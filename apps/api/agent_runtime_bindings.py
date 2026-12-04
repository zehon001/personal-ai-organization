"""Owner-managed Agent Runtime Bindings and immutable configuration versions."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import Field, model_validator

from . import db, dsh_agent, runtime_registry
from . import models as m
from .dependencies import Conn, RequiredKey

Purpose = Literal["chat", "task"]
Revision = Annotated[int, Field(strict=True, ge=0, le=2147483646)]
router = APIRouter(prefix="/bots/{bot_id}", tags=["运行绑定"])


class VersionSettings(m.Input):
    display_name: m.Short
    purposes: list[Purpose] = Field(min_length=1, max_length=2)
    allow_organization: bool
    project_ids: list[m.Project] = Field(max_length=80)
    change_reason: m.Short

    @model_validator(mode="after")
    def validate_scope(self):
        if len(set(self.purposes)) != len(self.purposes) or len(
            set(self.project_ids)
        ) != len(self.project_ids):
            raise ValueError("用途和项目不可重复")
        if self.allow_organization and "chat" not in self.purposes:
            raise ValueError("组织范围用于聊天")
        if not self.project_ids and (
            not self.allow_organization or "task" in self.purposes
        ):
            raise ValueError("请选择获授权的项目或组织聊天范围，任务需要项目")
        return self


class CreateBinding(VersionSettings):
    runtime_instance_id: UUID


class PublishVersion(VersionSettings):
    expected_revision: Revision


class SetPreferences(m.Input):
    default_binding_id: UUID | None
    backup_binding_id: UUID | None
    expected_revision: Revision

    @model_validator(mode="after")
    def validate_choices(self):
        if self.backup_binding_id and self.default_binding_id in (
            None,
            self.backup_binding_id,
        ):
            raise ValueError("备用绑定需要不同的默认绑定")
        return self


class BindingVersion(VersionSettings):
    id: UUID
    binding_id: UUID
    version_number: int
    configuration_source: str
    source_profile_version_id: UUID
    legacy_runtime_binding_id: UUID | None
    created_by: UUID
    created_at: datetime


class BindingView(m.Input):
    id: UUID
    bot_id: UUID
    runtime_instance_id: UUID
    enabled: bool
    version: BindingVersion


class BindingPreferences(m.Input):
    default_binding_id: UUID | None = None
    backup_binding_id: UUID | None = None
    revision: int = 0


class AllowedProject(m.Input):
    id: str
    title: str


class BindingDirectory(m.Input):
    bindings: list[BindingView]
    preferences: BindingPreferences
    projects: list[AllowedProject]
    editable: bool


BOT = """SELECT b.id, b.lifecycle, b.current_profile_version_id, v.profile,
                COALESCE(w.owner_id, v.created_by) AS owner_id, w.id AS workspace_binding_id,
                w.generation AS workspace_generation
         FROM bots b LEFT JOIN effective_profile_versions v ON v.id=b.current_profile_version_id
         LEFT JOIN bot_workspace_bindings w ON w.bot_id=b.id"""
BINDING = """SELECT b.id, b.bot_id, b.runtime_instance_id, b.enabled, to_jsonb(v) AS version
             FROM agent_runtime_bindings b JOIN agent_runtime_binding_versions v
               ON (v.binding_id,v.id)=(b.id,b.active_version_id)
             WHERE b.owner_id=%s AND b.bot_id=%s"""


def owned_bot(conn, bot_id):
    bot = conn.execute(
        BOT + " WHERE b.id=%s AND COALESCE(w.owner_id,v.created_by)=%s",
        (bot_id, db.OWNER),
    ).fetchone()
    if bot is None:
        raise HTTPException(404, "未找到可访问的成员")
    return bot


def editable(bot):
    return bool(bot["profile"]) and bot["lifecycle"] not in ("retired", "archived")


def require_editable(bot):
    if not editable(bot):
        raise HTTPException(409, "此成员需要已发布的 Profile 和可编辑状态")


def owner_projects(conn, bot):
    policy = (bot["profile"] or {}).get("permissions") or {}
    if "project.read" in policy.get("action_denylist", []):
        return []
    allowed = policy.get("project_allowlist", [])
    return conn.execute(
        """SELECT p.id, p.title FROM projects p
           JOIN current_owner_projects o ON o.project_id=p.id AND o.owner_id=%s
           JOIN current_bot_memberships b ON b.project_id=p.id AND b.bot_id=%s
           WHERE p.id=ANY(%s) ORDER BY p.title, p.id""",
        (db.OWNER, bot["id"], allowed),
    ).fetchall()


def authorize_scopes(conn, bot, settings):
    allowed = {project["id"] for project in owner_projects(conn, bot)}
    denied = (bot["profile"].get("permissions") or {}).get("action_denylist", [])
    if not allowed.issuperset(settings.project_ids) or (
        ("chat" in settings.purposes and "chat.respond" in denied)
        or ("task" in settings.purposes and "task.execute" in denied)
    ):
        raise HTTPException(403, "绑定包含未获授权的用途或项目")


def require_binding(conn, bot_id, binding_id):
    row = conn.execute(
        BINDING + " AND b.id=%s", (db.OWNER, bot_id, binding_id)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "未找到此成员的运行绑定")
    return binding_view(row)


def require_version(conn, bot_id, binding_id, version_id):
    row = conn.execute(
        """SELECT * FROM agent_runtime_binding_versions
           WHERE owner_id=%s AND bot_id=%s AND binding_id=%s AND id=%s""",
        (db.OWNER, bot_id, binding_id, version_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "未找到此成员的固定运行版本")
    return BindingVersion.model_validate(row, extra="ignore")


def binding_view(row):
    return BindingView.model_validate(row, extra="ignore")


def preferences(conn, bot_id):
    row = conn.execute(
        """SELECT default_binding_id, backup_binding_id, revision FROM bot_agent_runtime_preferences
           WHERE owner_id=%s AND bot_id=%s""",
        (db.OWNER, bot_id),
    ).fetchone()
    return BindingPreferences(**(row or {}))


def insert_version(
    conn,
    bot,
    binding_id,
    version_id,
    number,
    settings,
    *,
    configuration_source,
    legacy=None,
):
    conn.execute(
        """INSERT INTO agent_runtime_binding_versions
             (id,owner_id,bot_id,binding_id,version_number,display_name,purposes,
              allow_organization,project_ids,configuration_source,source_profile_version_id,
              legacy_runtime_binding_id,change_reason,created_by)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (
            version_id,
            db.OWNER,
            bot["id"],
            binding_id,
            number,
            settings.display_name,
            settings.purposes,
            settings.allow_organization,
            settings.project_ids,
            configuration_source,
            bot["current_profile_version_id"],
            legacy,
            settings.change_reason,
            db.OWNER,
        ),
    )


def create(conn, bot, instance_id, settings, *, legacy=None):
    instance = runtime_registry.get_instance(conn, instance_id)
    entry = runtime_registry.registered_adapter(instance)
    binding_id, version_id = uuid4(), uuid4()
    conn.execute(
        """INSERT INTO agent_runtime_bindings (id, owner_id, bot_id, runtime_instance_id, active_version_id)
           VALUES (%s, %s, %s, %s, %s)""",
        (binding_id, db.OWNER, bot["id"], instance_id, version_id),
    )
    insert_version(
        conn,
        bot,
        binding_id,
        version_id,
        1,
        settings,
        configuration_source=entry.configuration_source,
        legacy=legacy,
    )
    return require_binding(conn, bot["id"], binding_id)


def register_legacy(conn):
    instance = conn.execute(
        """SELECT id FROM runtime_instances WHERE owner_id=%s AND instance_key='dsh-desktop'
           AND agent_type_id=%s AND adapter_id=%s""",
        (db.OWNER, runtime_registry.DSH_TYPE, runtime_registry.DSH_ADAPTER),
    ).fetchone()
    if not instance:
        return
    for bot in conn.execute(
        BOT
        + """ WHERE COALESCE(w.owner_id,v.created_by)=%s AND v.id IS NOT NULL
                  AND b.lifecycle NOT IN ('draft','retired','archived')""",
        (db.OWNER,),
    ):
        profile = bot["profile"]
        runtime = profile.get("runtime") or {}
        if runtime.get("response_mode") == "deterministic_service":
            continue
        previous = conn.execute(
            """SELECT id FROM bot_runtime_bindings WHERE bot_id=%s AND created_by=%s
               AND enabled AND runtime_adapter=%s""",
            (bot["id"], db.OWNER, runtime_registry.DSH_ADAPTER),
        ).fetchone()
        adapter = runtime.get("runtime_adapter_id")
        if adapter != dsh_agent.ADAPTER and not (adapter is None and previous):
            continue
        denied = (profile.get("permissions") or {}).get("action_denylist", [])
        projects = [project["id"] for project in owner_projects(conn, bot)]
        chat = "chat.respond" not in denied
        task = bool(projects) and "task.execute" not in denied
        purposes = [
            purpose for purpose, allowed in (("chat", chat), ("task", task)) if allowed
        ]
        if purposes:
            settings = VersionSettings(
                display_name="兼容运行绑定",
                purposes=purposes,
                allow_organization=chat,
                project_ids=projects,
                change_reason="从已发布的 DSH 配置登记",
            )
            create(
                conn,
                bot,
                instance["id"],
                settings,
                legacy=previous["id"] if previous else None,
            )


def note_version(conn, action, binding):
    db.emit(
        conn,
        f"bot.agent_runtime_binding.{action}",
        "bot",
        binding.bot_id,
        payload={
            "binding_id": binding.id,
            "binding_version_id": binding.version.id,
            "runtime_instance_id": binding.runtime_instance_id,
        },
    )
    return binding


@router.get("/agent-runtime-bindings", response_model=BindingDirectory)
def list_bindings(bot_id: UUID, conn: Conn):
    bot = owned_bot(conn, bot_id)
    return BindingDirectory(
        bindings=[
            binding_view(row)
            for row in conn.execute(
                BINDING + " ORDER BY b.created_at, b.id",
                (db.OWNER, bot_id),
            )
        ],
        preferences=preferences(conn, bot_id),
        projects=owner_projects(conn, bot),
        editable=editable(bot),
    )


@router.post("/agent-runtime-bindings", status_code=201, response_model=BindingView)
def create_binding(bot_id: UUID, body: CreateBinding, conn: Conn, key: RequiredKey):
    bot = owned_bot(conn, bot_id)
    require_editable(bot)
    authorize_scopes(conn, bot, body)
    runtime_registry.registered_adapter(
        runtime_registry.get_instance(conn, body.runtime_instance_id)
    )
    return db.once(
        conn,
        key,
        f"agent_runtime_binding/{bot_id}",
        body,
        lambda: note_version(
            conn, "created", create(conn, bot, body.runtime_instance_id, body)
        ),
    )


@router.get(
    "/agent-runtime-bindings/{binding_id}/versions", response_model=list[BindingVersion]
)
def list_versions(bot_id: UUID, binding_id: UUID, conn: Conn):
    owned_bot(conn, bot_id)
    require_binding(conn, bot_id, binding_id)
    return [
        BindingVersion.model_validate(row, extra="ignore")
        for row in conn.execute(
            """SELECT * FROM agent_runtime_binding_versions WHERE owner_id=%s AND bot_id=%s AND binding_id=%s
           ORDER BY version_number DESC""",
            (db.OWNER, bot_id, binding_id),
        )
    ]


@router.post(
    "/agent-runtime-bindings/{binding_id}/versions",
    status_code=201,
    response_model=BindingView,
)
def publish_version(
    bot_id: UUID, binding_id: UUID, body: PublishVersion, conn: Conn, key: RequiredKey
):
    bot = owned_bot(conn, bot_id)
    require_editable(bot)
    binding = require_binding(conn, bot_id, binding_id)
    authorize_scopes(conn, bot, body)
    entry = runtime_registry.registered_adapter(
        runtime_registry.get_instance(conn, binding.runtime_instance_id)
    )

    def save():
        if body.expected_revision != binding.version.version_number:
            raise HTTPException(409, "运行绑定版本已更新，请重新读取")
        version_id = uuid4()
        insert_version(
            conn,
            bot,
            binding_id,
            version_id,
            body.expected_revision + 1,
            body,
            configuration_source=entry.configuration_source,
        )
        conn.execute(
            "UPDATE agent_runtime_bindings SET active_version_id=%s WHERE id=%s",
            (version_id, binding_id),
        )
        return note_version(
            conn, "version_added", require_binding(conn, bot_id, binding_id)
        )

    return db.once(
        conn, key, f"agent_runtime_binding_version/{bot_id}/{binding_id}", body, save
    )


@router.put("/agent-runtime-preferences", response_model=BindingPreferences)
def set_preferences(bot_id: UUID, body: SetPreferences, conn: Conn, key: RequiredKey):
    bot = owned_bot(conn, bot_id)
    require_editable(bot)
    for binding_id in (body.default_binding_id, body.backup_binding_id):
        if binding_id is None:
            continue
        binding = require_binding(conn, bot_id, binding_id)
        authorize_scopes(conn, bot, binding.version)
        instance = runtime_registry.get_instance(conn, binding.runtime_instance_id)
        runtime_registry.registered_adapter(instance)
        if not binding.enabled or not runtime_registry.instance_enabled(instance):
            raise HTTPException(409, "此绑定或运行实例已停用")

    def save():
        prior = preferences(conn, bot_id)
        if body.expected_revision != prior.revision:
            raise HTTPException(409, "默认与备用选择已更新，请重新读取")
        result = conn.execute(
            """INSERT INTO bot_agent_runtime_preferences
                 (owner_id,bot_id,default_binding_id,backup_binding_id,revision)
               VALUES (%s,%s,%s,%s,%s)
               ON CONFLICT (owner_id,bot_id) DO UPDATE SET default_binding_id=excluded.default_binding_id,
                 backup_binding_id=excluded.backup_binding_id, revision=excluded.revision, updated_at=now()
               RETURNING default_binding_id, backup_binding_id, revision""",
            (
                db.OWNER,
                bot_id,
                body.default_binding_id,
                body.backup_binding_id,
                prior.revision + 1,
            ),
        ).fetchone()
        db.emit(
            conn,
            "bot.agent_runtime_binding.preferences_updated",
            "bot",
            bot_id,
            payload={"previous": prior.model_dump(), "current": result},
        )
        return result

    return db.once(conn, key, f"agent_runtime_preferences/{bot_id}", body, save)
