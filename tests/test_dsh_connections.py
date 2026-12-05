"""The discovery socket and registry are real; the two desktop hosts are controlled."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from socketserver import UnixStreamServer
from tempfile import TemporaryDirectory
from threading import Event, Thread
from uuid import UUID, uuid4

import pytest

from apps.api import (
    agent_worker,
    chat_worker,
    db,
    dsh_bridge,
    execution_ledger,
    task_agent,
    worker,
)
from apps.api import runtime_binding_preflight as preflight
from apps.api.agent_execution import execution, saved_request
from apps.api.dsh_runtime_adapter import DshRuntimeAdapter
from apps.api.runtime_contract import AdapterError
from tests.fixtures.desktop_dsh import fixture_bridge
from tests.test_phase1_chat import conversation, messages, registry, send

API = "/api/v1/agent-runtime"


@contextmanager
def desktop_host(parent, discovery, name, *, before_reply=None):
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
            if before_reply:
                before_reply(method)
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
                                    "id": model,
                                    "reasoning": {
                                        "efforts": [{"id": "low"}, {"id": "high"}],
                                        "defaultEffort": "low",
                                    },
                                }
                                for model in (name, f"{name}-alternate")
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
def socket_discovery(monkeypatch):
    # Unix addresses on macOS are limited to 103 bytes.
    with TemporaryDirectory(prefix="pao-dsh-", dir="/tmp") as folder:
        parent = Path(folder).resolve()
        root = parent / "discovery"
        root.mkdir(mode=0o700)
        monkeypatch.setattr(dsh_bridge, "discovery_root", lambda: root)
        yield parent, root


@pytest.fixture
def profiles(socket_discovery):
    with ExitStack() as stack:
        yield tuple(
            stack.enter_context(desktop_host(*socket_discovery, name))
            for name in ("a", "b")
        )


def command(client, path, body=None, method="POST", *, key=None):
    return client.request(
        method, path, json=body, headers={"Idempotency-Key": key or uuid4().hex}
    )


def connect(client, bridge):
    response = command(
        client, API + "/dsh/connections", {"profile_id": bridge.instance_id}
    )
    assert response.is_success, response.text
    return response.json()


def default_binding(client, bindings_path, binding_id, revision=1):
    response = command(
        client,
        bindings_path.removesuffix("bindings") + "preferences",
        {
            "default_binding_id": binding_id,
            "backup_binding_id": None,
            "expected_revision": revision,
        },
        "PUT",
    )
    assert response.is_success, response.text
    return response.json()["revision"]


def new_binding(
    client, path, instance_id, *, projects=(), model="dsh-default", label="合成绑定"
):
    response = command(
        client,
        path,
        {
            "runtime_instance_id": instance_id,
            "display_name": label,
            "purposes": ["task"] if projects else ["chat"],
            "allow_organization": not projects,
            "project_ids": list(projects),
            "change_reason": "合成测试配置",
            "native_configuration": {"adapter_config_version": 1, "model": model},
        },
    )
    assert response.is_success, response.text
    return response.json()


def new_task(client, bot, project, title, *, binding_id=None):
    request = command(
        client,
        "/api/v1/requests",
        {"project_id": project, "title": title, "objective": "合成目标"},
    )
    assert request.is_success, request.text
    task = command(
        client,
        "/api/v1/tasks",
        {
            "request_id": request.json()["id"],
            "assignee_bot_id": bot,
            "title": title,
            "objective": "生成合成结果",
            "acceptance_criteria": ["返回合成回复"],
            "binding_id": binding_id,
        },
    )
    assert task.is_success, task.text
    return task.json()


def dsh_settings(instance, *, preference_revision=2, binding_revision=1):
    return {
        "runtime_instance_id": instance,
        "expected_preferences_revision": preference_revision,
        "expected_binding_revision": binding_revision,
        "native_configuration": {"model": "dsh-default", "thinking_level": "high"},
    }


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


@pytest.mark.parametrize("explicit", [True, False], ids=["explicit", "default"])
def test_task_dependencies_apply_owner_acl_before_display(client, profiles, explicit):
    (bridge, _, _, _), _ = profiles
    bot = registry(client)["personal-assistant"]["id"]
    instance = connect(client, bridge)["id"]
    bindings_path = f"/api/v1/bots/{bot}/agent-runtime-bindings"
    binding = new_binding(
        client, bindings_path, instance, projects=("atlas", "field-notes")
    )["id"]
    default_binding(client, bindings_path, binding)
    pinned = binding if explicit else None
    public = new_task(client, bot, "atlas", "合成可见任务", binding_id=pinned)
    private = new_task(client, bot, "field-notes", "合成撤权任务", binding_id=pinned)
    if not explicit:
        unrelated = new_task(client, bot, "documents", "默认绑定范围外")
        assert unrelated["binding_id"] is None
    for task in (public, private):
        assert task["status"] == "queued" and task["binding_id"] == pinned
        assert task["attempt"] == 0
    instance_path = f"{API}/instances/{instance}"
    dependency_path = instance_path + "/dependencies"
    assert {task["id"] for task in client.get(dependency_path).json()["tasks"]} == {
        public["id"],
        private["id"],
    }
    with db.command() as conn:
        conn.execute(
            "UPDATE owner_projects SET valid_until=now() WHERE owner_id=%s AND project_id='field-notes'",
            (db.OWNER,),
        )
    assert client.get(f"/api/v1/tasks/{private['id']}").status_code == 403
    dependencies = client.get(dependency_path)
    assert dependencies.json()["tasks"] == [
        {"id": public["id"], "title": public["title"]}
    ]
    assert dependencies.json()["has_hidden_tasks"] is True

    unbind_path = f"{bindings_path}/{binding}"
    blocked = command(client, unbind_path, method="DELETE")
    assert blocked.status_code == 409
    assert public["title"] in blocked.json()["detail"]
    assert "更换运行绑定" in blocked.json()["detail"]
    assert "无法查看" in blocked.json()["detail"]
    for response in (dependencies, blocked):
        assert private["id"] not in response.text
        assert private["title"] not in json.dumps(response.json(), ensure_ascii=False)
    assert (
        client.get(bindings_path).json()["preferences"]["default_binding_id"] == binding
    )

    assert command(
        client, f"/api/v1/tasks/{public['id']}/cancel", {"reason": "合成结束"}
    ).is_success
    blocked = command(client, unbind_path, method="DELETE")
    assert blocked.status_code == 409 and "无法查看" in blocked.json()["detail"]
    assert public["title"] not in blocked.json()["detail"]
    # A retired Bot no longer appears in the list of editable binding dependencies.
    with db.command() as conn:
        conn.execute("UPDATE bots SET lifecycle='retired' WHERE id=%s", (bot,))
    assert client.get(dependency_path).json()["bots"] == []
    removal = command(client, instance_path, method="DELETE")
    assert removal.status_code == 409 and "任务和会话" in removal.json()["detail"]
    assert private["id"] not in removal.text
    assert private["title"] not in removal.json()["detail"]


@pytest.mark.parametrize("switch_profile", [False, True], ids=["same", "switch"])
def test_saving_dsh_keeps_task_only_default_scope(client, profiles, switch_profile):
    (a, _, _, _), (b, _, _, _) = profiles
    bot = registry(client)["personal-assistant"]
    first = connect(client, a)["id"]
    selected = connect(client, b)["id"] if switch_profile else first
    path = f"/api/v1/bots/{bot['id']}"
    bindings_path = path + "/agent-runtime-bindings"
    chat_binding = new_binding(client, bindings_path, selected)
    task_binding = new_binding(client, bindings_path, first, projects=("atlas",))
    default_binding(client, bindings_path, task_binding["id"])
    queued = new_task(client, bot["id"], "atlas", "保存前后核对同一任务")
    with db.transaction() as conn:
        profile = conn.execute(
            "SELECT current_profile_version_id FROM bots WHERE id=%s", (bot["id"],)
        ).fetchone()["current_profile_version_id"]
    request = preflight.ExecutionRequest(
        UUID(bot["id"]), profile, "task", queued["project_id"]
    )
    assert str(preflight.select(request).binding_id) == task_binding["id"]
    saved = command(
        client,
        path + "/dsh-configuration",
        dsh_settings(selected, binding_revision=0 if switch_profile else 1),
        "PUT",
    )
    assert saved.is_success, saved.text
    binding = saved.json()
    assert (binding["id"] == task_binding["id"]) != switch_profile
    assert binding["id"] != chat_binding["id"]
    assert binding["version"]["purposes"] == ["task"]
    assert binding["version"]["allow_organization"] is False
    assert binding["version"]["project_ids"] == ["atlas"]
    assert binding["version"]["version_number"] == (1 if switch_profile else 2)
    assert binding["version"]["native_configuration"]["thinking_level"] == "high"
    assert str(preflight.select(request).binding_id) == binding["id"]
    with pytest.raises(AdapterError) as denied:
        preflight.select(replace(request, project_id="field-notes"))
    assert denied.value.error.code == "permission_denied"
    assert chat_binding in client.get(bindings_path).json()["bindings"]


@pytest.mark.parametrize("change", ["unchanged", "instance", "acl", "binding"])
def test_dsh_save_revalidates_after_unlocked_catalog(client, socket_discovery, change):
    waiting, release = Event(), Event()

    def pause(method):
        if method == "session/modelCatalog":
            waiting.set()
            assert release.wait(6)

    with desktop_host(*socket_discovery, "a", before_reply=pause) as (
        bridge,
        _,
        _,
        calls,
    ):
        instance = connect(client, bridge)
        bot = registry(client)["personal-assistant"]["id"]
        path = f"/api/v1/bots/{bot}"
        bindings_path = path + "/agent-runtime-bindings"
        binding = new_binding(
            client, bindings_path, instance["id"], projects=("atlas",)
        )
        default_binding(client, bindings_path, binding["id"])
        body = dsh_settings(instance["id"])
        key = uuid4().hex
        with ThreadPoolExecutor(2) as pool:
            saving = pool.submit(
                command, client, path + "/dsh-configuration", body, "PUT", key=key
            )
            try:
                assert waiting.wait(4)
                project = pool.submit(
                    command,
                    client,
                    "/api/v1/projects",
                    {"title": "目录等待期间的组织写入"},
                )
                assert project.result(timeout=2).status_code == 201
                if change == "instance":
                    # Even an enabled -> enabled command increases the revision checked at commit.
                    changed = command(
                        client,
                        f"{API}/instances/{instance['id']}/enabled",
                        {
                            "enabled": True,
                            "expected_revision": instance["revision"],
                            "reason": "合成并发修改",
                        },
                        "PUT",
                    )
                    assert changed.is_success, changed.text
                elif change == "acl":
                    with db.command() as conn:
                        conn.execute(
                            "UPDATE owner_projects SET valid_until=now() WHERE owner_id=%s AND project_id='atlas'",
                            (db.OWNER,),
                        )
                elif change == "binding":
                    changed = command(
                        client,
                        f"{bindings_path}/{binding['id']}/versions",
                        {
                            "display_name": "合成并发版本",
                            "purposes": ["task"],
                            "allow_organization": False,
                            "project_ids": ["atlas"],
                            "change_reason": "合成并发修改",
                            "native_configuration": {
                                "model": "dsh-default",
                                "thinking_level": "low",
                            },
                            "expected_revision": 1,
                        },
                    )
                    assert changed.is_success, changed.text
                assert not saving.done()
            finally:
                release.set()
            response = saving.result(timeout=5)
        assert (
            response.status_code
            == {"unchanged": 200, "instance": 409, "acl": 403, "binding": 409}[change]
        ), response.text
        if change == "unchanged":
            assert response.json()["version"]["version_number"] == 2
            observed = list(calls)
            replay = command(client, path + "/dsh-configuration", body, "PUT", key=key)
            assert replay.json() == response.json()
            assert calls == observed
        else:
            (current,) = [
                item
                for item in client.get(bindings_path).json()["bindings"]
                if item["id"] == binding["id"]
            ]
            assert current["version"]["native_configuration"]["thinking_level"] == (
                "low" if change == "binding" else None
            )


def test_registered_dsh_identity_is_immutable(client, profiles):
    import psycopg

    (profile, *_), _ = profiles
    instance = connect(client, profile)
    with (
        pytest.raises(psycopg.errors.RaiseException, match="immutable history"),
        db.transaction() as conn,
    ):
        conn.execute(
            "UPDATE runtime_instances SET dsh_profile_id=%s WHERE id=%s",
            ("0" * 32, instance["id"]),
        )


def test_queue_dependency_when_only_backup_can_run(client, profiles):
    (primary, _, _, _), (backup, _, _, _) = profiles
    bot = registry(client)["personal-assistant"]["id"]
    primary_instance = connect(client, primary)
    backup_instance = connect(client, backup)
    path = f"/api/v1/bots/{bot}/agent-runtime-bindings"
    primary_bind = new_binding(client, path, primary_instance["id"], projects=["atlas"])
    backup_bind = new_binding(client, path, backup_instance["id"], projects=["atlas"])
    prefs = command(
        client,
        path.removesuffix("bindings") + "preferences",
        {
            "default_binding_id": primary_bind["id"],
            "backup_binding_id": backup_bind["id"],
            "expected_revision": 1,
        },
        "PUT",
    )
    assert prefs.is_success, prefs.text
    off = command(
        client,
        f"{API}/instances/{primary_instance['id']}/enabled",
        {
            "reason": "合成停用",
            "enabled": False,
            "expected_revision": primary_instance["revision"],
        },
        "PUT",
    )
    assert off.is_success, off.text
    task = new_task(client, bot, "atlas", "合成排队任务")
    with db.transaction() as conn:
        current = conn.execute(
            "SELECT current_profile_version_id FROM bots WHERE id=%s", (bot,)
        ).fetchone()
    req = preflight.ExecutionRequest(
        UUID(bot), current["current_profile_version_id"], "task", "atlas"
    )
    choice = preflight.select(req)
    assert (
        choice.selected_by == "backup" and str(choice.binding_id) == backup_bind["id"]
    )
    deps = client.get(f"{API}/instances/{backup_instance['id']}/dependencies").json()
    unbound = command(client, path + "/" + backup_bind["id"], method="DELETE")
    assert task["id"] in {row["id"] for row in deps["tasks"]}
    assert unbound.status_code == 409


def test_retrying_request_returns_success_receipt_after_bot_archive(client, profiles):
    (a, *_), _ = profiles
    row = connect(client, a)
    bot = registry(client)["personal-assistant"]["id"]
    path = f"/api/v1/bots/{bot}"
    key = uuid4().hex
    body = dsh_settings(row["id"], preference_revision=1, binding_revision=0)
    first = command(client, path + "/dsh-configuration", body, "PUT", key=key)
    assert first.is_success, first.text
    archived = command(
        client,
        path + "/lifecycle",
        {"lifecycle": "archived", "reason": "归档合成测试成员"},
    )
    assert archived.is_success, archived.text
    replay = command(client, path + "/dsh-configuration", body, "PUT", key=key)
    assert replay.is_success, replay.text
    assert replay.json() == first.json()


def test_finished_attempt_is_not_a_dependency_of_retry_using_new_default(
    client, profiles, monkeypatch
):
    (left, *_), (right, *_) = profiles
    a, b = connect(client, left), connect(client, right)
    bot = registry(client)["personal-assistant"]["id"]
    path = f"/api/v1/bots/{bot}/agent-runtime-bindings"
    old = new_binding(client, path, a["id"], projects=["atlas"])
    new = new_binding(client, path, b["id"], projects=["atlas"])
    rev = default_binding(client, path, old["id"])
    task = new_task(client, bot, "atlas", "跨绑定重试的合成任务")

    def temporarily_unavailable(*_):
        raise AdapterError("runtime_unavailable", "派发前暂不可用")

    with monkeypatch.context() as mock:
        mock.setattr(DshRuntimeAdapter, "prepare_session", temporarily_unavailable)
        assert worker.claim_one() and worker.finish_one() and worker.finish_one()
    taskpath = "/api/v1/tasks/" + task["id"]
    view = client.get(taskpath).json()
    assert view["status"] == "failed" and view["retryable"], (
        view["status"],
        view.get("error_message"),
    )
    default_binding(client, path, new["id"], rev)
    retried = command(client, taskpath + "/retry", {"reason": "使用新默认绑定"})
    assert retried.is_success, retried.text
    assert worker.claim_one() and worker.finish_one()
    claim = agent_worker.claim(agent_worker.candidate("task"))
    with db.transaction() as conn:
        invocation, session = execution_ledger.load(conn, claim.invocation_id)
        request = saved_request(invocation, session)
    _, _, _, selected = execution.prepare(claim, request, task_agent.task_input)
    assert str(selected.binding_id) == new["id"]
    deps = client.get(f"{API}/instances/{a['id']}/dependencies").json()
    unbind = command(client, path + "/" + old["id"], method="DELETE")
    assert deps["tasks"] == []
    assert unbind.is_success, unbind.text
