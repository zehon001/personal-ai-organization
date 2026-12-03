"""Canonical input for Bot Studio and pinned Profile snapshots."""

import json
import re
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid5

from jsonschema import Draft202012Validator
from pydantic import (
    ConfigDict,
    Field,
    PrivateAttr,
    SerializationInfo,
    StringConstraints,
    field_serializer,
    model_validator,
)

from . import dsh_agent
from . import models as m
from .db import OWNER, SEED

LOCAL_ADAPTER = "llama.cpp"
SERVICE_ADAPTER = "builtin.service"
SERVICE_RUNTIME = "builtin-service-v1"
SERVICE_BOTS = {uuid5(OWNER, slug): slug for slug, *_ in SEED}
ASSISTANT_ID = uuid5(OWNER, "personal-assistant")

Slug = Annotated[
    str, StringConstraints(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=64)
]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)
]
Ref = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
Line = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12000)
]
Lines = Annotated[list[Line], Field(max_length=80)]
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
_LEGACY_REQUIRED_SECTIONS = ("role_card", "behavior_norms", "current_user_message")


class Section(m.Input):
    model_config = ConfigDict(strict=True, extra="forbid")


class Identity(Section):
    display_name: Name
    slug: Slug
    description: str = ""
    avatar_asset_id: Ref | None = None
    tags: Refs = Field(default_factory=list)
    language: Ref = "zh-CN"
    timezone: Ref | None = None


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


class Model(Section):
    provider_connection_id: Ref | None = None
    model_profile_id: Ref | None = None
    reasoning_effort: Ref | None = None
    dsh_permission: dsh_agent.PermissionMode | None = dsh_agent.PERMISSION
    temperature: float = Field(default=0.3, ge=0, le=2)
    top_p: float = Field(default=1.0, gt=0, le=1)
    max_output_tokens: int = Field(default=240, ge=1, le=32768)
    context_window_override: int | None = Field(default=None, ge=1, le=131072)
    vision_enabled: bool = False
    fallback_model_profile_ids: Refs = Field(default_factory=list)


class Runtime(Section):
    runtime_adapter_id: Ref | None = None
    runtime_profile_id: Ref | None = None
    session_policy: Literal["per_conversation", "per_thread"] = "per_conversation"
    resume_policy: Literal["snapshot"] = "snapshot"
    timeout_policy: Literal["bounded"] = "bounded"
    tool_gateway_profile_id: Ref | None = None
    response_mode: Literal["model_runtime", "deterministic_service", "hybrid"] = (
        "model_runtime"
    )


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
    _legacy_context_sections: list[str] | None = PrivateAttr(default=None)

    @model_validator(mode="wrap")
    @classmethod
    def normalize_legacy_context_sections(cls, data, handler):
        sections = data.get("context_sections") if isinstance(data, dict) else None
        if not isinstance(sections, list) or len(sections) > 9:
            return handler(data)
        optional = [name for name in sections if name not in _LEGACY_REQUIRED_SECTIONS]
        if optional == sections:
            return handler(data)
        context = handler({**data, "context_sections": optional})
        context._legacy_context_sections = sections
        return context

    @field_serializer("context_sections")
    def serialize_context_sections(self, sections, info: SerializationInfo):
        if (info.context or {}).get("command_signature"):
            # Keep retries compatible with command receipts written before normalization.
            if self._legacy_context_sections is not None:
                return self._legacy_context_sections
            if "context_sections" not in self.model_fields_set:
                return [
                    "role_card",
                    "behavior_norms",
                    "recent_messages",
                    "current_user_message",
                ]
        return sections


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


class Permissions(Section):
    project_allowlist: Refs = Field(default_factory=list)
    domain_allowlist: Refs = Field(default_factory=list)
    action_allowlist: Refs = Field(default_factory=list)
    action_denylist: Refs = Field(
        default_factory=lambda: ["write", "delete", "deploy", "publish"]
    )
    tool_grants: Refs = Field(default_factory=list)
    file_access_policy: Literal["none", "workspace_readonly"] = "none"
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


class Appearance(Section):
    avatar_asset_id: Ref | None = None
    accent_color: Literal["blue", "violet", "jade", "amber", "rose", "slate"] = "blue"
    display_label: str = Field(default="", max_length=80)
    show_model_badge: bool = True


class Advanced(Section):
    custom_prompt_appendix: str = Field(default="", max_length=12000)
    debug_context_preview: bool = False
    experimental_flags: Refs = Field(default_factory=list)
    notes: str = Field(default="", max_length=4000)


class BotProfile(Section):
    schema_version: Literal[2] = 2
    role_card: RoleCards
    behavior_norms: SectionText = Field(default_factory=SectionText)
    model: Model = Field(default_factory=Model)
    runtime: Runtime = Field(default_factory=Runtime)
    context: Context = Field(default_factory=Context)
    memory_policy: MemoryPolicy = Field(default_factory=MemoryPolicy)
    knowledge_policy: KnowledgePolicy = Field(default_factory=KnowledgePolicy)
    skill_refs: list[SkillRef] = Field(default_factory=list, max_length=80)
    tools: list[Tool] = Field(default_factory=list, max_length=40)
    permissions: Permissions = Field(default_factory=Permissions)
    behavior: Behavior = Field(default_factory=Behavior)
    notifications: Notifications = Field(default_factory=Notifications)
    appearance: Appearance = Field(default_factory=Appearance)
    advanced: Advanced = Field(default_factory=Advanced)

    @property
    def identity(self) -> Identity:
        return self.role_card.identity


SCHEMA = (
    Path(__file__).resolve().parents[2]
    / "docs/phase-1-bot-chat/schemas/bot-profile.schema.json"
)
VALIDATOR = Draft202012Validator(json.loads(SCHEMA.read_text()))


def schema_issues(value):
    return [
        {"path": ".".join(map(str, error.absolute_path)), "message": error.message}
        for error in VALIDATOR.iter_errors(value)
    ]


def with_dsh_model(profile: BotProfile) -> BotProfile:
    """Keep native model references and normalize retired providers to the DSH default."""
    fixed = profile.runtime.response_mode == "deterministic_service"
    model_ref = profile.model.model_profile_id
    if profile.model.provider_connection_id != dsh_agent.PROVIDER or not re.fullmatch(
        r"dsh-model-[0-9a-f]{24}", model_ref or ""
    ):
        model_ref = dsh_agent.DEFAULT_MODEL
    return profile.model_copy(
        update={
            "model": profile.model.model_copy(
                update={
                    "provider_connection_id": dsh_agent.PROVIDER,
                    "model_profile_id": model_ref,
                    "fallback_model_profile_ids": [],
                }
            ),
            "runtime": profile.runtime.model_copy(
                update={
                    "runtime_adapter_id": SERVICE_ADAPTER
                    if fixed
                    else dsh_agent.ADAPTER,
                    "runtime_profile_id": SERVICE_RUNTIME
                    if fixed
                    else dsh_agent.RUNTIME,
                }
            ),
        }
    )


def profile_for(version):
    """Read the effective snapshot selected by version ID, including migrated history."""
    return BotProfile.model_validate(version["profile"])
