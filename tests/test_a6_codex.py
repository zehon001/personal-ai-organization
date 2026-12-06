"""Codex policies, live protocol receipts, and the PAO execution fence."""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from dataclasses import replace
from pathlib import Path
from time import monotonic, sleep
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest

from apps.api import agent_sessions, chat_worker, db, execution_ledger, runtime_registry
from apps.api import codex_protocol as protocol
from apps.api import codex_runtime_adapter as codex
from apps.api.agent_adapter import desktop
from apps.api.agent_execution import AgentExecutionService, ExecutionRequest
from apps.api.codex_receipts import ZERO_USAGE, ThreadReference
from apps.api.runtime_contract import AdapterError, RuntimeInput, RuntimePolicy
from tests.test_a1_runtime_bindings import base, get, payload, save
from tests.test_a2_agent_execution import expire_claim, invocation_row
from tests.test_bot_profiles import command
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


@pytest.mark.parametrize("phase", [{}, {"phase": None}])
def test_single_unphased_final_from_complete_history(phase):
    from types import SimpleNamespace

    result = codex.final_result(
        SimpleNamespace(id=uuid4(), attempt=1),
        {
            "status": "completed",
            "itemsView": "full",
            "items": [
                {"type": "userMessage"},
                {"type": "agentMessage", "text": "完整的最终回复", **phase},
            ],
        },
        None,
    )
    assert result.status == "completed" and result.text == "完整的最终回复"


@pytest.mark.parametrize(
    ("view", "items"),
    [
        ("full", [("commentary", "正在处理")]),
        ("full", [(None, "第一段"), (None, "第二段")]),
        ("full", [("commentary", "过程"), (None, "用途不明")]),
        ("full", [(None, "先查资料"), ("tool", "")]),
        ("summary", [(None, "可能只是片段")]),
    ],
)
def test_unphased_receipt_with_insufficient_final_evidence_stays_unknown(view, items):
    native = [
        {"type": "commandExecution"}
        if phase == "tool"
        else {"type": "agentMessage", "phase": phase, "text": text}
        for phase, text in items
    ]
    with pytest.raises(AdapterError) as pending:
        codex.final_result(
            None, {"status": "completed", "itemsView": view, "items": native}, None
        )
    assert pending.value.code == "unknown_outcome"


def assert_message_model(client, chat, reply):
    session = get(client, f"conversations/{chat['id']}/agent-session")
    assert reply["content"]["model"] == session["model"]
    with db.transaction() as conn:
        delivery = conn.execute(
            "SELECT model FROM chat_deliveries WHERE message_id=%s", (reply["id"],)
        ).fetchone()
        assert delivery["model"] == session["model"]
        row = agent_sessions.session(conn, UUID(session["id"]))
    return session, row["selection"]


def test_dsh_chat_persists_contract_model_label(client, desktop_dsh, monkeypatch):
    from apps.api.dsh_runtime_adapter import dsh_runtime

    original = dsh_runtime.prepare

    def prepare(request, health):
        return original(request, health).model_copy(
            update={"model_label": "固定运行标签"}
        )

    def invoke(config, key, prompt, active):
        assert active()
        config["observe"]("dispatching")
        config["observe"]("accepted")
        return "固定模型验收", 2

    monkeypatch.setattr(
        type(dsh_runtime),
        "prepare",
        lambda _, *args, **kwargs: prepare(*args, **kwargs),
    )
    monkeypatch.setattr(desktop, "invoke", invoke)
    chat = conversation(client, bots(client)["personal-assistant"]["id"])
    assert send(client, chat, text="回读模型标签").status_code == 201
    chat_worker.generate(chat_worker.claim())
    reply = messages(client, chat)[-1]
    assert reply["delivery_status"] == "completed"
    session, selection = assert_message_model(client, chat, reply)
    assert session["model"] == "固定运行标签"
    assert selection["native_configuration"]["selection"]["model"] != session["model"]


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
        "atlas",
        conversation_id=UUID(chat["id"]),
        pao_session_id=UUID(selected["id"]),
    )
    return request, binding


@pytest.mark.parametrize(
    "history", ["unique", "duplicate_on_last_page", "repeated_cursor"]
)
def test_codex_recovers_missing_turn_id_in_a_long_thread(
    client,
    request,
    monkeypatch,
    tmp_path,
    history,
):
    root = tmp_path.resolve()
    endpoint = protocol.Endpoint(root, "unix")
    key = root / protocol.KEY_FILE
    key.write_bytes(b"synthetic-pagination-key")
    key.chmod(0o600)
    transport = Mock()
    monkeypatch.setattr(
        protocol.Endpoint, "configured", classmethod(lambda cls: endpoint)
    )
    monkeypatch.setattr(protocol.Endpoint, "client", lambda _: nullcontext(transport))
    account = {"account": {"type": "chatgpt", "email": "synthetic@example.test"}}
    model = {
        "model": "synthetic-codex",
        "displayName": "Synthetic Codex",
        "hidden": False,
        "isDefault": True,
        "defaultReasoningEffort": "low",
        "supportedReasoningEfforts": [{"reasoningEffort": "low"}],
    }
    setup = {
        "account/read": account,
        "config/read": {
            "config": {
                "features": {
                    **dict.fromkeys(protocol.DISABLED_FEATURES, False),
                    "code_mode_host": True,
                    "skip_host_skill_discovery": True,
                },
                "approval_policy": "never",
                "web_search": "disabled",
                "default_permissions": protocol.PERMISSION_PROFILE,
                "permissions": {
                    protocol.PERMISSION_PROFILE: {
                        "filesystem": {":minimal": "read"},
                        "network": {"enabled": False},
                    }
                },
                "project_doc_max_bytes": 0,
                "project_root_markers": [],
                "model_provider": protocol.PROVIDER,
                "chatgpt_base_url": protocol.CHATGPT_BASE_URL,
                "shell_environment_policy": {"inherit": "none"},
            }
        },
        "model/list": {"data": [model], "nextCursor": None},
    }
    transport.call.side_effect = lambda method, params, **kwargs: setup[method]
    execution_request, _ = request.getfixturevalue("codex_session")

    service = AgentExecutionService()
    ident = service.enqueue(
        execution_request,
        RuntimeInput(text="原派发正文", context=("固定上下文",)),
        command_key="missing-codex-turn",
    )
    assert service.claim(ident, 1) is not None
    thread_id = uuid4()
    store = codex.Receipts(root)
    with db.command() as conn:
        item, row = execution_ledger.load(conn, ident)
        selection = agent_sessions.target(row).prepared
        row = agent_sessions.prepare_workspace(conn, row, selection)
        target = agent_sessions.target(row)
        row = agent_sessions.save_mapping(
            conn,
            row,
            target.session.model_copy(update={"native_session_id": str(thread_id)}),
        )
        # Seed the persisted facts from an accepted dispatch with a lost Turn ID.
        execution_ledger.dispatch_intent(conn, item)
        execution_ledger.finish(
            conn,
            item,
            row,
            "unknown_outcome",
            error=AdapterError("unknown_outcome", "受理回包丢失"),
        )
        invocation = execution_ledger.runtime_invocation(item, row)
        store.save_thread(
            invocation.target,
            ThreadReference(scope=store.scope(invocation.target), thread_id=thread_id),
        )
    assert store.turn(invocation) is None
    original = uuid4()
    final_text = "原轮次已完成"
    matching_turn = {
        "id": str(original),
        "status": "completed",
        "itemsView": "full",
        "items": [
            {
                "type": "userMessage",
                "clientId": str(ident),
                "content": [
                    {"type": "text", "text": "固定上下文\n\n原派发正文"},
                ],
            },
            {"type": "agentMessage", "phase": "final_answer", "text": final_text},
        ],
    }
    turns = [
        matching_turn,
        *(
            {
                "id": str(uuid4()),
                "status": "completed",
                "itemsView": "full",
                "items": [],
            }
            for _ in range(200)
        ),
    ]
    if history == "duplicate_on_last_page":
        turns[-1] = {**matching_turn, "id": str(uuid4())}
    offsets = list(range(0, len(turns), 10))
    cursors = [None, *(f"page-{offset}" for offset in offsets[1:])]
    last_cursor = cursors[1] if history == "repeated_cursor" else None
    pages = {
        cursor: {"data": turns[offset : offset + 10], "nextCursor": following}
        for offset, cursor, following in zip(
            offsets,
            cursors,
            [*cursors[1:], last_cursor],
            strict=True,
        )
    }

    def read(method, params, **kwargs):
        if method == "account/read":
            assert params == {"refreshToken": False}
            return account
        assert params["threadId"] == str(thread_id)
        if method == "thread/read":
            assert params["includeTurns"] is False
            return {"thread": {"id": str(thread_id), "cwd": row["working_directory"]}}
        assert method == "thread/turns/list"
        assert (params["itemsView"], params["sortDirection"], params["limit"]) == (
            "full",
            "desc",
            10,
        )
        return pages[params["cursor"]]

    transport.call.reset_mock()
    transport.call.side_effect = read
    response = command(client, f"agent-invocations/{ident}/reconcile", {})
    calls = transport.call.call_args_list
    methods = [rpc.args[0] for rpc in calls]
    assert methods.count("turn/start") == 0
    assert methods[:2] == ["account/read", "thread/read"]
    assert methods[2:] == ["thread/turns/list"] * len(cursors)
    assert [rpc.args[1]["cursor"] for rpc in calls[2:]] == cursors
    saved = invocation_row(ident)
    if history == "unique":
        assert response.status_code == 200, response.text
        assert saved["status"] == "completed" and saved["result"]["text"] == final_text
        receipt = store.turn(invocation)
        assert (receipt.thread_id, receipt.turn_id) == (thread_id, original)
    else:
        assert response.status_code == 409
        assert response.json()["code"] == saved["status"] == "unknown_outcome"
        assert (
            saved["outcome_certainty"] == "unknown" and store.turn(invocation) is None
        )


def fault_worker(path, fault):
    """Injection runs in a disposable worker process after the real App Server accepted."""
    original_call = protocol.Client.call

    def lose_ack(client, method, params, **options):
        response = original_call(client, method, params, **options)
        if method == "turn/start":
            with Path(path).open("x") as out:
                json.dump(
                    {
                        "thread": params["threadId"],
                        "client": params["clientUserMessageId"],
                        "turn": response["turn"]["id"],
                    },
                    out,
                )
                out.flush()
                os.fsync(out.fileno())
            if fault == "worker_exit":
                os._exit(73)
            raise ConnectionError("controlled loss of turn/start response")
        return response

    protocol.Client.call = lose_ack
    job = chat_worker.claim()
    assert job is not None
    chat_worker.generate(job)


@contextmanager
def standalone_chat_worker():
    with subprocess.Popen(
        [sys.executable, "-m", "scripts.model_service"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    ) as worker:
        try:
            yield worker
        finally:
            if worker.poll() is None:
                worker.terminate()
                try:
                    worker.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    worker.kill()


def wait_for_reply(client, chat, worker, marker):
    deadline = monotonic() + 60
    while monotonic() < deadline:
        assert worker.poll() is None, worker.stdout.read().decode()
        reply = messages(client, chat)[-1]
        if reply["delivery_status"] == "completed":
            assert marker in reply["content"]["text"]
            return reply
        sleep(0.15)
    pytest.fail("真实 Chat Worker 未在期限内交付")


def native_history(thread):
    with protocol.Endpoint.configured().client() as client:
        return list(codex.codex_runtime.native_turns(client, thread))


@live
@pytest.mark.parametrize("fault", ["lost_response", "worker_exit"])
def test_live_codex_recovers_before_turn_id_was_saved(
    client, codex_session, monkeypatch, tmp_path, fault
):
    request, _ = codex_session
    chat = {"id": str(request.conversation_id)}
    marker = "PAO-ORIGINAL-4981"
    assert (
        send(
            client,
            chat,
            text=f"Remember the synthetic marker {marker}. Reply with the marker alone.",
        ).status_code
        == 201
    )
    assistant = messages(client, chat)[-1]
    ident = UUID(assistant["invocation"]["agent_invocation_id"])
    proof_path = tmp_path / "native-acceptance.json"
    with subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import sys; from tests.test_a6_codex import fault_worker; fault_worker(*sys.argv[1:])",
            str(proof_path),
            fault,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as process:
        try:
            _, errors = process.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            process.kill()
            raise
    assert process.returncode == (73 if fault == "worker_exit" else 0), errors.decode()
    proof = json.loads(proof_path.read_text())
    assert proof["client"] == str(ident)
    with db.transaction() as conn:
        item, row = execution_ledger.load(conn, ident)
        invocation = execution_ledger.runtime_invocation(item, row)
    assert item["dispatched_at"] is not None
    assert item["status"] == (
        "running" if fault == "worker_exit" else "unknown_outcome"
    )
    store = codex.Receipts(protocol.state_directory())
    assert store.turn(invocation) is None
    assert row["native_session_id"] == proof["thread"]
    if fault == "worker_exit":
        expire_claim(request.pao_session_id)

    deadline = monotonic() + 60
    while monotonic() < deadline:
        original = native_history(proof["thread"])
        if original and original[0]["status"] == "completed":
            break
        sleep(0.15)
    else:
        pytest.fail("原生轮次没有返回确认终态")
    assert [turn["id"] for turn in original] == [proof["turn"]]

    if fault == "lost_response":
        real_call = protocol.Client.call
        replay_page = None

        def ambiguous(client, method, params, **options):
            nonlocal replay_page
            assert method != "turn/start"
            if method == "thread/turns/list" and params.get("cursor") == "duplicate":
                return replay_page
            result = real_call(client, method, params, **options)
            if method == "thread/turns/list":
                match = result["data"][0]
                replay_page = {**result, "data": [{**match, "id": "another-turn"}]}
                return {**result, "nextCursor": "duplicate"}
            return result

        with monkeypatch.context() as patch:
            patch.setattr(protocol.Client, "call", ambiguous)
            uncertain = command(client, f"agent-invocations/{ident}/reconcile", {})
        assert uncertain.status_code == 409
        assert uncertain.json()["code"] == "unknown_outcome"
        assert store.turn(invocation) is None
        assert invocation_row(ident)["status"] == "unknown_outcome"

    with standalone_chat_worker() as worker:
        reply = wait_for_reply(client, chat, worker, marker)
        assert reply["id"] == assistant["id"]
        assert str(store.turn(invocation).turn_id) == proof["turn"]
        assert invocation_row(ident)["attempt"] == 1
        assert invocation_row(ident)["result"]["output_tokens"] is None
        assert [turn["id"] for turn in native_history(proof["thread"])] == [
            proof["turn"]
        ]
        assert (
            send(
                client,
                chat,
                text="Recall the exact synthetic marker from the last turn. Output it alone.",
            ).status_code
            == 201
        )
        followup = wait_for_reply(client, chat, worker, marker)
        assert followup["id"] != reply["id"]
        session, selection = assert_message_model(client, chat, followup)
        assert session["id"] == str(request.pao_session_id)
        assert session["native_session_id"] == proof["thread"]
        assert session["model"] == selection["native_configuration"]["model"]
        assert len(native_history(proof["thread"])) == 2


@live
def test_live_codex_normal_chat_and_continuation(client, codex_session):
    request, _ = codex_session
    chat = {"id": str(request.conversation_id)}
    marker = "PAO-CODEX-CHAT-2207"
    with standalone_chat_worker() as worker:
        assert (
            send(
                client,
                chat,
                text=f"Remember this synthetic marker for the next turn and reply with it: {marker}",
            ).status_code
            == 201
        )
        first = wait_for_reply(client, chat, worker, marker)
        first_session, _ = assert_message_model(client, chat, first)
        assert first["invocation"]["usage"]["output_tokens"] > 0
        assert (
            send(
                client,
                chat,
                text="Reply with the exact marker from the preceding user message.",
            ).status_code
            == 201
        )
        result = wait_for_reply(client, chat, worker, marker)
        session, selection = assert_message_model(client, chat, result)
        assert session["id"] == first_session["id"]
        assert session["native_session_id"] == first_session["native_session_id"]
        assert session["model"] == selection["native_configuration"]["model"]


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
    native_settings = []
    original_call = protocol.Client.call

    def capture(client, method, params, **kwargs):
        result = original_call(client, method, params, **kwargs)
        if method in ("thread/start", "thread/resume"):
            native_settings.append(
                (result["model"], result["modelProvider"], result["sandbox"])
            )
        if method == "turn/start":
            assert (
                params["model"] == binding["version"]["native_configuration"]["model"]
            )
            assert params["effort"] == "low"
            assert params["permissions"] == protocol.PERMISSION_PROFILE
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
    assert native_settings and all(
        settings
        == (
            binding["version"]["native_configuration"]["model"],
            protocol.PROVIDER,
            {"type": "readOnly", "networkAccess": False},
        )
        for settings in native_settings
    )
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
