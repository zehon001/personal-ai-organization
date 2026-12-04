"""Native runtime port. Only the scoped local Desktop bridge may drive a DSH agent."""

from typing import Literal, Protocol

from pydantic import BaseModel

from . import dsh_agent
from .runtime_contract import AgentRuntimeAdapter

__all__ = ["AgentRuntimeAdapter", "Capabilities", "DesktopDshAdapter", "desktop"]


class Capabilities(BaseModel):
    adapter: str = "dsh-desktop"
    transport: str = "scoped-unix-socket"
    supports_streaming: bool = True
    streaming_granularity: str = "turn_events"
    supports_resume: bool = True
    supports_interrupt: bool = True
    agent_file_tools: Literal["unsupported"] = "unsupported"
    supports_tool_events: bool = True
    supports_permission_mode: bool = True
    supports_approval_policy: bool = False
    supports_working_directory: bool = True
    supports_model_override: bool = True
    supports_structured_output: bool = False
    allowed_tools: list[str] = []


class DesktopSessionPort(Protocol):
    def capabilities(self) -> Capabilities: ...
    def health_check(self): ...
    def create_session(self, config): ...
    def set_permission(self, config, permission): ...
    def invoke(self, config, request_id, prompt, active): ...
    def resume(self, config): ...
    def interrupt(self, config): ...
    def get_status(self, config): ...
    def close_session(self, config): ...
    def result(self, config, request_id): ...


class DesktopDshAdapter:
    def capabilities(self):
        return Capabilities()

    def health_check(self):
        return dsh_agent.status(None)

    def create_session(self, config):
        return dsh_agent.ensure_session(
            config["project_id"],
            config["session_id"],
            config["title"],
            config["selection"],
            directory=config["workspace_path"],
            workspace_id=config.get("workspace_id"),
            permission=config["permission"],
            follow_default=False,
            follow_default_reasoning=False,
        )

    def get_status(self, config):
        permission = config["permission"]
        dsh_agent.require_permission_mode(permission)
        if dsh_agent.verify_scope(
            config["session_id"],
            config["workspace_path"],
            workspace_id=config["workspace_id"],
            check_lifecycle=True,
        ) not in (permission, config.get("permission_target", permission)):
            raise dsh_agent.DSHErr(
                "原 Agent 会话权限已变化，请重置上下文",
                code="scope-changed",
                status=409,
            )
        return "ready"

    def resume(self, config):
        return self.get_status(config)

    def set_permission(self, config, permission):
        return dsh_agent.set_session_permission(
            config["session_id"],
            config.get("workspace_id"),
            config["workspace_path"],
            config["permission"],
            permission,
        )

    def invoke(self, config, request_id, prompt, active):
        return dsh_agent.native_turn(config, request_id, prompt, active)

    def interrupt(self, config):
        return dsh_agent.call("session/cancel", {"sessionId": config["session_id"]})

    def close_session(self, config):
        result = dsh_agent.call(
            "session/archive",
            {
                "sessionId": config["session_id"],
                "workspacePath": config["workspace_path"],
            },
        )
        if not result or not result.get("archived"):
            raise dsh_agent.DSHErr("桌面 DSH 未确认归档")

    def result(self, config, request_id):
        page = dsh_agent.call(
            "session/events",
            {
                "address": {"kind": "session", "sessionId": config["session_id"]},
                "maxMessages": 64,
            },
        )
        return dsh_agent.turn_result(
            page, request_id, reported_usage=config.get("reported_usage")
        )


desktop: DesktopSessionPort = DesktopDshAdapter()
