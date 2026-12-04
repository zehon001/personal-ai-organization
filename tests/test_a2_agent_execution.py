import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from threading import Barrier
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest

from apps.api import db, dsh_agent, main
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
from tests.test_a1_runtime_bindings import base, choices, get, payload, save
from tests.test_phase1_chat import conversation
from tests.test_phase1_chat import registry as bots


@pytest.fixture
def stage(client, monkeypatch, tmp_path):
    monkeypatch.setenv("PAO_ENABLE_TURN_BASED", "1")
    main.initialize()
    bot = bots(client)["personal-assistant"]
    instances = {
        row["agent_type_id"]: row["id"]
        for row in get(client, "agent-runtime/instances")
    }
    turn = save(client, base(bot), payload(instances[registry.TURN_TYPE], "逐轮验收"))
    desktop = save(client, base(bot), payload(instances[registry.DSH_TYPE], "DSH 验收"))
    assert choices(client, bot, turn["id"], desktop["id"]).is_success

    # 104 requires a legacy reference even for this synthetic PAO session anchor.
    # The adapter must receive no native reference or workspace from it.
    session_id = uuid4()
    with db.command() as conn:
        workspace = conn.execute(
            "SELECT id FROM bot_workspace_bindings WHERE bot_id=%s", (bot["id"],)
        ).fetchone()["id"]
        legacy = conn.execute(
            """INSERT INTO bot_runtime_bindings(bot_id,version_number,workspace_binding_id,
                       runtime_adapter,selection,permission_snapshot,enabled,created_by,change_reason)
               VALUES(%s,99,%s,%s,'{}','{}',false,%s,'A2.1 测试锚点') RETURNING id""",
            (bot["id"], workspace, turn_based.adapter_id, db.OWNER),
        ).fetchone()["id"]
        chat = conn.execute(
            """INSERT INTO conversations(bot_id,owner_id,title,project_id,profile_version_id)
               VALUES(%s,%s,'A2.1 测试会话','dolphin',%s) RETURNING id""",
            (bot["id"], db.OWNER, bot["current_profile_version_id"]),
        ).fetchone()["id"]
        conn.execute(
            """INSERT INTO agent_sessions(id,owner_id,bot_id,project_id,kind,scope_key,
                       conversation_id,runtime_adapter,runtime_session_ref,workspace_binding_id,
                       working_directory,profile_version_id,runtime_binding_version_id,
                       model_profile_id,permission_snapshot,context_snapshot,runtime_config,status,resume_supported)
               VALUES(%s,%s,%s,'dolphin','chat','main',%s,%s,%s,%s,%s,%s,%s,
                      'fixture','{}','{}','{}','ready',false)""",
            (
                session_id,
                db.OWNER,
                bot["id"],
                chat,
                turn_based.adapter_id,
                f"pao:{session_id}",
                workspace,
                str(tmp_path),
                bot["current_profile_version_id"],
                legacy,
            ),
        )
    request = ExecutionRequest(
        UUID(bot["id"]),
        UUID(bot["current_profile_version_id"]),
        "chat",
        "dolphin",
        pao_session_id=session_id,
    )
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
    assert (
        binding["version"]["configuration_source"]
        == version["configuration_source"]
        == "turn_input"
    )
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
        return invoke(invocation, sink, active=active)

    monkeypatch.setattr(db, "transaction", tracked)
    monkeypatch.setattr(turn_based, "prepare", checked_prepare)
    monkeypatch.setattr(turn_based, "invoke", checked_invoke)
    plan = service.plan(replace(request, explicit_binding_id=UUID(binding["id"])))
    assert plan.selected_by == "explicit" and plan.configuration_source == "turn_input"
    invocation_id = enqueue(service, stage)
    result = service.execute(service.claim(invocation_id, 1))
    assert result.text == "PAO 提供的上下文\n本轮正文" and result.output_tokens is None
    assert invocation_row(invocation_id)["outcome_certainty"] == "confirmed"
    assert service.reconcile(invocation_id) == result
    no_dsh.assert_not_called()


def test_only_authorized_new_default_can_use_backup(client, stage, monkeypatch):
    request, bot, turn, desktop = stage
    assert choices(client, bot, desktop["id"], turn["id"], revision=1).is_success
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


@pytest.mark.parametrize("cost_limited", [False, True])
def test_dsh_uses_registered_adapter_with_pinned_native_scope(
    client, stage, desktop_dsh, monkeypatch, cost_limited
):
    _, bot, _, binding = stage
    chat = conversation(client, bot["id"])
    with db.transaction() as conn:
        session = conn.execute(
            "SELECT * FROM agent_sessions WHERE conversation_id=%s", (chat["id"],)
        ).fetchone()
    request = ExecutionRequest(
        session["bot_id"],
        session["profile_version_id"],
        "chat",
        session["project_id"],
        pao_session_id=session["id"],
        explicit_binding_id=UUID(binding["id"]),
    )
    service = AgentExecutionService()
    invocation_id = service.enqueue(
        request, RuntimeInput(text="原生测试"), command_key="native"
    )
    claim = service.claim(invocation_id, 1)

    def run(config, request_key, prompt, active):
        assert config["session_id"] == session["runtime_session_ref"]
        assert config["workspace_id"] == session["native_workspace_id"]
        assert config["workspace_path"] == session["working_directory"]
        assert (
            config["permission"]
            == session["permission_snapshot"]["permission"]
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
    assert choices(client, bot, desktop["id"], turn["id"], revision=1).is_success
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
    with db.transaction() as conn:
        assert (
            conn.execute(
                "SELECT 1 FROM command_receipts WHERE key=%s",
                (row["idempotency_key"] + ":result",),
            ).fetchone()
            is None
        )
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
        mark(invocation, sink, "accepted")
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
    assert choices(client, bot, desktop["id"], turn["id"], revision=1).is_success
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
    invoke.assert_called_once()
    reconcile.assert_called_once()
    selection.assert_not_called()
