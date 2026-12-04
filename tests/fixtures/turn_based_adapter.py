"""A stateless text runner for contract tests. Its only input comes from PAO."""

from apps.api.runtime_contract import (
    AdapterError,
    AgentRuntimeAdapter,
    Preparation,
    RuntimeEvent,
    RuntimeHealth,
    RuntimeResult,
    unsupported,
)


class TurnBasedTestAdapter(AgentRuntimeAdapter):
    adapter_id = "turn-based-test"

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
            "permission_mode": False,
            "streaming": False,
        }

    def health(self):
        return RuntimeHealth(
            enabled=True, status="ready", observed_capabilities={"turn_based": True}
        )

    def prepare(self, request, health):
        if (
            request.scope.adapter_id != self.adapter_id
            or request.configuration_source != "turn_input"
        ):
            raise AdapterError("configuration_error", "逐轮测试只接受 PAO 输入配置")
        return Preparation(permission_snapshot={"allowed_tools": []})

    def invoke(self, invocation, sink, *, active=None):
        target = invocation.target
        if target.prepared.adapter_id != self.adapter_id:
            raise AdapterError("configuration_error", "执行计划与逐轮实例不匹配")
        if (
            target.session.native_session_id
            or target.session.workspace
            or invocation.attachments
        ):
            raise unsupported("逐轮测试实例只支持 PAO 文本输入")
        if active and not active():
            raise AdapterError("execution_failed", "逐轮调用在开始前结束")
        sink(
            RuntimeEvent(
                invocation_id=invocation.id,
                attempt=invocation.attempt,
                kind="dispatching",
            )
        )
        sink(
            RuntimeEvent(
                invocation_id=invocation.id, attempt=invocation.attempt, kind="accepted"
            )
        )
        return RuntimeResult(
            invocation_id=invocation.id,
            attempt=invocation.attempt,
            text="\n".join((*invocation.context, invocation.text)),
        )
