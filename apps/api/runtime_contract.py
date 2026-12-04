"""Application-side execution contract. Only PAO issues authorized plans and calls."""

from abc import ABC, abstractmethod
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

ErrorCode = Literal[
    "runtime_unavailable",
    "capability_unsupported",
    "configuration_error",
    "permission_denied",
    "rate_limited",
    "execution_failed",
    "unknown_outcome",
]
DispatchState = Literal["not_dispatched", "possibly_dispatched", "accepted", "terminal"]
HealthStatus = Literal["ready", "unavailable", "unknown"]
HealthReason = Literal[
    "not_checked",
    "disabled",
    "expired",
    "disconnected",
    "no_models",
    "timeout",
    "probe_failed",
]


class RuntimeErrorView(BaseModel):
    code: ErrorCode
    message: str
    dispatch: DispatchState = "not_dispatched"
    output_tokens: int | None = None


class AdapterError(Exception):
    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        dispatch: DispatchState = "not_dispatched",
        output_tokens: int | None = None,
    ):
        super().__init__(message)
        if code == "unknown_outcome" and dispatch == "not_dispatched":
            dispatch = "possibly_dispatched"
        self.error = RuntimeErrorView(
            code=code, message=message, dispatch=dispatch, output_tokens=output_tokens
        )

    @property
    def code(self) -> ErrorCode:
        return self.error.code


class NativeSessionInvalid(AdapterError):
    """The original native mapping was confirmed unusable by the Adapter."""


class RuntimeHealth(BaseModel):
    enabled: bool
    status: HealthStatus
    reason: HealthReason | None = None
    observed_at: datetime | None = None
    expires_at: datetime | None = None
    observed_capabilities: dict[str, bool] = Field(
        default_factory=dict,
        description="permission_mode 表示支持配置原生权限模式。具体模式见 observed_permission_modes。",
    )
    observed_permission_modes: list[str] | None = Field(
        default=None,
        description="当前观测到的可选原生权限模式。null 表示无有效观测，空数组表示观测到没有可选模式。",
    )
    error: RuntimeErrorView | None = None


class RuntimeScope(BaseModel):
    model_config = ConfigDict(frozen=True)

    owner_id: UUID
    bot_id: UUID
    adapter_id: str
    runtime_instance_id: UUID
    binding_id: UUID
    binding_version_id: UUID
    profile_version_id: UUID
    workspace_binding_id: UUID | None
    purpose: Literal["chat", "task"]
    project_id: str | None
    required_capabilities: tuple[str, ...] = ()


class PrepareRequest(BaseModel):
    scope: RuntimeScope
    configuration_source: str
    fixed_profile: dict[str, Any]
    current_profile: dict[str, Any]
    publication_evidence: dict[str, Any] = Field(default_factory=dict)


class Preparation(BaseModel):
    permission_snapshot: dict[str, Any] = Field(default_factory=dict)
    native_configuration: dict[str, Any] = Field(default_factory=dict)


class PreparedRuntime(RuntimeScope, Preparation):
    configuration_source: str


class WorkspaceView(BaseModel):
    model_config = ConfigDict(frozen=True)

    binding_id: UUID
    directory: str
    instructions_sha256: Annotated[str, Field(pattern="^[0-9a-f]{64}$")] | None = None


class RuntimeSession(BaseModel):
    model_config = ConfigDict(frozen=True)

    pao_session_id: UUID
    native_session_id: str | None = None
    native_workspace_id: str | None = None
    workspace: WorkspaceView | None = None
    title: str = "Agent 会话"


class ExecutionTarget(BaseModel):
    model_config = ConfigDict(frozen=True)

    prepared: PreparedRuntime
    session: RuntimeSession


class AttachmentView(BaseModel):
    id: UUID
    name: str
    mime_type: Literal["text/plain", "text/markdown"]
    byte_size: Annotated[int, Field(ge=0, le=65536)]
    sha256: Annotated[str, Field(pattern="^[0-9a-f]{64}$")]


class RuntimeInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str
    context: tuple[str, ...] = ()
    message_id: UUID | None = None
    attachments: tuple[AttachmentView, ...] = ()
    timeout_seconds: Annotated[int, Field(gt=0, le=120)] = 120


class RuntimeInvocation(RuntimeInput):
    """Validated PAO turn, constructed from one authorized attempt."""

    target: ExecutionTarget
    id: UUID
    attempt: Annotated[int, Field(gt=0)]
    idempotency_key: Annotated[str, Field(min_length=1, max_length=160)]


class RuntimeEvent(BaseModel):
    invocation_id: UUID
    attempt: Annotated[int, Field(gt=0)]
    kind: Literal[
        "dispatching",
        "execution_accepted",
        "execution_started",
        "output_delta",
        "tool_started",
        "tool_completed",
        "waiting_approval",
    ]
    source_id: Annotated[str, Field(min_length=1, max_length=160)] | None = None
    delta: Annotated[str, Field(min_length=1, max_length=4096)] | None = None
    tool_name: Annotated[str, Field(min_length=1, max_length=160)] | None = None

    @model_validator(mode="after")
    def event_metadata_matches_kind(self):
        if self.kind == "output_delta" and (
            self.source_id is None or self.delta is None
        ):
            raise ValueError("输出片段需要来源标识和正文")
        if self.kind in ("tool_started", "tool_completed") and (
            self.source_id is None or self.tool_name is None
        ):
            raise ValueError("工具事件需要来源标识和名称")
        if (self.delta is not None and self.kind != "output_delta") or (
            self.tool_name is not None
            and self.kind not in ("tool_started", "tool_completed")
        ):
            raise ValueError("事件字段与类型不匹配")
        return self


class RuntimeResult(BaseModel):
    invocation_id: UUID
    attempt: int
    text: str
    output_tokens: int | None = None
    status: Literal["completed", "interrupted"] = "completed"
    cached_input_tokens: Annotated[int, Field(ge=0)] | None = None


EventSink = Callable[[RuntimeEvent], None]


def unsupported(message):
    return AdapterError("capability_unsupported", message)


class AgentRuntimeAdapter(ABC):
    @abstractmethod
    def describe(self) -> dict[str, bool]: ...

    @abstractmethod
    def health(self) -> RuntimeHealth: ...

    @abstractmethod
    def prepare(self, request: PrepareRequest, health: RuntimeHealth) -> Preparation:
        """Validate settings and policy through read-only operations."""
        ...

    @abstractmethod
    def invoke(
        self,
        invocation: RuntimeInvocation,
        sink: EventSink,
        *,
        active: Callable[[], bool] | None = None,
    ) -> RuntimeResult:
        """Invoke a PAO-claimed attempt. Retries and reconciliation belong to PAO."""
        ...

    def authorize_prepared(
        self, prepared: PreparedRuntime, current_profile: dict
    ) -> None:
        """Pure policy check before dispatching a fixed binding."""

    def prepare_session(
        self, target: ExecutionTarget, profile_version: dict
    ) -> RuntimeSession:
        """Stage the fixed Session inputs needed by this Adapter."""
        return target.session

    def release_inputs(self, invocation: RuntimeInvocation) -> None:
        """Revoke invocation-scoped runtime inputs after a confirmed terminal state."""

    def create_session(self, target: ExecutionTarget) -> RuntimeSession:
        raise unsupported("运行实例不支持创建原生会话")

    def inspect_session(self, target: ExecutionTarget) -> str:
        raise unsupported("运行实例不支持核验原生会话")

    def resume_session(self, target: ExecutionTarget) -> str:
        raise unsupported("运行实例不支持续接原生会话")

    def close_session(self, target: ExecutionTarget) -> None:
        raise unsupported("运行实例不支持关闭原生会话")

    def interrupt(self, invocation: RuntimeInvocation) -> Literal["requested"]:
        raise unsupported("运行实例不支持中断已派发调用")

    def reconcile(self, invocation: RuntimeInvocation) -> RuntimeResult:
        raise unsupported("运行实例不支持查询原调用回执")

    def update_permissions(
        self, target: ExecutionTarget, next_policy: PreparedRuntime
    ) -> str:
        raise unsupported("运行实例不支持原地更新原生权限")
