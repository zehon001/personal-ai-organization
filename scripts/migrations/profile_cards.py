"""Migration 100. Project historical inputs forward once, preserving their originals."""

from pathlib import Path
from uuid import UUID

from psycopg.types.json import Jsonb

from apps.api import db

from .profile_before_a3 import (
    ASSISTANT_ID,
    SERVICE_BOTS,
    BotProfile,
    schema_issues,
    with_dsh_model,
)

CARD_SECTIONS = (
    ("positioning", "角色定位", (("mission", "使命"), ("goals", "目标"))),
    (
        "responsibilities",
        "职责与非职责",
        (("responsibilities", "职责"), ("non_responsibilities", "非职责")),
    ),
    ("personality", "性格与人设", (("summary", "人设摘要"), ("traits", "性格特征"))),
    (
        "expression",
        "表达方式",
        (
            ("tone", "沟通风格"),
            ("response_structure", "回复结构"),
            ("output_format", "默认格式"),
            ("report_structure", "报告结构"),
            ("good_examples", "正向示例"),
            ("bad_examples", "反向示例"),
            ("greeting_style", "问候风格"),
            ("emoji_policy", "Emoji 偏好"),
        ),
    ),
)
NORM_SECTIONS = (
    ("communication_rules", "沟通规则"),
    ("quality_standards", "工作质量标准"),
    ("forbidden_behaviors", "禁止行为"),
    ("escalation_rules", "异常处理与升级规则"),
)


def text(value):
    if isinstance(value, list):
        return "\n".join("- " + item.replace("\n", "\n  ") for item in value)
    return value


def documents(identity, fields, expertise):
    sections = []
    for ident, title, members in CARD_SECTIONS:
        blocks = [
            f"### {label}\n{value}"
            for key, label in members
            if (value := text(fields.get(key)))
        ]
        if blocks:
            sections.append({"id": ident, "title": title, "text": "\n\n".join(blocks)})
    return {
        "role_card": {
            "identity": identity,
            "active_card_id": "default",
            "cards": [
                {
                    "id": "default",
                    "name": "默认角色卡",
                    "lead": identity.get("description", ""),
                    "tags": identity.get("tags", []),
                    "sections": sections,
                }
            ],
            "expertise_references": expertise,
        },
        "behavior_norms": {
            "sections": [
                {"id": key, "title": title, "text": value}
                for key, title in NORM_SECTIONS
                if (value := text(fields.get(key)))
            ]
        },
    }


def from_v1(bot, raw):
    identity, role, persona = raw["identity"], raw["role"], raw["persona"]
    fields = {
        "responsibilities": role["responsibilities"],
        "non_responsibilities": role["non_responsibilities"],
        "quality_standards": role["quality_bar"],
        "escalation_rules": role["escalation_rules"],
        "tone": persona["tone"],
        "communication_rules": persona["style_rules"],
    }
    identity = {
        "slug": bot["slug"],
        "display_name": identity["display_name"][:40],
        "description": identity["description"],
        "avatar_asset_id": identity.get("avatar") or None,
        "language": raw["reporting"].get("language") or "zh-CN",
    }
    mode = "model_runtime"
    if bot["id"] == ASSISTANT_ID:
        mode = "hybrid"
    elif bot["id"] in SERVICE_BOTS:
        mode = "deterministic_service"
    profile = BotProfile.model_validate(
        {
            **documents(identity, fields, raw["expertise"]),
            "runtime": {"response_mode": mode},
            "permissions": {
                "project_allowlist": sorted(bot["legacy_chat_projects"]),
                "domain_allowlist": raw["expertise"]["domain_ids"][:80],
            },
            "memory_policy": {
                "read_scope_refs": raw["memory_policy"]["read"][:80],
                "write_scope_refs": raw["memory_policy"]["write"][:80],
            },
            "behavior": {
                "proactive_mode": "user_requested"
                if raw["behavior"]["proactivity"] in ("on_request", "user_requested")
                else "disabled",
                "clarify_when_ambiguous": raw["behavior"]["clarify_when_ambiguous"],
            },
        }
    )
    return with_dsh_model(profile)


def from_v2(raw, original=None):
    data = raw.copy()
    if "role_card" not in data:
        role = data.pop("role")
        persona = data.pop("persona", {})
        output = role.get("output_preferences", {})
        fields = {
            **role,
            **persona,
            "output_format": output.get("format", "markdown"),
            "report_structure": output.get("report_structure", []),
            "emoji_policy": persona.get("emoji_policy", "minimal"),
        }
        data.update(
            documents(data.pop("identity"), fields, (original or {}).get("expertise"))
        )
    context = data.get("context", {})
    if "context_sections" in context:
        data["context"] = {
            **context,
            "context_sections": [
                section
                for section in context["context_sections"]
                if section not in ("role", "persona")
            ],
        }
    if "timeout_seconds" in data.get("model", {}):
        data["model"] = {
            k: v for k, v in data["model"].items() if k != "timeout_seconds"
        }
    return BotProfile.model_validate(data)


def checked(profile):
    value = profile.model_dump(mode="json")
    if errors := schema_issues(value):
        raise ValueError(f"历史 Profile 校验失败，字段 {errors[0]['path']}")
    return value


def backfill(conn):
    bots = {
        b["id"]: b
        for b in conn.execute("SELECT id,slug,legacy_chat_projects FROM bots")
    }
    originals = {}
    for v in conn.execute("SELECT * FROM bot_profile_versions"):
        raw = v["profile"]
        v1 = v["profile_schema_version"] == 1
        originals[v["id"]] = raw if v1 else v["legacy_profile"]
        profile = (
            from_v1(bots[v["bot_id"]], raw) if v1 else from_v2(raw, v["legacy_profile"])
        )
        canonical = checked(profile)
        if canonical != raw:
            conn.execute(
                "INSERT INTO historical_profile_cards VALUES (%s,%s)",
                (v["id"], Jsonb(canonical)),
            )

    for d in conn.execute("SELECT *,to_jsonb(d) AS original FROM profile_drafts d"):
        canonical = checked(
            from_v2(d["profile"], originals.get(d["base_published_version_id"]))
        )
        if canonical != d["profile"]:
            conn.execute(
                "INSERT INTO profile_migration_originals VALUES ('draft',%s,%s)",
                (d["bot_id"], Jsonb(d["original"])),
            )
            conn.execute(
                "UPDATE profile_drafts SET profile=%s WHERE bot_id=%s",
                (Jsonb(canonical), d["bot_id"]),
            )

    for job in conn.execute(
        "SELECT *,to_jsonb(t) AS original FROM profile_sandbox_tests t WHERE status IN ('queued','running')"
    ):
        canonical = checked(from_v2(job["profile"]))
        if canonical != job["profile"]:
            conn.execute(
                "INSERT INTO profile_migration_originals VALUES ('sandbox',%s,%s)",
                (job["id"], Jsonb(job["original"])),
            )
            conn.execute(
                "UPDATE profile_sandbox_tests SET profile=%s WHERE id=%s",
                (Jsonb(canonical), job["id"]),
            )

    for receipt in conn.execute(
        "SELECT key,response FROM command_receipts WHERE response ? 'profile' AND response->'profile'->>'schema_version'='2'"
    ):
        body = receipt["response"]
        base = body.get("base_published_version_id") or body.get("id")
        original = originals.get(UUID(base)) if base else None
        canonical = checked(from_v2(body["profile"], original))
        if canonical != body["profile"]:
            conn.execute(
                "INSERT INTO historical_profile_receipts VALUES (%s,%s)",
                (receipt["key"], Jsonb({**body, "profile": canonical})),
            )

    conn.execute("""ALTER TABLE bot_profile_versions ADD CONSTRAINT published_profile_cards
                    CHECK (profile_schema_version=2 AND profile ?& ARRAY['role_card','behavior_norms']
                           AND NOT profile ?| ARRAY['identity','role','persona']) NOT VALID""")
    conn.execute("""ALTER TABLE profile_drafts ADD CONSTRAINT draft_profile_cards
                    CHECK (profile ?& ARRAY['role_card','behavior_norms'] AND NOT profile ?| ARRAY['identity','role','persona'])""")


def migrate(conn):
    conn.execute("SELECT pg_advisory_xact_lock(71303)")
    if conn.execute("SELECT 1 FROM pao_migrations WHERE version=100").fetchone():
        return
    conn.execute("SELECT pg_advisory_xact_lock(71305)")
    conn.execute(
        (
            (Path(__file__).with_name("a4_sql") / "api") / "100_profile_cards.sql"
        ).read_text()
    )
    conn.execute(
        "LOCK TABLE bot_profile_versions, profile_drafts, profile_sandbox_tests, command_receipts IN SHARE ROW EXCLUSIVE MODE"
    )
    backfill(conn)
    conn.execute("INSERT INTO pao_migrations(version) VALUES(100)")


if __name__ == "__main__":
    with db.transaction() as connection:
        migrate(connection)
