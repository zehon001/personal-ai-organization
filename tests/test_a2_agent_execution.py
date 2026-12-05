import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from threading import Barrier
from unittest.mock import Mock
from uuid import UUID

import pytest

from apps.api import agent_sessions, db, dsh_agent, main
from apps.api import runtime_binding_preflight as preflight
from apps.api import runtime_registry as registry
from apps.api.agent_adapter import desktop
from apps.api.agent_execution import AgentExecutionService, ExecutionRequest
from apps.api.runtime_contract import (
    AdapterError,
    RuntimeEvent,
    RuntimeHealth,
    RuntimeInput,
    RuntimeResult,
)
from apps.api.turn_based_adapter import turn_based
from scripts.migrations.initialize_before_empty import migrate as migrate_database
from tests.test_a1_runtime_bindings import base, choices, get, payload, save
from tests.test_phase1_chat import conversation
from tests.test_phase1_chat import registry as bots


def controlled_instance(client, key=None):
    return save(
        client,
        "agent-runtime/instances",
        {
            "agent_type_id": registry.TURN_TYPE,
            "instance_key": registry.TURN_INSTANCE_KEY,
            "display_name": "受控逐轮验收实例",
        },
        key=key,
    )


@pytest.fixture
def stage(client, monkeypatch):
    monkeypatch.setenv("PAO_ENABLE_TURN_BASED", "1")
    controlled_instance(client)
    bot = bots(client)["personal-assistant"]
    instances = {
        row["agent_type_id"]: row["id"]
        for row in get(client, "agent-runtime/instances")
    }
    turn = save(client, base(bot), payload(instances[registry.TURN_TYPE], "逐轮验收"))
    desktop = save(client, base(bot), payload(instances[registry.DSH_TYPE], "DSH 验收"))
    revision = get(client, base(bot))["preferences"]["revision"]
    assert choices(client, bot, turn["id"], desktop["id"], revision=revision).is_success

    chat = conversation(client, bot["id"])
    request = ExecutionRequest(
        UUID(bot["id"]),
        UUID(bot["current_profile_version_id"]),
        "chat",
        "dolphin",
        conversation_id=UUID(chat["id"]),
    )
    with db.command() as conn:
        session = agent_sessions.create(conn, request, title="A2.1 测试会话")
        assert session["native_session_id"] is None
        assert session["native_workspace_id"] is None
        assert session["workspace_binding_id"] is None
        assert (
            conn.execute(
                "SELECT to_regclass('bot_runtime_bindings') AS relation"
            ).fetchone()["relation"]
            is None
        )
    request = replace(request, pao_session_id=session["id"])
    return request, bot, turn, desktop


def invocation_row(invocation_id):
    with db.transaction() as conn:
        return conn.execute(
            "SELECT * FROM agent_invocations WHERE id=%s", (invocation_id,)
        ).fetchone()


def enqueue(service, stage, *, key="a2.1-turn"):
    return service.enqueue(
        stage[0],
        RuntimeInput(text="本轮正文", context=("PAO 提供的上下文",)),
        command_key=key,
    )


def mark(invocation, sink, kind="dispatching"):
    sink(
        RuntimeEvent(invocation_id=invocation.id, attempt=invocation.attempt, kind=kind)
    )


def expire_claim(session_id):
    with db.command() as conn:
        conn.execute(
            "UPDATE agent_sessions SET lease_expires_at=now()-interval '1 second' WHERE id=%s",
            (session_id,),
        )


def test_controlled_instance_is_opt_in_and_registered_once(client, monkeypatch):
    monkeypatch.delenv("PAO_ENABLE_TURN_BASED", raising=False)
    assert registry.TURN_TYPE not in {
        row["id"] for row in get(client, "agent-runtime/types")
    }
    monkeypatch.setenv("PAO_ENABLE_TURN_BASED", "1")
    main.initialize()
    main.initialize()
    assert not any(
        row["agent_type_id"] == registry.TURN_TYPE
        for row in get(client, "agent-runtime/instances")
    )
    assert controlled_instance(client, key="register-turn-once") == controlled_instance(
        client, key="register-turn-once"
    )
    (instance,) = [
        row
        for row in get(client, "agent-runtime/instances")
        if row["agent_type_id"] == registry.TURN_TYPE
    ]
    assert (
        instance["enabled"] and instance["instance_key"] == registry.TURN_INSTANCE_KEY
    )
    bot = bots(client)["personal-assistant"]
    binding = save(client, base(bot), payload(instance["id"], "逐轮测试"))
    version = save(
        client,
        f"{base(bot)}/{binding['id']}/versions",
        payload(None, "逐轮续版", expected_revision=1),
    )["version"]
    assert binding["version"]["native_configuration"] == version["native_configuration"]
    assert version["native_configuration"]["provider"] == "pao"
    monkeypatch.delenv("PAO_ENABLE_TURN_BASED")
    after = get(client, f"agent-runtime/instances/{instance['id']}")
    assert not after["enabled"] and after["health"]["reason"] == "disabled"
    assert version["id"] == get(client, base(bot))["bindings"][-1]["version"]["id"]
    request = ExecutionRequest(
        UUID(bot["id"]),
        UUID(bot["current_profile_version_id"]),
        "task",
        "dolphin",
        explicit_binding_id=UUID(binding["id"]),
    )
    with pytest.raises(AdapterError) as blocked:
        AgentExecutionService().plan(request)
    assert blocked.value.code == "runtime_unavailable"


def test_explicit_switch_pins_selection_and_preserves_original_session(
    client, stage, desktop_dsh, monkeypatch
):
    from tests.test_bot_profiles import command

    request, _, turn, native = stage
    path = f"conversations/{request.conversation_id}"
    before = get(client, path + "/agent-session")
    body = {"session_id": before["id"], "binding_id": native["id"]}
    with monkeypatch.context() as patch:
        patch.setattr(
            registry,
            "refresh_health",
            Mock(
                return_value=RuntimeHealth(
                    enabled=True, status="unavailable", reason="disconnected"
                )
            ),
        )
        rejected = command(client, path + "/reset-agent-context", body)
        assert rejected.status_code == 503
        assert get(client, path + "/agent-session") == before

    service = AgentExecutionService()
    ident = enqueue(service, stage)
    with monkeypatch.context() as patch:

        def lose_result(attempt, sink, *, active):
            mark(attempt, sink)
            raise AdapterError("unknown_outcome", "回执丢失", dispatch="accepted")

        patch.setattr(turn_based, "invoke", lose_result)
        with pytest.raises(AdapterError, match="结果待核验"):
            service.execute(service.claim(ident, 1))
        assert command(client, path + "/reset-agent-context", body).status_code == 409
        assert (
            command(client, f"agent-sessions/{before['id']}/close", {}).status_code
            == 409
        )
        assert get(client, path + "/agent-session")["id"] == before["id"]
        assert invocation_row(ident)["status"] == "unknown_outcome"

    other = conversation(client, str(request.bot_id))
    other_path = f"conversations/{other['id']}"
    with monkeypatch.context() as patch:
        probe = Mock(side_effect=AssertionError("跨 Bot 绑定不得探测"))
        patch.setattr(registry, "refresh_health", probe)
        denied = command(
            client, other_path + "/reset-agent-context", {"binding_id": str(db.OWNER)}
        )
        assert denied.status_code == 403
        probe.assert_not_called()
    chosen = save(
        client,
        other_path + "/reset-agent-context",
        {"binding_id": native["id"]},
        key="initial-choice",
    )
    assert chosen["runtime_binding_version_id"] == native["version"]["id"]
    assert chosen["native_session_id"] is None
    assert (
        command(
            client, other_path + "/reset-agent-context", {"binding_id": turn["id"]}
        ).status_code
        == 409
    )
    switched = save(
        client,
        other_path + "/reset-agent-context",
        {
            "session_id": chosen["id"],
            "binding_id": turn["id"],
        },
        key="switch-choice",
    )
    assert switched["generation"] == 2
    assert switched["runtime_binding_version_id"] == turn["version"]["id"]
    assert switched["context_snapshot_id"] != chosen["context_snapshot_id"]
    assert get(client, f"agent-sessions/{chosen['id']}")["status"] == "closed"
    assert (
        get(client, other_path + "/context-boundaries")[0]["reason"] == "binding_switch"
    )
    resume = command(client, f"agent-sessions/{switched['id']}/resume", {})
    assert (
        resume.status_code == 422 and resume.json()["code"] == "capability_unsupported"
    )


def test_plan_and_invoke_outside_transactions_without_native_dependencies(
    stage, monkeypatch
):
    service = AgentExecutionService()
    request, _, binding, _ = stage
    no_dsh = Mock(side_effect=AssertionError("逐轮执行不能访问 DSH"))
    for name in ("rpc", "status", "ensure_session", "native_turn", "workspace"):
        monkeypatch.setattr(dsh_agent, name, no_dsh)
    transaction = db.transaction
    prepare = turn_based.prepare
    invoke = turn_based.invoke
    inside = False

    @contextmanager
    def tracked():
        nonlocal inside
        assert not inside
        with transaction() as conn:
            inside = True
            try:
                yield conn
            finally:
                inside = False

    def checked_prepare(*args):
        assert not inside
        return prepare(*args)

    def checked_invoke(invocation, sink, *, active):
        assert not inside
        assert invocation.target.session.pao_session_id == request.pao_session_id
        assert invocation.target.session.native_session_id is None
        assert invocation.target.session.workspace is None
        assert invocation.target.prepared.binding_version_id == UUID(
            binding["version"]["id"]
        )
        assert (
            invocation.context == ("PAO 提供的上下文",)
            and invocation.text == "本轮正文"
        )
        return invoke(invocation, sink, active=active)

    monkeypatch.setattr(db, "transaction", tracked)
    monkeypatch.setattr(turn_based, "prepare", checked_prepare)
    monkeypatch.setattr(turn_based, "invoke", checked_invoke)
    plan = service.plan(replace(request, explicit_binding_id=UUID(binding["id"])))
    assert plan.selected_by == "explicit" and plan.adapter_id == "turn-based"
    invocation_id = enqueue(service, stage)
    result = service.execute(service.claim(invocation_id, 1))
    assert (
        result.text == "受控逐轮回执。已收到本轮输入及 1 项上下文。"
        and result.output_tokens is None
    )
    assert invocation_row(invocation_id)["outcome_certainty"] == "confirmed"
    assert service.reconcile(invocation_id) == result
    no_dsh.assert_not_called()


def test_only_authorized_new_default_can_use_backup(client, stage, monkeypatch):
    request, bot, turn, desktop = stage
    assert choices(client, bot, desktop["id"], turn["id"], revision=2).is_success
    probe = registry.refresh_health

    def offline(instance):
        if instance["agent_type_id"] == registry.DSH_TYPE:
            return RuntimeHealth(
                enabled=True, status="unavailable", reason="disconnected"
            )
        return probe(instance)

    monkeypatch.setattr(registry, "refresh_health", offline)
    service = AgentExecutionService()
    plan = service.plan(request)
    assert plan.selected_by == "backup"
    assert plan.default_error.code == "runtime_unavailable"
    assert plan.binding_version_id == UUID(turn["version"]["id"])
    with pytest.raises(AdapterError) as explicit:
        service.plan(replace(request, explicit_binding_id=UUID(desktop["id"])))
    assert explicit.value.code == "runtime_unavailable"
    unexpected = Mock(side_effect=AssertionError("离线默认实例不可派发"))
    from apps.api.dsh_runtime_adapter import dsh_runtime

    monkeypatch.setattr(dsh_runtime, "invoke", unexpected)
    ident = enqueue(service, stage)
    assert service.execute(service.claim(ident, 1)).invocation_id == ident
    unexpected.assert_not_called()
    with db.transaction() as conn:
        fixed = agent_sessions.session(conn, request.pao_session_id)["selection"]
    assert fixed["selected_by"] == "backup" and fixed["binding_id"] == turn["id"]


@pytest.mark.parametrize("cost_limited", [False, True])
def test_dsh_uses_registered_adapter_with_pinned_native_scope(
    client, stage, desktop_dsh, monkeypatch, cost_limited
):
    _, bot, _, binding = stage
    chat = conversation(client, bot["id"])
    request = ExecutionRequest(
        UUID(bot["id"]),
        UUID(bot["current_profile_version_id"]),
        "chat",
        "dolphin",
        conversation_id=UUID(chat["id"]),
        explicit_binding_id=UUID(binding["id"]),
    )
    with db.command() as conn:
        session = agent_sessions.create(conn, request, title="原生测试")
    request = replace(request, pao_session_id=session["id"])
    service = AgentExecutionService()
    invocation_id = service.enqueue(
        request, RuntimeInput(text="原生测试"), command_key="native"
    )
    claim = service.claim(invocation_id, 1)

    def run(config, request_key, prompt, active):
        with db.transaction() as conn:
            fixed = agent_sessions.session(conn, session["id"])
        assert config["session_id"] == fixed["native_session_id"]
        assert config["workspace_id"] == fixed["native_workspace_id"]
        assert config["workspace_path"] == fixed["working_directory"]
        assert (
            config["permission"]
            == fixed["selection"]["permission_snapshot"]["permission"]
            == "read-only"
        )
        assert request_key == invocation_row(invocation_id)["idempotency_key"]
        assert active()
        for event in ("dispatching", "accepted", "turn.started"):
            config["observe"](event)
        return "已确认的 DSH 测试回执", 3

    native = Mock(side_effect=run)
    monkeypatch.setattr(desktop, "invoke", native)
    if cost_limited:
        monkeypatch.setenv("PAO_DSH_MAX_COST", "1")
        with pytest.raises(AdapterError) as blocked:
            service.execute(claim)
        assert blocked.value.code == "configuration_error"
        assert invocation_row(invocation_id)["dispatched_at"] is None
        native.assert_not_called()
    else:
        result = service.execute(claim)
        assert result.text == "已确认的 DSH 测试回执" and result.output_tokens == 3
        native.assert_called_once()


def test_concurrent_same_command_and_worker_claims(stage):
    service = AgentExecutionService()
    barrier = Barrier(2)

    def submit():
        barrier.wait(timeout=5)
        return enqueue(service, stage)

    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [pool.submit(submit) for _ in range(2)]
        first, second = [work.result(timeout=8) for work in pending]
    assert first == second
    competitor = enqueue(service, stage, key="other-turn")
    assert service.claim(first, 2) is None

    barrier = Barrier(2)

    def claim():
        barrier.wait(timeout=5)
        return service.claim(first, 1)

    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [pool.submit(claim) for _ in range(2)]
        claims = [work.result(timeout=8) for work in pending]
    (winner,) = [value for value in claims if value is not None]
    assert service.claim(competitor, 1) is None
    with pytest.raises(AdapterError):
        service.execute(replace(winner, attempt=2))
    assert service.execute(winner).invocation_id == first
    with pytest.raises(AdapterError):
        service.execute(winner)
    assert service.claim(competitor, 1)


def test_idempotent_replay_uses_original_receipt_after_default_changes(
    client, stage, monkeypatch
):
    request, bot, turn, desktop = stage
    service = AgentExecutionService()
    original = enqueue(service, stage)
    assert choices(client, bot, desktop["id"], turn["id"], revision=2).is_success
    plan = Mock(side_effect=AssertionError("同一请求不允许重新选路"))
    monkeypatch.setattr(service, "plan", plan)
    assert enqueue(service, stage) == original
    with pytest.raises(AdapterError) as conflict:
        service.enqueue(
            request, RuntimeInput(text="不同的请求"), command_key="a2.1-turn"
        )
    assert conflict.value.code == "configuration_error"
    plan.assert_not_called()


def test_permission_revoked_after_enqueue_stops_claim_and_replay(stage, monkeypatch):
    service = AgentExecutionService()
    original = enqueue(service, stage)
    with db.command() as conn:
        conn.execute(
            "UPDATE owner_projects SET valid_until=now() WHERE owner_id=%s AND project_id='dolphin'",
            (db.OWNER,),
        )
    probe = Mock(side_effect=AssertionError("拒绝授权后不得接触运行实例"))
    monkeypatch.setattr(registry, "refresh_health", probe)
    for command in (
        lambda: service.claim(original, 1),
        lambda: enqueue(service, stage),
    ):
        with pytest.raises(AdapterError) as revoked:
            command()
        assert revoked.value.code == "permission_denied"
    assert invocation_row(original)["status"] == "queued"
    probe.assert_not_called()


def test_revocation_before_settlement_preserves_unknown_without_delivering_result(
    stage, monkeypatch
):
    service = AgentExecutionService()
    invocation_id = enqueue(service, stage)

    def invoke(invocation, sink, *, active):
        mark(invocation, sink)
        with db.command() as conn:
            conn.execute(
                "UPDATE owner_projects SET valid_until=now() WHERE owner_id=%s AND project_id='dolphin'",
                (db.OWNER,),
            )
        return RuntimeResult(
            invocation_id=invocation.id, attempt=invocation.attempt, text="已撤权结果"
        )

    monkeypatch.setattr(turn_based, "invoke", invoke)
    with pytest.raises(AdapterError) as unknown:
        service.execute(service.claim(invocation_id, 1))
    assert unknown.value.code == "unknown_outcome"
    row = invocation_row(invocation_id)
    assert row["status"] == "unknown_outcome"
    assert row["result"] is None
    with pytest.raises(AdapterError) as denied:
        service.reconcile(invocation_id)
    assert denied.value.code == "permission_denied"


@pytest.mark.parametrize("revoked", [False, True])
def test_queued_execution_pins_version_and_rechecks_scope(
    client, stage, monkeypatch, revoked
):
    _, bot, turn, _ = stage
    service = AgentExecutionService()
    invocation_id = enqueue(service, stage)
    scope = {"purposes": ["chat"], "project_ids": []} if revoked else {}
    newer = save(
        client,
        f"{base(bot)}/{turn['id']}/versions",
        payload(None, "后续版本", expected_revision=1, **scope),
    )["version"]
    assert newer["id"] != turn["version"]["id"]
    if revoked:
        with pytest.raises(AdapterError) as denied:
            service.claim(invocation_id, 1)
        assert denied.value.code == "permission_denied"
        assert invocation_row(invocation_id)["dispatched_at"] is None
    else:
        invoke = Mock(wraps=turn_based.invoke)
        monkeypatch.setattr(turn_based, "invoke", invoke)
        assert service.execute(service.claim(invocation_id, 1)).status == "completed"
        selected = invoke.call_args.args[0].target.prepared
        assert selected.binding_version_id == UUID(turn["version"]["id"])


def test_intent_rollback_prevents_external_submission(stage, monkeypatch):
    service = AgentExecutionService()
    invocation_id = enqueue(service, stage)
    claim = service.claim(invocation_id, 1)
    command = db.command
    submitted = []
    rejected_commit = False

    @contextmanager
    def fail_commit():
        nonlocal rejected_commit
        with command() as conn:
            yield conn
            if (
                not rejected_commit
                and conn.execute(
                    "SELECT dispatched_at FROM agent_invocations WHERE id=%s",
                    (invocation_id,),
                ).fetchone()["dispatched_at"]
            ):
                rejected_commit = True
                raise RuntimeError("模拟意图事务提交前退出")

    def invoke(invocation, sink, *, active):
        mark(invocation, sink)
        submitted.append(invocation)

    monkeypatch.setattr(turn_based, "invoke", invoke)
    monkeypatch.setattr(db, "command", fail_commit)
    with pytest.raises(AdapterError) as failed:
        service.execute(claim)
    assert rejected_commit and not submitted and failed.value.code == "execution_failed"
    row = invocation_row(invocation_id)
    assert row["dispatched_at"] is None and row["status"] == "failed"


def test_process_exit_after_committed_intent_leaves_original_unknown(
    stage, monkeypatch
):
    service = AgentExecutionService()
    invocation_id = enqueue(service, stage)
    script = """import os, sys
from uuid import UUID
from apps.api.agent_execution import AgentExecutionService
from apps.api.runtime_contract import RuntimeEvent
from apps.api.turn_based_adapter import turn_based

def crash(invocation, sink, *, active):
    sink(RuntimeEvent(invocation_id=invocation.id, attempt=invocation.attempt, kind="dispatching"))
    os._exit(73)

turn_based.invoke = crash
service = AgentExecutionService()
service.execute(service.claim(UUID(sys.argv[1]), 1))
"""
    process = subprocess.run(
        [sys.executable, "-c", script, str(invocation_id)], timeout=8, check=False
    )
    assert process.returncode == 73
    assert invocation_row(invocation_id)["dispatched_at"] is not None
    dispatch = Mock(side_effect=AssertionError("退出后的调用不得重新派发"))
    monkeypatch.setattr(turn_based, "invoke", dispatch)
    expire_claim(stage[0].pao_session_id)
    fresh = AgentExecutionService()
    with pytest.raises(AdapterError) as unsupported:
        fresh.reconcile(invocation_id)
    assert unsupported.value.code == "capability_unsupported"
    assert invocation_row(invocation_id)["status"] == "unknown_outcome"
    with pytest.raises(AdapterError) as unknown:
        fresh.claim(invocation_id, 1)
    assert unknown.value.code == "unknown_outcome"
    assert enqueue(fresh, stage) == invocation_id
    dispatch.assert_not_called()


def test_lost_receipt_reconciles_original_instance_and_attempt(
    client, stage, monkeypatch
):
    request, bot, turn, desktop = stage
    service = AgentExecutionService()
    entry = registry.ADAPTERS[turn_based.adapter_id]
    monkeypatch.setitem(
        registry.ADAPTERS,
        turn_based.adapter_id,
        replace(entry, describe=lambda: {**entry.describe(), "reconcile": True}),
    )
    receipts = {}

    def lost(invocation, sink, *, active):
        mark(invocation, sink)
        mark(invocation, sink, "execution_accepted")
        receipts[invocation.idempotency_key] = RuntimeResult(
            invocation_id=invocation.id, attempt=invocation.attempt, text="原请求已执行"
        )
        raise AdapterError("unknown_outcome", "模拟接收后丢失回执", dispatch="accepted")

    def read(invocation):
        assert invocation.target.prepared.runtime_instance_id == UUID(
            turn["runtime_instance_id"]
        )
        assert invocation.target.prepared.binding_version_id == UUID(
            turn["version"]["id"]
        )
        return receipts[invocation.idempotency_key]

    invoke = Mock(side_effect=lost)
    reconcile = Mock(side_effect=read)
    monkeypatch.setattr(turn_based, "invoke", invoke)
    monkeypatch.setattr(turn_based, "reconcile", reconcile)
    invocation_id = enqueue(service, stage)
    with pytest.raises(AdapterError) as unknown:
        service.execute(service.claim(invocation_id, 1))
    assert unknown.value.code == "unknown_outcome"
    assert choices(client, bot, desktop["id"], turn["id"], revision=2).is_success
    selection = Mock(side_effect=AssertionError("核验不重新选路"))
    monkeypatch.setattr(preflight, "candidate", selection)
    with pytest.raises(AdapterError) as no_retry:
        service.plan(replace(request, invocation_id=invocation_id))
    assert no_retry.value.code == "unknown_outcome"
    recovered = AgentExecutionService().reconcile(invocation_id)
    assert recovered.invocation_id == invocation_id and recovered.attempt == 1
    assert recovered.text == "原请求已执行"
    assert service.reconcile(invocation_id) == recovered
    assert invocation_row(invocation_id)["status"] == "completed"
    assert len(receipts) == 1
    timeline = get(client, f"agent-sessions/{request.pao_session_id}/events")
    assert [
        event["event_type"]
        for event in timeline
        if event["event_type"] in ("execution_unknown", "execution_completed")
    ] == ["execution_unknown", "execution_completed"]
    invoke.assert_called_once()
    reconcile.assert_called_once()
    selection.assert_not_called()


def test_chat_and_task_share_ledger_with_no_native_resources(
    client, stage, monkeypatch
):
    from apps.api import agent_worker, worker
    from apps.api import chat_worker as text_runtime
    from tests.test_bot_profiles import command
    from tests.test_phase1_chat import messages, send

    request, bot, binding, _ = stage
    native = Mock(side_effect=AssertionError("逐轮 Adapter 不能调用 DSH"))
    monkeypatch.setattr(desktop, "health_check", native)
    monkeypatch.setattr(desktop, "create_session", native)
    original = turn_based.invoke
    invocations = []

    def observe(invocation, sink, *, active):
        invocations.append(invocation)
        result = original(invocation, sink, active=active)
        return result.model_copy(
            update={
                "text": "逐轮回执",
                "cached_input_tokens": 7 if len(invocations) == 3 else None,
            }
        )

    monkeypatch.setattr(turn_based, "invoke", observe)
    chat = {"id": str(request.conversation_id)}
    first = send(client, chat, text="第一轮提供项目线索")
    assert first.status_code == 201, first.text
    _, first_claim = text_runtime.claim()
    agent_worker.run(first_claim, text_runtime.chat_input)
    assert messages(client, chat)[-1]["delivery_status"] == "running"

    response = send(client, chat, text="第二轮引用前一轮")
    assert response.status_code == 201, response.text
    claimed = text_runtime.claim()
    assert claimed
    text_runtime.generate(claimed)
    assert messages(client, chat)[-1]["content"]["text"] == "逐轮回执"
    text_runtime.deliver_agent_result(first_claim.invocation_id)

    assert invocations[0].target.session == invocations[1].target.session
    assert invocations[0].target.session.pao_session_id == request.pao_session_id
    history = "\n".join(invocations[1].context)
    assert "第一轮提供项目线索" in history and "逐轮回执" in history
    assert any("行为规范" in line for line in invocations[1].context)
    assert "cached_input_tokens" not in invocation_row(invocations[1].id)["usage_json"]

    req = command(
        client,
        "requests",
        {"project_id": "dolphin", "title": "逐轮任务", "objective": "产生可审查结果"},
    )
    assert req.status_code == 201, req.text
    task = command(
        client,
        "tasks",
        {
            "request_id": req.json()["id"],
            "assignee_bot_id": bot["id"],
            "title": "逐轮任务",
            "objective": "整理项目状态",
            "execution_mode": "agent_runtime",
        },
    )
    assert task.status_code == 201, task.text
    assert worker.claim_one()
    assert worker.finish_one()
    assert worker.finish_one()
    detail = get(client, f"tasks/{task.json()['id']}")
    assert detail["status"] == "completed"
    assert detail["artifacts"][0]["name"] == "agent-result.md"
    with db.transaction() as conn:
        saved = conn.execute(
            "SELECT * FROM agent_sessions ORDER BY created_at"
        ).fetchall()
        assert len(saved) == 2 and {row["kind"] for row in saved} == {"chat", "task"}
        assert all(
            row["native_session_id"] is None and row["native_workspace_id"] is None
            for row in saved
        )
        assert all(
            row["working_directory"] is None and row["workspace_binding_id"] is None
            for row in saved
        )
        assert all(
            str(row["runtime_binding_version_id"]) == binding["version"]["id"]
            for row in saved
        )
        run = next(row for row in saved if row["kind"] == "task")
        assert run["id"] != run["task_run_id"]
        artifact = conn.execute(
            "SELECT session_id,invocation_id FROM artifact_sources"
        ).fetchone()
        assert (
            artifact["session_id"] == run["id"]
            and artifact["invocation_id"] == invocations[-1].id
        )
    assert invocation_row(invocations[-1].id)["usage_json"]["cached_input_tokens"] == 7
    native.assert_not_called()


def test_task_explicit_binding_gate_and_delivery_recovery(client, stage, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from apps.api import gates, task_agent, worker
    from apps.extensions import assets
    from tests.test_bot_profiles import command

    _, bot, turn, native = stage
    assert choices(client, bot, native["id"], turn["id"], revision=2).is_success
    req = save(
        client,
        "requests",
        {"project_id": "dolphin", "title": "核验任务", "objective": "整理合成材料"},
    )
    task_input = {
        "request_id": req["id"],
        "assignee_bot_id": bot["id"],
        "title": "只读验收",
        "objective": "核对合成材料",
        "execution_mode": "agent_runtime",
        "input_question": "需要检查哪条记录？",
    }
    parameters = {
        **{
            key: task_input[key]
            for key in ("title", "objective", "execution_mode", "input_question")
        },
        "input_answer": "只检查合成记录",
        "acceptance_criteria": ["按目标生成有来源的 Agent 交付物"],
        "binding_id": turn["id"],
        "binding_version_id": turn["version"]["id"],
    }
    now = datetime.now(UTC)
    ticket = {
        "action": "task.execute",
        "resource_type": "request",
        "resource_id": req["id"],
        "bot_id": bot["id"],
        "project_id": "dolphin",
        "risk": "R0",
        "parameters": parameters,
        "summary": "本地合成审批",
        "reason": "核对执行边界",
        "execute_after": (now - timedelta(minutes=1)).isoformat(),
        "expires_at": (now + timedelta(hours=1)).isoformat(),
    }
    proposal = save(client, "approvals", ticket)
    task_input["approval_id"] = proposal["id"]
    probe = Mock(wraps=registry.refresh_health)
    memories = Mock(wraps=assets.read_memories)
    monkeypatch.setattr(registry, "refresh_health", probe)
    monkeypatch.setattr(assets, "read_memories", memories)
    assert (
        command(
            client, "tasks", {**task_input, "binding_id": str(db.OWNER)}
        ).status_code
        == 403
    )
    assert (
        command(client, "tasks", {**task_input, "binding_id": native["id"]}).status_code
        == 403
    )
    task = save(client, "tasks", {**task_input, "binding_id": turn["id"]})
    assert task["risk_level"] == "R0"
    path = f"tasks/{task['id']}"
    assert worker.claim_one()
    waiting = get(client, path)
    assert waiting["status"] == "waiting_for_input" and waiting["runs"] == []
    assert (
        command(client, path + "/input", {"text": "检查另一份记录"}).status_code == 403
    )
    assert (
        save(client, path + "/input", {"text": "只检查合成记录"})["status"]
        == "waiting_approval"
    )
    assert get(client, path)["runs"] == []
    assert not worker.claim_one()
    assert not worker.finish_one()
    probe.assert_not_called()
    memories.assert_not_called()
    save(
        client,
        f"approvals/{proposal['id']}/decision",
        {
            "decision": "approved",
            "reason": "同项目只读核对",
            "digest": proposal["digest"],
        },
    )
    restricted = save(client, "tasks", {**task_input, "binding_id": turn["id"]})
    restricted_ticket = save(client, "approvals", {**ticket, "risk": "R1"})
    save(
        client,
        f"approvals/{restricted_ticket['id']}/decision",
        {
            "decision": "approved",
            "reason": "同一实际参数的 R1 测试",
            "digest": restricted_ticket["digest"],
        },
    )
    with db.command() as conn:
        stored = conn.execute(
            "UPDATE tasks SET risk_level='R1' WHERE id=%s RETURNING *",
            (restricted["id"],),
        ).fetchone()
        gate = conn.execute(
            """UPDATE task_requirements SET approval_id=%s,approval_digest=%s
               WHERE task_id=%s RETURNING *""",
            (restricted_ticket["id"], restricted_ticket["digest"], restricted["id"]),
        ).fetchone()
        assert gates.check_approval(conn, stored, gate)["status"] == "approved"
        assert gates.required_state(conn, stored).status == "blocked"
    assert worker.claim_one()
    blocked = get(client, f"tasks/{restricted['id']}")
    assert blocked["status"] == "blocked" and blocked["runs"] == []
    assert blocked["error_message"] == "当前任务 Worker 仅执行 R0 只读任务"
    assert not worker.finish_one()
    probe.assert_not_called()
    memories.assert_not_called()

    with db.command() as conn:
        assert gates.resume_waiting(conn)
    assert worker.claim_one() and worker.finish_one()

    deliver = task_agent.deliver_output
    call = Mock(wraps=turn_based.invoke)
    monkeypatch.setattr(turn_based, "invoke", call)

    def lose_projection(*args, **kwargs):
        deliver(*args, **kwargs)
        raise OSError("交付文件已经落盘，模拟数据库投影回滚")

    with monkeypatch.context() as patch:
        patch.setattr(task_agent, "deliver_output", lose_projection)
        assert worker.finish_one()
    failed = get(client, path)
    (run,) = failed["runs"]
    assert (
        failed["status"] == "failed"
        and failed["retryable"]
        and failed["artifacts"] == []
    )
    assert run["agent_invocation_status"] == "completed"
    assert run["pao_session_id"] != run["id"]
    assert run["runtime_binding_version_id"] == turn["version"]["id"]
    assert run["runtime_source"] == "turn-based"
    assert run["input_snapshot"]["binding_id"] == turn["id"]
    assert run["input_snapshot"]["binding_version_id"] == turn["version"]["id"]
    result = save(
        client, path + "/retry", {"reason": "恢复原结果交付"}, key="a2-task-delivery"
    )
    assert result["status"] == "completed"
    assert (
        save(
            client,
            path + "/retry",
            {"reason": "恢复原结果交付"},
            key="a2-task-delivery",
        )
        == result
    )
    final = get(client, path)
    assert final["risk_level"] == "R0" and final["attempt"] == 1
    assert (
        len(final["artifacts"]) == 1
        and final["artifacts"][0]["name"] == "agent-result.md"
    )
    assert final["runs"][0]["agent_invocation_id"] == run["agent_invocation_id"]
    with db.transaction() as conn:
        (evidence,) = conn.execute(
            "SELECT source_ref,source_checksum,artifact_checksum FROM run_evidence WHERE task_id=%s",
            (task["id"],),
        ).fetchall()
    assert evidence["source_ref"] == run["agent_invocation_id"]
    assert (
        evidence["source_checksum"]
        == evidence["artifact_checksum"]
        == final["artifacts"][0]["checksum"]
    )
    call.assert_called_once()
    assert all(
        args[0]["agent_type_id"] == registry.TURN_TYPE
        for args, _ in probe.call_args_list
    )


def test_native_reuse_across_worker_restart_and_profile_reset(
    client, desktop_dsh, monkeypatch
):
    from apps.api import chat_worker as text_runtime
    from tests.test_bot_profiles import command
    from tests.test_phase1_chat import messages, send

    bot = bots(client)["personal-assistant"]
    chat = conversation(client, bot["id"])
    path = f"conversations/{chat['id']}/agent-session"
    created = Mock(wraps=desktop.create_session)
    resume = Mock(wraps=desktop.resume)
    monkeypatch.setattr(desktop, "create_session", created)
    monkeypatch.setattr(desktop, "resume", resume)
    received = []

    def invoke(config, key, prompt, active):
        assert active()
        received.append((config["session_id"], prompt))
        for event in ("dispatching", "accepted", "turn.started"):
            config["observe"](event)
        return "首次原生回执", 4

    monkeypatch.setattr(desktop, "invoke", invoke)
    assert get(client, path) is None
    assert send(client, chat, text="第一轮私有线索").status_code == 201
    text_runtime.generate(text_runtime.claim())
    first = get(client, path)
    assert first["native_session_id"] and first["native_workspace_id"]
    for _ in range(3):
        assert get(client, path)["id"] == first["id"]
        get(client, f"conversations/{chat['id']}/messages")
    created.assert_called_once()

    assert send(client, chat, text="第二轮在新 Worker").status_code == 201
    script = """import sys
from unittest.mock import Mock
from apps.api.agent_adapter import desktop
from apps.api import chat_worker as text_runtime

def resume(config):
    assert config['session_id'] == sys.argv[1]
    return 'ready'

def invoke(config, key, prompt, active):
    assert config['session_id'] == sys.argv[1] and active()
    assert '第一轮私有线索' not in str(prompt)
    for event in ('dispatching','accepted','turn.started'):
        config['observe'](event)
    return '重启后使用原生会话', 5

desktop.create_session = Mock(side_effect=AssertionError('重启不得创建原生会话'))
desktop.resume = resume
desktop.invoke = invoke
job = text_runtime.claim()
assert job
text_runtime.generate(job)
desktop.create_session.assert_not_called()
"""
    process = subprocess.run(
        [sys.executable, "-c", script, first["native_session_id"]],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert process.returncode == 0, process.stderr
    assert messages(client, chat)[-1]["content"]["text"] == "重启后使用原生会话"
    assert get(client, path)["native_session_id"] == first["native_session_id"]

    profile_path = f"bots/{bot['id']}/profile"
    draft = get(client, profile_path + "/draft")
    draft["profile"]["behavior_norms"]["lead"] = "新代次固定指令"
    saved = command(
        client,
        profile_path + "/draft",
        {"expected_revision": draft["revision"], "profile": draft["profile"]},
        method="PUT",
    )
    assert saved.is_success, saved.text
    published = command(
        client,
        profile_path + "/publish",
        {
            "expected_revision": saved.json()["revision"],
            "change_reason": "验证固定指令",
        },
    )
    assert published.is_success, published.text
    assert send(client, chat, text="第三轮继续原生对话").status_code == 201
    text_runtime.generate(text_runtime.claim())
    third = get(client, path)
    assert third["profile_version_id"] == first["profile_version_id"]
    assert third["native_session_id"] == first["native_session_id"] == received[-1][0]
    assert "第一轮私有线索" not in str(received[-1][1])
    assert "新代次固定指令" not in str(received[-1][1])
    created.assert_called_once()
    resume.assert_called_once()

    from apps.api.dsh_runtime_adapter import dsh_runtime

    with monkeypatch.context() as patch:
        patch.setattr(
            dsh_runtime,
            "prepare_session",
            lambda target, _: target.session.model_copy(
                update={"native_session_id": None}
            ),
        )
        assert send(client, chat, text="拒绝改写固定映射").status_code == 201
        text_runtime.generate(text_runtime.claim())
        assert messages(client, chat)[-1]["delivery_status"] == "failed"
        assert get(client, path)["native_session_id"] == first["native_session_id"]
        created.assert_called_once()
        resume.assert_called_once()

    with monkeypatch.context() as patch:
        patch.setattr(
            desktop,
            "resume",
            Mock(side_effect=dsh_agent.DSHErr("测试归档", code="archived")),
        )
        observed = command(client, f"agent-sessions/{first['id']}/resume", {})
        assert observed.is_success and observed.json()["status"] == "needs_reset"
        assert observed.json()["native_session_id"] == first["native_session_id"]
        assert send(client, chat, text="普通消息不能重建").status_code == 201
        assert text_runtime.claim() is None
        assert get(client, path)["id"] == first["id"]
        created.assert_called_once()

    reset = command(client, f"conversations/{chat['id']}/reset-agent-context", {})
    assert reset.is_success, reset.text
    new = reset.json()
    assert (
        new["generation"] == first["generation"] + 1
        and new["native_session_id"] is None
    )
    assert new["profile_version_id"] == published.json()["id"]
    assert new["context_start_sequence"] > first["context_start_sequence"]
    assert send(client, chat, text="新代次首轮").status_code == 201
    text_runtime.generate(text_runtime.claim())
    assert get(client, path)["native_session_id"] != first["native_session_id"]
    assert created.call_count == 2


def test_dispatched_cancel_preserves_active_worker_fence(stage, monkeypatch):
    from apps.api import execution_ledger

    registered = registry.ADAPTERS[turn_based.adapter_id]
    monkeypatch.setitem(
        registry.ADAPTERS,
        turn_based.adapter_id,
        replace(
            registered, describe=lambda: {**registered.describe(), "interrupt": True}
        ),
    )
    service = AgentExecutionService()
    ident = enqueue(service, stage)
    second = enqueue(service, stage, key="next-turn")

    def cancelled(attempt, sink, *, active):
        mark(attempt, sink)
        with db.command() as conn:
            item, row = execution_ledger.load(conn, ident)
            token = item["claim_token"]
            assert execution_ledger.cancel(conn, ident) == "unknown_outcome"
            updated, session = execution_ledger.load(conn, ident)
            assert updated["cancel_requested_at"] is not None
            assert (
                updated["claim_token"]
                == session["lease_id"]
                == row["lease_id"]
                == token
            )
        assert not active()
        assert service.claim(second, 1) is None
        raise AdapterError("unknown_outcome", "取消结果待核验", dispatch="accepted")

    monkeypatch.setattr(turn_based, "invoke", cancelled)
    with pytest.raises(AdapterError) as original:
        service.execute(service.claim(ident, 1))
    assert original.value.code == "unknown_outcome"
    assert invocation_row(ident)["status"] == "unknown_outcome"


def test_chat_stops_queued_turn_but_preserves_dispatched_turn_without_interrupt(
    client, stage, monkeypatch
):
    from apps.api import chat_worker as text_runtime
    from tests.test_bot_profiles import command
    from tests.test_phase1_chat import messages, send

    request, *_ = stage
    chat = {"id": str(request.conversation_id)}
    assert send(client, chat, text="尚未开始的逐轮消息").status_code == 201
    reply = messages(client, chat)[-1]
    stop = f"messages/{reply['id']}/stop"
    assert command(client, stop, {}).json()["status"] == "cancelled"
    assert (
        get(client, f"agent-sessions/{request.pao_session_id}/events")[-1]["event_type"]
        == "execution_interrupted"
    )
    assert text_runtime.claim() is None
    retry = f"conversations/{chat['id']}/invocations/{reply['invocation']['id']}/retry"
    assert command(client, retry, {}).is_success

    def invoke(attempt, sink, *, active):
        mark(attempt, sink)
        result = command(client, stop, {})
        assert result.status_code == 422
        assert result.json()["code"] == "capability_unsupported"
        assert active()
        return RuntimeResult(
            invocation_id=attempt.id, attempt=attempt.attempt, text="原轮次完成"
        )

    monkeypatch.setattr(turn_based, "invoke", invoke)
    text_runtime.generate(text_runtime.claim())
    final = messages(client, chat)[-1]
    assert final["id"] == reply["id"] and final["delivery_status"] == "completed"
    assert final["content"]["text"] == "原轮次完成"


def test_runtime_events_dedupe_without_losing_distinct_deltas_or_accepting_late_events(
    client, stage, monkeypatch
):
    from apps.api import chat_worker as text_runtime
    from tests.test_bot_profiles import command
    from tests.test_phase1_chat import send

    request, *_ = stage
    chat = {"id": str(request.conversation_id)}
    registration = registry.ADAPTERS[turn_based.adapter_id]
    monkeypatch.setitem(
        registry.ADAPTERS,
        turn_based.adapter_id,
        replace(
            registration,
            describe=lambda: {
                **registration.describe(),
                "streaming": True,
                "tool_events": True,
                "approval_policy": True,
            },
        ),
    )
    late = []

    def invoke(attempt, sink, *, active):
        def event(kind, **content):
            return RuntimeEvent(
                invocation_id=attempt.id, attempt=attempt.attempt, kind=kind, **content
            )

        wrong = event("execution_started").model_copy(
            update={"attempt": attempt.attempt + 1}
        )
        with pytest.raises(AdapterError, match="原调用身份"):
            sink(wrong)
        mark(attempt, sink)
        for runtime_event in (
            event("execution_accepted"),
            event("execution_accepted", source_id="replayed-native-ack"),
            event("execution_started"),
            event("waiting_approval"),
            event("tool_started", source_id="tool-1", tool_name="只读核验"),
            event("tool_completed", source_id="tool-1", tool_name="只读核验"),
            event("output_delta", source_id="delta-1", delta="合成片段"),
            event("output_delta", source_id="delta-1", delta="合成片段"),
            event("output_delta", source_id="delta-2", delta="合成片段"),
        ):
            sink(runtime_event)
        late.append(
            lambda: sink(
                event("output_delta", source_id="late", delta="已终止后的片段")
            )
        )
        return RuntimeResult(
            invocation_id=attempt.id, attempt=attempt.attempt, text="已确认文本"
        )

    monkeypatch.setattr(turn_based, "invoke", invoke)
    assert send(client, chat, text="运行事件验收").status_code == 201
    _, claim = job = text_runtime.claim()
    text_runtime.generate(job)
    late[0]()
    path = f"agent-sessions/{request.pao_session_id}/events"
    stored = get(client, path)
    kinds = [event["event_type"] for event in stored]
    assert kinds == [
        "session.created",
        "invocation.queued",
        "invocation_started",
        "dispatching",
        "execution_accepted",
        "execution_started",
        "waiting_approval",
        "tool_started",
        "tool_completed",
        "output_delta",
        "output_delta",
        "execution_completed",
    ]
    assert [event["sequence"] for event in stored] == list(range(1, len(stored) + 1))
    assert all(
        event["invocation_id"] == str(claim.invocation_id) for event in stored[1:]
    )
    assert get(client, path + "?after=8") == stored[8:]
    assert (
        get(client, f"agent-invocations/{claim.invocation_id}")["last_event_sequence"]
        == stored[-1]["sequence"]
    )
    outbox = [
        event
        for event in get(client, f"events?conversation_id={chat['id']}&after_cursor=0")
        if event["payload"].get("agent_session_id") == str(request.pao_session_id)
    ]
    assert [event["event_type"] for event in outbox] == [
        "agent." + kind for kind in kinds
    ]
    assert len({event["event_id"] for event in outbox}) == len(outbox)

    other = conversation(client, str(request.bot_id))
    second = command(client, f"conversations/{other['id']}/agent-session", {}).json()
    with db.command() as conn, pytest.raises(AdapterError, match="不属于当前会话"):
        agent_sessions.event(
            conn, second["id"], "execution_completed", claim.invocation_id
        )


def test_runtime_events_recheck_recipient_acl_for_thread_and_conversation(
    client, stage
):
    from apps.api import chat_worker as text_runtime
    from tests.test_phase1_chat import send

    request, _, turn, _ = stage
    recipient = bots(client)["dolphin-investigator"]
    binding = save(
        client, base(recipient), payload(turn["runtime_instance_id"], "逐轮分支")
    )
    revision = get(client, base(recipient))["preferences"]["revision"]
    assert choices(client, recipient, binding["id"], revision=revision).is_success
    chat = {"id": str(request.conversation_id)}
    owner = send(client, chat, text="合成分支根")
    text_runtime.generate(text_runtime.claim())
    topic = save(client, f"messages/{owner.json()['id']}/threads", {})
    mentioned = send(
        client,
        chat,
        thread_id=topic["id"],
        content_json=[
            {"type": "text", "text": "合成分支输入"},
            {
                "type": "mention",
                "bot_id": recipient["id"],
                "display_name": recipient["display_name"],
            },
        ],
    )
    assert mentioned.status_code == 201, mentioned.text
    text_runtime.generate(text_runtime.claim())
    (session,) = get(client, f"threads/{topic['id']}")["agent_sessions"]

    def agent_events():
        return [
            event
            for event in main.read_events(0, request.conversation_id, UUID(topic["id"]))
            if event["event_type"].startswith("agent.")
        ]

    assert agent_events() and all(
        event["payload"]["agent_session_id"] == session["id"]
        for event in agent_events()
    )
    with db.command() as conn:
        conn.execute(
            "DELETE FROM bot_memberships WHERE bot_id=%s AND project_id='dolphin'",
            (recipient["id"],),
        )
    assert not agent_events()
    assert (
        client.get(f"/api/v1/agent-sessions/{session['id']}/events").status_code == 403
    )
    scoped = get(client, f"events?conversation_id={chat['id']}&after_cursor=0")
    assert all(
        event["payload"].get("agent_session_id") != session["id"] for event in scoped
    )
    assert get(client, f"conversations/{chat['id']}/agent-session")["id"] == str(
        request.pao_session_id
    )


def test_104_imports_unknown_receipt_without_a_second_dispatch(
    isolated_database, monkeypatch
):
    from uuid import uuid4

    from psycopg.types.json import Jsonb

    migrate_database(target_version=104)
    session_id, invocation_id = uuid4(), uuid4()
    native_id, ws = f"session-pao-{session_id}", "original-workspace"
    with db.command() as conn:
        bot = conn.execute(
            "SELECT * FROM bots WHERE slug='personal-assistant'"
        ).fetchone()
        workspace = conn.execute(
            "SELECT id,generation FROM bot_workspace_bindings WHERE bot_id=%s",
            (bot["id"],),
        ).fetchone()
        chat = conn.execute(
            """INSERT INTO conversations(bot_id,owner_id,title,project_id,profile_version_id)
               VALUES (%s,%s,'历史核验','dolphin',%s) RETURNING id""",
            (bot["id"], db.OWNER, bot["current_profile_version_id"]),
        ).fetchone()
        model = {"provider": "fixture", "model": "original", "reasoning": None}
        permission = {"preset": dsh_agent.PRESET, "permission": "read-only"}
        old = conn.execute(
            """INSERT INTO bot_runtime_bindings(bot_id,version_number,workspace_binding_id,runtime_adapter,
                   selection,permission_snapshot,created_by,change_reason)
               VALUES (%s,1,%s,'dsh-desktop',%s,%s,%s,'原生历史夹具') RETURNING id""",
            (bot["id"], workspace["id"], Jsonb(model), Jsonb(permission), db.OWNER),
        ).fetchone()
        conn.execute(
            """INSERT INTO agent_sessions(id,owner_id,bot_id,project_id,kind,scope_key,conversation_id,
                 runtime_adapter,runtime_session_ref,native_workspace_id,workspace_binding_id,working_directory,
                 profile_version_id,runtime_binding_version_id,model_profile_id,permission_snapshot,context_snapshot,
                 runtime_config,status)
               VALUES (%s,%s,%s,'dolphin','chat','main',%s,'dsh-desktop',%s,%s,%s,'/original/workspace',
                 %s,%s,'original',%s,'{}',%s,'ready')""",
            (
                session_id,
                db.OWNER,
                bot["id"],
                chat["id"],
                native_id,
                ws,
                workspace["id"],
                bot["current_profile_version_id"],
                old["id"],
                Jsonb(permission),
                Jsonb(
                    {
                        "selection": model,
                        "permission": "read-only",
                        "binding_generation": workspace["generation"],
                    }
                ),
            ),
        )
        conn.execute(
            """INSERT INTO agent_invocations(id,agent_session_id,idempotency_key,attempt,input_digest,
                   status,outcome_certainty,started_at,dispatched_at)
               VALUES (%s,%s,'original-receipt',4,'recorded-input','unknown_outcome','unknown',now(),now())""",
            (invocation_id, session_id),
        )
        intent = conn.execute("SELECT dispatched_at FROM agent_invocations").fetchone()[
            "dispatched_at"
        ]

    migrate_database()
    migrate_database()
    assert invocation_row(invocation_id)["dispatched_at"] == intent
    assert invocation_row(invocation_id)["status"] == "unknown_outcome"
    with db.transaction() as conn:
        row = agent_sessions.session(conn, session_id)
        assert (
            row["native_session_id"] == native_id and row["native_workspace_id"] == ws
        )
        original = conn.execute(
            """SELECT original FROM configuration_migration_archive
               WHERE record_type='session_selection' AND source_key=%s""",
            (str(session_id),),
        ).fetchone()["original"]
        assert original["binding_version_id"] == str(old["id"])
        assert row["selection"]["binding_version_id"] == str(
            row["runtime_binding_version_id"]
        )
        assert (
            row["selection"]["native_configuration"] == original["native_configuration"]
        )
        assert (
            conn.execute(
                "SELECT to_regclass('bot_runtime_bindings') AS relation"
            ).fetchone()["relation"]
            is None
        )

    probe = Mock(side_effect=AssertionError("迁移的核验只能使用原请求"))
    monkeypatch.setattr(desktop, "invoke", probe)
    monkeypatch.setattr(preflight, "candidate", probe)

    def receipt(config, key):
        assert config["session_id"] == native_id and config["workspace_id"] == ws
        assert key == "original-receipt" and config["selection"] == model
        return "原调用确认", 9

    read = Mock(side_effect=receipt)
    monkeypatch.setattr(desktop, "result", read)
    result = AgentExecutionService().reconcile(invocation_id)
    assert result.text == "原调用确认" and result.attempt == 4
    assert invocation_row(invocation_id)["outcome_certainty"] == "confirmed"
    read.assert_called_once()
    probe.assert_not_called()
