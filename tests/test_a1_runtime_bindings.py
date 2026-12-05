from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier
from unittest.mock import Mock
from uuid import UUID, uuid4

import psycopg
import pytest

from apps.api import db, dsh_agent
from apps.api import runtime_binding_preflight as preflight
from tests.test_a1_runtime_registry import fingerprints
from tests.test_bot_profiles import command
from tests.test_phase1_chat import conversation, registry, send


def base(bot):
    return f"bots/{bot['id']}/agent-runtime-bindings"


def get(client, path):
    result = client.get("/api/v1/" + path)
    assert result.is_success, result.text
    return result.json()


def save(client, path, body, *, key=None, method="POST"):
    result = command(client, path, body, key=key, method=method)
    assert result.is_success, result.text
    return result.json()


def payload(instance, name, **settings):
    values = {
        "display_name": name,
        "purposes": ["chat", "task"],
        "allow_organization": True,
        "project_ids": ["atlas"],
        "change_reason": "A1.2 定向验收",
        "native_configuration": {"adapter_config_version": 1},
    }
    if instance is not None:
        values["runtime_instance_id"] = instance
    return {**values, **settings}


def choices(client, bot, primary, backup=None, revision=0, *, key=None, purpose="task"):
    return command(
        client,
        f"bots/{bot['id']}/agent-runtime-preferences",
        {
            "purpose": purpose,
            "default_binding_id": primary,
            "backup_binding_id": backup,
            "expected_revision": revision,
        },
        key=key,
        method="PUT",
    )


def request(bot, **values):
    return preflight.PreflightRequest(
        bot_id=UUID(bot["id"]),
        profile_version_id=UUID(bot["current_profile_version_id"]),
        purpose="task",
        project_id="atlas",
        **values,
    )


@pytest.fixture
def member(client):
    bots = registry(client)
    (instance,) = get(client, "agent-runtime/instances")
    members = (bots["personal-assistant"], bots["evidence-reviewer"])
    # Exercise creation of a preference row independently from 105's imported defaults.
    with db.command() as conn:
        conn.execute(
            "DELETE FROM bot_agent_runtime_preferences WHERE bot_id=ANY(%s::uuid[])",
            ([member["id"] for member in members],),
        )
    return *members, instance["id"]


@pytest.fixture
def pair(client, member):
    bot, _, instance = member
    primary = save(client, base(bot), payload(instance, "默认验收"))
    backup = save(client, base(bot), payload(instance, "备用验收"))
    result = choices(client, bot, primary["id"], backup["id"])
    assert result.is_success, result.text
    assert choices(client, bot, primary["id"], backup["id"], purpose="chat").is_success
    return bot, primary, backup


def test_multiple_bindings_immutable_versions_preferences_and_audit(client, member):
    bot, _, instance = member
    with db.transaction() as conn:
        before = conn.execute(
            "SELECT max(cursor) AS cursor FROM event_outbox"
        ).fetchone()["cursor"]
    path = base(bot)
    first = save(client, path, payload(instance, "主绑定"), key="create-one")
    second = save(client, path, payload(instance, "备用绑定"))
    initial = get(client, path)
    assert (
        initial["preferences"]["task"]
        == initial["preferences"]["chat"]
        == {
            "default_binding_id": None,
            "backup_binding_id": None,
            "revision": 0,
        }
    )
    assert [
        row for row in initial["bindings"] if row["id"] in {first["id"], second["id"]}
    ] == [first, second]
    assert first["runtime_instance_id"] == second["runtime_instance_id"] == instance
    assert first["version"]["native_configuration"]["model"] == dsh_agent.DEFAULT_MODEL
    assert "source_profile_version_id" not in first["version"]
    assert (
        command(
            client, path, payload(instance, "不同命令"), key="create-one"
        ).status_code
        == 409
    )
    response = choices(client, bot, first["id"], second["id"], key="selection-one")
    updated = response.json()
    assert (
        choices(client, bot, first["id"], second["id"], key="selection-one").json()
        == updated
    )
    assert updated == {
        "default_binding_id": first["id"],
        "backup_binding_id": second["id"],
        "revision": 1,
    }
    assert choices(client, bot, first["id"], first["id"], revision=1).status_code == 422
    assert choices(client, bot, None, second["id"], revision=1).status_code == 422

    versions = f"{path}/{first['id']}/versions"
    changes = payload(
        None, "主绑定新版", expected_revision=1, purposes=["chat"], project_ids=[]
    )
    new = save(client, versions, changes, key="publish-two")
    assert save(client, versions, changes, key="publish-two") == new
    assert command(client, versions, changes).status_code == 409
    assert new["version"]["version_number"] == 2
    assert (
        new["version"]["native_configuration"]
        == first["version"]["native_configuration"]
    )
    assert new["version"]["created_by"] == str(db.OWNER)
    assert get(client, versions) == [new["version"], first["version"]]
    assert get(client, path)["preferences"]["task"] == updated

    with (
        pytest.raises(psycopg.errors.RaiseException, match="immutable history"),
        db.transaction() as conn,
    ):
        conn.execute(
            "UPDATE agent_runtime_binding_versions SET change_reason='changed' WHERE id=%s",
            (first["version"]["id"],),
        )
    with (
        pytest.raises(psycopg.errors.RaiseException, match="immutable history"),
        db.transaction() as conn,
    ):
        conn.execute(
            "DELETE FROM agent_runtime_binding_versions WHERE id=%s",
            (first["version"]["id"],),
        )
    with db.transaction() as conn:
        audit = conn.execute(
            """SELECT event_type,payload FROM event_outbox WHERE aggregate_id=%s
               AND event_type LIKE 'bot.agent_runtime_binding.%%' AND cursor>%s ORDER BY cursor""",
            (bot["id"], before),
        ).fetchall()
    assert [event["event_type"].split(".")[-1] for event in audit] == [
        "created",
        "created",
        "preferences_updated",
        "version_added",
    ]
    assert audit[-1]["payload"]["binding_version_id"] == new["version"]["id"]


def test_concurrent_revision_and_idempotency(client, member):
    bot, _, instance = member
    path = base(bot)
    barrier = Barrier(2)

    def duplicate():
        barrier.wait(timeout=5)
        return save(
            client, path, payload(instance, "幂等成员绑定"), key="simultaneous-create"
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [pool.submit(duplicate) for _ in range(2)]
        first, duplicate_result = [future.result(timeout=8) for future in pending]
    assert first == duplicate_result
    assert (
        sum(
            item["version"]["display_name"] == "幂等成员绑定"
            for item in get(client, path)["bindings"]
        )
        == 1
    )
    second = save(client, path, payload(instance, "并发备用绑定"))
    barrier = Barrier(2)

    def choose(order):
        barrier.wait(timeout=5)
        return choices(client, bot, *order, revision=0)

    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [
            pool.submit(choose, order)
            for order in ((first["id"], second["id"]), (second["id"], first["id"]))
        ]
        results = [future.result(timeout=8) for future in pending]
    assert sorted(response.status_code for response in results) == [200, 409]
    accepted = next(response.json() for response in results if response.is_success)
    assert get(client, path)["preferences"]["task"] == accepted
    assert accepted["revision"] == 1


def test_chat_setup_preflight_and_atomic_default_leave_task_route_intact(
    client, member, desktop_dsh
):
    bot, _, instance = member
    path = base(bot)
    task = save(
        client,
        path,
        payload(instance, "任务处理", purposes=["task"], allow_organization=False),
    )
    assert choices(client, bot, task["id"]).is_success

    before = get(client, path)
    chat = payload(
        instance,
        "项目对话",
        purposes=["chat"],
        allow_organization=False,
        chat_default_revision=1,
    )
    assert command(client, path, chat).status_code == 409
    assert get(client, path) == before
    chat["chat_default_revision"] = 0
    saved = save(client, path, chat, key="chat-setup-atomic")
    assert save(client, path, chat, key="chat-setup-atomic") == saved
    assert get(client, path)["preferences"]["task"] == before["preferences"]["task"]

    preview = f"bots/{bot['id']}/agent-runtime-preflight"
    ready = get(client, preview + "?project_id=atlas")
    assert ready["binding_version_id"] == saved["version"]["id"]
    assert ready["model"] == "default-fixture" and ready["permission"] == "read-only"
    assert ready["selected_by"] == "default"
    assert get(client, preview)["error"]["code"] == "permission_denied"
    assert (
        client.get("/api/v1/" + preview + "?project_id=unavailable-ux2").status_code
        == 403
    )


def test_owner_and_bot_guards_run_before_replaying_receipts(client, member):
    bot, other, instance = member
    foreign_owner = uuid4()
    other_binding = save(client, base(other), payload(instance, "其他成员绑定"))
    command_body = payload(instance, "检查回执前授权")
    first = save(client, base(bot), command_body, key="require-current-scope")
    assert (
        client.get(f"/api/v1/{base(bot)}/{other_binding['id']}/versions").status_code
        == 404
    )
    assert choices(client, bot, first["id"], other_binding["id"]).status_code == 404
    assert (
        command(
            client,
            base(bot),
            {**command_body, "adapter_config": {"permission": "danger-full-access"}},
        ).status_code
        == 422
    )

    with db.transaction() as conn:
        conn.execute("INSERT INTO owners VALUES (%s,'隔离验收')", (foreign_owner,))
    with pytest.raises(psycopg.errors.ForeignKeyViolation), db.transaction() as conn:
        conn.execute(
            """INSERT INTO agent_runtime_bindings(id,owner_id,bot_id,runtime_instance_id,active_version_id)
               VALUES(gen_random_uuid(),%s,%s,%s,gen_random_uuid())""",
            (foreign_owner, bot["id"], instance),
        )
    with pytest.raises(psycopg.errors.ForeignKeyViolation), db.transaction() as conn:
        conn.execute(
            """INSERT INTO bot_agent_runtime_preferences(owner_id,bot_id,purpose,default_binding_id,revision)
               VALUES(%s,%s,'task',%s,1)""",
            (db.OWNER, bot["id"], other_binding["id"]),
        )

    with db.transaction() as conn:
        conn.execute(
            "UPDATE bot_memberships SET valid_until=now() WHERE bot_id=%s AND project_id='atlas'",
            (bot["id"],),
        )
    assert (
        command(
            client, base(bot), command_body, key="require-current-scope"
        ).status_code
        == 403
    )
    with db.transaction() as conn:
        conn.execute(
            "UPDATE bot_workspace_bindings SET owner_id=%s WHERE bot_id=%s",
            (foreign_owner, bot["id"]),
        )
    assert client.get("/api/v1/" + base(bot)).status_code == 404
    assert (
        command(
            client, base(bot), command_body, key="require-current-scope"
        ).status_code
        == 404
    )


def test_two_bots_share_real_instance_with_separate_profile_workspace_and_scope(
    client, member, desktop_dsh
):
    bot, other, instance = member
    primary = save(client, base(bot), payload(instance, "成员一授权"))
    secondary = save(client, base(other), payload(instance, "成员二授权"))
    assert choices(client, bot, primary["id"]).is_success
    assert choices(client, other, secondary["id"], purpose="chat").is_success
    with db.transaction() as conn:
        before = fingerprints(conn)
        first = preflight.select(request(bot))
        second = preflight.select(
            replace(request(other), purpose="chat", project_id=None)
        )
        assert first.runtime_instance_id == second.runtime_instance_id == UUID(instance)
        assert first.bot_id != second.bot_id
        assert (
            first.workspace_binding_id is not None
            and second.workspace_binding_id is not None
        )
        assert first.workspace_binding_id != second.workspace_binding_id
        assert first.profile_version_id != second.profile_version_id
        assert first.binding_version_id == UUID(primary["version"]["id"])
        assert second.binding_version_id == UUID(secondary["version"]["id"])
        assert (first.scope, first.project_id) == ("project", "atlas")
        assert (second.scope, second.project_id) == ("organization", None)
        assert first.permission_snapshot["permission"] == "read-only"
        with pytest.raises(preflight.Rejected) as denied:
            preflight.select(
                replace(request(bot), explicit_binding_id=UUID(secondary["id"]))
            )
        assert denied.value.code == "permission_denied"
        assert fingerprints(conn) == before


@pytest.mark.parametrize(
    ("code", "dispatch", "can_fallback"),
    [
        ("runtime_unavailable", "not_dispatched", True),
        ("capability_unsupported", "not_dispatched", True),
        ("configuration_error", "not_dispatched", False),
        ("permission_denied", "not_dispatched", False),
        ("rate_limited", "not_dispatched", False),
        ("execution_failed", "terminal", False),
        ("unknown_outcome", "possibly_dispatched", False),
        ("runtime_unavailable", "accepted", False),
    ],
)
def test_fallback_is_limited_to_two_preflight_errors(
    client, pair, desktop_dsh, monkeypatch, code, dispatch, can_fallback
):
    bot, first, backup = pair
    evaluate = preflight.candidate
    calls = []

    def controlled(intent, ident, selected_by, observations):
        calls.append(ident)
        if ident == UUID(first["id"]):
            raise preflight.Rejected(code, "受控的默认绑定预检结果", dispatch=dispatch)
        return evaluate(intent, ident, selected_by, observations)

    monkeypatch.setattr(preflight, "candidate", controlled)
    if can_fallback:
        result = preflight.select(request(bot))
        assert result.selected_by == "backup" and result.binding_id == UUID(
            backup["id"]
        )
    else:
        with pytest.raises(preflight.Rejected) as rejected:
            preflight.select(request(bot))
        assert rejected.value.code == code
    assert calls == [UUID(first["id"])] + ([UUID(backup["id"])] if can_fallback else [])
    calls.clear()
    intent = request(bot, explicit_binding_id=UUID(first["id"]))
    with pytest.raises(preflight.Rejected) as explicit:
        preflight.select(intent)
    assert explicit.value.code == code and calls == [UUID(first["id"])]


def test_permission_denials_never_enter_fallback(client, pair, monkeypatch):
    bot, first, _ = pair
    changed = payload(
        None, "仅限组织聊天", purposes=["chat"], project_ids=[], expected_revision=1
    )
    save(client, f"{base(bot)}/{first['id']}/versions", changed)
    health = Mock(side_effect=AssertionError("范围拒绝必须先于探测"))
    monkeypatch.setattr(preflight.runtime_registry, "refresh_health", health)
    with pytest.raises(preflight.Rejected) as wrong_purpose:
        preflight.select(request(bot))
    assert wrong_purpose.value.code == "permission_denied"
    with db.transaction() as conn:
        conn.execute(
            "UPDATE owner_projects SET valid_until=now() WHERE owner_id=%s AND project_id='atlas'",
            (db.OWNER,),
        )
    with pytest.raises(preflight.Rejected) as revoked:
        preflight.select(request(bot))
    assert revoked.value.code == "permission_denied"
    health.assert_not_called()


def test_shared_unavailable_runtime_cannot_be_reprobed_as_backup(
    client, pair, monkeypatch
):
    bot, _, _ = pair
    unavailable = preflight.runtime_registry.RuntimeHealth(
        enabled=True, status="unavailable", reason="timeout"
    )
    health = Mock(return_value=unavailable)
    monkeypatch.setattr(preflight.runtime_registry, "refresh_health", health)
    with pytest.raises(preflight.Rejected) as rejected:
        preflight.select(request(bot))
    assert rejected.value.code == "runtime_unavailable"
    health.assert_called_once()


@pytest.mark.parametrize(
    ("restriction", "code"),
    [
        ("model", "configuration_error"),
        ("permission", "permission_denied"),
        ("budget", "rate_limited"),
    ],
)
def test_native_preflight_keeps_configuration_permission_and_budget_errors(
    pair, desktop_dsh, monkeypatch, restriction, code
):
    bot, first, _ = pair
    status = dsh_agent.status(None)
    if restriction == "budget":
        monkeypatch.setattr(preflight.runtime_budget, "MAX_DAILY_INVOCATIONS", 0)
    else:
        patch = (
            {"effective_selection": None}
            if restriction == "model"
            else {"permissions": ["workspace-write"]}
        )
        monkeypatch.setattr(
            dsh_agent, "status", lambda _: status.model_copy(update=patch)
        )
    evaluate = Mock(wraps=preflight.candidate)
    monkeypatch.setattr(preflight, "candidate", evaluate)
    capabilities = ("file_tools",) if restriction == "permission" else ()
    with pytest.raises(preflight.Rejected) as rejected:
        preflight.select(request(bot, required_capabilities=capabilities))
    assert rejected.value.code == code
    if restriction == "budget":
        evaluate.assert_not_called()
    else:
        evaluate.assert_called_once()
        assert evaluate.call_args.args[1] == UUID(first["id"])


def test_existing_session_and_unknown_outcome_keep_original_history(
    client, pair, desktop_dsh, monkeypatch
):
    bot, first, backup = pair
    chat = conversation(client, bot["id"])
    assert send(client, chat, text="隔离环境中的已记录调用").status_code == 201
    with db.transaction() as conn:
        original = conn.execute(
            "SELECT * FROM agent_sessions WHERE conversation_id=%s", (chat["id"],)
        ).fetchone()
        attempt = conn.execute(
            """UPDATE agent_invocations SET status='unknown_outcome',outcome_certainty='unknown',dispatched_at=now()
               WHERE agent_session_id=%s RETURNING id""",
            (original["id"],),
        ).fetchone()
        before = fingerprints(conn)

    changed = choices(
        client, bot, backup["id"], first["id"], revision=1, purpose="chat"
    )
    assert changed.is_success, changed.text
    save(
        client,
        f"{base(bot)}/{backup['id']}/versions",
        payload(None, "改用备用为默认", expected_revision=1),
    )
    probe = Mock(side_effect=AssertionError("未知结果应保留原调用"))
    monkeypatch.setattr(preflight, "candidate", probe)
    monkeypatch.setattr(dsh_agent, "native_turn", probe)
    with db.transaction() as conn:
        intent = replace(
            request(bot),
            purpose="chat",
            profile_version_id=original["profile_version_id"],
            invocation_id=attempt["id"],
        )
        with pytest.raises(preflight.Rejected) as rejected:
            preflight.select(intent)
        assert rejected.value.code == "unknown_outcome"
        assert (
            conn.execute(
                "SELECT * FROM agent_sessions WHERE id=%s", (original["id"],)
            ).fetchone()
            == original
        )
        assert fingerprints(conn) == before
    probe.assert_not_called()
