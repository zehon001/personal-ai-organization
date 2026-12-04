"""Canonical input for Bot Studio and pinned Profile snapshots."""

from typing import Annotated, Literal

from pydantic import (
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from . import models as m

PROFILE_SCHEMA_VERSION = 3

Slug = Annotated[
    str, StringConstraints(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=64)
]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)
]
Ref = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
Refs = Annotated[list[Ref], Field(max_length=80)]
Clock = Annotated[str, StringConstraints(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")]
ContextSection = Literal[
    "project_context",
    "knowledge",
    "skills",
    "memory",
    "conversation_summary",
    "recent_messages",
]


class Section(m.Input):
    model_config = ConfigDict(strict=True, extra="forbid")


class Identity(Section):
    display_name: Name
    description: str = ""
    avatar_asset_id: Ref | None = None
    tags: Refs = Field(default_factory=list)


class TextSection(Section):
    id: Ref
    title: Annotated[str, StringConstraints(pattern=r"^[^\r\n]*$", max_length=200)]
    text: str


class SectionText(Section):
    lead: str = ""
    sections: list[TextSection] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_section_ids(self):
        if len({section.id for section in self.sections}) != len(self.sections):
            raise ValueError("分节标识不能重复")
        return self


class RoleCard(SectionText):
    id: Ref
    name: Annotated[str, StringConstraints(max_length=60)] = ""
    tags: Refs = Field(default_factory=list)


class RoleCards(Section):
    identity: Identity
    active_card_id: Ref | None = None
    cards: list[RoleCard] = Field(default_factory=list)
    expertise_references: m.Expertise | None = None
    accent_color: Literal["blue", "violet", "jade", "amber", "rose", "slate"] = "blue"
    display_label: str = Field(default="", max_length=80)

    @property
    def active_card(self):
        return next(
            (card for card in self.cards if card.id == self.active_card_id), None
        )

    def sync_identity(self):
        active = self.active_card
        self.identity = self.identity.model_copy(
            update={
                "description": active.lead if active else "",
                "tags": list(active.tags) if active else [],
            }
        )

    @model_validator(mode="after")
    def validate_cards(self):
        card_ids = {card.id for card in self.cards}
        if len(card_ids) != len(self.cards):
            raise ValueError("角色卡标识不能重复")
        if (self.cards and self.active_card_id not in card_ids) or (
            not self.cards and self.active_card_id is not None
        ):
            raise ValueError("当前角色卡必须指向已有角色卡")
        self.sync_identity()
        return self


class Context(Section):
    system_instruction: str = Field(default="", max_length=12000)
    context_sections: list[ContextSection] = Field(
        default_factory=lambda: ["recent_messages"],
        max_length=9,
        description="可选上下文来源。角色卡、行为规范和当前用户消息始终加载。",
    )
    history_strategy: Literal["last_n", "token_budget", "summary_plus_recent"] = (
        "last_n"
    )
    max_history_messages: int = Field(default=8, ge=0, le=100)
    context_token_budget: int = Field(default=1600, ge=1, le=131072)
    compression_enabled: bool = False
    include_tool_results: bool = False
    include_images: bool = False


class MemoryPolicy(Section):
    enabled: bool = False
    allowed_types: list[
        Literal["working", "episodic", "semantic", "procedural", "relationship"]
    ] = Field(default_factory=list)
    read_scope_refs: Refs = Field(default_factory=list)
    write_scope_refs: Refs = Field(default_factory=list)
    auto_capture: Literal["off", "important_events", "task_end"] = "off"
    confirmation_required_for: Refs = Field(default_factory=list)
    retrieval_top_k: int = Field(default=5, ge=0, le=50)
    retention_policy_ref: Ref | None = None


class KnowledgePolicy(Section):
    knowledge_scope_refs: Refs = Field(default_factory=list)
    knowledge_type_allowlist: Refs = Field(default_factory=list)
    excluded_tags: Refs = Field(default_factory=list)
    discovery_enabled: bool = False
    adoption_requests_enabled: bool = False
    keep_unconnected_refs: bool = False


class SkillRef(Section):
    skill_id: Ref
    version_id: Ref
    enabled: bool = False


class ToolParameters(Section):
    include_title: bool = True


class Tool(Section):
    tool_id: Ref
    enabled: bool = False
    config_ref: Ref | None = None
    parameter_overrides: ToolParameters = Field(default_factory=ToolParameters)
    max_calls_per_session: int = Field(default=1, ge=0, le=100)
    timeout_seconds: int = Field(default=5, ge=1, le=120)
    execution_mode: Literal["dry_run", "live"] = "dry_run"


class ApprovalRule(Section):
    action: Ref
    require_confirmation: bool = True


FileAccess = Literal["none", "workspace_readonly", "workspace_write", "unrestricted"]
FILE_ACCESS_ORDER = ("none", "workspace_readonly", "workspace_write", "unrestricted")


class Permissions(Section):
    project_allowlist: Refs = Field(default_factory=list)
    domain_allowlist: Refs = Field(default_factory=list)
    action_allowlist: Refs = Field(default_factory=list)
    action_denylist: Refs = Field(
        default_factory=lambda: ["write", "delete", "deploy", "publish"]
    )
    tool_grants: Refs = Field(default_factory=list)
    tools: list[Tool] = Field(default_factory=list, max_length=40)
    file_access_policy: FileAccess = "none"
    network_policy_ref: Ref | None = None
    risk_policy_ref: Ref | None = None
    approval_rules: list[ApprovalRule] = Field(default_factory=list, max_length=80)


class Behavior(Section):
    proactive_mode: Literal["disabled", "user_requested"] = "disabled"
    clarify_when_ambiguous: bool = True
    report_progress: bool = True
    summarize_on_completion: bool = False
    failure_escalation: str = Field(default="owner", max_length=4000)
    max_autonomous_steps: Literal[1] = 1
    interruption_policy: Literal["owner_can_interrupt", "finish_running"] = (
        "owner_can_interrupt"
    )


class QuietHours(Section):
    start: Clock
    end: Clock
    timezone: Ref | None = None


class Notifications(Section):
    in_app_enabled: bool = True
    events: Refs = Field(default_factory=list)
    quiet_hours: QuietHours | None = None
    severity_filter: Refs = Field(default_factory=list)


class BehaviorNorms(SectionText):
    policy: Behavior = Field(default_factory=Behavior)


class OrganizationContext(Context):
    language: Ref = "zh-CN"
    timezone: Ref | None = None
    knowledge_policy: KnowledgePolicy = Field(default_factory=KnowledgePolicy)
    skill_refs: list[SkillRef] = Field(default_factory=list, max_length=80)
    notifications: Notifications = Field(default_factory=Notifications)
    custom_prompt_appendix: str = Field(default="", max_length=12000)
    session_policy: Literal["per_conversation", "per_thread"] = "per_conversation"
    response_mode: Literal["model_runtime", "deterministic_service", "hybrid"] = (
        "model_runtime"
    )


class BotProfile(Section):
    role_card: RoleCards
    behavior_norms: BehaviorNorms = Field(default_factory=BehaviorNorms)
    organization_context: OrganizationContext = Field(
        default_factory=OrganizationContext
    )
    memory_policy: MemoryPolicy = Field(default_factory=MemoryPolicy)
    organization_permissions: Permissions = Field(default_factory=Permissions)

    @property
    def identity(self) -> Identity:
        return self.role_card.identity


def profile_for(version):
    return BotProfile.model_validate(version["profile"])
