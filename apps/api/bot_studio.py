"""Bot registry and Profile publication for the single Owner."""

import re
from datetime import datetime
from itertools import zip_longest
from typing import Annotated, Literal
from uuid import UUID, uuid5

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, StrictBool, model_validator

from . import chat_registry, core, db, dsh_agent, profile_avatars, profile_instructions
from . import models as m
from .profile_schema import (
    SERVICE_BOTS,
    BotProfile,
    KnowledgePolicy,
    MemoryPolicy,
    Model,
    Name,
    Permissions,
    Runtime,
    Slug,
    from_legacy,
    merge_split_profile,
    profile_for,
    read_saved_profile,
    schema_issues,
    set_role_lead,
    to_legacy,
    with_dsh_model,
)

# Preserve existing idempotency signatures for requests without confirmation.
DangerConfirmation = Annotated[
    StrictBool, Field(exclude_if=lambda confirmed: not confirmed)
]


def require_danger_confirmation(value, confirmed, previous=None):
    if (
        value.model.dsh_permission == dsh_agent.DANGER_PERMISSION
        and not confirmed
        and (
            previous is None
            or previous.model.dsh_permission != dsh_agent.DANGER_PERMISSION
        )
    ):
        raise HTTPException(
            409,
            "完全访问（danger-full-access）解除 DSH 文件沙箱限制，可能读取、修改或删除工作区外的本机文件。发布会同步到开放聊天，需要 Owner 二次确认。",
        )


class CreateBot(m.Input):
    slug: Slug
    profile: BotProfile | m.Profile
    change_reason: m.Text
    confirm_danger_full_access: DangerConfirmation = False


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
        """SELECT b.*,v.profile_schema_version,v.profile,v.legacy_profile,d.profile AS draft_profile,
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
            profile = profile_for(row, row)
        elif row["draft_profile"] is not None:
            profile = read_saved_profile(row["draft_profile"])
        public = {
            key: value
            for key, value in row.items()
            if key
            not in {
                "profile_schema_version",
                "profile",
                "legacy_profile",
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
        if "role_card" not in saved["profile"]:
            base_id = saved["base_published_version_id"]
            original = None
            if base_id:
                base = core.row(conn, "bot_profile_versions", base_id)
                original = (
                    base["profile"]
                    if base["profile_schema_version"] == 1
                    else base["legacy_profile"]
                )
            return {**saved, "profile": read_saved_profile(saved["profile"], original)}
        return saved
    version = current(conn, bot)
    if not version:
        raise HTTPException(404, "暂无配置草稿")
    return {
        "bot_id": bot["id"],
        "base_published_version_id": version["id"],
        "profile": profile_for(bot, version),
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
    value = with_dsh_model(value)
    inspect_content(value.model_dump(mode="json"))
    if value.identity.slug != slug:
        raise HTTPException(422, "Profile slug 须与成员标识一致")
    bot = conn.execute(
        """INSERT INTO bots(slug,display_name,description,lifecycle)
           VALUES(%s,%s,%s,'draft') ON CONFLICT(slug) DO NOTHING RETURNING *""",
        (slug, value.identity.display_name, value.identity.description),
    ).fetchone()
    if not bot:
        raise HTTPException(409, "成员标识已存在")
    # Creation establishes identity only. Project grants require a separate publication decision.
    value.permissions = Permissions()
    value.tools = []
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
    if isinstance(value, m.Profile):
        value = from_legacy(body.slug, value.model_dump(mode="json"))
    elif not value._legacy_prompt_sections and value.identity.avatar_asset_id:
        raise HTTPException(422, "请先创建成员，再上传头像")
    require_danger_confirmation(value, body.confirm_danger_full_access)
    return create(conn, body.slug, value, body.change_reason)


def duplicate(conn, bot, body):
    version = current(conn, bot)
    value = (
        profile_for(bot, version)
        if version
        else BotProfile.model_validate(draft(conn, bot)["profile"])
    ).model_copy(deep=True)
    value.identity.slug = body.slug
    value.identity.display_name = body.display_name
    value.identity.avatar_asset_id = None
    value.appearance.avatar_asset_id = None
    value.model = Model()
    value.runtime = Runtime()
    value.memory_policy = MemoryPolicy()
    value.knowledge_policy = KnowledgePolicy()
    value.skill_refs = []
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
        profile = profile_for(bot, published)
        errors, _ = validate(conn, bot, profile, 0)
        if errors["errors"]:
            raise HTTPException(422, errors["errors"])
    changed = conn.execute(
        "UPDATE bots SET lifecycle=%s,updated_at=now() WHERE id=%s RETURNING *",
        (body.lifecycle, bot["id"]),
    ).fetchone()
    if body.lifecycle == "active":
        activate_workspace(conn, changed, published, profile)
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


def activate_workspace(conn, bot, version, profile):
    from . import managed_workspaces

    managed_workspaces.reconcile(conn, bot["id"])
    if default_conversation_id(conn, bot["id"]) is None:
        core.new_conversation(
            conn,
            bot,
            version,
            profile,
            ident=uuid5(bot["id"], f"default-conversation:{db.OWNER}"),
            title=f"与 {bot['display_name']} 聊天",
            project=None,
            is_default=True,
        )


def provision_default_conversation(chat_id):
    with db.command() as conn:
        chat = core.conversation(conn, chat_id, lock=True)
        if (
            not chat["is_default"]
            or chat["agent_state"] != "provisioning"
            or chat["status"] != "open"
        ):
            return
        bot = core.row(conn, "bots", chat["bot_id"])
        if bot["lifecycle"] != "active":
            return
        version = lookup_version(conn, bot, chat["profile_version_id"])
        core.provision_conversation(conn, chat, bot, version, profile_for(bot, version))


class EditMetadata(m.Input):
    expected_revision: int = Field(ge=0)
    display_name: Name | None = None
    description: str | None = Field(default=None, max_length=160)


class DraftRevision(m.Input):
    expected_revision: int = Field(ge=0)


class SaveDraft(DraftRevision):
    profile: BotProfile
    confirm_danger_full_access: DangerConfirmation = False


def profile_receipt_body(body: CreateBot | SaveDraft):
    profile = body.profile
    if not isinstance(profile, BotProfile) or not profile._legacy_prompt_sections:
        return body
    # Receipts from before the role card use the normalized split request shape.
    payload = body.model_dump(mode="json")
    fields = payload["profile"]
    fields["identity"] = fields.pop("role_card")["identity"]
    fields.pop("behavior_norms")
    fields.update(profile._legacy_prompt_sections)
    return payload


class Publish(DraftRevision):
    change_reason: m.Text
    confirm_project_grants: bool = False
    confirm_danger_full_access: DangerConfirmation = False


class SandboxRequest(DraftRevision):
    text: m.Text = Field(max_length=4000)
    project_id: m.Project | None = None
    attachment_ids: list[UUID] = Field(default_factory=list, max_length=10)
    confirm_danger_full_access: DangerConfirmation = False


class SandboxResult(BaseModel):
    id: UUID
    bot_id: UUID
    draft_revision: int
    model_profile_id: str | None
    runtime_profile_id: str
    status: str
    result: str | None
    context_preview: list[str] | None = None
    created_at: datetime
    completed_at: datetime | None

    @model_validator(mode="before")
    @classmethod
    def native_model(cls, row):
        if (
            isinstance(row, dict)
            and row.get("runtime_profile_id") == dsh_agent.RUNTIME
            and row.get("runtime_snapshot")
        ):
            return {
                **row,
                "model_profile_id": row["runtime_snapshot"]["model_profile_id"],
            }
        return row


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


def save_draft(conn, bot, expected, value, *, confirm_danger_full_access=False):
    from apps.extensions.assets import inspect_content

    editable(bot)
    saved = check_revision(conn, bot, expected)
    previous = BotProfile.model_validate(saved["profile"])
    require_danger_confirmation(value, confirm_danger_full_access, previous)
    if value.identity.slug != bot["slug"]:
        raise HTTPException(422, "成员创建后不可修改稳定标识")
    if value._legacy_prompt_sections:
        merge_split_profile(value, **value._legacy_prompt_sections, previous=previous)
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
    value = with_dsh_model(value)
    serialized = value.model_dump(mode="json")
    inspect_content(serialized)
    if issues := schema_issues(serialized):
        raise HTTPException(422, issues)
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


def metadata(conn, bot, body):
    saved = check_revision(conn, bot, body.expected_revision)
    value = BotProfile.model_validate(saved["profile"])
    if body.display_name is not None:
        value.identity.display_name = body.display_name
    if body.description is not None:
        set_role_lead(value, body.description)
    return save_draft(conn, bot, body.expected_revision, value)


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
        set(profile_for(bot, published).permissions.project_allowlist)
        if published
        else set()
    )
    selected = set(value.permissions.project_allowlist)
    return selected - current_projects, (previous - selected) & current_projects


def validate(conn, bot, value, revision):
    route, route_errors = chat_registry.inspect_route(
        conn, value, defer_unavailable=True
    )
    errors = schema_issues(value.model_dump(mode="json"))
    errors.extend({"path": field, "message": msg} for field, msg in route_errors)
    warnings = []

    def issue(path, message, *, warning=False):
        (warnings if warning else errors).append({"path": path, "message": message})

    mode = value.runtime.response_mode
    service = SERVICE_BOTS.get(bot["id"])
    if mode != "model_runtime" and (
        not service
        or (
            mode == "hybrid"
            and service
            not in ("personal-assistant", "dolphin-investigator", "dolphin-reporter")
        )
    ):
        issue("runtime.response_mode", "该 Bot 没有已注册的固定业务服务")
    if not route and mode == "model_runtime" and not route_errors:
        issue(
            "runtime.runtime_profile_id",
            "DSH 模型暂不可用，可在连接恢复后继续聊天",
            warning=True,
        )
    if not route and mode == "hybrid" and not route_errors:
        issue(
            "runtime.runtime_profile_id",
            "DSH 默认模型未就绪，当前可使用该成员的内置服务",
            warning=True,
        )
    if value.context.include_images and not value.model.vision_enabled:
        issue("context.include_images", "需要在模型分区启用视觉")
    if value.model.vision_enabled and not value.context.include_images:
        issue("context.include_images", "启用视觉时须允许包含图片")
    sections = value.context.context_sections
    if len(set(sections)) != len(sections):
        issue("context.context_sections", "上下文分区不能重复")
    if "current_user_message" not in sections:
        issue("context.context_sections", "上下文必须包含当前用户消息")
    for path, text in (
        ("context.system_instruction", value.context.system_instruction),
        ("advanced.custom_prompt_appendix", value.advanced.custom_prompt_appendix),
    ):
        if any(
            name.strip() not in {"bot_name", "project_id", "language"}
            for name in re.findall(r"\{\{([^{}]*)\}\}", text)
        ):
            issue(path, "变量只支持 bot_name、project_id、language")
    if (
        value.context.compression_enabled
        or value.context.history_strategy == "summary_plus_recent"
    ):
        issue(
            "context.history_strategy",
            "本阶段按保留消息与预算裁剪；自动摘要与压缩未接入",
            warning=True,
        )
    permissions = value.permissions
    for name in set(permissions.action_allowlist) & set(permissions.action_denylist):
        issue("permissions.action_allowlist", f"动作 {name} 同时允许和禁止，禁止优先")
    for index, project in enumerate(permissions.project_allowlist):
        try:
            db.authorize_project(conn, project)
        except HTTPException:
            issue(f"permissions.project_allowlist.{index}", "Owner 未获该项目授权")
    if any(
        p not in {"project.read", "chat.respond"} for p in permissions.action_allowlist
    ):
        issue(
            "permissions.action_allowlist", "聊天支持 chat.respond 和 project.read 授权"
        )
    if (
        permissions.file_access_policy != "none"
        or permissions.network_policy_ref
        or permissions.risk_policy_ref
        or permissions.approval_rules
    ):
        issue(
            "permissions.file_access_policy",
            "文件、网络、风险和审批策略仅保存配置",
            warning=True,
        )
    if value.runtime.tool_gateway_profile_id not in (None, "builtin.context"):
        issue("runtime.tool_gateway_profile_id", "请选择已登记的上下文工具网关")
    tool_ids = set()
    for index, tool in enumerate(value.tools):
        if tool.tool_id != "project.context" or tool.tool_id in tool_ids:
            issue(f"tools.{index}.tool_id", "工具未登记或重复")
        tool_ids.add(tool.tool_id)
        if tool.config_ref:
            issue(f"tools.{index}.config_ref", "项目上下文工具直接使用本表单的参数")
        if tool.enabled and (
            tool.tool_id not in permissions.tool_grants
            or "project.read" not in permissions.action_allowlist
            or "project.read" in permissions.action_denylist
            or "read" in permissions.action_denylist
        ):
            issue(
                f"tools.{index}.enabled",
                "启用工具需要对应 Grant 和 project.read，禁止规则优先",
            )
    if set(permissions.tool_grants) - {"project.context"}:
        issue("permissions.tool_grants", "包含未登记的工具")
    knowledge = value.knowledge_policy
    for index, ref in enumerate(knowledge.knowledge_scope_refs):
        if ref not in {f"project:{p}" for p in permissions.project_allowlist}:
            issue(
                f"knowledge_policy.knowledge_scope_refs.{index}",
                "该知识范围未绑定已配置项目",
                warning=knowledge.keep_unconnected_refs,
            )
    for index, skill in enumerate(value.skill_refs):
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
                f"skill_refs.{index}.version_id",
                "Skill 或版本在已配置项目范围内不可用",
                warning=knowledge.keep_unconnected_refs,
            )
    if (
        value.memory_policy.enabled
        or value.skill_refs
        or knowledge.knowledge_scope_refs
    ):
        issue(
            "memory_policy", "记忆、知识和 Skill 引用未注入 Phase 1 聊天", warning=True
        )
    if value.notifications.events or value.notifications.quiet_hours:
        issue("notifications", "当前保存通知偏好，事件投递未接入", warning=True)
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
    if value.appearance.avatar_asset_id:
        issue(
            "appearance.avatar_asset_id",
            "头像资产引用仅保存，当前使用主题头像",
            warning=True,
        )
    return {
        "revision": revision,
        "status": "rejected" if errors else "valid",
        "errors": errors,
        "warnings": warnings,
    }, route


def append_version(
    conn, bot, value, reason, *, legacy=None, restored=None, confirm_danger=False
):
    value.role_card.sync_identity()
    version = conn.execute(
        """INSERT INTO bot_profile_versions(bot_id,version_number,profile_schema_version,profile,
                    legacy_profile,change_reason,created_by,restored_from_id)
           SELECT %s, COALESCE(max(version_number),0)+1,2,%s,%s,%s,%s,%s
           FROM bot_profile_versions WHERE bot_id=%s RETURNING *""",
        (
            bot["id"],
            Jsonb(value.model_dump(mode="json")),
            Jsonb(legacy) if legacy else None,
            reason,
            db.OWNER,
            restored,
            bot["id"],
        ),
    ).fetchone()
    profile_instructions.published(bot, version)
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
        activate_workspace(conn, changed, version, value)
    db.emit(
        conn,
        "bot.profile.updated",
        "bot",
        bot["id"],
        payload={
            "profile_version_id": version["id"],
            "restored_from_id": restored,
            **({"confirm_danger_full_access": True} if confirm_danger else {}),
        },
    )
    return version


def version_view(bot, version, *, current_id=None, default_conversation_id=None):
    return {
        **version,
        "default_conversation_id": default_conversation_id,
        "profile": profile_for(bot, version),
        "status": "published"
        if version["id"] == (current_id or bot["current_profile_version_id"])
        else "superseded",
    }


def lookup_version(conn, bot, ident):
    version = core.row(conn, "bot_profile_versions", ident)
    if version["bot_id"] != bot["id"]:
        raise HTTPException(404, "此成员没有该版本")
    return version


def confirm_publication(conn, bot, body, restore_id=None):
    editable(bot)
    saved = check_revision(conn, bot, body.expected_revision)
    if not saved["dirty"] and not restore_id:
        raise HTTPException(409, "暂无待发布的草稿改动")
    previous = current(conn, bot)
    restored = lookup_version(conn, bot, restore_id) if restore_id else None
    value = with_dsh_model(
        profile_for(bot, restored)
        if restored
        else BotProfile.model_validate(saved["profile"])
    )
    require_danger_confirmation(value, body.confirm_danger_full_access)
    validation, _ = validate(conn, bot, value, body.expected_revision)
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
    source = restored or previous
    old_json = (
        (
            source["legacy_profile"]
            if source["profile_schema_version"] == 2
            else source["profile"]
        )
        if source
        else None
    )
    version = append_version(
        conn,
        bot,
        value,
        body.change_reason,
        legacy=old_json,
        restored=restore_id,
        confirm_danger=value.model.dsh_permission == dsh_agent.DANGER_PERMISSION,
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


def legacy_write(conn, bot, expected_version, reason, *, value=None, restore_id=None):
    editable(bot)
    previous = current(conn, bot)
    if not previous or previous["version_number"] != expected_version:
        raise HTTPException(409, "Profile 版本已变更")
    saved = draft(conn, bot)
    if saved["dirty"]:
        raise HTTPException(409, "有独立草稿正在编辑，请使用 Bot Studio 发布")
    legacy_data = None
    if restore_id:
        version = lookup_version(conn, bot, restore_id)
        value = with_dsh_model(profile_for(bot, version))
        require_danger_confirmation(value, False, profile_for(bot, previous))
        legacy_data = to_legacy(bot, version)
    else:
        legacy_data = value.model_dump(mode="json")
        for project in value.expertise.project_ids:
            db.authorize_project(conn, project, bot["id"])
        value = from_legacy(
            bot["slug"],
            legacy_data,
            base=profile_for(bot, previous),
            prior=to_legacy(bot, previous),
        )
    from apps.extensions.assets import inspect_content

    inspect_content(legacy_data)
    validation, _ = validate(conn, bot, value, saved["revision"])
    if validation["errors"]:
        raise HTTPException(422, validation["errors"])
    if restore_id and any(project_changes(conn, bot, value)):
        raise HTTPException(409, "回滚涉及项目授权变更，请在 Bot Studio 确认")
    result = append_version(
        conn, bot, value, reason, legacy=legacy_data, restored=restore_id
    )
    put_draft(conn, bot["id"], result["id"], saved["revision"] + 1, value, dirty=False)
    return {**result, "profile": legacy_data}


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


def enqueue_sandbox(conn, bot, body):
    from apps.extensions.assets import inspect_content

    from . import bot_workspaces, chat_images

    editable(bot)
    saved = check_revision(conn, bot, body.expected_revision)
    value = BotProfile.model_validate(saved["profile"])
    if value.runtime.response_mode != "deterministic_service":
        require_danger_confirmation(value, body.confirm_danger_full_access)
    report, routes = validate(conn, bot, value, saved["revision"])
    if report["errors"]:
        raise HTTPException(422, report["errors"])
    service = value.runtime.response_mode == "deterministic_service"
    if not routes and not service:
        raise HTTPException(409, "该草稿没有可用于沙盒测试的模型连接")
    if (
        value.knowledge_policy.keep_unconnected_refs
        and any(
            issue["path"].startswith(("knowledge_policy.", "skill_refs."))
            for issue in report["warnings"]
        )
        and any(
            section in value.context.context_sections
            for section in ("knowledge", "skills")
        )
    ):
        raise HTTPException(
            422, "该测试引用了未接入的知识或 Skill，请移除这些上下文分区"
        )
    if body.project_id:
        db.authorize_project(conn, body.project_id, bot["id"])
        if body.project_id not in value.permissions.project_allowlist:
            raise HTTPException(403, "项目不在草稿授权范围")
    if service and not body.project_id:
        raise HTTPException(422, "固定业务服务沙盒需要选择已授权项目")
    if body.attachment_ids:
        if not body.project_id or not routes or not routes[0]["vision"]:
            raise HTTPException(422, "仅支持在视觉模型和明确项目范围下测试图片")
        if len(body.attachment_ids) != len(set(body.attachment_ids)):
            raise HTTPException(422, "沙盒图片引用不可重复")
        for image_id in body.attachment_ids:
            if chat_images.data_for(conn, image_id)["project_id"] != body.project_id:
                raise HTTPException(403, "图片须在沙盒选定的项目内")
    inspect_content(body.text)
    snapshot = (
        routes[0]
        if routes
        else {
            "runtime_profile_id": value.runtime.runtime_profile_id,
            "runtime_adapter_id": value.runtime.runtime_adapter_id,
        }
    )
    if snapshot["runtime_adapter_id"] == dsh_agent.ADAPTER:
        plan = bot_workspaces.prepare(
            conn, bot["id"], value, body.project_id, sandbox=True
        )
        snapshot = {
            **snapshot,
            "workspace_path": plan.path,
            "workspace_generation": plan.generation,
            "title": plan.session_title or dsh_agent.session_title(value, "沙盒测试"),
            "archive_after_run": plan.archive_after_run,
        }
    status, result = "queued", None
    if service:
        try:
            with conn.transaction(force_rollback=True):
                output = core.chat_reply(conn, bot, body.project_id, body.text)
            result = output["text"]
            if output.get("lookup", {}).get("status") == "unknown":
                result = "该项目内暂无已确认记录。沙盒结果保存在本次测试。"
            elif output.get("finding_id"):
                result = result.removesuffix("。").rsplit("。调查编号 ", 1)[0] + "。"
            status = "completed"
        except HTTPException as error:
            status, result = "failed", str(error.detail)
    return conn.execute(
        """INSERT INTO profile_sandbox_tests(bot_id,draft_revision,model_profile_id,runtime_profile_id,
                    profile,runtime_snapshot,input_text,project_id,attachment_ids,status,result,completed_at)
           VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,CASE WHEN %s='queued' THEN NULL ELSE now() END) RETURNING *""",
        (
            bot["id"],
            saved["revision"],
            None
            if snapshot["runtime_profile_id"] == dsh_agent.RUNTIME
            else snapshot.get("model_profile_id"),
            snapshot["runtime_profile_id"],
            Jsonb(value.model_dump(mode="json")),
            Jsonb(snapshot),
            body.text,
            body.project_id,
            body.attachment_ids,
            status,
            result,
            status,
        ),
    ).fetchone()


def upgrade_service_seed(conn, slug, reason):
    """Publish a hybrid version for a built-in service that still uses the legacy profile."""
    bot = conn.execute(
        "SELECT * FROM bots WHERE slug=%s FOR UPDATE", (slug,)
    ).fetchone()
    if not bot or SERVICE_BOTS.get(bot["id"]) != slug or bot["lifecycle"] != "active":
        return
    old = current(conn, bot)
    if not old or old["profile_schema_version"] != 1 or old["version_number"] != 1:
        return
    profile = profile_for(bot, old)
    profile.runtime.response_mode = "hybrid"
    profile = with_dsh_model(profile)
    new = append_version(conn, bot, profile, reason, legacy=old["profile"])
    conn.execute(
        """UPDATE profile_drafts SET base_published_version_id=%s,profile=%s,
                  revision=revision+1,updated_at=now()
           WHERE bot_id=%s AND NOT dirty AND base_published_version_id=%s""",
        (new["id"], Jsonb(profile.model_dump(mode="json")), bot["id"], old["id"]),
    )
    return bot, old, new


def upgrade_reporter_chat(conn):
    from . import agent_sessions

    upgraded = upgrade_service_seed(
        conn, "dolphin-reporter", "报表成员的普通对话使用 DSH，报表命令查询项目数据"
    )
    if not upgraded:
        return
    bot, old, new = upgraded
    # These native-enabled conversations only used the seed's fixed service. Allocate the
    # first model turn on demand. Preserve model history, explicit closes and custom profiles.
    chats = conn.execute(
        """SELECT c.* FROM conversations c
           WHERE c.bot_id=%s AND c.profile_version_id=%s AND c.status='open'
             AND (c.dsh_session_id IS NOT NULL OR c.agent_state IS NOT NULL)
             AND (c.agent_state IS NULL OR c.agent_state IN ('provisioning','ready','runtime_unavailable'))
             AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.conversation_id=c.id AND m.sender_id=c.bot_id
                 AND (m.content->>'runtime'='dsh' OR lower(m.content->>'source') IN ('demo','local_model')))
             AND NOT EXISTS (SELECT 1 FROM chat_invocations i WHERE i.conversation_id=c.id
                 AND i.bot_id=c.bot_id AND i.status IN ('queued','running'))
             AND NOT EXISTS (SELECT 1 FROM agent_sessions s JOIN agent_invocations i ON i.agent_session_id=s.id
                 WHERE s.bot_id=c.bot_id AND s.conversation_id=c.id)
           FOR UPDATE""",
        (bot["id"], old["id"]),
    ).fetchall()
    for chat in chats:
        for row in conn.execute(
            "SELECT * FROM agent_sessions WHERE conversation_id=%s AND bot_id=%s AND closed_at IS NULL FOR UPDATE",
            (chat["id"], bot["id"]),
        ).fetchall():
            agent_sessions.close(conn, row)
        conn.execute(
            """UPDATE conversations SET profile_version_id=%s,agent_state='provisioning',
               dsh_workspace_id=NULL,dsh_session_id=NULL,dsh_selection=NULL WHERE id=%s""",
            (new["id"], chat["id"]),
        )
        db.emit(
            conn,
            "conversation.profile.upgraded",
            "conversation",
            chat["id"],
            project=chat["project_id"],
            payload={
                "previous_profile_version_id": old["id"],
                "profile_version_id": new["id"],
                "previous_native_session_id": chat["dsh_session_id"],
                "previous_native_workspace_id": chat["dsh_workspace_id"],
            },
        )
