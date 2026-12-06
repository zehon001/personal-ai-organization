"""Present the scoped Desktop implementation through the PAO execution contract."""

import os
from collections.abc import Callable
from contextlib import contextmanager
from typing import Literal

from pydantic import Field

from . import dsh_agent, dsh_bridge, dsh_instructions
from .agent_adapter import desktop
from .runtime_contract import (
    AdapterError,
    AgentRuntimeAdapter,
    DispatchState,
    EventSink,
    ExecutionTarget,
    NativeConfiguration,
    NativeSessionInvalid,
    Preparation,
    PreparedRuntime,
    PrepareRequest,
    RuntimeEvent,
    RuntimeHealth,
    RuntimeInvocation,
    RuntimePolicy,
    RuntimeResult,
    RuntimeSession,
)


def native_error(
    error: dsh_agent.DSHErr,
    *,
    dispatch: DispatchState = "not_dispatched",
    configuration=False,
):
    if error.code == "turn-failed":
        return AdapterError(
            "execution_failed",
            "原生轮次已返回失败终态",
            dispatch="terminal",
            output_tokens=error.output_tokens,
        )
    if dispatch != "not_dispatched":
        return AdapterError(
            "unknown_outcome", "请按原调用标识核验 DSH 结果", dispatch=dispatch
        )
    if error.code in ("bridge/unsupported-operation", "attachments-unsupported"):
        return AdapterError("capability_unsupported", "当前 DSH 桥接不支持所需操作")
    if error.code == "bridge/upload-failed":
        return AdapterError("runtime_unavailable", "原生附件上传失败，可沿原消息重试")
    if error.code in (
        "scope-changed",
        "bridge/session-scope",
        "bridge/workspace-scope",
        "bridge/private-directory",
        "bridge/permission-unavailable",
        "attachment-mismatch",
        "unsafe-input",
    ) or error.status_code in (401, 403):
        return AdapterError(
            "permission_denied", "DSH 原生权限、附件或会话范围核验未通过"
        )
    if error.status_code == 429:
        return AdapterError("rate_limited", "DSH 达到调用限制")
    if error.code in ("archived", "missing"):
        return NativeSessionInvalid("runtime_unavailable", "原生会话已失效，请显式重置")
    if error.code in dsh_bridge.ADVICE:
        dsh_bridge.issue(error)
        return AdapterError("runtime_unavailable", error.detail)
    if error.code == "timeout":
        return AdapterError("runtime_unavailable", "原生会话或运行实例当前不可用")
    if isinstance(error, dsh_agent.ModelConfigurationError):
        return AdapterError("configuration_error", error.detail)
    if error.code == "bridge/default-model-changed":
        return AdapterError(
            "configuration_error", "DSH 默认模型已变化。请刷新目录并重新预检运行配置。"
        )
    if (
        configuration
        or error.status_code in (400, 422)
        or error.code
        in (
            "bridge/model-unavailable",
            "dsh-default-model-unavailable",
            "dsh-model-unavailable",
            "reasoning-unavailable",
        )
    ):
        return AdapterError("configuration_error", "无法应用 DSH 原生配置")
    if error.status_code == 503:
        return AdapterError("runtime_unavailable", "DSH 当前不可连接")
    return AdapterError("execution_failed", "DSH 原生操作失败")


def require_cost_budget():
    if os.environ.get("PAO_DSH_MAX_COST"):
        raise AdapterError("configuration_error", "桌面 DSH 无法满足已配置的货币限额")


def allowed_permissions(file_access):
    maximum = {"workspace_write": 2, "unrestricted": 3}.get(file_access, 1)
    return dsh_agent.PERMISSION_MODES[:maximum]


class DshConfiguration(NativeConfiguration):
    adapter_config_version: Literal[1] = 1
    provider: str | None = Field(default=None, max_length=200)
    model: str = Field(
        default=dsh_agent.DEFAULT_MODEL,
        pattern=r"^(dsh-default|dsh-model-[0-9a-f]{24})$",
    )
    thinking_level: str | None = Field(default=None, max_length=80)
    native_permission: dsh_agent.PermissionMode = dsh_agent.PERMISSION
    tools: list[str] = Field(default_factory=list, max_length=0)
    session_parameters: dict[str, None] = Field(default_factory=dict, max_length=0)
    adapter_configuration: dict[str, None] = Field(default_factory=dict, max_length=0)


class DshRuntimeAdapter(AgentRuntimeAdapter):
    adapter_id = "dsh-desktop"
    configuration_model = DshConfiguration
    high_permission_modes = (dsh_agent.DANGER_PERMISSION,)

    def __init__(self, profile_id=None):
        self.profile_id = profile_id

    @contextmanager
    def connection(self):
        try:
            bridge = dsh_bridge.require(self.profile_id)
        except dsh_agent.DSHErr as error:
            raise native_error(error) from error
        with dsh_agent.use_bridge(bridge):
            yield bridge

    def configuration_choices(self):
        with self.connection():
            status = desktop.health_check()
        if not status.connected:
            raise AdapterError(
                "runtime_unavailable", status.message or "无法读取 DSH 配置"
            )
        default = status.effective_selection
        default_option = next(
            (
                model
                for model in status.models
                if default
                and dsh_agent.same_model(model, default.provider, default.model)
            ),
            None,
        )
        return {
            "model": [
                *(
                    [
                        {
                            "value": dsh_agent.DEFAULT_MODEL,
                            "label": "跟随 Profile 默认模型",
                            "thinking_levels": default_option.efforts,
                        }
                    ]
                    if default_option
                    else []
                ),
                *[
                    {
                        "value": model.profile_id,
                        "label": model.label,
                        "provider": model.provider,
                        "thinking_levels": model.efforts,
                    }
                    for model in status.models
                ],
            ],
            "native_permission": status.permissions,
            "default_model_label": default_option.label if default_option else None,
            "default_reasoning": default.reasoning if default else None,
        }

    def describe(self):
        capabilities = desktop.capabilities()
        return {
            "native_session": True,
            "native_workspace": True,
            "session_inspection": True,
            "session_close": True,
            "reconcile": True,
            "permission_update": capabilities.supports_permission_mode,
            "native_attachments": True,
            "file_input": True,
            "streaming": capabilities.supports_streaming,
            "resume": capabilities.supports_resume,
            "interrupt": capabilities.supports_interrupt,
            "working_directory": capabilities.supports_working_directory,
            "model_override": capabilities.supports_model_override,
            "permission_mode": capabilities.supports_permission_mode,
            "read_only": capabilities.supports_permission_mode,
            "file_tools": capabilities.agent_file_tools != "unsupported",
            "tool_events": capabilities.supports_tool_events,
            "structured_output": capabilities.supports_structured_output,
            "approval_policy": capabilities.supports_approval_policy,
        }

    def health(self):
        try:
            bridge = dsh_bridge.require(self.profile_id)
            with dsh_agent.use_bridge(bridge):
                result = desktop.health_check()
        except dsh_agent.DSHErr as error:
            diagnosis = dsh_bridge.issue(error)
            return RuntimeHealth(
                enabled=True,
                status="unavailable",
                reason=diagnosis.code,
                error=AdapterError("runtime_unavailable", diagnosis.message).error,
            )
        if not result.enabled or not result.connected:
            error = AdapterError(
                "runtime_unavailable", "无法读取 DSH Desktop 的模型或权限目录"
            )
            return RuntimeHealth(
                enabled=True,
                status="unavailable",
                reason=result.error_code
                if result.error_code in dsh_bridge.ADVICE
                else "disconnected",
                error=error.error,
            )
        has_models = bool(result.models)
        return RuntimeHealth(
            enabled=True,
            status="ready" if has_models else "unavailable",
            reason=None if has_models else "no_models",
            observed_capabilities={
                "model_override": has_models,
                "permission_mode": True,
                "read_only": dsh_agent.PERMISSION in result.permissions,
            },
            observed_permission_modes=result.permissions,
            error=None
            if has_models
            else AdapterError("runtime_unavailable", "桌面 DSH 当前没有可用模型").error,
        )

    def prepare(self, request: PrepareRequest, health: RuntimeHealth):
        if request.scope.adapter_id != self.adapter_id:
            raise AdapterError("configuration_error", "选择的运行实例与 DSH 契约不匹配")
        require_cost_budget()
        configuration = self.validate_configuration(request.configuration)
        permission = (
            configuration.native_permission
            if request.scope.purpose == "chat"
            else dsh_agent.PERMISSION
        )
        self.check_permission(permission, configuration, request.policy)
        if (
            permission == dsh_agent.DANGER_PERMISSION
            and not request.high_permission_confirmed
        ):
            raise AdapterError("permission_denied", "此运行版本缺少原生完全访问确认")
        if health.status != "ready":
            if health.error:
                raise AdapterError(
                    health.error.code,
                    health.error.message,
                    dispatch=health.error.dispatch,
                )
            raise AdapterError("runtime_unavailable", "DSH 运行实例当前不可用")
        if permission not in (health.observed_permission_modes or []):
            raise AdapterError(
                "permission_denied", "运行实例没有提供所需的原生权限模式"
            )
        with self.connection() as bridge:
            try:
                status = desktop.health_check()
                config = dsh_agent.session_configuration(
                    status,
                    configuration.model,
                    configuration.thinking_level,
                    permission,
                )
            except dsh_agent.DSHErr as error:
                raise native_error(error, configuration=True) from error
        if (
            configuration.provider
            and configuration.provider != config["selection"]["provider"]
        ):
            raise AdapterError("configuration_error", "模型与所选供应配置不匹配")
        return Preparation(
            permission_snapshot={
                "preset": bridge.agent_preset,
                "permission": permission,
                "allowed_tools": [],
            },
            native_configuration={**config, "dsh_profile_id": bridge.instance_id},
            model_label=config["selection"]["model"],
        )

    def check_permission(self, permission, configuration, policy: RuntimePolicy):
        modes = dsh_agent.PERMISSION_MODES
        if permission not in allowed_permissions(policy.file_access) or (
            modes.index(permission) > modes.index(configuration.native_permission)
        ):
            raise AdapterError(
                "permission_denied",
                "固定原生权限超出当前运行版本或组织授权，请重置 Agent 上下文",
            )

    def authorize_prepared(self, prepared, current_configuration, policy):
        self.check_permission(
            prepared.permission_snapshot.get("permission"),
            self.validate_configuration(current_configuration),
            policy,
        )

    def prepare_session(self, target, profile_version):
        session = target.session
        workspace = session.workspace
        if workspace is None:
            raise AdapterError("configuration_error", "DSH 会话缺少已授权目录")
        if workspace.instructions_sha256:
            return session
        try:
            content = profile_version["instruction_markdown"].encode("utf-8")
            if len(content) > 1_000_000:
                raise AdapterError("configuration_error", "固定指令超过 DSH 的加载上限")
            digest = dsh_instructions.write_file(workspace.directory, content)
        except dsh_agent.DSHErr as error:
            raise native_error(error) from error
        return session.model_copy(
            update={
                "workspace": workspace.model_copy(
                    update={"instructions_sha256": digest}
                ),
            }
        )

    def release_inputs(self, invocation):
        if invocation.attachments:
            with self.connection():
                try:
                    dsh_agent.release_attachments(
                        self.session_config(invocation.target),
                        invocation.idempotency_key,
                    )
                except dsh_agent.DSHErr as error:
                    raise native_error(error) from error

    def session_config(self, target, *, creating=False):
        prepared, session = target.prepared, target.session
        workspace = session.workspace
        if prepared.adapter_id != self.adapter_id:
            raise AdapterError("configuration_error", "执行计划与 DSH 实例不匹配")
        if workspace is None or not os.path.isabs(workspace.directory):
            raise AdapterError("configuration_error", "DSH 会话需要 PAO 授权的工作目录")
        if workspace.binding_id != prepared.workspace_binding_id:
            raise AdapterError("permission_denied", "DSH 工作目录不属于当前绑定范围")
        bridge = dsh_agent.bridge_connection()
        if prepared.native_configuration.get("dsh_profile_id") not in (
            None,
            bridge.instance_id,
        ):
            raise AdapterError("permission_denied", "固定会话属于另一个 DSH Profile")
        expected = f"{bridge.session_prefix}{session.pao_session_id}"
        if session.native_session_id not in (None, expected):
            raise NativeSessionInvalid(
                "runtime_unavailable",
                "原会话的 DSH Profile 范围已变化，请重置 Agent 上下文",
            )
        if not creating and (
            not session.native_session_id or not session.native_workspace_id
        ):
            raise AdapterError("configuration_error", "DSH 原生会话或工作区映射缺失")
        permission = prepared.permission_snapshot.get("permission")
        selection = prepared.native_configuration.get("selection")
        if permission not in dsh_agent.PERMISSION_MODES or not selection:
            raise AdapterError("configuration_error", "DSH 模型或权限快照不完整")
        if (
            prepared.native_configuration.get("permission") != permission
            or prepared.permission_snapshot.get("preset") != bridge.agent_preset
        ):
            raise AdapterError("permission_denied", "DSH 原生配置与固定权限快照不一致")
        return {
            "selection": selection,
            "session_id": expected,
            "workspace_id": session.native_workspace_id,
            "workspace_path": workspace.directory,
            "project_id": prepared.project_id,
            "title": session.title,
            "permission": permission,
            "managed": True,
            "follow_default": False,
            "follow_default_reasoning": False,
            dsh_instructions.SNAPSHOT_KEY: workspace.instructions_sha256,
        }

    def checked_session_config(self, target, *, creating=False):
        config = self.session_config(target, creating=creating)
        try:
            dsh_instructions.verify_file(
                config["workspace_path"], config[dsh_instructions.SNAPSHOT_KEY]
            )
        except dsh_agent.DSHErr as error:
            raise native_error(error) from error
        return config

    def create_session(self, target: ExecutionTarget) -> RuntimeSession:
        with self.connection():
            config = self.checked_session_config(target, creating=True)
            try:
                workspace_id = desktop.create_session(config)
            except dsh_agent.DSHErr as error:
                raise native_error(error) from error
            if not isinstance(workspace_id, str) or not workspace_id:
                raise AdapterError("execution_failed", "DSH 未返回原生工作区映射")
            return target.session.model_copy(
                update={
                    "native_session_id": config["session_id"],
                    "native_workspace_id": workspace_id,
                }
            )

    def inspect_session(self, target: ExecutionTarget) -> str:
        with self.connection():
            config = self.checked_session_config(target)
            try:
                return desktop.get_status(config)
            except dsh_agent.DSHErr as error:
                raise native_error(error) from error

    def resume_session(self, target: ExecutionTarget) -> str:
        with self.connection():
            config = self.checked_session_config(target)
            try:
                return desktop.resume(config)
            except dsh_agent.DSHErr as error:
                raise native_error(error) from error

    def close_session(self, target: ExecutionTarget) -> None:
        with self.connection():
            config = self.session_config(target)
            try:
                desktop.close_session(config)
            except dsh_agent.DSHErr as error:
                raise native_error(error) from error

    def update_permissions(
        self, target: ExecutionTarget, next_policy: PreparedRuntime
    ) -> str:
        with self.connection():
            config = self.checked_session_config(target)
            current = target.prepared
            scope_keys = (
                "owner_id",
                "bot_id",
                "adapter_id",
                "runtime_instance_id",
                "binding_id",
                "workspace_binding_id",
                "purpose",
                "project_id",
            )
            if any(
                getattr(current, key) != getattr(next_policy, key) for key in scope_keys
            ):
                raise AdapterError("permission_denied", "更新权限必须沿用原会话范围")
            next_config = self.session_config(
                ExecutionTarget(prepared=next_policy, session=target.session)
            )
            try:
                return desktop.set_permission(config, next_config["permission"])
            except dsh_agent.DSHErr as error:
                raise native_error(error) from error

    def prompt(self, invocation):
        prompt = [
            {"role": "user", "content": text}
            for text in (*invocation.context, invocation.text)
        ]
        if invocation.attachments:
            if invocation.message_id is None:
                raise AdapterError("configuration_error", "原生附件缺少所属消息标识")
            prompt[-1]["attachment_files"] = [
                {
                    "attachmentId": str(item.id),
                    "name": item.name,
                    "mimeType": item.mime_type,
                    "bytes": item.byte_size,
                    "sha256": item.sha256,
                    "path": f"input/{invocation.message_id}/{item.id}{'.md' if item.mime_type == 'text/markdown' else '.txt'}",
                }
                for item in invocation.attachments
            ]
        return prompt

    def invoke(
        self,
        invocation: RuntimeInvocation,
        sink: EventSink,
        *,
        active: Callable[[], bool] | None = None,
    ) -> RuntimeResult:
        with self.connection():
            require_cost_budget()
            config = self.session_config(invocation.target)
            prompt = self.prompt(invocation)
            dispatch: DispatchState = "not_dispatched"

            def observe(event):
                nonlocal dispatch
                if event == "accepted":
                    dispatch = "accepted"
                sink(
                    RuntimeEvent(
                        invocation_id=invocation.id,
                        attempt=invocation.attempt,
                        kind={
                            "dispatching": "dispatching",
                            "accepted": "execution_accepted",
                            "turn.started": "execution_started",
                        }[event],
                    )
                )
                if event == "dispatching":
                    dispatch = "possibly_dispatched"

            def observe_tool(event, call_id, name):
                sink(
                    RuntimeEvent(
                        invocation_id=invocation.id,
                        attempt=invocation.attempt,
                        kind="tool_started"
                        if event == "tool/call"
                        else "tool_completed",
                        source_id=call_id,
                        tool_name=name,
                    )
                )

            config.update(
                observe=observe,
                observe_tool=observe_tool,
                reported_usage={},
                timeout=invocation.timeout_seconds,
                message_id=str(invocation.message_id)
                if invocation.message_id
                else None,
            )
            try:
                answer = desktop.invoke(
                    config, invocation.idempotency_key, prompt, active or (lambda: True)
                )
            except dsh_agent.DSHErr as error:
                if error.code == "turn-interrupted":
                    return self.interrupted_result(invocation, error)
                raise native_error(error, dispatch=dispatch) from error
            except Exception as error:
                if dispatch != "not_dispatched":
                    raise AdapterError(
                        "unknown_outcome", "DSH 接收后的状态未能确认", dispatch=dispatch
                    ) from error
                raise AdapterError(
                    "execution_failed", "DSH 调用在派发前结束"
                ) from error
            if answer is None:
                if dispatch != "not_dispatched":
                    raise AdapterError(
                        "unknown_outcome",
                        "需要核验已派发的 DSH 调用",
                        dispatch=dispatch,
                    )
                raise AdapterError("execution_failed", "DSH 调用在派发前结束")
            return self.result(invocation, answer, config["reported_usage"])

    def interrupt(self, invocation: RuntimeInvocation):
        with self.connection():
            config = self.checked_session_config(invocation.target)
            try:
                desktop.get_status(config)
            except dsh_agent.DSHErr as error:
                raise native_error(error) from error
            try:
                desktop.interrupt(config)
            except dsh_agent.DSHErr as error:
                raise native_error(error, dispatch="possibly_dispatched") from error
            except (OSError, TypeError, ValueError, KeyError, AttributeError) as error:
                raise AdapterError(
                    "unknown_outcome",
                    "DSH 未确认中断请求",
                    dispatch="possibly_dispatched",
                ) from error
            return "requested"

    def reconcile(self, invocation: RuntimeInvocation) -> RuntimeResult:
        with self.connection():
            config = self.session_config(invocation.target)
            config["reported_usage"] = {}
            try:
                answer = desktop.result(config, invocation.idempotency_key)
            except dsh_agent.DSHErr as error:
                if error.code == "turn-interrupted":
                    return self.interrupted_result(invocation, error)
                raise native_error(error, dispatch="possibly_dispatched") from error
            except (OSError, TypeError, ValueError, KeyError, AttributeError) as error:
                raise AdapterError(
                    "unknown_outcome",
                    "DSH 未返回可核验回执",
                    dispatch="possibly_dispatched",
                ) from error
            if answer is None:
                raise AdapterError(
                    "unknown_outcome",
                    "DSH 尚无可核验的原调用终态",
                    dispatch="possibly_dispatched",
                )
            return self.result(invocation, answer, config["reported_usage"])

    def interrupted_result(self, invocation, error):
        return RuntimeResult(
            invocation_id=invocation.id,
            attempt=invocation.attempt,
            text="",
            status="interrupted",
            output_tokens=error.output_tokens,
        )

    def result(self, invocation, answer, usage):
        try:
            text, tokens = answer
            if invocation.target.prepared.purpose == "preview" and not text.strip():
                raise AdapterError(
                    "execution_failed", "运行实例未返回预览正文", dispatch="terminal"
                )
            return RuntimeResult(
                invocation_id=invocation.id,
                attempt=invocation.attempt,
                text=text,
                output_tokens=tokens,
                cached_input_tokens=usage.get("cached_input_tokens"),
            )
        except (TypeError, ValueError) as error:
            raise AdapterError(
                "execution_failed", "DSH 终态回执无法转为标准结果", dispatch="terminal"
            ) from error


dsh_runtime = DshRuntimeAdapter()
