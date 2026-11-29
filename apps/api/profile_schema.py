"""Versioned Bot Studio input and the lossless legacy read boundary."""

import json
import re
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid5

from jsonschema import Draft202012Validator
from pydantic import ConfigDict, Field, PrivateAttr, StringConstraints, model_validator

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
    description: str = ""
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
    expertise_references: legacy.Expertise | None = None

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

    _legacy_prompt_sections: dict[str, dict] | None = PrivateAttr(default=None)

    @property
    def identity(self) -> Identity:
        return self.role_card.identity

    @model_validator(mode="wrap")
    @classmethod
    def read_split_profile(cls, value, handler):
        if (
            not isinstance(value, dict)
            or "role_card" in value
            or "behavior_norms" in value
            or not {"identity", "role"} <= value.keys()
        ):
            return handler(value)
        fields = value.copy()
        identity = fields.pop("identity")
        role = Role.model_validate(fields.pop("role")).model_dump(mode="json")
        persona = Persona.model_validate(fields.pop("persona", {})).model_dump(
            mode="json"
        )
        profile = handler(
            {
                **fields,
                "role_card": {
                    "identity": identity,
                    "active_card_id": "default",
                    "cards": [default_role_card(identity)],
                },
            }
        )
        merge_split_profile(profile, role, persona)
        profile._legacy_prompt_sections = {"role": role, "persona": persona}
        return profile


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


ROLE_TEXT_GROUPS = (
    ("positioning", "角色定位", {"mission": "使命", "goals": "目标"}),
    (
        "responsibilities",
        "职责与非职责",
        {"responsibilities": "职责", "non_responsibilities": "非职责"},
    ),
    ("personality", "性格与人设", {"summary": "人设摘要", "traits": "性格特征"}),
    (
        "expression",
        "表达方式",
        {
            "tone": "沟通风格",
            "response_structure": "回复结构",
            "output_format": "默认格式",
            "report_structure": "报告结构",
            "good_examples": "正向示例",
            "bad_examples": "反向示例",
            "greeting_style": "问候风格",
            "emoji_policy": "Emoji 偏好",
        },
    ),
)
NORMS_TEXT_GROUPS = (
    ("communication_rules", "沟通规则", {"communication_rules": "沟通规则"}),
    ("quality_standards", "工作质量标准", {"quality_standards": "工作质量标准"}),
    ("forbidden_behaviors", "禁止行为", {"forbidden_behaviors": "禁止行为"}),
    (
        "escalation_rules",
        "异常处理与升级规则",
        {"escalation_rules": "异常处理与升级规则"},
    ),
)
LEGACY_FIELD_HEADING = re.compile(r"^### ([^\r\n]+)\n", re.MULTILINE)


def default_role_card(identity):
    return RoleCard(
        id="default",
        name="默认角色卡",
        tags=identity.get("tags", []),
        lead=identity.get("description", ""),
    )


def set_role_lead(profile: BotProfile, lead: str):
    group = profile.role_card
    active = group.active_card
    if active:
        active.lead = lead
    elif lead:
        active = default_role_card({"description": lead})
        group.cards.append(active)
        group.active_card_id = active.id
    group.sync_identity()


def legacy_text(value):
    if isinstance(value, list):
        return "\n".join("- " + item.replace("\n", "\n  ") for item in value)
    return value


def legacy_items(text):
    lines = text.strip().splitlines()
    if not lines:
        return []
    if not lines[0].startswith("- "):
        return [text.strip()[:12000]]
    items = []
    for line in lines:
        if line.startswith("- "):
            items.append(line[2:])
        else:
            items[-1] += "\n" + line.removeprefix("  ")
    return [item.strip()[:12000] for item in items if item.strip()]


def legacy_blocks(text):
    matches = list(LEGACY_FIELD_HEADING.finditer(text))
    return [
        (match, next_match.start() if next_match else len(text))
        for match, next_match in zip(matches, [*matches[1:], None])
    ]


def read_legacy_text(document, groups):
    if document is None:
        return {}
    sections = {section.id: section.text for section in document.sections}
    values = {}
    for section_id, _, fields in groups:
        if section_id not in sections:
            continue
        text = sections[section_id]
        if len(fields) == 1:
            values[next(iter(fields))] = text
            continue
        blocks = {
            match[1]: text[match.end() : end].strip()
            for match, end in legacy_blocks(text)
        }
        values.update(
            {key: blocks[label] for key, label in fields.items() if label in blocks}
        )
    return values


def patch_legacy_block(text, label, value):
    block = f"### {label}\n{value}\n\n" if value else ""
    for match, end in legacy_blocks(text):
        if match[1] == label:
            return (text[: match.start()] + block + text[end:]).rstrip()
    if block:
        return "\n\n".join(part for part in (text.rstrip(), block.rstrip()) if part)
    return text


def write_legacy_text(document, groups, values, prior):
    current = {section.id: section for section in document.sections}
    for section_id, title, fields in groups:
        updates = {
            label: value
            for key, label in fields.items()
            if key in values
            and (value := legacy_text(values[key])) != legacy_text(prior.get(key, ""))
        }
        if not updates:
            continue
        existing = current.get(section_id)
        text = existing.text if existing else ""
        if len(fields) == 1:
            text = next(iter(updates.values()))
        elif existing is None:
            text = "\n\n".join(
                f"### {label}\n{value}" for label, value in updates.items() if value
            )
        else:
            for label, value in updates.items():
                text = patch_legacy_block(text, label, value)
        if existing:
            existing.text = text
        elif text:
            document.sections.append(TextSection(id=section_id, title=title, text=text))


def write_legacy_role_text(profile, values, prior):
    group = profile.role_card
    card = group.active_card or default_role_card({})
    write_legacy_text(card, ROLE_TEXT_GROUPS, values, prior)
    if not group.cards and card.sections:
        group.cards.append(card)
        group.active_card_id = card.id


def split_legacy_fields(role, persona):
    return {
        **role,
        **persona,
        "output_format": role["output_preferences"]["format"],
        "report_structure": role["output_preferences"]["report_structure"],
    }


def merge_split_profile(profile, role, persona, previous=None):
    values = split_legacy_fields(role, persona)
    prior = {}
    if previous:
        identity = profile.identity
        profile.role_card = previous.role_card.model_copy(
            deep=True, update={"identity": identity}
        )
        profile.behavior_norms = previous.behavior_norms.model_copy(deep=True)
        if previous._legacy_prompt_sections:
            if identity.description != previous.identity.description:
                set_role_lead(profile, identity.description)
            if (
                identity.tags != previous.identity.tags
                and profile.role_card.active_card
            ):
                profile.role_card.active_card.tags = identity.tags
            prior = split_legacy_fields(**previous._legacy_prompt_sections)
        else:
            prior = {
                **read_legacy_text(profile.role_card.active_card, ROLE_TEXT_GROUPS),
                **read_legacy_text(profile.behavior_norms, NORMS_TEXT_GROUPS),
            }
    write_legacy_role_text(profile, values, prior)
    write_legacy_text(profile.behavior_norms, NORMS_TEXT_GROUPS, values, prior)
    profile.role_card.sync_identity()


def seed_expertise(profile, expertise, prior=None):
    if expertise != prior:
        profile.role_card.expertise_references = legacy.Expertise.model_validate(
            expertise
        )


def v1_role_fields(raw):
    return {
        "responsibilities": raw["role"]["responsibilities"],
        "non_responsibilities": raw["role"]["non_responsibilities"],
        "quality_standards": raw["role"]["quality_bar"],
        "escalation_rules": raw["role"]["escalation_rules"],
        "tone": raw["persona"]["tone"],
        "communication_rules": raw["persona"]["style_rules"],
    }


def from_legacy(slug, raw, *, seed=None, projects=None, base=None, prior=None):
    details = raw["identity"]
    policy = raw["memory_policy"]
    profile = (
        base.model_copy(deep=True)
        if base
        else BotProfile(
            role_card=RoleCards(
                identity=Identity(
                    slug=slug,
                    display_name=details["display_name"][:40],
                ),
                active_card_id="default",
                cards=[default_role_card(details)],
            ),
        )
    )
    prior_identity = prior["identity"] if prior else {}
    if details["display_name"] != prior_identity.get("display_name"):
        profile.identity.display_name = details["display_name"][:40]
    if details["description"] != prior_identity.get("description"):
        set_role_lead(profile, details["description"])
    if details.get("avatar") != prior_identity.get("avatar"):
        profile.identity.avatar_asset_id = details.get("avatar") or None
    language = raw.get("reporting", {}).get("language")
    if language and (
        not prior or language != prior.get("reporting", {}).get("language")
    ):
        profile.identity.language = language
    updated_text = v1_role_fields(raw)
    previous_text = v1_role_fields(prior) if prior else {}
    write_legacy_role_text(profile, updated_text, previous_text)
    write_legacy_text(
        profile.behavior_norms, NORMS_TEXT_GROUPS, updated_text, previous_text
    )
    seed_expertise(profile, raw["expertise"], prior.get("expertise") if prior else None)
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
    profile.role_card.sync_identity()
    return with_dsh_model(profile)


def profile_for(bot, version):
    if version["profile_schema_version"] == 2:
        return read_saved_profile(version["profile"], version.get("legacy_profile"))
    raw = version["profile"]
    profile = from_legacy(
        bot["slug"], raw, seed=bot["id"], projects=bot["legacy_chat_projects"]
    )
    role = raw["role"]
    persona = raw["persona"]
    profile._legacy_prompt_sections = {
        "role": Role(
            mission=role["responsibilities"][0][:500],
            responsibilities=role["responsibilities"],
            non_responsibilities=role["non_responsibilities"][:80],
            quality_standards=role["quality_bar"][:80],
            escalation_rules=role["escalation_rules"][:80],
        ).model_dump(mode="json"),
        "persona": Persona(
            tone=persona["tone"], communication_rules=persona["style_rules"][:80]
        ).model_dump(mode="json"),
    }
    return profile


def read_saved_profile(raw, original=None):
    profile = BotProfile.model_validate(raw)
    if profile._legacy_prompt_sections and original and "expertise" in original:
        seed_expertise(profile, original["expertise"])
    return profile


def profile_introduction(profile):
    if profile._legacy_prompt_sections:
        return profile._legacy_prompt_sections["role"]["mission"]
    card = profile.role_card.active_card
    fields = read_legacy_text(card, ROLE_TEXT_GROUPS)
    duties = legacy_items(fields.get("responsibilities", ""))
    return (
        fields.get("mission")
        or (duties[0][:500] if duties else "")
        or (card.lead if card else "")
        or profile.identity.description
    )


def to_legacy(bot, version):
    if version["profile_schema_version"] == 1:
        return version["profile"]
    p = profile_for(bot, version)
    original = version["legacy_profile"] or {}
    expertise = p.role_card.expertise_references
    card = p.role_card.active_card
    known_role = read_legacy_text(card, ROLE_TEXT_GROUPS)
    known_norms = read_legacy_text(p.behavior_norms, NORMS_TEXT_GROUPS)
    role = {
        "responsibilities": legacy_items(known_role.get("responsibilities", ""))[:20]
        or [
            (
                (card.lead.strip() if card else "")
                or p.identity.description
                or p.identity.display_name
            )[:12000]
        ],
        "non_responsibilities": legacy_items(
            known_role.get("non_responsibilities", "")
        ),
        "quality_bar": legacy_items(known_norms.get("quality_standards", "")),
        "escalation_rules": legacy_items(known_norms.get("escalation_rules", "")),
    }
    persona = {
        "tone": known_role.get("tone", "")[:200] or "准确、简洁",
        "style_rules": legacy_items(known_norms.get("communication_rules", "")),
    }
    return {
        "identity": {
            "display_name": p.identity.display_name,
            "description": (p.identity.description.strip() or p.identity.display_name)[
                :12000
            ],
            "avatar": p.identity.avatar_asset_id,
        },
        "role": role,
        "persona": persona,
        "expertise": expertise.model_dump(mode="json")
        if expertise
        else {
            "domain_ids": p.permissions.domain_allowlist,
            "project_ids": p.permissions.project_allowlist,
        },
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
        "reporting": {**original.get("reporting", {}), "language": p.identity.language},
    }
