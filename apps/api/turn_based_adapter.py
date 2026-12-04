"""Controlled, stateless execution of the text supplied by PAO."""

from typing import Literal

from pydantic import Field

from .runtime_contract import (
    AdapterError,
    AgentRuntimeAdapter,
    NativeConfiguration,
    Preparation,
    RuntimeEvent,
    RuntimeHealth,
    RuntimeResult,
    unsupported,
)


class TurnConfiguration(NativeConfiguration):
    adapter_config_version: Literal[1] = 1
    provider: Literal["pao"] = "pao"
    model: None = None
    thinking_level: None = None
    native_permission: None = None
    tools: list[str] = Field(default_factory=list, max_length=0)
    session_parameters: dict[str, None] = Field(default_factory=dict, max_length=0)
    adapter_configuration: dict[str, None] = Field(default_factory=dict, max_length=0)


class TurnBasedAdapter(AgentRuntimeAdapter):
    adapter_id = "turn-based"
    configuration_model = TurnConfiguration

    def describe(self):
        return {
            "turn_based": True,
            "native_session": False,
            "native_workspace": False,
            "working_directory": False,
            "resume": False,
            "interrupt": False,
            "reconcile": False,
            "native_attachments": False,
            "file_input": True,
            "file_tools": False,
            "vision": False,
            "token_usage": False,
            "permission_mode": False,
            "read_only": True,
            "streaming": False,
        }

    def health(self):
        return RuntimeHealth(
            enabled=True, status="ready", observed_capabilities={"turn_based": True}
        )

    def prepare(self, request, health):
        self.check_scope(request.scope)
        self.validate_configuration(request.configuration)
        return Preparation(permission_snapshot={"allowed_tools": []})

    def check_scope(self, scope):
        if scope.adapter_id != self.adapter_id:
            raise AdapterError("configuration_error", "逐轮执行只接受 PAO 文本配置")

    def invoke(self, invocation, sink, *, active=None):
        target = invocation.target
        self.check_scope(target.prepared)
        if (
            target.session.native_session_id
            or target.session.native_workspace_id
            or target.session.workspace
            or invocation.attachments
        ):
            raise unsupported("逐轮实例只支持 PAO 文本输入")
        if active and not active():
            raise AdapterError("execution_failed", "逐轮调用在开始前结束")
        for kind in ("dispatching", "execution_accepted", "execution_started"):
            sink(
                RuntimeEvent(
                    invocation_id=invocation.id, attempt=invocation.attempt, kind=kind
                )
            )
        return RuntimeResult(
            invocation_id=invocation.id,
            attempt=invocation.attempt,
            text=f"受控逐轮回执。已收到本轮输入及 {len(invocation.context)} 项上下文。",
        )


turn_based = TurnBasedAdapter()
