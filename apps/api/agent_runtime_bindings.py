"""Owner-managed Agent Runtime Bindings and immutable configuration versions."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb
from pydantic import Field, model_validator

from . import db, runtime_registry
from . import models as m
from .dependencies import Conn, RequiredKey
from .runtime_contract import AdapterError, NativeConfiguration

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


class ConfigureVersion(VersionSettings):
    native_configuration: NativeConfiguration
    confirm_high_permission: bool = False


class CreateBinding(ConfigureVersion):
    runtime_instance_id: UUID
    expected_revision: Literal[0] = 0


class PublishVersion(ConfigureVersion):
    expected_revision: Revision


class RollbackVersion(m.Input):
    expected_revision: Revision
    change_reason: m.Short
    confirm_high_permission: bool = False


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
    native_configuration: NativeConfiguration | None
    confirmed_high_permission: bool
    restored_from_id: UUID | None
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


class ConfigurationSuggestion(m.Input):
    draft_revision: int
    native_configuration: NativeConfiguration


class BindingDirectory(m.Input):
    bindings: list[BindingView]
    preferences: BindingPreferences
    projects: list[AllowedProject]
    editable: bool
    configuration_suggestion: ConfigurationSuggestion | None


BOT = """SELECT b.id, b.lifecycle, b.current_profile_version_id, v.profile,
                COALESCE(w.owner_id, v.created_by) AS owner_id, w.id AS workspace_binding_id,
                w.generation AS workspace_generation
         FROM bots b LEFT JOIN bot_profile_versions v ON v.id=b.current_profile_version_id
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
    return bot["lifecycle"] not in ("retired", "archived")


def require_editable(bot):
    if not editable(bot):
        raise HTTPException(409, "该成员的运行绑定只读")


def owner_projects(conn, bot):
    policy = (bot["profile"] or {}).get("organization_permissions") or {}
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
    denied = (
        (bot["profile"] or {})
        .get("organization_permissions", {})
        .get("action_denylist", [])
    )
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
    configuration,
    confirmed,
    restored_from_id=None,
):
    conn.execute(
        """INSERT INTO agent_runtime_binding_versions
             (id,owner_id,bot_id,binding_id,version_number,display_name,purposes,
              allow_organization,project_ids,native_configuration,confirmed_high_permission,
              restored_from_id,change_reason,created_by)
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
            Jsonb(configuration.model_dump(mode="json")),
            confirmed,
            restored_from_id,
            settings.change_reason,
            db.OWNER,
        ),
    )
    conn.execute(
        """UPDATE binding_configuration_suggestions SET applied_version_id=%s
           WHERE bot_id=%s AND applied_version_id IS NULL AND native_configuration=%s""",
        (version_id, bot["id"], Jsonb(configuration.model_dump(mode="json"))),
    )


def validate_native(conn, bot, instance_id, value, confirmation):
    from apps.extensions.assets import inspect_content

    instance = runtime_registry.get_instance(conn, instance_id)
    adapter = runtime_registry.registered_adapter(instance).runtime
    if adapter is None or value is None:
        raise HTTPException(422, "请选择有配置契约的实例并提供原生配置")
    try:
        configuration = adapter.validate_configuration(value)
    except AdapterError as error:
        raise HTTPException(422, error.error.message) from error
    inspect_content(configuration.model_dump(mode="json"))
    high = adapter.requires_high_permission_confirmation(configuration)
    if high:
        policy = (bot["profile"] or {}).get("organization_permissions", {})
        if policy.get("file_access_policy") != "unrestricted":
            raise HTTPException(403, "当前组织权限未授权原生完全访问")
        if not confirmation:
            raise HTTPException(409, "启用原生完全访问需要 Owner 明确确认")
    return configuration, high


def create(conn, bot, instance_id, settings):
    configuration, confirmed = validate_native(
        conn,
        bot,
        instance_id,
        settings.native_configuration,
        settings.confirm_high_permission,
    )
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
        configuration=configuration,
        confirmed=confirmed,
    )
    return require_binding(conn, bot["id"], binding_id)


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
            "restored_from_id": binding.version.restored_from_id,
            "confirmed_high_permission": binding.version.confirmed_high_permission,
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
        configuration_suggestion=conn.execute(
            """SELECT draft_revision,native_configuration FROM binding_configuration_suggestions
               WHERE bot_id=%s AND applied_version_id IS NULL""",
            (bot_id,),
        ).fetchone(),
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
    return db.once(
        conn,
        key,
        f"agent_runtime_binding_version/{bot_id}/{binding_id}",
        body,
        lambda: append_version(conn, bot_id, binding_id, body),
    )


def append_version(conn, bot_id, binding_id, command, restored=None):
    bot = owned_bot(conn, bot_id)
    require_editable(bot)
    binding = require_binding(conn, bot_id, binding_id)
    if command.expected_revision != binding.version.version_number:
        raise HTTPException(409, "运行绑定版本已更新，请重新读取")
    settings = command
    if restored is not None:
        settings = require_version(conn, bot_id, binding_id, restored).model_copy(
            update={"change_reason": command.change_reason}
        )
    authorize_scopes(conn, bot, settings)
    configuration, confirmed = validate_native(
        conn,
        bot,
        binding.runtime_instance_id,
        settings.native_configuration,
        command.confirm_high_permission,
    )
    number = conn.execute(
        "SELECT max(version_number)+1 AS next FROM agent_runtime_binding_versions WHERE binding_id=%s",
        (binding_id,),
    ).fetchone()["next"]
    version_id = uuid4()
    insert_version(
        conn,
        bot,
        binding_id,
        version_id,
        number,
        settings,
        configuration=configuration,
        confirmed=confirmed,
        restored_from_id=restored,
    )
    conn.execute(
        "UPDATE agent_runtime_bindings SET active_version_id=%s WHERE id=%s",
        (version_id, binding_id),
    )
    return note_version(
        conn,
        "version_restored" if restored else "version_added",
        require_binding(conn, bot_id, binding_id),
    )


@router.post(
    "/agent-runtime-bindings/{binding_id}/versions/{version_id}/rollback",
    status_code=201,
    response_model=BindingView,
)
def rollback_version(
    bot_id: UUID,
    binding_id: UUID,
    version_id: UUID,
    body: RollbackVersion,
    conn: Conn,
    key: RequiredKey,
):
    return db.once(
        conn,
        key,
        f"agent_runtime_binding_rollback/{bot_id}/{binding_id}/{version_id}",
        body,
        lambda: append_version(conn, bot_id, binding_id, body, restored=version_id),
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
