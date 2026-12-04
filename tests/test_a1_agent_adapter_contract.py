from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest

from apps.api import db, dsh_agent, main, profile_instructions
from apps.api import runtime_binding_preflight as preflight
from apps.api import runtime_registry as registry
from apps.api.dsh_runtime_adapter import dsh_runtime, native_error
from apps.api.runtime_contract import (
    AdapterError,
    AttachmentView,
    ExecutionTarget,
    PreparedRuntime,
    PrepareRequest,
    RuntimeInvocation,
    RuntimeScope,
    RuntimeSession,
    WorkspaceView,
)
from tests.fixtures.turn_based_adapter import TurnBasedTestAdapter
from tests.test_a1_runtime_registry import fingerprints
from tests.test_bot_profiles import command
from tests.test_phase1_chat import registry as bots


@pytest.fixture
def turn_instance(client, monkeypatch):
    test_adapter = TurnBasedTestAdapter()
    provider = registry.AgentProvider(id="contract-test", display_name="Contract test")
    kind = registry.AgentType(
        id="test.turn",
        provider_id=provider.id,
        display_name="Turn-based test",
        adapter_id=test_adapter.adapter_id,
        contract_version=1,
        declared_capabilities=test_adapter.describe(),
    )
    entry = registry.RegistryAdapter(
        "test.turn.local", test_adapter.describe, test_adapter.health, test_adapter
    )
    monkeypatch.setitem(registry.PROVIDERS, provider.id, provider)
    monkeypatch.setitem(registry.TYPES, kind.id, kind)
    monkeypatch.setitem(registry.ADAPTERS, kind.adapter_id, entry)
    main.initialize()

    bot = bots(client)["personal-assistant"]
    instance_id, binding_id, version_id = uuid4(), uuid4(), uuid4()
    with db.transaction() as conn:
        conn.execute(
            """INSERT INTO runtime_instances(id,owner_id,agent_type_id,adapter_id,connection_ref,instance_key,display_name)
               VALUES(%s,%s,%s,%s,%s,'contract-test','Turn-based test')""",
            (instance_id, db.OWNER, kind.id, kind.adapter_id, entry.connection_ref),
        )
        conn.execute(
            """INSERT INTO agent_runtime_bindings(id,owner_id,bot_id,runtime_instance_id,active_version_id)
               VALUES(%s,%s,%s,%s,%s)""",
            (binding_id, db.OWNER, bot["id"], instance_id, version_id),
        )
        conn.execute(
            """INSERT INTO agent_runtime_binding_versions(id,owner_id,bot_id,binding_id,version_number,
                   display_name,purposes,allow_organization,project_ids,configuration_source,
                   source_profile_version_id,change_reason,created_by)
               VALUES(%s,%s,%s,%s,1,'测试逐轮绑定',ARRAY['chat'],true,ARRAY[]::text[],
                   'turn_input',%s,'隔离契约夹具',%s)""",
            (
                version_id,
                db.OWNER,
                bot["id"],
                binding_id,
                bot["current_profile_version_id"],
                db.OWNER,
            ),
        )
    response = command(
        client,
        f"bots/{bot['id']}/agent-runtime-preferences",
        {
            "default_binding_id": str(binding_id),
            "backup_binding_id": None,
            "expected_revision": 1,
        },
        method="PUT",
    )
    assert response.is_success, response.text
    return bot, instance_id, version_id


def test_independent_turns_through_registry_binding_and_contract(
    client, turn_instance, monkeypatch, tmp_path
):
    bot, instance_id, version_id = turn_instance
    absent = tmp_path / "unavailable.sock"
    monkeypatch.setattr(dsh_agent, "SOCKET", absent)
    assert not absent.exists()
    forbidden = Mock(side_effect=AssertionError("逐轮实现不能接触 DSH"))
    for name in ("rpc", "status", "ensure_session", "native_turn", "workspace"):
        monkeypatch.setattr(dsh_agent, name, forbidden)

    response = client.get(f"/api/v1/agent-runtime/instances/{instance_id}").json()
    for capability in ("native_session", "native_workspace", "resume", "interrupt"):
        assert response["declared_capabilities"][capability] is False
    request = preflight.PreflightRequest(
        UUID(bot["id"]),
        UUID(bot["current_profile_version_id"]),
        "chat",
        required_capabilities=("turn_based",),
    )
    with registry.ADAPTERS[registry.DSH_ADAPTER].probe_slot, db.transaction() as conn:
        before = fingerprints(conn)
        plan = preflight.select(request)
        assert (
            plan.runtime_instance_id == instance_id
            and plan.binding_version_id == version_id
        )
        assert (
            plan.configuration_source == "turn_input"
            and plan.native_configuration == {}
        )
        adapter = registry.registered_adapter(
            registry.get_instance(conn, plan.runtime_instance_id)
        ).runtime
        assert isinstance(adapter, TurnBasedTestAdapter)
        session = RuntimeSession(pao_session_id=uuid4())
        assert session.native_session_id is None and session.workspace is None
        target = ExecutionTarget(prepared=plan, session=session)
        events = []
        first = RuntimeInvocation(
            target=target,
            id=uuid4(),
            attempt=1,
            idempotency_key="turn-one",
            text="第一轮",
        )
        second = RuntimeInvocation(
            target=target,
            id=uuid4(),
            attempt=1,
            idempotency_key="turn-two",
            text="第二轮",
            context=("PAO 提供的上下文",),
        )
        assert (
            adapter.invoke(first, events.append).text
            == "受控逐轮回执。已收到本轮输入及 0 项上下文。"
        )
        result = adapter.invoke(second, events.append)
        assert (
            result.status == "completed"
            and result.text == "受控逐轮回执。已收到本轮输入及 1 项上下文。"
        )
        assert (result.invocation_id, result.attempt, result.output_tokens) == (
            second.id,
            1,
            None,
        )
        assert [event.kind for event in events] == [
            "dispatching",
            "execution_accepted",
            "execution_started",
        ] * 2
        assert [event.invocation_id for event in events] == [
            first.id,
            first.id,
            first.id,
            second.id,
            second.id,
            second.id,
        ]
        for operation in (
            lambda: adapter.create_session(target),
            lambda: adapter.resume_session(target),
            lambda: adapter.interrupt(second),
            lambda: adapter.reconcile(second),
        ):
            with pytest.raises(AdapterError) as denied:
                operation()
            assert denied.value.code == "capability_unsupported"
        with pytest.raises(AdapterError) as needed:
            preflight.select(
                preflight.PreflightRequest(
                    request.bot_id,
                    request.profile_version_id,
                    "chat",
                    required_capabilities=("resume",),
                ),
            )
        assert needed.value.code == "capability_unsupported"
        assert fingerprints(conn) == before
    forbidden.assert_not_called()


def desktop_scope():
    return RuntimeScope(
        owner_id=uuid4(),
        bot_id=uuid4(),
        adapter_id=dsh_runtime.adapter_id,
        runtime_instance_id=uuid4(),
        binding_id=uuid4(),
        binding_version_id=uuid4(),
        profile_version_id=uuid4(),
        workspace_binding_id=uuid4(),
        purpose="chat",
        project_id=None,
    )


def prepare_desktop(scope, mode, evidence):
    profile = {
        "model": {"model_profile_id": "dsh-default", "dsh_permission": mode},
        "runtime": {"response_mode": "model_runtime"},
    }
    request = PrepareRequest(
        scope=scope,
        configuration_source="profile",
        fixed_profile=profile,
        current_profile=profile,
        publication_evidence=evidence,
    )
    value = dsh_runtime.prepare(request, dsh_runtime.health())
    return PreparedRuntime(
        **scope.model_dump(),
        **value.model_dump(),
        configuration_source=request.configuration_source,
    )


@pytest.mark.parametrize("mode", dsh_agent.PERMISSION_MODES)
def test_dsh_prepare_keeps_native_permissions(mode, desktop_dsh, monkeypatch):
    status = dsh_agent.status(None).model_copy(
        update={"permissions": list(dsh_agent.PERMISSION_MODES)}
    )
    monkeypatch.setattr(dsh_agent, "status", lambda _: status)
    scope = desktop_scope()
    if mode == dsh_agent.DANGER_PERMISSION:
        with pytest.raises(AdapterError) as denied:
            prepare_desktop(scope, mode, {})
        assert denied.value.code == "permission_denied"
    prepared = prepare_desktop(scope, mode, {"confirm_danger_full_access": True})
    assert prepared.permission_snapshot == {
        "preset": "pao-chat",
        "permission": mode,
        "allowed_tools": [],
    }
    assert prepared.native_configuration["permission"] == mode
    assert (
        prepared.native_configuration["selection"]["model"]
        == status.effective_selection.model
    )
    task = prepare_desktop(
        scope.model_copy(update={"purpose": "task", "project_id": "scope"}), mode, {}
    )
    assert task.permission_snapshot["permission"] == "read-only"


@pytest.fixture
def desktop_target(monkeypatch, tmp_path):
    model = dsh_agent.ModelOption(
        provider="fixture", model="text", label="Text", efforts=[]
    )
    monkeypatch.setattr(
        dsh_agent,
        "status",
        lambda _: dsh_agent.Status(
            enabled=True,
            connected=True,
            models=[model],
            effective_selection=model,
        ),
    )
    scope = desktop_scope()
    prepared = prepare_desktop(scope, "read-only", {})
    cwd = tmp_path.resolve() / "authorized"
    cwd.mkdir(mode=0o700)
    digest = profile_instructions.write_file(
        cwd, b"# Fixed Profile\nFirst instruction.\n"
    )
    workspace = WorkspaceView(
        binding_id=scope.workspace_binding_id,
        directory=str(cwd),
        instructions_sha256=digest,
    )
    return ExecutionTarget(
        prepared=prepared,
        session=RuntimeSession(pao_session_id=uuid4(), workspace=workspace),
    )


def test_dsh_contract_wraps_original_session_attachments_and_receipts(
    desktop_target, monkeypatch
):
    calls = []
    create = Mock(return_value="native-workspace")
    verify = Mock(return_value="read-only")
    monkeypatch.setattr(dsh_agent, "ensure_session", create)
    monkeypatch.setattr(dsh_agent, "verify_scope", verify)
    native = dsh_runtime.create_session(desktop_target)
    assert native.native_session_id == f"session-pao-{native.pao_session_id}"
    assert native.native_workspace_id == "native-workspace"
    assert create.call_args.kwargs["directory"] == native.workspace.directory
    target = desktop_target.model_copy(update={"session": native})
    assert (
        dsh_runtime.inspect_session(target)
        == dsh_runtime.resume_session(target)
        == "ready"
    )
    assert verify.call_count == 2
    update = Mock(return_value="workspace-write")
    monkeypatch.setattr(dsh_agent, "set_session_permission", update)
    policy = target.prepared.model_copy(
        update={
            "permission_snapshot": {
                **target.prepared.permission_snapshot,
                "permission": "workspace-write",
            },
            "native_configuration": {
                **target.prepared.native_configuration,
                "permission": "workspace-write",
            },
        }
    )
    assert dsh_runtime.update_permissions(target, policy) == "workspace-write"
    update.assert_called_once_with(
        native.native_session_id,
        "native-workspace",
        native.workspace.directory,
        "read-only",
        "workspace-write",
    )
    unrelated = policy.model_copy(update={"bot_id": uuid4()})
    with pytest.raises(AdapterError) as forbidden:
        dsh_runtime.update_permissions(target, unrelated)
    assert forbidden.value.code == "permission_denied"
    update.assert_called_once()

    attachment = AttachmentView(
        id=uuid4(),
        name="message.md",
        mime_type="text/markdown",
        byte_size=4,
        sha256="a" * 64,
    )
    invocation = RuntimeInvocation(
        target=target,
        id=uuid4(),
        attempt=1,
        idempotency_key="original-turn",
        text="用户消息",
        attachments=(attachment,),
        message_id=uuid4(),
    )

    def native_turn(config, request_id, prompt, active):
        assert request_id == invocation.idempotency_key and active()
        assert config["agents_md_sha256"] == native.workspace.instructions_sha256
        assert (
            config["workspace_id"] == "native-workspace"
            and config["permission"] == "read-only"
        )
        assert prompt[0]["content"] == "用户消息"
        assert (
            prompt[0]["attachment_files"][0]["path"]
            == f"input/{invocation.message_id}/{attachment.id}.md"
        )
        for event in ("dispatching", "accepted", "turn.started"):
            config["observe"](event)
        return "确认结果", 3

    invoke = Mock(side_effect=native_turn)
    monkeypatch.setattr(dsh_agent, "native_turn", invoke)

    def rpc(method, body):
        calls.append((method, body))
        if method == "session/events":
            return {
                "records": [
                    {
                        "event": {
                            "type": "user/message",
                            "data": {
                                "turn": "one",
                                "source": {"rpcId": invocation.idempotency_key},
                            },
                        }
                    },
                    {
                        "event": {
                            "type": "assistant/message",
                            "data": {
                                "turn": "one",
                                "message": {
                                    "content": [{"type": "text", "text": "确认结果"}]
                                },
                                "usage": {"outputTokens": 3},
                            },
                        }
                    },
                    {
                        "event": {
                            "type": "turn/end",
                            "data": {"turn": "one", "reason": {"kind": "completed"}},
                        }
                    },
                ]
            }
        if method == "session/archive":
            return {"archived": True}
        assert method == "session/cancel"
        return {"requested": True}

    monkeypatch.setattr(dsh_agent, "call", rpc)
    events = []
    result = dsh_runtime.invoke(invocation, events.append)
    assert [event.kind for event in events] == [
        "dispatching",
        "execution_accepted",
        "execution_started",
    ]
    assert result.text == "确认结果" and result.output_tokens == 3
    assert dsh_runtime.reconcile(invocation) == result
    assert dsh_runtime.interrupt(invocation) == "requested"
    dsh_runtime.close_session(target)
    assert [method for method, _ in calls] == [
        "session/events",
        "session/cancel",
        "session/archive",
    ]
    invoke.assert_called_once()


def test_dsh_post_dispatch_errors_require_original_receipt(desktop_target, monkeypatch):
    session = desktop_target.session.model_copy(
        update={
            "native_session_id": f"session-pao-{desktop_target.session.pao_session_id}",
            "native_workspace_id": "native-workspace",
        }
    )
    target = desktop_target.model_copy(update={"session": session})
    invocation = RuntimeInvocation(
        target=target, id=uuid4(), attempt=1, idempotency_key="pending", text="输入"
    )

    def unknown(config, *_):
        config["observe"]("dispatching")
        raise dsh_agent.DSHErr("内部传输细节")

    invoke = Mock(side_effect=unknown)
    monkeypatch.setattr(dsh_agent, "native_turn", invoke)
    pending_result = Mock(return_value={"records": []})
    monkeypatch.setattr(dsh_agent, "call", pending_result)
    with pytest.raises(AdapterError) as failure:
        dsh_runtime.invoke(invocation, lambda _: None)
    assert (
        failure.value.code == "unknown_outcome"
        and failure.value.error.dispatch == "possibly_dispatched"
    )
    assert "内部传输细节" not in str(failure.value)
    with pytest.raises(AdapterError) as unresolved:
        dsh_runtime.reconcile(invocation)
    assert unresolved.value.code == "unknown_outcome"
    pending_result.assert_called_once()
    assert pending_result.call_args.args[0] == "session/events"
    invoke.assert_called_once()


@pytest.mark.parametrize(
    ("code", "http_status", "dispatch", "expected"),
    [
        ("", 503, "not_dispatched", "runtime_unavailable"),
        ("attachments-unsupported", 422, "not_dispatched", "capability_unsupported"),
        ("reasoning-unavailable", 422, "not_dispatched", "configuration_error"),
        ("scope-changed", 409, "not_dispatched", "permission_denied"),
        ("bridge/private-directory", 409, "not_dispatched", "permission_denied"),
        ("unsafe-input", 422, "not_dispatched", "permission_denied"),
        ("", 429, "not_dispatched", "rate_limited"),
        ("turn-failed", 503, "accepted", "execution_failed"),
        ("timeout", 503, "accepted", "unknown_outcome"),
    ],
)
def test_standard_dsh_error_categories(code, http_status, dispatch, expected):
    source = dsh_agent.DSHErr(
        "不应输出的原生路径", code=code, status=http_status, output_tokens=7
    )
    error = native_error(source, dispatch=dispatch)
    assert error.code == expected and "原生路径" not in str(error)
    if expected == "execution_failed":
        assert error.error.dispatch == "terminal" and error.error.output_tokens == 7
