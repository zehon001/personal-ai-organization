"""The discovery socket and registry are real; the two desktop hosts are controlled."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from socketserver import UnixStreamServer
from tempfile import TemporaryDirectory
from threading import Thread
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from apps.api import (
    agent_runtime_bindings,
    bootstrap,
    chat_worker,
    db,
    dsh_agent,
    dsh_bridge,
    main,
    runtime_registry,
    worker,
)
from tests.fixtures.chat import conversation, messages, registry, send
from tests.fixtures.desktop_dsh import fixture_bridge
from tests.fixtures.http import get, save
from tests.fixtures.organization import seed_organization
from tests.fixtures.runtime import base, choices, payload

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
    workspaces = {}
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
                targets = Path(bridge.workspace_root).joinpath(".targets")
                assert any(
                    str(link.readlink()) == args["path"] for link in targets.iterdir()
                )
                workspace_id = f"workspace-{name}-{len(workspaces)}"
                workspace = {
                    "workspaceId": workspace_id,
                    "path": args["path"],
                    "sessionIds": [],
                }
                workspaces[workspace_id] = workspace
                value = {"workspace": workspace}
            elif method == "session/create":
                workspace = workspaces[args["workspaceId"]]
                assert args["sessionId"].startswith(bridge.session_prefix)
                workspace["sessionIds"].append(args["sessionId"])
                sessions[args["sessionId"]] = (workspace, args["permission"])
                value = {
                    "sessionId": args["sessionId"],
                    "agentPreset": bridge.agent_preset,
                }
            elif method == "session/projections":
                workspace, permission = sessions[args["sessionId"]]
                value = {
                    "kind": "sequenced",
                    "values": {
                        "agentPreset": bridge.agent_preset,
                        "workingDirectory": workspace["path"],
                        "permissions": {"currentValue": permission},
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
                    and source["sessionId"] == args["address"]["sessionId"]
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
    configure_path = f"/api/v1/bots/{bot['id']}/dsh-configuration"
    preview = client.get(
        configure_path + "/preview", params={"runtime_instance_id": second}
    ).json()
    save = command(
        client,
        configure_path,
        {
            "runtime_instance_id": second,
            "expected_preferences_revision": 1,
            "expected_scope_version_id": preview["scope_version_id"],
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


@pytest.mark.parametrize("shared", [False, True], ids=["task-only", "mixed"])
def test_saving_dsh_chat_keeps_task_routes_versions_queue_and_history(
    client, profiles, shared, monkeypatch
):
    (a, _, _, calls_a), (b, _, _, calls_b) = profiles
    first, second = connect(client, a), connect(client, b)
    bot = registry(client)["personal-assistant"]
    path = base(bot)
    primary = save(
        client,
        path,
        payload(
            first["id"],
            "任务默认",
            purposes=["chat", "task"] if shared else ["task"],
            allow_organization=shared,
        ),
    )
    backup = save(
        client,
        path,
        payload(second["id"], "任务备用", purposes=["task"], allow_organization=False),
    )
    assert choices(client, bot, primary["id"], backup["id"], revision=1).is_success
    assert (
        choices(client, bot, primary["id"], revision=1, purpose="chat").is_success
        == shared
    )
    if shared:
        old = conversation(client, bot["id"])
        assert send(client, old, text="旧聊天第一轮").status_code == 201
        chat_worker.generate(chat_worker.claim())
        old_session = get(client, f"conversations/{old['id']}/agent-session")
        old_history = messages(client, old)

    def queue(title):
        request = save(
            client,
            "requests",
            {"project_id": "atlas", "title": title, "objective": title},
        )
        result = save(
            client,
            "tasks",
            {
                "request_id": request["id"],
                "assignee_bot_id": bot["id"],
                "title": title,
                "objective": title,
                "execution_mode": "agent_runtime",
            },
        )
        return result["id"]

    queued = queue("保存前排队")
    config = f"bots/{bot['id']}/dsh-configuration"
    task_choices = get(client, path)["preferences"]["task"]
    assert task_choices["default_binding_id"] == primary["id"]
    assert task_choices["backup_binding_id"] == backup["id"]
    commit_route = agent_runtime_bindings.save_preferences

    def conflicting_update(*args):
        commit_route(*args)
        raise HTTPException(409, "合成一致性冲突")

    for instance in (first, second):
        preview = get(client, config + "/preview?runtime_instance_id=" + instance["id"])
        assert preview["pending_task_count"] == 1
        assert preview["preferences"]["task"] == task_choices
        body = {
            "runtime_instance_id": instance["id"],
            "expected_preferences_revision": preview["preferences"]["chat"]["revision"],
            "expected_scope_version_id": preview["scope_version_id"],
            "native_configuration": {"model": "dsh-default", "thinking_level": "high"},
        }
        before = get(client, path)
        for change, status in (
            ({"expected_scope_version_id": str(uuid4())}, 409),
            (
                {"native_configuration": {"native_permission": "danger-full-access"}},
                403,
            ),
        ):
            response = client.put(
                "/api/v1/" + config,
                json={**body, **change},
                headers={"Idempotency-Key": uuid4().hex},
            )
            assert response.status_code == status, response.text
            assert get(client, path) == before
        key = "save-chat-" + instance["id"]
        if instance == first:
            with monkeypatch.context() as failure:
                failure.setattr(
                    agent_runtime_bindings, "save_preferences", conflicting_update
                )
                response = client.put(
                    "/api/v1/" + config, json=body, headers={"Idempotency-Key": key}
                )
                assert response.status_code == 409, response.text
            assert get(client, path) == before
        change = save(client, config, body, method="PUT", key=key)
        assert change["version"]["purposes"] == ["chat"]
        assert change["id"] not in (primary["id"], backup["id"])
        assert save(client, config, body, method="PUT", key=key) == change
        updated = get(client, path)
        assert updated["preferences"]["chat"]["default_binding_id"] == change["id"]
        assert updated["preferences"]["task"] == task_choices
        assert primary in updated["bindings"] and backup in updated["bindings"]

    after = queue("保存后提交")
    artifacts = {}
    for task in (queued, after):
        assert worker.claim_one()
        assert worker.finish_one()
        assert worker.finish_one()
        details = get(client, f"tasks/{task}")
        assert details["status"] == "completed", details
        assert details["artifacts"][0]["content"] == "reply-a"
        artifacts[task] = details["artifacts"]
        with db.transaction() as conn:
            session = conn.execute(
                "SELECT runtime_binding_version_id, selection FROM agent_sessions WHERE task_run_id=%s",
                (details["runs"][0]["id"],),
            ).fetchone()
        assert session["runtime_binding_version_id"] == UUID(primary["version"]["id"])
        assert session["selection"]["permission_snapshot"]["permission"] == "read-only"

    new = conversation(client, bot["id"], project=None)
    assert send(client, new, text="新聊天走新 Profile").status_code == 201
    chat_worker.generate(chat_worker.claim())
    assert messages(client, new)[-1]["content"]["text"] == "reply-b"
    assert (
        get(client, f"conversations/{new['id']}/agent-session")["reasoning"] == "high"
    )
    if shared:
        assert send(client, old, text="恢复旧聊天").status_code == 201
        chat_worker.generate(chat_worker.claim())
        assert messages(client, old)[: len(old_history)] == old_history
        resumed = get(client, f"conversations/{old['id']}/agent-session")
        assert resumed["native_session_id"] == old_session["native_session_id"]
        assert (
            resumed["runtime_binding_version_id"]
            == old_session["runtime_binding_version_id"]
        )
        assert resumed["reasoning"] == "low"
    assert sum(method == "session/prompt" for method, _ in calls_a) == (
        4 if shared else 2
    )
    assert sum(method == "session/prompt" for method, _ in calls_b) == 1
    for task, expected in artifacts.items():
        assert get(client, f"tasks/{task}")["artifacts"] == expected


def test_new_chat_preflight_explains_dsh_default_drift_without_changing_pins(
    client, profiles, monkeypatch
):
    (bridge, _, _, calls), _ = profiles
    instance = connect(client, bridge)
    bot = registry(client)["personal-assistant"]
    route = f"bots/{bot['id']}/dsh-configuration"
    prior = get(client, route + "/preview?runtime_instance_id=" + instance["id"])
    save(
        client,
        route,
        {
            "runtime_instance_id": instance["id"],
            "expected_preferences_revision": prior["preferences"]["chat"]["revision"],
            "expected_scope_version_id": prior["scope_version_id"],
            "native_configuration": {"model": "dsh-default", "thinking_level": "high"},
        },
        method="PUT",
    )
    preflight = f"bots/{bot['id']}/agent-runtime-preflight"
    before = get(client, preflight)
    assert before["model"] == before["provider"] == "a"
    assert before["reasoning"] == "high"
    old = conversation(client, bot["id"])
    assert send(client, old, text="先固定旧模型").status_code == 201
    chat_worker.generate(chat_worker.claim())
    fixed = get(client, f"conversations/{old['id']}/agent-session")
    assert fixed["native_configuration_confirmed"] and fixed["native_turn_accepted_at"]

    original_catalog = dsh_agent.catalog
    with dsh_agent.use_bridge(bridge):
        old_models, default = original_catalog()
    new_model = dsh_agent.ModelOption(
        provider="replacement",
        model="b",
        label="新默认",
        reasoning="low",
        efforts=["low"],
    )
    models = [*old_models, new_model]
    monkeypatch.setattr(dsh_agent, "catalog", lambda: (models, new_model))
    rejected = get(client, preflight)
    assert not rejected["binding_id"]
    assert rejected["error"]["code"] == "configuration_error"
    assert "b 不支持推理档 high" in rejected["error"]["message"]
    assert "可选档位为 low" in rejected["error"]["message"]

    new_chat = conversation(client, bot["id"])
    before_dispatch = len([1 for method, _ in calls if method == "session/prompt"])
    assert send(client, new_chat, text="新聊天等待修正").status_code == 201
    chat_worker.generate(chat_worker.claim())
    failed = messages(client, new_chat)[-1]
    assert failed["delivery_status"] == "failed"
    assert "可选档位为 low" in failed["invocation"]["failure_reason"]
    assert (
        len([1 for method, _ in calls if method == "session/prompt"]) == before_dispatch
    )

    assert send(client, old, text="续接固定上下文").status_code == 201
    chat_worker.generate(chat_worker.claim())
    old_reply = messages(client, old)[-1]
    assert old_reply["delivery_status"] == "completed"
    assert old_reply["invocation"]["native_turn_accepted"]
    old_prompt = next(
        body for method, body in reversed(calls) if method == "session/prompt"
    )
    assert old_prompt["selection"] == {
        "provider": "a",
        "model": "a",
        "reasoning": "high",
    }
    assert old_prompt["sessionId"] == fixed["native_session_id"]

    monkeypatch.setattr(dsh_agent, "catalog", lambda: (models, None))
    assert "暂无可用的默认模型" in get(client, preflight)["error"]["message"]
    monkeypatch.setattr(dsh_agent, "catalog", lambda: (models, default))
    assert get(client, preflight)["reasoning"] == "high"
    save(
        client,
        f"conversations/{new_chat['id']}/invocations/{failed['invocation']['id']}/retry",
        {},
    )
    chat_worker.generate(chat_worker.claim())
    assert messages(client, new_chat)[-1]["content"]["text"] == "reply-a"


@pytest.mark.parametrize(
    ("default_purposes", "backup_purposes", "invalid", "pending"),
    [
        pytest.param(["chat", "task"], ["chat", "task"], None, {}, id="shared-pair"),
        pytest.param(
            ["chat"],
            None,
            None,
            {"task": {"default": "purpose_mismatch"}},
            id="chat-only",
        ),
        pytest.param(
            ["task"],
            None,
            None,
            {"chat": {"default": "purpose_mismatch"}},
            id="task-only",
        ),
        pytest.param(
            ["chat"],
            ["task"],
            None,
            {
                "chat": {"backup": "purpose_mismatch"},
                "task": {
                    "default": "purpose_mismatch",
                    "backup": "default_unavailable",
                },
            },
            id="opposite-purposes",
        ),
        pytest.param(
            ["chat", "task"],
            ["task"],
            None,
            {"chat": {"backup": "purpose_mismatch"}},
            id="backup-task-only",
        ),
        pytest.param(
            ["chat", "task"],
            ["chat", "task"],
            "default_disabled",
            {
                purpose: {
                    "default": "binding_disabled",
                    "backup": "default_unavailable",
                }
                for purpose in ("chat", "task")
            },
            id="disabled-default",
        ),
        pytest.param(
            ["chat", "task"],
            ["chat", "task"],
            "backup_disabled",
            {purpose: {"backup": "binding_disabled"} for purpose in ("chat", "task")},
            id="disabled-backup",
        ),
        pytest.param(
            ["chat", "task"],
            None,
            "instance_removed",
            {purpose: {"default": "instance_disabled"} for purpose in ("chat", "task")},
            id="removed-instance",
        ),
        pytest.param(
            ["chat", "task"],
            None,
            "configuration_missing",
            {
                purpose: {"default": "configuration_missing"}
                for purpose in ("chat", "task")
            },
            id="unconfigured-version",
        ),
    ],
)
def test_upgrade_preserves_legacy_routing_ids_revisions_and_event_history(
    client, native_reply, caplog, default_purposes, backup_purposes, invalid, pending
):
    bot = registry(client)["personal-assistant"]
    path = base(bot)
    directory = get(client, path)
    primary = next(
        row
        for row in directory["bindings"]
        if row["id"] == directory["preferences"]["chat"]["default_binding_id"]
    )
    instance = primary["runtime_instance_id"]
    old_chat = conversation(client, bot["id"])
    sent = send(client, old_chat, text="旧版合成验收")
    assert sent.status_code == 201, sent.text
    chat_worker.generate(chat_worker.claim())
    reply = messages(client, old_chat)[-1]
    assert reply["delivery_status"] == "completed"
    task = save(
        client, f"messages/{sent.json()['id']}/create-task", {"objective": "旧任务快照"}
    )
    assert worker.claim_one() and worker.finish_one() and worker.finish_one()
    assert get(client, f"tasks/{task['id']}")["status"] == "completed"

    if default_purposes != primary["version"]["purposes"]:
        save(
            client,
            f"{path}/{primary['id']}/versions",
            payload(
                None,
                "变更旧默认用途",
                purposes=default_purposes,
                allow_organization="chat" in default_purposes,
                expected_revision=1,
            ),
        )
    backup_id = None
    if backup_purposes:
        backup_id = save(
            client,
            path,
            payload(
                instance,
                "旧备用",
                purposes=backup_purposes,
                allow_organization="chat" in backup_purposes,
            ),
        )["id"]

    def history(conn):
        tables = (
            "agent_runtime_bindings",
            "agent_runtime_binding_versions",
            "runtime_instances",
            "project_membership_events",
            "agent_sessions",
            "agent_invocations",
            "agent_runtime_events",
            "task_runs",
            "event_outbox",
        )
        return {
            table: conn.execute(
                f"SELECT to_jsonb(t) FROM {table} t ORDER BY to_jsonb(t)"
            ).fetchall()
            for table in tables
        }

    def migration_state(conn):
        return (
            conn.execute(
                "SELECT * FROM bot_agent_runtime_preferences ORDER BY owner_id,bot_id,purpose"
            ).fetchall(),
            conn.execute(
                "SELECT * FROM configuration_migration_archive ORDER BY record_type,source_key"
            ).fetchall(),
            conn.execute("SELECT * FROM pao_migrations ORDER BY version").fetchall(),
        )

    with db.command() as conn:
        if invalid in ("default_disabled", "backup_disabled"):
            conn.execute(
                "UPDATE agent_runtime_bindings SET enabled=false WHERE id=%s",
                (primary["id"] if invalid == "default_disabled" else backup_id,),
            )
        if invalid == "instance_removed":
            conn.execute(
                "UPDATE runtime_instances SET enabled=false, removed_at=now() WHERE id=%s",
                (instance,),
            )
        if invalid == "configuration_missing":
            version_id = uuid4()
            conn.execute(
                """INSERT INTO agent_runtime_binding_versions
                       (id,owner_id,bot_id,binding_id,version_number,display_name,purposes,
                        allow_organization,project_ids,change_reason,created_by)
                   SELECT %s,owner_id,bot_id,binding_id,version_number+1,display_name,purposes,
                          allow_organization,project_ids,change_reason,created_by
                   FROM agent_runtime_binding_versions WHERE id=%s""",
                (version_id, primary["version"]["id"]),
            )
            conn.execute(
                "UPDATE agent_runtime_bindings SET active_version_id=%s WHERE id=%s",
                (version_id, primary["id"]),
            )
        conn.execute("DELETE FROM bot_agent_runtime_preferences WHERE purpose='task'")
        conn.execute("ALTER TABLE bot_agent_runtime_preferences DROP COLUMN purpose")
        conn.execute(
            "ALTER TABLE bot_agent_runtime_preferences ADD PRIMARY KEY (owner_id, bot_id)"
        )
        conn.execute(
            "UPDATE bot_agent_runtime_preferences SET backup_binding_id=%s,revision=7 WHERE bot_id=%s",
            (backup_id, bot["id"]),
        )
        before = {
            (row["owner_id"], row["bot_id"]): row
            for row in conn.execute(
                "SELECT p.*,to_jsonb(p) AS original FROM bot_agent_runtime_preferences p"
            )
        }
        conn.execute(
            "ALTER TABLE asset_invocations DROP COLUMN message_id, DROP COLUMN output"
        )
        conn.execute("ALTER TABLE asset_invocations ALTER COLUMN task_id SET NOT NULL")
        conn.execute("DROP INDEX asset_invocations_adoption_time")
        conn.execute(
            "DELETE FROM pao_migrations WHERE version>=%s",
            (bootstrap.RUNTIME_BASELINE,),
        )
        original_history = history(conn)

    bootstrap.initialize()
    with db.transaction() as conn:
        first = migration_state(conn)
        assert history(conn) == original_history
    preferences, archived, revisions = first
    assert revisions[-1]["version"] == bootstrap.BASELINE
    assert len(preferences) == 2 * len(before)
    expected_archive = []
    for preference in preferences:
        owner, member, purpose = (
            preference[k] for k in ("owner_id", "bot_id", "purpose")
        )
        prior = before[owner, member]
        issues = pending.get(purpose, {}) if str(member) == bot["id"] else {}
        if str(member) != bot["id"] and invalid == "instance_removed":
            issues = {"default": "instance_disabled"}
        assert preference["revision"] == prior["revision"]
        assert preference["updated_at"] == prior["updated_at"]
        for choice in ("default", "backup"):
            field = f"{choice}_binding_id"
            assert preference[field] == (None if choice in issues else prior[field])
        if issues:
            expected_archive.append(
                {
                    "record_type": "runtime_preferences_review",
                    "source_key": f"{owner}/{member}/{purpose}",
                    "original": {
                        **prior["original"],
                        "purpose": purpose,
                        "status": "pending",
                        "issues": issues,
                    },
                }
            )
    assert archived == expected_archive
    bootstrap.initialize()
    with db.transaction() as conn:
        assert history(conn) == original_history
        assert migration_state(conn) == first
    warnings = [
        record.getMessage()
        for record in caplog.records
        if record.name == bootstrap.LOG.name
    ]
    assert len(warnings) == int(bool(archived))
    if archived:
        assert f"{len(archived)} 条用途待确认" in warnings[0]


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
