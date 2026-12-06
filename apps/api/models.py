from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    model_validator,
)

Short = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12000)
]
Project = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
Life = Literal["draft", "configured", "active", "paused", "retired", "archived"]
ConversationScope = Literal["organization", "project"]
TaskStatus = Literal[
    "draft",
    "queued",
    "assigned",
    "running",
    "waiting_for_input",
    "waiting_approval",
    "blocked",
    "retrying",
    "unknown_outcome",
    "completed",
    "failed",
    "cancelled",
]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Expertise(Input):
    domain_ids: list[Short]
    project_ids: list[Project]


class Bot(BaseModel):
    id: UUID
    slug: str
    display_name: str
    description: str
    tags: list[str] = Field(default_factory=list)
    avatar_asset_id: str | None = None
    lifecycle: Life
    current_profile_version_id: UUID | None
    default_conversation_id: UUID | None = None
    created_at: datetime
    updated_at: datetime


class Lifecycle(Input):
    lifecycle: Life
    reason: Text


class ConversationCreate(Input):
    bot_id: UUID
    title: Short
    project_id: Project | None = None
    scope: ConversationScope | None = None

    @model_validator(mode="after")
    def validate_scope(self):
        if self.scope is not None and self.scope != conversation_scope(self.project_id):
            raise ValueError("组织会话不带项目，项目会话须指定项目")
        return self


def conversation_scope(project_id) -> ConversationScope:
    return "organization" if project_id is None else "project"


class Conversation(BaseModel):
    id: UUID
    bot_id: UUID
    owner_id: UUID
    project_id: str | None
    scope: ConversationScope
    is_default: bool = False
    profile_version_id: UUID | None = None
    latest_message: str | None = None
    last_activity_at: datetime | None = None
    agent_state: str | None = None
    title: str
    status: str
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="before")
    @classmethod
    def pre_scope_receipt(cls, value):
        if isinstance(value, dict) and "scope" not in value and "project_id" in value:
            return {**value, "scope": conversation_scope(value["project_id"])}
        return value


class TextBlock(Input):
    type: Literal["text"]
    text: Text


class ImageBlock(Input):
    type: Literal["image"]
    attachment_id: UUID
    alt_text: str = Field(default="", max_length=250)


class MentionBlock(Input):
    type: Literal["mention"]
    bot_id: UUID
    display_name: str = Field(default="", max_length=80)
    start: int | None = Field(default=None, ge=0)
    end: int | None = Field(default=None, ge=0)


Block = Annotated[TextBlock | ImageBlock | MentionBlock, Field(discriminator="type")]


class AttachmentInput(Input):
    name: Annotated[
        str,
        StringConstraints(
            max_length=120, pattern=r"^[^/\\\x00-\x1f\x7f]{1,120}\.(txt|md)$"
        ),
    ]
    mime_type: Literal["text/plain", "text/markdown"]
    content: Annotated[str, StringConstraints(min_length=1, max_length=65536)]


class Attachment(BaseModel):
    id: UUID
    message_id: UUID
    name: str
    mime_type: str
    byte_size: int
    checksum: str
    scanned_at: datetime


class AttachmentContent(Attachment):
    content: str


class HistoricalAttachmentRef(Input):
    kind: Literal["history"]
    attachment_id: UUID
    checksum: str = Field(pattern="^[a-f0-9]{64}$")


class WorkspaceAttachmentRef(Input):
    kind: Literal["workspace"]
    bot_id: UUID
    project_id: str | None = Field(min_length=1, max_length=100)
    generation: int = Field(gt=0)
    session_id: UUID | None = None
    path: str = Field(max_length=512)
    sha256: str = Field(pattern="^[a-f0-9]{64}$")


AttachmentRef = Annotated[
    HistoricalAttachmentRef | WorkspaceAttachmentRef, Field(discriminator="kind")
]


class AttachmentReferenceCheck(Input):
    references: list[AttachmentRef] = Field(max_length=10)
    bot_ids: list[UUID] = Field(default_factory=list, max_length=3)
    thread_id: UUID | None = None


class CapabilitySelection(Input):
    binding_id: UUID
    action: Short = "execute"
    input: dict = Field(default_factory=dict)


class MessageCreate(Input):
    attachments: list[AttachmentInput] = Field(default_factory=list, max_length=10)
    attachment_refs: list[AttachmentRef] = Field(default_factory=list, max_length=10)
    text: Text | None = None
    content_json: list[Block] | None = Field(default=None, max_length=14, min_length=1)
    reply_to_message_id: UUID | None = None
    thread_id: UUID | None = None
    client_message_id: UUID | None = None
    allow_unread_images: bool | None = None
    capability: CapabilitySelection | None = None
    skill: "SkillSelection | None" = None


class SkillSelection(Input):
    adoption_id: UUID
    input: dict[Short, JsonValue] = Field(default_factory=dict, max_length=40)


class InvocationView(BaseModel):
    agent_session_id: UUID | None = None
    native_turn_accepted: bool = False
    agent_invocation_id: UUID | None = None
    capability_invocation_id: UUID | None = None
    outcome_certainty: str | None = None
    dispatched: bool = False
    interrupt_supported: bool | None = None
    usage: dict | None = None
    id: UUID
    bot_id: UUID
    bot_name: str
    profile_version_id: UUID
    status: str
    failure_reason: str | None = None
    attempt: int


class ThreadReplyPreview(BaseModel):
    sender_type: Literal["owner", "bot", "system"]
    sender_id: UUID
    sender_name: str
    summary: str
    created_at: datetime


class ThreadSummary(BaseModel):
    id: UUID
    reply_count: int
    latest_reply: ThreadReplyPreview | None
    last_activity_at: datetime


class Message(BaseModel):
    attachments: list[Attachment] = Field(default_factory=list)
    assistant_message_ids: list[UUID] = Field(default_factory=list)
    invocation_ids: list[UUID] = Field(default_factory=list)
    id: UUID
    conversation_id: UUID
    sequence: int
    sender_type: Literal["owner", "bot", "system"]
    sender_id: UUID
    message_type: str
    content: dict[str, Any]
    content_json: list[Block] = Field(default_factory=list)
    reply_to_message_id: UUID | None = None
    thread_id: UUID | None = None
    client_message_id: UUID | None = None
    delivery_status: Literal[
        "sent", "queued", "running", "completed", "failed", "cancelled"
    ] = "completed"
    invocation: InvocationView | None = None
    root_thread_id: UUID | None = None
    thread_summary: ThreadSummary | None = None
    created_at: datetime


class ThreadView(BaseModel):
    id: UUID
    conversation_id: UUID
    root_message_id: UUID
    profile_version_id: UUID
    created_at: datetime


class SessionConfiguration(BaseModel):
    runtime_instance_id: UUID | None = None
    connection: str | None = None
    agent_type: str | None = None
    runtime_binding_id: UUID | None = None
    runtime_binding_version_id: UUID | None = None
    binding_name: str | None = None
    binding_version: int | None = None
    runtime_adapter: str | None = None
    profile_version: int | None = None
    provider: str | None = None
    model: str | None = None
    reasoning: str | None = None
    native_configuration_confirmed: bool = False
    native_turn_accepted_at: datetime | None = None
    permission_snapshot: dict[str, Any] = Field(default_factory=dict)


class ThreadAgentSession(SessionConfiguration):
    id: UUID
    bot_id: UUID
    native_session_id: str | None
    native_workspace_id: str | None
    workspace_binding_id: UUID | None = None
    profile_version_id: UUID
    generation: int = 1
    status: str
    failure_summary: str | None


class ThreadDetail(ThreadView):
    root: Message
    messages: list[Message]
    summary: ThreadSummary
    runtime_state: Literal[
        "not_started",
        "available",
        "runtime_unavailable",
        "unknown_outcome",
        "needs_reset",
        "closed",
        "provisioning",
        "running",
        "interrupted",
        "archived",
        "missing",
    ]
    agent_session: ThreadAgentSession | None
    agent_sessions: list[ThreadAgentSession] = Field(default_factory=list)


class SessionReset(Input):
    session_id: UUID | None = None
    binding_id: UUID | None = None


class ThreadReset(SessionReset):
    bot_id: UUID
    session_id: UUID


class ContextBoundary(BaseModel):
    id: str
    start_sequence: int
    bot_id: UUID
    bot_name: str
    profile_version_id: UUID
    profile_version_number: int
    reason: str
    created_at: datetime


class Recipient(BaseModel):
    id: UUID
    display_name: str
    slug: str
    vision: bool
    model_available: bool


class RequestCreate(Input):
    title: Short
    objective: Text
    project_id: Project
    priority: int = Field(default=0, ge=0, le=5)


class RequestView(BaseModel):
    id: UUID
    owner_id: UUID
    title: str
    objective: str
    status: str
    priority: int
    project_id: str
    source_conversation_id: UUID | None
    source_message_id: UUID | None
    created_at: datetime
    updated_at: datetime


class TaskTarget(Input):
    execution_mode: Literal["agent_runtime", "capability"] = "agent_runtime"
    binding_id: UUID | None = None
    capability: CapabilitySelection | None = None

    @model_validator(mode="after")
    def target_matches_mode(self):
        if (self.execution_mode == "capability") != (self.capability is not None):
            raise ValueError("能力任务需要选择一个能力授权")
        if self.capability is not None and self.binding_id is not None:
            raise ValueError("任务只能选择一种执行目标")
        return self


class FromQuote(TaskTarget):
    title: Short | None = None
    objective: Text | None = None


class TaskCreate(TaskTarget):
    input_question: Text | None = None
    approval_id: UUID | None = None
    request_id: UUID
    assignee_bot_id: UUID
    title: Short
    objective: Text
    acceptance_criteria: list[Text] = Field(
        default_factory=lambda: ["按目标交付并记录来源"],
        min_length=1,
        max_length=20,
    )
    dependency_ids: list[UUID] = Field(default_factory=list, max_length=50)


class TaskView(BaseModel):
    execution_mode: Literal["agent_runtime", "capability", "historical"]
    id: UUID
    binding_id: UUID | None = None
    capability_binding_id: UUID | None = None
    capability_action: str | None = None
    request_id: UUID
    assignee_bot_id: UUID
    project_id: str
    title: str
    objective: str
    status: TaskStatus
    risk_level: str
    attempt: int
    priority: int
    acceptance_criteria: list[str]
    retryable: bool
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class Run(BaseModel):
    cost_metadata: dict[str, Any]
    id: UUID
    attempt: int
    runtime_adapter: str
    runtime_session_ref: str | None
    pao_session_id: UUID | None = None
    agent_invocation_id: UUID | None = None
    capability_invocation_id: UUID | None = None
    agent_invocation_status: str | None = None
    dispatched: bool = False
    interrupt_supported: bool | None = None
    runtime_instance_id: UUID | None = None
    runtime_binding_version_id: UUID | None = None
    runtime_source: str | None = None
    profile_version_id: UUID
    status: str
    input_snapshot: dict[str, Any]
    output_summary: str | None
    created_at: datetime
    updated_at: datetime


class Artifact(BaseModel):
    id: UUID
    task_id: UUID
    run_id: UUID
    name: str
    mime_type: str
    content: str
    checksum: str
    artifact_type: str
    project_id: str
    created_at: datetime


class RequirementView(BaseModel):
    input_question: str | None
    input_answer: str | None
    approval_id: UUID | None
    approval_digest: str | None
    answered_at: datetime | None


class TaskDetail(TaskView):
    requirements: RequirementView | None = None
    runs: list[Run]
    artifacts: list[Artifact]
    dependency_ids: list[UUID]


class Event(BaseModel):
    event_id: UUID
    cursor: int
    event_type: str
    schema_version: int
    aggregate_type: str
    aggregate_id: UUID
    occurred_at: datetime
    actor: str
    scope: dict[str, Any]
    correlation_id: UUID
    payload: dict[str, Any]


class Action(Input):
    reason: Text


class Assign(Action):
    assignee_bot_id: UUID
    binding_id: UUID | None = None
    capability_binding_id: UUID | None = None


class Dependencies(Input):
    prerequisite_id: UUID


class Reconcile(Action):
    outcome: Literal["no_effect", "cancelled", "verified_receipt"]
    receipt_checksum: (
        Annotated[str, StringConstraints(pattern="^[0-9a-f]{64}$")] | None
    ) = None


class Health(BaseModel):
    api: str
    db: str
    runtime: str
    pending_events: int
    dead_letters: int
    worker: Literal["ready", "stale", "not_started"]
    worker_last_seen: datetime | None
    chat_worker: Literal["ready", "stale", "not_started"]
    chat_worker_last_seen: datetime | None
    running_tasks: int
    blocked_tasks: int


class ProjectView(BaseModel):
    id: str
    title: str


class DecomposedTask(Input):
    input_question: Text | None = None
    approval_id: UUID | None = None
    assignee_bot_id: UUID
    title: Short
    objective: Text
    acceptance_criteria: list[Text] = Field(min_length=1, max_length=20)
    dependency_ids: list[UUID] = Field(default_factory=list, max_length=50)


class Decompose(Input):
    tasks: list[DecomposedTask] = Field(min_length=1, max_length=20)


class DomainError(BaseModel):
    detail: str


class EvidenceNote(Action):
    evidence_ref: Short
