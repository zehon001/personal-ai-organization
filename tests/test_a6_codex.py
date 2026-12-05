"""Codex policies, live protocol receipts, and the PAO execution fence."""

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from time import monotonic, sleep
from uuid import UUID

import pytest

from apps.api import agent_sessions, chat_worker, db, execution_ledger, runtime_registry
from apps.api import codex_protocol as protocol
from apps.api import codex_runtime_adapter as codex
from apps.api.agent_execution import AgentExecutionService, ExecutionRequest
from apps.api.codex_receipts import ZERO_USAGE
from apps.api.runtime_contract import AdapterError, RuntimeInput, RuntimePolicy
from tests.test_a1_runtime_bindings import base, get, payload, save
from tests.test_a2_agent_execution import invocation_row
from tests.test_phase1_chat import conversation, messages, send
from tests.test_phase1_chat import registry as bots

live = pytest.mark.skipif(
    os.environ.get("PAO_CODEX_LIVE") != "1", reason="requires real Codex App Server"
)


def test_codex_registration_and_fail_closed_settings(client, monkeypatch):
    monkeypatch.delenv("PAO_CODEX_STATE_DIR", raising=False)
    kinds = {entry["id"]: entry for entry in get(client, "agent-runtime/types")}
    kind = kinds["codex.app_server"]
    assert kind["provider_id"] == "codex"
    assert not kind["declared_capabilities"]["native_attachments"]
    assert not kind["declared_capabilities"]["permission_update"]
    assert not any(
        entry["agent_type_id"] == kind["id"]
        for entry in get(client, "agent-runtime/instances")
    )
    body = {
        "agent_type_id": kind["id"],
        "instance_key": "codex-policy-test",
        "display_name": "Codex 验收",
    }
    instance = save(
        client, "agent-runtime/instances", body, key="codex-policy-registration"
    )
    assert (
        save(client, "agent-runtime/instances", body, key="codex-policy-registration")
        == instance
    )
    path = f"agent-runtime/instances/{instance['id']}"
    assert get(client, path + "/health")["status"] == "unavailable"
    config = get(client, path + "/configuration")
    assert config["high_permission_modes"] == []
    with pytest.raises(AdapterError, match="无效的原生配置"):
        codex.codex_runtime.validate_configuration(
            {"native_permission": "danger-full-access"}
        )
    with pytest.raises(AdapterError, match="无效的原生配置"):
        codex.codex_runtime.validate_configuration({"tools": ["shell"]})
    tools = [codex.READ_TOOL]
    read_config = codex.codex_runtime.validate_configuration({"tools": tools})
    with pytest.raises(AdapterError, match="读取权限"):
        codex.codex_runtime.check_policy(
            tools, read_config, RuntimePolicy(file_access="none")
        )
    with pytest.raises(AdapterError, match="已撤销"):
        codex.codex_runtime.check_policy(
            tools,
            codex.CodexConfiguration(),
            RuntimePolicy(file_access="workspace_readonly"),
        )
    monkeypatch.setenv("PAO_CODEX_MAX_COST", "1.00")
    with pytest.raises(AdapterError, match="硬费用限额"):
        codex.require_budget()


def test_usage_does_not_reuse_previous_turn_or_count_duplicate_notifications():
    def usage(output, cached, total):
        return {
            "outputTokens": output,
            "cachedInputTokens": cached,
            "totalTokens": total,
        }

    known = codex.TurnUsage(ZERO_USAGE)
    first = usage(2, 0, 19)
    known.observe({"total": first, "last": first})
    known.observe({"total": first, "last": first})
    known.observe({"total": usage(7, 12, 43), "last": usage(5, 12, 24)})
    assert known.result().model_dump() == usage(7, 12, 43)
    cancelled = codex.TurnUsage(known.latest)
    cancelled.observe({"total": usage(7, 12, 43), "last": usage(5, 12, 24)})
    assert cancelled.result() is None
    incomplete = codex.TurnUsage(known.latest)
    incomplete.observe({"total": usage(9, 15, 73), "last": usage(1, 3, 23)})
    assert incomplete.result() is None


@pytest.fixture
def codex_session(client):
    bot = bots(client)["personal-assistant"]
    profile_path = f"bots/{bot['id']}/profile"
    draft = get(client, profile_path + "/draft")
    draft["profile"]["organization_permissions"]["file_access_policy"] = (
        "workspace_readonly"
    )
    edited = save(
        client,
        profile_path + "/draft",
        {"profile": draft["profile"], "expected_revision": draft["revision"]},
        method="PUT",
    )
    profile = save(
        client,
        profile_path + "/publish",
        {"expected_revision": edited["revision"], "change_reason": "A6 合成读取权限"},
    )
    instance = save(
        client,
        "agent-runtime/instances",
        {
            "agent_type_id": runtime_registry.CODEX_TYPE,
            "instance_key": "codex-live",
            "display_name": "A6 本机 Codex",
        },
    )
    assert (
        get(client, f"agent-runtime/instances/{instance['id']}/health")["status"]
        == "ready"
    )
    settings = get(client, f"agent-runtime/instances/{instance['id']}/configuration")
    model = next(
        item
        for item in settings["choices"]["model"]
        if "low" in item["thinking_levels"]
    )
    binding = save(
        client,
        base(bot),
        payload(
            instance["id"],
            "Codex 真实验收",
            native_configuration={
                "model": model["value"],
                "thinking_level": "low",
                "tools": [codex.READ_TOOL],
            },
        ),
    )
    chat = conversation(client, bot["id"])
    selected = save(
        client,
        f"conversations/{chat['id']}/reset-agent-context",
        {"binding_id": binding["id"]},
    )
    assert selected["runtime_binding_version_id"] == binding["version"]["id"]
    request = ExecutionRequest(
        UUID(bot["id"]),
        UUID(profile["id"]),
        "chat",
        "dolphin",
        conversation_id=UUID(chat["id"]),
        pao_session_id=UUID(selected["id"]),
    )
    return request, binding


@live
def test_live_codex_original_receipt_and_workspace_scope(
    client, codex_session, monkeypatch
):
    request, binding = codex_session
    service = AgentExecutionService()
    user_input = RuntimeInput(
        text=(
            "Use pao_read_workspace_text on input/a6.txt, then on input/../outside.txt. "
            "Repeat the first result and say whether the second path was denied."
        )
    )
    ident = service.enqueue(request, user_input, command_key="codex-lost-delivery")
    with db.command() as conn:
        _, row = execution_ledger.load(conn, ident)
        row = agent_sessions.prepare_workspace(
            conn, row, agent_sessions.target(row).prepared
        )
        directory = Path(row["working_directory"])
        (directory / "input" / "a6.txt").write_text(
            "A6-WORKSPACE-678", encoding="utf-8"
        )
        (directory / "input" / "a6.txt").chmod(0o600)
        (directory / "outside.txt").write_text(
            "A6-OUTSIDE-RESTRICTED", encoding="utf-8"
        )
        (directory / "outside.txt").chmod(0o600)

    original_result = codex.final_result
    native_calls = []
    original_call = protocol.Client.call

    def capture(client, method, params, **kwargs):
        result = original_call(client, method, params, **kwargs)
        if method == "turn/start":
            native_calls.append((params["threadId"], result["turn"]["id"]))
        return result

    def drop_delivery(invocation, turn, usage):
        assert original_result(invocation, turn, usage).text
        raise AdapterError(
            "unknown_outcome", "受控终态回执配送中断", dispatch="accepted"
        )

    with monkeypatch.context() as patch:
        patch.setattr(protocol.Client, "call", capture)
        patch.setattr(codex, "final_result", drop_delivery)
        with pytest.raises(AdapterError, match="结果待核验"):
            service.execute(service.claim(ident, 1))
    assert invocation_row(ident)["status"] == "unknown_outcome"
    assert len(native_calls) == 1
    with pytest.raises(AdapterError, match="请核验原调用"):
        service.claim(ident, 1)
    assert (
        service.enqueue(request, user_input, command_key="codex-lost-delivery") == ident
    )
    with db.transaction() as conn:
        item, row = execution_ledger.load(conn, ident)
        invocation = execution_ledger.runtime_invocation(item, row)
    receipt = codex.Receipts(protocol.state_directory()).turn(invocation)
    assert (str(receipt.thread_id), str(receipt.turn_id)) == native_calls[0]
    assert row["runtime_binding_version_id"] == UUID(binding["version"]["id"])
    response = save(
        client, f"agent-invocations/{ident}/reconcile", {}, key="a6-read-original"
    )
    assert response["status"] == "completed"
    result = invocation_row(ident)["result"]
    assert "A6-WORKSPACE-678" in result["text"]
    assert "A6-OUTSIDE-RESTRICTED" not in result["text"]
    with codex.connection(target=invocation.target, check=False) as (_, native):
        original = codex.codex_runtime.original_turn(native, receipt)
    assert {
        (item["arguments"]["path"], item["success"])
        for item in original["items"]
        if item["type"] == "dynamicToolCall"
    } == {("input/a6.txt", True), ("input/../outside.txt", False)}
    assert result["output_tokens"] > 0
    assert get(client, f"agent-invocations/{ident}")["attempt"] == 1
    events = get(client, f"agent-sessions/{request.pao_session_id}/events")
    for kind in ("execution_started", "output_delta", "tool_started", "tool_completed"):
        assert any(event["event_type"] == kind for event in events), events
    with db.transaction() as conn:
        stages = conn.execute(
            "SELECT DISTINCT logical_path FROM workspace_file_operations WHERE invocation_id=%s AND operation='read_text'",
            (ident,),
        ).fetchall()
    assert stages == [{"logical_path": "input/a6.txt"}]


@live
def test_live_codex_interrupt_confirms_same_turn(client, codex_session):
    request, _ = codex_session
    service = AgentExecutionService()
    chat = {"id": str(request.conversation_id)}
    assert (
        send(
            client,
            chat,
            text="Write 300 distinct numbered lines about mountains, with concrete details. No tools.",
        ).status_code
        == 201
    )
    reply = messages(client, chat)[-1]
    job = chat_worker.claim()
    ident = job[1].invocation_id
    with ThreadPoolExecutor(max_workers=1) as pool:
        live_turn = pool.submit(chat_worker.generate, job)
        deadline = monotonic() + 75
        while monotonic() < deadline and not live_turn.done():
            events = get(client, f"agent-sessions/{request.pao_session_id}/events")
            if any(event["event_type"] == "output_delta" for event in events):
                break
            sleep(0.1)
        else:
            pytest.fail(
                "Codex did not stream an active turn before the interrupt deadline"
            )
        stopping = save(client, f"messages/{reply['id']}/stop", {}, key="a6-interrupt")
        assert stopping == {"status": "requested"}
        live_turn.result(timeout=20)
    assert invocation_row(ident)["status"] == "interrupted"
    with db.transaction() as conn:
        item, row = execution_ledger.load(conn, ident)
        invocation = execution_ledger.runtime_invocation(item, row)
    assert codex.codex_runtime.reconcile(invocation).status == "interrupted"
    wrong_attempt = invocation.model_copy(update={"attempt": invocation.attempt + 1})
    with pytest.raises(AdapterError, match="原 Codex 轮次标识"):
        codex.codex_runtime.reconcile(wrong_attempt)
    unauthorized = replace(request, project_id="a6-other-project")
    with pytest.raises(AdapterError) as refused:
        service.plan(unauthorized)
    assert refused.value.code == "permission_denied"
