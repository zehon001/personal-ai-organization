"""Versioned Bot Studio input and the lossless legacy read boundary."""

import json
import re
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid5

from jsonschema import Draft202012Validator
from pydantic import ConfigDict, Field, StringConstraints, model_validator

from . import dsh_agent
from . import models as legacy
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
Description = Annotated[str, StringConstraints(max_length=160)]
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
    "role",
    "persona",
    "project_context",
    "knowledge",
    "skills",
    "memory",
    "conversation_summary",
    "recent_messages",
    "current_user_message",
]


class Section(legacy.Input):
    model_config = ConfigDict(strict=True, extra="forbid")


class Identity(Section):
    display_name: Name
    slug: Slug
    description: Description = ""
    avatar_asset_id: Ref | None = None
    tags: Refs = Field(default_factory=list)
    language: Ref = "zh-CN"
    timezone: Ref | None = None


class OutputPreferences(Section):
    format: Literal["markdown", "report"] = "markdown"
    report_structure: Lines = Field(default_factory=list)


class Role(Section):
    mission: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]
    responsibilities: Lines = Field(min_length=1)
    non_responsibilities: Lines = Field(default_factory=list)
    goals: Lines = Field(default_factory=list)
    quality_standards: Lines = Field(default_factory=list)
    escalation_rules: Lines = Field(default_factory=list)
    output_preferences: OutputPreferences = Field(default_factory=OutputPreferences)


class Persona(Section):
    summary: str = Field(default="", max_length=4000)
    traits: Refs = Field(default_factory=list)
    tone: str = Field(default="", max_length=200)
    communication_rules: Lines = Field(default_factory=list)
    response_structure: str = Field(default="", max_length=4000)
    good_examples: Lines = Field(default_factory=list)
    bad_examples: Lines = Field(default_factory=list)
    forbidden_behaviors: Lines = Field(default_factory=list)
    greeting_style: str = Field(default="", max_length=4000)
    emoji_policy: Literal["off", "minimal", "natural"] = "minimal"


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

    @model_validator(mode="before")
    @classmethod
    def remove_legacy_timeout(cls, value):
        if isinstance(value, dict) and "timeout_seconds" in value:
            return {
                key: field for key, field in value.items() if key != "timeout_seconds"
            }
        return value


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
        default_factory=lambda: [
            "role",
            "persona",
            "recent_messages",
            "current_user_message",
        ],
        max_length=9,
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
    identity: Identity
    role: Role
    persona: Persona = Field(default_factory=Persona)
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


def from_legacy(slug, raw, *, seed=None, projects=None, base=None):
    details = raw["identity"]
    role = raw["role"]
    persona = raw["persona"]
    policy = raw["memory_policy"]
    profile = (
        base.model_copy(deep=True)
        if base
        else BotProfile(
            identity=Identity(
                slug=slug,
                display_name=details["display_name"][:40],
                description=details["description"][:160],
            ),
            role=Role(
                mission=role["responsibilities"][0][:500],
                responsibilities=role["responsibilities"],
            ),
        )
    )
    profile.identity.display_name = details["display_name"][:40]
    profile.identity.description = details["description"][:160]
    profile.identity.avatar_asset_id = details.get("avatar") or None
    if raw.get("reporting", {}).get("language"):
        profile.identity.language = raw["reporting"]["language"]
    profile.role.responsibilities = role["responsibilities"]
    profile.role.non_responsibilities = role["non_responsibilities"][:80]
    profile.role.quality_standards = role["quality_bar"][:80]
    profile.role.escalation_rules = role["escalation_rules"][:80]
    profile.persona.tone = persona["tone"]
    profile.persona.communication_rules = persona["style_rules"][:80]
    profile.memory_policy.read_scope_refs = policy["read"][:80]
    profile.memory_policy.write_scope_refs = policy["write"][:80]
    profile.behavior.clarify_when_ambiguous = raw["behavior"]["clarify_when_ambiguous"]
    profile.behavior.proactive_mode = (
        "user_requested"
        if raw["behavior"]["proactivity"] in ("on_request", "user_requested")
        else "disabled"
    )
    if projects is not None:
        profile.permissions.project_allowlist = sorted(projects)
        profile.permissions.domain_allowlist = raw["expertise"]["domain_ids"][:80]
    if not base and seed == ASSISTANT_ID:
        profile.runtime = Runtime(response_mode="hybrid")
    elif not base and seed in SERVICE_BOTS:
        profile.runtime = Runtime(response_mode="deterministic_service")
    return with_dsh_model(profile)


def profile_for(bot, version):
    if version["profile_schema_version"] == 2:
        return BotProfile.model_validate(version["profile"])
    return from_legacy(
        bot["slug"],
        version["profile"],
        seed=bot["id"],
        projects=bot["legacy_chat_projects"],
    )


def to_legacy(bot, version):
    if version["profile_schema_version"] == 1:
        return version["profile"]
    p = profile_for(bot, version)
    original = version["legacy_profile"] or {}
    return {
        "identity": {
            "display_name": p.identity.display_name,
            "description": p.identity.description or p.identity.display_name,
            "avatar": p.identity.avatar_asset_id,
        },
        "role": {
            "responsibilities": p.role.responsibilities,
            "non_responsibilities": p.role.non_responsibilities,
            "quality_bar": p.role.quality_standards,
            "escalation_rules": p.role.escalation_rules,
        },
        "persona": {
            "tone": p.persona.tone or "准确、简洁",
            "style_rules": p.persona.communication_rules,
        },
        "expertise": original.get(
            "expertise",
            {
                "domain_ids": p.permissions.domain_allowlist,
                "project_ids": p.permissions.project_allowlist,
            },
        ),
        "behavior": {
            "proactivity": original.get("behavior", {}).get(
                "proactivity", p.behavior.proactive_mode
            ),
            "clarify_when_ambiguous": p.behavior.clarify_when_ambiguous,
        },
        "memory_policy": {
            "read": p.memory_policy.read_scope_refs,
            "write": p.memory_policy.write_scope_refs,
        },
        "capability_refs": original.get("capability_refs", []),
        "model_policy": original.get("model_policy", {}),
        "reporting": original.get("reporting", {"language": p.identity.language}),
    }
