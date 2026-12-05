"""The discovery socket and registry are real; the two desktop hosts are controlled."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from socketserver import UnixStreamServer
from tempfile import TemporaryDirectory
from threading import Thread
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from apps.api import chat_worker, dsh_bridge, main, runtime_registry
from tests.fixtures.desktop_dsh import fixture_bridge
from tests.fixtures.organization import seed_organization
from tests.test_phase1_chat import conversation, messages, registry, send

API = "/api/v1/agent-runtime"


@contextmanager
def desktop_host(parent, discovery, name):
    bridge = fixture_bridge(
        parent, name, prefix=f"session-{name}-", preset=f"preset-{name}"
    )
    record = bridge.model_dump(by_alias=True)
    directory = discovery / bridge.instance_id
    directory.mkdir(mode=0o700)
    manifest = directory / "bridge.json"

    def publish():
        manifest.write_text(json.dumps(record))
        manifest.chmod(0o600)

    publish()
    workspace = {}
    sessions = {}
    operations = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            raw = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            method, args = raw["method"], raw["payload"]["args"].get("request", {})
            assert self.path == f"/api/{method}" and raw["type"] == "client-request"
            operations.append((method, args))
            if method == "bridge/handshake":
                value = record
            elif method == "session/modelCatalog":
                value = {
                    "default": {
                        "provider": name,
                        "model": name,
                        "reasoningEffort": "low",
                    },
                    "routableProviders": [name],
                    "groups": [
                        {
                            "id": name,
                            "models": [
                                {
                                    "id": name,
                                    "reasoning": {
                                        "efforts": [{"id": "low"}, {"id": "high"}],
                                        "defaultEffort": "low",
                                    },
                                }
                            ],
                        }
                    ],
                }
            elif method == "permissionPresets/catalog":
                modes = (
                    ["read-only", "workspace-write"] if name == "a" else ["read-only"]
                )
                value = {"options": [{"value": mode} for mode in modes]}
            elif method == "workspace/create":
                link = next(Path(bridge.workspace_root).joinpath(".targets").iterdir())
                assert str(link.readlink()) == args["path"]
                workspace.update(
                    workspaceId=f"workspace-{name}", path=args["path"], sessionIds=[]
                )
                value = {"workspace": workspace}
            elif method == "session/create":
                assert args["workspaceId"] == workspace["workspaceId"]
                assert args["sessionId"].startswith(bridge.session_prefix)
                workspace["sessionIds"].append(args["sessionId"])
                sessions[args["sessionId"]] = args["permission"]
                value = {
                    "sessionId": args["sessionId"],
                    "agentPreset": bridge.agent_preset,
                }
            elif method == "session/projections":
                value = {
                    "kind": "sequenced",
                    "values": {
                        "agentPreset": bridge.agent_preset,
                        "workingDirectory": workspace["path"],
                        "permissions": {"currentValue": sessions[args["sessionId"]]},
                    },
                }
            elif method == "session/selectModel":
                value = {
                    "selected": {
                        "provider": name,
                        "model": name,
                        "reasoningEffort": args["selection"]["reasoning"],
                    }
                }
            elif method == "session/prompt":
                assert (
                    args["sessionId"] in sessions and args["selection"]["model"] == name
                )
                value = {"accepted": True}
            elif method == "session/events":
                assert args["address"]["sessionId"] in sessions
                request_id = next(
                    source["requestId"]
                    for rpc, source in reversed(operations)
                    if rpc == "session/prompt"
                )
                value = {
                    "records": [
                        {"event": event}
                        for event in (
                            {
                                "type": "turn/start",
                                "data": {"turn": 1, "requestId": request_id},
                            },
                            {
                                "type": "user/message",
                                "data": {"turn": 1, "source": {"rpcId": request_id}},
                            },
                            {
                                "type": "assistant/message",
                                "data": {
                                    "turn": 1,
                                    "message": {
                                        "content": [
                                            {"type": "text", "text": f"reply-{name}"}
                                        ]
                                    },
                                },
                            },
                            {
                                "type": "turn/end",
                                "data": {"turn": 1, "reason": {"kind": "completed"}},
                            },
                        )
                    ]
                }
            else:
                assert method == "session/rename", method
                value = None
            reply = json.dumps({"result": {"ok": True, "value": value}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(reply)

    with UnixStreamServer(bridge.socket_path, Handler) as server:
        Path(bridge.socket_path).chmod(0o600)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield bridge, record, publish, operations
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def profiles(monkeypatch):
    # Unix addresses on macOS are limited to 103 bytes.
    with (
        TemporaryDirectory(prefix="pao-dsh-", dir="/tmp") as folder,
        ExitStack() as stack,
    ):
        parent = Path(folder).resolve()
        root = parent / "discovery"
        root.mkdir(mode=0o700)
        monkeypatch.setattr(dsh_bridge, "discovery_root", lambda: root)
        yield tuple(
            stack.enter_context(desktop_host(parent, root, name)) for name in ("a", "b")
        )


def command(client, path, body=None, method="POST"):
    return client.request(
        method, path, json=body, headers={"Idempotency-Key": uuid4().hex}
    )


def connect(client, bridge, **extra):
    response = command(
        client, API + "/dsh/connections", {"profile_id": bridge.instance_id, **extra}
    )
    assert response.is_success, response.text
    return response.json()


def test_verified_profiles_are_reused_concurrently_and_route_catalog_and_worker(
    client, profiles
):
    (a, record, publish, calls_a), (b, _, _, calls_b) = profiles
    discovery = client.get(API + "/dsh/profiles").json()
    assert {profile["id"] for profile in discovery["profiles"]} == {
        a.instance_id,
        b.instance_id,
    }
    assert discovery["issues"] == []
    with ThreadPoolExecutor(6) as pool:
        ids = {
            result["id"] for result in pool.map(lambda _: connect(client, a), range(6))
        }
    assert len(ids) == 1
    first = ids.pop()
    record["connectionId"] = str(uuid4())
    publish()
    assert connect(client, a)["id"] == first
    second = connect(client, b)["id"]
    assert first != second

    catalog = lambda ident: client.get(f"{API}/instances/{ident}/configuration").json()[
        "choices"
    ]
    assert catalog(first)["default_model_label"] == "a"
    assert catalog(second)["default_model_label"] == "b"
    health_a = client.get(f"{API}/instances/{first}/health").json()
    health_b = client.get(f"{API}/instances/{second}/health").json()
    assert health_a["observed_permission_modes"] == ["read-only", "workspace-write"]
    assert health_b["observed_permission_modes"] == ["read-only"]

    bot = registry(client)["personal-assistant"]
    save = command(
        client,
        f"/api/v1/bots/{bot['id']}/dsh-configuration",
        {
            "runtime_instance_id": second,
            "expected_preferences_revision": 1,
            "native_configuration": {"model": "dsh-default", "thinking_level": "high"},
        },
        "PUT",
    )
    assert save.is_success, save.text
    binding = save.json()["id"]
    chat = conversation(client, bot["id"])
    assert send(client, chat, text="合成验收").status_code == 201
    dependencies = f"{API}/instances/{second}/dependencies"
    bot_use = client.get(dependencies).json()["bots"]
    assert [(row["bot_id"], row["binding_id"]) for row in bot_use] == [
        (str(bot["id"]), binding)
    ]
    assert (
        command(client, f"{API}/instances/{second}", method="DELETE").status_code == 409
    )

    unbind = f"/api/v1/bots/{bot['id']}/agent-runtime-bindings/{binding}"
    assigned = chat_worker.claim()
    assert assigned
    assert command(client, unbind, method="DELETE").status_code == 409
    chat_worker.generate(assigned)
    assert messages(client, chat)[-1]["content"]["text"] == "reply-b"
    before = client.get(f"/api/v1/conversations/{chat['id']}/agent-session").json()
    assert (
        before["native_session_id"].startswith(b.session_prefix)
        and before["reasoning"] == "high"
    )
    assert send(client, chat, text="第二轮").status_code == 201
    chat_worker.generate(chat_worker.claim())
    assert messages(client, chat)[-1]["content"]["text"] == "reply-b"
    prompts = [
        args["sessionId"] for method, args in calls_b if method == "session/prompt"
    ]
    assert prompts == [before["native_session_id"]] * 2
    assert not any(
        method.startswith("workspace/") or method == "session/prompt"
        for method, _ in calls_a
    )

    assert command(client, unbind, method="DELETE").is_success
    removed = command(client, f"{API}/instances/{second}", method="DELETE")
    assert removed.json() == {"preserved": True}
    assert second not in {row["id"] for row in client.get(API + "/instances").json()}
    assert client.get(f"{API}/instances/{second}").json()["removed_at"]
    assert not any(method == "session/archive" for method, _ in calls_b)


def test_legacy_pick_and_removal_keep_discovery_read_only(client, profiles):
    (a, _, _, _), (b, _, _, _) = profiles
    old = command(
        client,
        API + "/instances",
        {
            "agent_type_id": "dsh.desktop",
            "instance_key": "old-dsh",
            "display_name": "旧登记",
        },
    ).json()["id"]
    assert (
        client.get(f"{API}/instances/{old}/health").json()["reason"]
        == "bridge/legacy-profile"
    )
    assert not any(
        profile["runtime_instance_id"]
        for profile in client.get(API + "/dsh/profiles").json()["profiles"]
    )
    assert connect(client, a, legacy_instance_id=old)["id"] == old
    assert connect(client, a)["id"] == old
    assert connect(client, b)["id"] != old
    response = command(client, f"{API}/instances/{old}", method="DELETE")
    assert response.json() == {"preserved": False}
    assert client.get(f"{API}/instances/{old}").status_code == 404
    other = command(
        client,
        API + "/instances",
        {
            "agent_type_id": "dsh.desktop",
            "instance_key": "other-legacy",
            "display_name": "另一个旧登记",
        },
    ).json()["id"]
    runtime_registry.recover_legacy_connections()
    assert client.get(f"{API}/instances/{other}").json()["dsh_profile_id"] is None
    assert connect(client, a)["id"] != old


def test_discovery_rejects_wrong_mode_and_stale_handshake(profiles):
    (a, _, _, calls), (b, record, _, _) = profiles
    Path(a.socket_path).chmod(0o666)
    record["connectionId"] = str(uuid4())
    result = dsh_bridge.discover()
    assert result.bridges == []
    assert {item.profile_id: item.code for item in result.issues} == {
        a.instance_id: "bridge/unsafe-discovery",
        b.instance_id: "bridge/stale-discovery",
    }
    assert calls == []


def test_startup_keeps_legacy_binding_and_read_only_discovery_respects_removal(
    isolated_database, profiles, monkeypatch
):
    (bridge, _, _, _), _ = profiles
    seed_organization()
    monkeypatch.setattr(
        dsh_bridge, "discover", lambda: dsh_bridge.Discovery([bridge], [])
    )
    with TestClient(
        main.app, base_url="http://localhost", client=("127.0.0.1", 9100)
    ) as client:
        (instance,) = client.get(API + "/instances").json()
        assert instance["instance_key"] == "dsh-desktop"
        assert instance["dsh_profile_id"] == bridge.instance_id
        for bot in registry(client).values():
            base = f"/api/v1/bots/{bot['id']}/agent-runtime-bindings"
            bindings = client.get(base).json()
            for binding in bindings["bindings"]:
                assert binding["runtime_instance_id"] == instance["id"]
                assert command(
                    client, f"{base}/{binding['id']}", method="DELETE"
                ).is_success
        assert command(
            client, f"{API}/instances/{instance['id']}", method="DELETE"
        ).json() == {"preserved": True}
        stale = command(
            client,
            API + "/instances",
            {
                "agent_type_id": "dsh.desktop",
                "instance_key": "unused-legacy",
                "display_name": "旧空登记",
            },
        ).json()
        runtime_registry.recover_legacy_connections()
        assert (
            client.get(f"{API}/instances/{stale['id']}").json()["dsh_profile_id"]
            is None
        )
        assert (
            client.get(API + "/dsh/profiles").json()["profiles"][0][
                "runtime_instance_id"
            ]
            is None
        )
        assert connect(client, bridge)["id"] not in (stale["id"], instance["id"])
