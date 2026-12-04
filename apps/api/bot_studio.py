"""Bot registry and Profile publication for the single Owner."""

import re
from datetime import datetime
from itertools import zip_longest
from typing import Literal
from uuid import UUID, uuid5

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from . import chat_prompt, core, db, profile_avatars
from . import models as m
from .profile_schema import (
    PROFILE_SCHEMA_VERSION,
    BotProfile,
    KnowledgePolicy,
    MemoryPolicy,
    Name,
    Permissions,
    Slug,
    profile_for,
)


class CreateBot(m.Input):
    slug: Slug
    profile: BotProfile
    change_reason: m.Text


class CopyBot(m.Input):
    slug: Slug
    display_name: Name
    change_reason: m.Text


class DraftView(m.Input):
    bot_id: UUID
    base_published_version_id: UUID | None
    profile: BotProfile
    revision: int
    dirty: bool
    status: Literal["draft"] = "draft"
    updated_at: datetime


def current(conn, bot):
    version = bot["current_profile_version_id"]
    return core.row(conn, "bot_profile_versions", version) if version else None


def registry_metadata(profile):
    return {
        "display_name": profile.identity.display_name,
        "description": profile.identity.description,
        "tags": profile.identity.tags,
        "avatar_asset_id": profile.identity.avatar_asset_id,
    }


def registry(conn, bot_id=None, *, include_archived=False):
    rows = conn.execute(
        """SELECT b.*,v.profile,d.profile AS draft_profile,
                  c.id AS default_conversation_id
           FROM bots b
           LEFT JOIN bot_profile_versions v ON v.id=b.current_profile_version_id
           LEFT JOIN profile_drafts d ON d.bot_id=b.id
           LEFT JOIN conversations c ON c.bot_id=b.id AND c.owner_id=%s AND c.is_default
           WHERE (%s::uuid IS NULL OR b.id=%s) AND (%s OR b.lifecycle<>'archived')
           ORDER BY b.created_at,b.display_name""",
        (db.OWNER, bot_id, bot_id, include_archived),
    ).fetchall()
    bots = []
    for row in rows:
        profile = None
        if row["profile"] is not None:
            profile = profile_for(row)
        elif row["draft_profile"] is not None:
            profile = BotProfile.model_validate(row["draft_profile"])
        public = {
            key: value
            for key, value in row.items()
            if key
            not in {
                "profile",
                "draft_profile",
            }
        }
        if profile is not None:
            public.update(registry_metadata(profile))
        bots.append(public)
    return bots


def registry_bot(conn, bot_id):
    matches = registry(conn, bot_id, include_archived=True)
    if not matches:
        raise HTTPException(404, "资源不存在")
    return matches[0]


def draft(conn, bot):
    saved = conn.execute(
        "SELECT * FROM profile_drafts WHERE bot_id=%s", (bot["id"],)
    ).fetchone()
    if saved:
        return saved
    version = current(conn, bot)
    if not version:
        raise HTTPException(404, "暂无配置草稿")
    return {
        "bot_id": bot["id"],
        "base_published_version_id": version["id"],
        "profile": profile_for(version),
        "revision": 0,
        "dirty": False,
        "updated_at": version["created_at"],
    }


def editable(bot):
    if bot["lifecycle"] in ("retired", "archived"):
        raise HTTPException(409, "退役或归档成员的历史只读")


def put_draft(conn, bot_id, base, revision, value, *, dirty=True):
    value.role_card.sync_identity()
    return conn.execute(
        """INSERT INTO profile_drafts(bot_id,base_published_version_id,revision,profile,dirty)
           VALUES(%s,%s,%s,%s,%s) ON CONFLICT(bot_id) DO UPDATE
           SET base_published_version_id=excluded.base_published_version_id,
           revision=excluded.revision,profile=excluded.profile,dirty=excluded.dirty,updated_at=now()
           RETURNING *""",
        (bot_id, base, revision, Jsonb(value.model_dump(mode="json")), dirty),
    ).fetchone()


def create(conn, slug, value, reason, source=None):
    from apps.extensions.assets import inspect_content

    from . import managed_workspaces

    value.role_card.sync_identity()
    inspect_content(value.model_dump(mode="json"))
    bot = conn.execute(
        """INSERT INTO bots(slug,display_name,description,lifecycle)
           VALUES(%s,%s,%s,'draft') ON CONFLICT(slug) DO NOTHING RETURNING *""",
        (slug, value.identity.display_name, value.identity.description),
    ).fetchone()
    if not bot:
        raise HTTPException(409, "成员标识已存在")
    # Creation establishes identity only. Project grants require a separate publication decision.
    value.organization_permissions = Permissions()
    put_draft(conn, bot["id"], None, 1, value)
    managed_workspaces.reconcile(conn, bot["id"])
    db.emit(
        conn,
        "bot.created",
        "bot",
        bot["id"],
        payload={"reason": reason, "copied_from": source},
    )
    return {**bot, **registry_metadata(value)}


def new_bot(conn, body):
    value = body.profile
    if value.identity.avatar_asset_id:
        raise HTTPException(422, "请先创建成员，再上传头像")
    return create(conn, body.slug, value, body.change_reason)


def duplicate(conn, bot, body):
    version = current(conn, bot)
    value = (
        profile_for(version)
        if version
        else BotProfile.model_validate(draft(conn, bot)["profile"])
    ).model_copy(deep=True)
    value.identity.display_name = body.display_name
    value.identity.avatar_asset_id = None
    value.organization_context.response_mode = "model_runtime"
    value.memory_policy = MemoryPolicy()
    value.organization_context.knowledge_policy = KnowledgePolicy()
    value.organization_context.skill_refs = []
    return create(conn, body.slug, value, body.change_reason, source=bot["id"])


def change_lifecycle(conn, bot, body):
    allowed = {
        "draft": ("configured", "archived"),
        "configured": ("active", "retired", "archived"),
        "active": ("paused", "retired", "archived"),
        "paused": ("active", "retired", "archived"),
        "retired": ("archived",),
        "archived": (),
    }
    if body.lifecycle not in allowed[bot["lifecycle"]]:
        raise HTTPException(409, "成员状态转换无效")
    if body.lifecycle in ("configured", "active"):
        published = current(conn, bot)
        if not published:
            raise HTTPException(409, "需要先发布有效的 Bot Profile")
        profile = profile_for(published)
        errors = validate(conn, bot, profile, 0)
        if errors["errors"]:
            raise HTTPException(422, errors["errors"])
    changed = conn.execute(
        "UPDATE bots SET lifecycle=%s,updated_at=now() WHERE id=%s RETURNING *",
        (body.lifecycle, bot["id"]),
    ).fetchone()
    if body.lifecycle == "active":
        activate_workspace(conn, changed, published)
    db.emit(
        conn,
        "bot.lifecycle.updated",
        "bot",
        bot["id"],
        payload={
            **body.model_dump(),
            "from": bot["lifecycle"],
        },
    )
    return registry_bot(conn, changed["id"])


def default_conversation_id(conn, bot_id):
    row = conn.execute(
        "SELECT id FROM conversations WHERE owner_id=%s AND bot_id=%s AND is_default",
        (db.OWNER, bot_id),
    ).fetchone()
    return row["id"] if row else None


def activate_workspace(conn, bot, version):
    from . import managed_workspaces

    managed_workspaces.reconcile(conn, bot["id"])
    if default_conversation_id(conn, bot["id"]) is None:
        core.new_conversation(
            conn,
            bot,
            version,
            ident=uuid5(bot["id"], f"default-conversation:{db.OWNER}"),
            title=f"与 {bot['display_name']} 聊天",
            project=None,
            is_default=True,
        )


class DraftRevision(m.Input):
    expected_revision: int = Field(ge=0)


class SaveDraft(DraftRevision):
    profile: BotProfile


class Publish(DraftRevision):
    change_reason: m.Text
    confirm_project_grants: bool = False


class Issue(m.Input):
    path: str
    message: str


class Validation(m.Input):
    revision: int
    status: Literal["valid", "rejected"]
    errors: list[Issue]
    warnings: list[Issue]


class VersionView(BaseModel):
    id: UUID
    bot_id: UUID
    version_number: int
    profile: BotProfile
    status: Literal["published", "superseded"]
    profile_schema_version: int
    restored_from_id: UUID | None
    change_reason: str
    created_by: UUID
    created_at: datetime
    default_conversation_id: UUID | None = None


class Difference(m.Input):
    path: str
    before: object
    after: object


def check_revision(conn, bot, expected):
    saved = draft(conn, bot)
    if (
        expected != saved["revision"]
        or saved["base_published_version_id"] != bot["current_profile_version_id"]
    ):
        raise HTTPException(409, "草稿或发布版本已更新，请重新读取")
    return saved


def save_draft(conn, bot, expected, value):
    from apps.extensions.assets import inspect_content

    editable(bot)
    saved = check_revision(conn, bot, expected)
    previous = BotProfile.model_validate(saved["profile"])
    value.role_card.sync_identity()
    avatar = value.identity.avatar_asset_id
    if (
        avatar
        and (
            profile_avatars.managed(avatar)
            or avatar != previous.identity.avatar_asset_id
        )
        and not profile_avatars.present(bot["id"], avatar)
    ):
        raise HTTPException(
            422,
            [{"path": profile_avatars.FIELD, "message": "请选择此成员上传的头像"}],
        )
    serialized = value.model_dump(mode="json")
    inspect_content(serialized)
    if (
        bot["lifecycle"] == "draft"
        and bot["current_profile_version_id"] is None
        and (
            value.identity.display_name != bot["display_name"]
            or value.identity.description != bot["description"]
        )
    ):
        conn.execute(
            "UPDATE bots SET display_name=%s,description=%s,updated_at=now() WHERE id=%s",
            (value.identity.display_name, value.identity.description, bot["id"]),
        )
    return put_draft(
        conn, bot["id"], saved["base_published_version_id"], expected + 1, value
    )


def project_changes(conn, bot, value):
    current_projects = {
        row["project_id"]
        for row in conn.execute(
            "SELECT project_id FROM current_bot_memberships WHERE bot_id=%s",
            (bot["id"],),
        )
    }
    published = current(conn, bot)
    previous = (
        set(profile_for(published).organization_permissions.project_allowlist)
        if published
        else set()
    )
    selected = set(value.organization_permissions.project_allowlist)
    return selected - current_projects, (previous - selected) & current_projects


def validate(conn, bot, value, revision):
    errors = []
    warnings = []

    def issue(path, message, *, warning=False):
        (warnings if warning else errors).append({"path": path, "message": message})

    sections = value.organization_context.context_sections
    if len(set(sections)) != len(sections):
        issue("organization_context.context_sections", "上下文分区不能重复")
    for path, text in (
        (
            "organization_context.system_instruction",
            value.organization_context.system_instruction,
        ),
        (
            "organization_context.custom_prompt_appendix",
            value.organization_context.custom_prompt_appendix,
        ),
    ):
        if any(
            name.strip() not in {"bot_name", "project_id", "language"}
            for name in re.findall(r"\{\{([^{}]*)\}\}", text)
        ):
            issue(path, "变量只支持 bot_name、project_id、language")
    if (
        value.organization_context.compression_enabled
        or value.organization_context.history_strategy == "summary_plus_recent"
    ):
        issue(
            "organization_context.history_strategy",
            "本阶段按保留消息与预算裁剪；自动摘要与压缩未接入",
            warning=True,
        )
    permissions = value.organization_permissions
    for name in set(permissions.action_allowlist) & set(permissions.action_denylist):
        issue(
            "organization_permissions.action_allowlist",
            f"动作 {name} 同时允许和禁止，禁止优先",
        )
    for index, project in enumerate(permissions.project_allowlist):
        try:
            db.authorize_project(conn, project)
        except HTTPException:
            issue(
                f"organization_permissions.project_allowlist.{index}",
                "Owner 未获该项目授权",
            )
    if any(
        p not in {"project.read", "chat.respond"} for p in permissions.action_allowlist
    ):
        issue(
            "organization_permissions.action_allowlist",
            "聊天支持 chat.respond 和 project.read 授权",
        )
    if permissions.network_policy_ref or permissions.risk_policy_ref:
        issue("organization_permissions", "当前仅保存网络和风险策略引用", warning=True)
    tool_ids = set()
    for index, tool in enumerate(value.organization_permissions.tools):
        if tool.tool_id != "project.context" or tool.tool_id in tool_ids:
            issue(f"organization_permissions.tools.{index}.tool_id", "工具未登记或重复")
        tool_ids.add(tool.tool_id)
        if tool.config_ref:
            issue(
                f"organization_permissions.tools.{index}.config_ref",
                "项目上下文工具直接使用本表单的参数",
            )
        if tool.enabled and (
            tool.tool_id not in permissions.tool_grants
            or "project.read" not in permissions.action_allowlist
            or "project.read" in permissions.action_denylist
            or "read" in permissions.action_denylist
        ):
            issue(
                f"organization_permissions.tools.{index}.enabled",
                "启用工具需要对应 Grant 和 project.read，禁止规则优先",
            )
    if set(permissions.tool_grants) - {"project.context"}:
        issue("organization_permissions.tool_grants", "包含未登记的工具")
    knowledge = value.organization_context.knowledge_policy
    for index, ref in enumerate(knowledge.knowledge_scope_refs):
        if ref not in {f"project:{p}" for p in permissions.project_allowlist}:
            issue(
                f"organization_context.knowledge_policy.knowledge_scope_refs.{index}",
                "该知识范围未绑定已配置项目",
                warning=knowledge.keep_unconnected_refs,
            )
    for index, skill in enumerate(value.organization_context.skill_refs):
        try:
            ident, version = UUID(skill.skill_id), UUID(skill.version_id)
            found = conn.execute(
                """SELECT a.project_id FROM org_assets a JOIN asset_versions v ON v.asset_id=a.id
                   WHERE a.id=%s AND v.id=%s AND a.kind='skill'""",
                (ident, version),
            ).fetchone()
        except ValueError:
            found = None
        if not found or found["project_id"] not in permissions.project_allowlist:
            issue(
                f"organization_context.skill_refs.{index}.version_id",
                "Skill 或版本在已配置项目范围内不可用",
                warning=knowledge.keep_unconnected_refs,
            )
    if (
        value.memory_policy.enabled
        or value.organization_context.skill_refs
        or knowledge.knowledge_scope_refs
    ):
        issue(
            "memory_policy", "记忆、知识和 Skill 引用未注入 Phase 1 聊天", warning=True
        )
    if (
        value.organization_context.notifications.events
        or value.organization_context.notifications.quiet_hours
    ):
        issue(
            "organization_context.notifications",
            "当前保存通知偏好，事件投递未接入",
            warning=True,
        )
    avatar = value.identity.avatar_asset_id
    if avatar:
        if not profile_avatars.managed(avatar):
            issue(
                profile_avatars.FIELD,
                "历史头像引用无法读取，当前使用主题头像",
                warning=True,
            )
        elif not profile_avatars.present(bot["id"], avatar):
            issue(profile_avatars.FIELD, "头像不存在或文件校验失败")
    return {
        "revision": revision,
        "status": "rejected" if errors else "valid",
        "errors": errors,
        "warnings": warnings,
    }


def append_version(conn, bot, value, reason, *, restored=None):
    value.role_card.sync_identity()
    version = conn.execute(
        """INSERT INTO bot_profile_versions(bot_id,version_number,profile_schema_version,profile,
                    change_reason,created_by,restored_from_id,instruction_markdown)
           SELECT %s, COALESCE(max(version_number),0)+1,%s,%s,%s,%s,%s,%s
           FROM bot_profile_versions WHERE bot_id=%s AND NOT is_preview RETURNING *""",
        (
            bot["id"],
            PROFILE_SCHEMA_VERSION,
            Jsonb(value.model_dump(mode="json")),
            reason,
            db.OWNER,
            restored,
            chat_prompt.agents_markdown(value),
            bot["id"],
        ),
    ).fetchone()
    return activate_version(conn, bot, version, value)


def activate_version(conn, bot, version, value):
    changed = conn.execute(
        """UPDATE bots SET current_profile_version_id=%s,display_name=%s,description=%s,updated_at=now(),
           lifecycle=CASE WHEN lifecycle IN ('draft','configured') THEN 'active' ELSE lifecycle END WHERE id=%s
           RETURNING *""",
        (
            version["id"],
            value.identity.display_name,
            value.identity.description,
            bot["id"],
        ),
    ).fetchone()
    if changed["lifecycle"] == "active" and bot["lifecycle"] != "active":
        activate_workspace(conn, changed, version)
    db.emit(
        conn,
        "bot.profile.updated",
        "bot",
        bot["id"],
        payload={
            "profile_version_id": version["id"],
            "restored_from_id": version["restored_from_id"],
        },
    )
    return version


def version_view(bot, version, *, current_id=None, default_conversation_id=None):
    return {
        **version,
        "default_conversation_id": default_conversation_id,
        "profile": profile_for(version),
        "status": "published"
        if version["id"] == (current_id or bot["current_profile_version_id"])
        else "superseded",
    }


def lookup_version(conn, bot, ident):
    version = core.row(conn, "bot_profile_versions", ident)
    if version["bot_id"] != bot["id"] or version["is_preview"]:
        raise HTTPException(404, "此成员没有该版本")
    return version


def confirm_publication(conn, bot, body, restore_id=None):
    editable(bot)
    saved = check_revision(conn, bot, body.expected_revision)
    if not saved["dirty"] and not restore_id:
        raise HTTPException(409, "暂无待发布的草稿改动")
    restored = lookup_version(conn, bot, restore_id) if restore_id else None
    value = (
        profile_for(restored)
        if restored
        else BotProfile.model_validate(saved["profile"])
    )
    validation = validate(conn, bot, value, body.expected_revision)
    if validation["errors"]:
        raise HTTPException(422, validation["errors"])
    add, remove = project_changes(conn, bot, value)
    if (add or remove) and not body.confirm_project_grants:
        raise HTTPException(409, "发布涉及项目授权变更，需要明确确认")
    for project in sorted(add):
        db.authorize_project(conn, project)
        conn.execute(
            """INSERT INTO bot_memberships(bot_id,project_id,valid_from) VALUES(%s,%s,now())
               ON CONFLICT(bot_id,project_id) DO UPDATE SET valid_from=now(),valid_until=NULL""",
            (bot["id"], project),
        )
    for project in sorted(remove):
        conn.execute(
            "UPDATE bot_memberships SET valid_until=GREATEST(now(),valid_from+interval '1 microsecond') WHERE bot_id=%s AND project_id=%s",
            (bot["id"], project),
        )
    version = append_version(
        conn,
        bot,
        value,
        body.change_reason,
        restored=restore_id,
    )
    put_draft(
        conn, bot["id"], version["id"], body.expected_revision + 1, value, dirty=False
    )
    return version_view(
        bot,
        version,
        current_id=version["id"],
        default_conversation_id=default_conversation_id(conn, bot["id"]),
    )


def version_diff(conn, bot, left, right):
    a = profile_for(lookup_version(conn, bot, left))
    b = profile_for(lookup_version(conn, bot, right))
    derived = {"role_card": {"identity": {"description", "tags"}}}
    return diff(
        a.model_dump(mode="json", exclude=derived),
        b.model_dump(mode="json", exclude=derived),
    )


def diff(before, after, path=""):
    if before == after:
        return []
    if isinstance(before, dict) and isinstance(after, dict):
        return [
            item
            for key in sorted(before.keys() | after.keys())
            for item in diff(
                before.get(key), after.get(key), f"{path}.{key}" if path else key
            )
        ]
    if isinstance(before, list) and isinstance(after, list):
        return [
            item
            for index, (a, b) in enumerate(zip_longest(before, after))
            for item in diff(a, b, f"{path}.{index}")
        ]
    return [{"path": path, "before": before, "after": after}]
