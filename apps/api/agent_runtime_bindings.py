"""Owner-managed Agent Runtime Bindings and immutable configuration versions."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb
from pydantic import Field, model_validator

from . import db, dsh_agent, runtime_registry
from . import models as m
from .agent_adapter import desktop
from .dependencies import Conn, RequiredKey
from .dsh_runtime_adapter import DshConfiguration, allowed_permissions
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
    chat_default_revision: Revision | None = None


class PublishVersion(ConfigureVersion):
    expected_revision: Revision


class RollbackVersion(m.Input):
    expected_revision: Revision
    change_reason: m.Short
    confirm_high_permission: bool = False


class SetPreferences(m.Input):
    purpose: Purpose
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


class SaveDshConfiguration(m.Input):
    runtime_instance_id: UUID
    expected_preferences_revision: Revision
    expected_scope_version_id: UUID | None
    native_configuration: DshConfiguration
    confirm_high_permission: bool = False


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


class RuntimePreferences(m.Input):
    chat: BindingPreferences
    task: BindingPreferences


class AllowedProject(m.Input):
    id: str
    title: str


class ConfigurationSuggestion(m.Input):
    draft_revision: int
    native_configuration: NativeConfiguration


class BindingDirectory(m.Input):
    bindings: list[BindingView]
    preferences: RuntimePreferences
    projects: list[AllowedProject]
    editable: bool
    configuration_suggestion: ConfigurationSuggestion | None
    allowed_dsh_permissions: tuple[str, ...]


class DshSavePreview(m.Input):
    preferences: RuntimePreferences
    scope_version_id: UUID | None
    current_configuration: DshConfiguration | None
    allow_organization: bool
    project_ids: list[str]
    pending_task_count: int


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


def preferences(conn, bot_id, purpose: Purpose):
    row = conn.execute(
        """SELECT default_binding_id, backup_binding_id, revision FROM bot_agent_runtime_preferences
           WHERE owner_id=%s AND bot_id=%s AND purpose=%s""",
        (db.OWNER, bot_id, purpose),
    ).fetchone()
    return BindingPreferences(**(row or {}))


def routing_preferences(conn, bot_id):
    return RuntimePreferences(
        chat=preferences(conn, bot_id, "chat"), task=preferences(conn, bot_id, "task")
    )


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
    if instance["removed_at"]:
        raise HTTPException(409, "此运行连接已移除")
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
        preferences=routing_preferences(conn, bot_id),
        projects=owner_projects(conn, bot),
        editable=editable(bot),
        allowed_dsh_permissions=dsh_permissions(bot),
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
    instance = runtime_registry.get_instance(conn, body.runtime_instance_id)
    runtime_registry.registered_adapter(instance)

    def save():
        if body.chat_default_revision is not None and (
            "chat" not in body.purposes
            or not runtime_registry.instance_enabled(instance)
        ):
            raise HTTPException(422, "聊天默认需要包含聊天用途的可用运行连接")
        binding = note_version(conn, "created", create(conn, bot, instance["id"], body))
        if body.chat_default_revision is not None:
            current = preferences(conn, bot_id, "chat")
            save_preferences(
                conn,
                bot_id,
                SetPreferences(
                    purpose="chat",
                    default_binding_id=binding.id,
                    backup_binding_id=current.backup_binding_id,
                    expected_revision=body.chat_default_revision,
                ),
            )
        return binding

    return db.once(
        conn,
        key,
        f"agent_runtime_binding/{bot_id}",
        body.model_dump(exclude={"chat_default_revision"})
        if body.chat_default_revision is None
        else body,
        save,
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
    if not binding.enabled:
        raise HTTPException(409, "此运行绑定已解除")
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
        if body.purpose not in binding.version.purposes:
            raise HTTPException(422, "此绑定不适用于所选用途")
        authorize_scopes(conn, bot, binding.version)
        instance = runtime_registry.get_instance(conn, binding.runtime_instance_id)
        runtime_registry.registered_adapter(instance)
        if not binding.enabled or not runtime_registry.instance_enabled(instance):
            raise HTTPException(409, "此绑定或运行实例已停用")

    return db.once(
        conn,
        key,
        f"agent_runtime_preferences/{bot_id}",
        body,
        lambda: save_preferences(conn, bot_id, body),
    )


def save_preferences(conn, bot_id, body):
    prior = preferences(conn, bot_id, body.purpose)
    if body.expected_revision != prior.revision:
        raise HTTPException(409, "默认与备用选择已更新，请重新读取")
    result = conn.execute(
        """INSERT INTO bot_agent_runtime_preferences
                 (owner_id,bot_id,purpose,default_binding_id,backup_binding_id,revision)
               VALUES (%s,%s,%s,%s,%s,%s)
               ON CONFLICT (owner_id,bot_id,purpose) DO UPDATE SET default_binding_id=excluded.default_binding_id,
                 backup_binding_id=excluded.backup_binding_id, revision=excluded.revision, updated_at=now()
               RETURNING default_binding_id, backup_binding_id, revision""",
        (
            db.OWNER,
            bot_id,
            body.purpose,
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
        payload={
            "purpose": body.purpose,
            "previous": prior.model_dump(),
            "current": result,
        },
    )
    return result


def dsh_permissions(bot):
    policy = (bot["profile"] or {}).get("organization_permissions", {})
    return allowed_permissions(policy.get("file_access_policy"))


def dsh_save_target(conn, bot_id, instance_id, current):
    candidates = [
        binding_view(row)
        for row in conn.execute(
            BINDING
            + " AND b.runtime_instance_id=%s AND b.enabled AND 'chat'=ANY(v.purposes)"
            " ORDER BY (b.id=%s) DESC NULLS LAST,b.created_at,b.id",
            (db.OWNER, bot_id, instance_id, current.default_binding_id),
        )
    ]
    # Editing a shared version can change the next task even if its default ID stays the same.
    target = next(
        (
            item
            for item in candidates
            if item.version.purposes == ["chat"]
            and item.id != current.backup_binding_id
        ),
        None,
    )
    initial = target or (candidates[0] if candidates else None)
    scope = target.version if target else None
    if scope is None and current.default_binding_id:
        prior = require_binding(conn, bot_id, current.default_binding_id).version
        if "chat" in prior.purposes:
            scope = prior
    if scope is None and initial:
        scope = initial.version
    return target, scope, initial


@router.get("/dsh-configuration/preview", response_model=DshSavePreview)
def preview_dsh(bot_id: UUID, runtime_instance_id: UUID, conn: Conn):
    owned_bot(conn, bot_id)
    require_dsh_instance(conn, runtime_instance_id)
    current = routing_preferences(conn, bot_id)
    _, scope, initial = dsh_save_target(conn, bot_id, runtime_instance_id, current.chat)
    configuration = initial.version.native_configuration if initial else None
    queued = conn.execute(
        """SELECT count(*) AS count FROM tasks t JOIN current_owner_projects o ON o.project_id=t.project_id
           WHERE o.owner_id=%s AND t.assignee_bot_id=%s AND t.execution_mode='agent_runtime'
             AND t.status IN ('queued','assigned','retrying','waiting_approval')""",
        (db.OWNER, bot_id),
    ).fetchone()["count"]
    return DshSavePreview(
        preferences=current,
        scope_version_id=scope.id if scope else None,
        current_configuration=DshConfiguration.model_validate(
            configuration.model_dump()
        )
        if configuration
        else None,
        allow_organization=scope.allow_organization if scope else True,
        project_ids=scope.project_ids if scope else [],
        pending_task_count=queued,
    )


def require_dsh_instance(conn, instance_id):
    instance = runtime_registry.get_instance(conn, instance_id)
    if instance[
        "agent_type_id"
    ] != runtime_registry.DSH_TYPE or not runtime_registry.instance_enabled(instance):
        raise HTTPException(409, "请选择可用的 DSH Desktop 连接")
    return instance


@router.put("/dsh-configuration", response_model=BindingView)
def configure_dsh(
    bot_id: UUID, body: SaveDshConfiguration, conn: Conn, key: RequiredKey
):
    bot = owned_bot(conn, bot_id)
    require_editable(bot)

    def save():
        current = preferences(conn, bot_id, "chat")
        if current.revision != body.expected_preferences_revision:
            raise HTTPException(409, "默认与备用选择已更新，请重新读取")
        instance = require_dsh_instance(conn, body.runtime_instance_id)
        binding, scope, _ = dsh_save_target(conn, bot_id, instance["id"], current)
        if body.expected_scope_version_id != (scope.id if scope else None):
            raise HTTPException(409, "运行配置已更新，请重新读取")
        configuration = body.native_configuration
        if configuration.native_permission not in dsh_permissions(bot):
            raise HTTPException(403, "当前 Bot 的组织权限未授权所选 DSH 权限")
        adapter = runtime_registry.registered_adapter(instance).runtime
        with adapter.connection():
            try:
                selected = dsh_agent.session_configuration(
                    desktop.health_check(),
                    configuration.model,
                    configuration.thinking_level,
                    configuration.native_permission,
                )
            except dsh_agent.DSHErr as error:
                raise HTTPException(409, error.detail) from error
        if (
            configuration.provider
            and configuration.provider != selected["selection"]["provider"]
        ):
            raise HTTPException(422, "模型与所选供应配置不匹配")
        version = binding.version if binding else None
        settings = ConfigureVersion(
            display_name=version.display_name if version else instance["display_name"],
            purposes=["chat"],
            allow_organization=scope.allow_organization if scope else True,
            project_ids=scope.project_ids if scope else [],
            change_reason="保存 DSH Desktop 配置",
            native_configuration=configuration,
            confirm_high_permission=body.confirm_high_permission,
        )
        authorize_scopes(conn, bot, settings)
        if binding is None:
            binding = note_version(
                conn, "created", create(conn, bot, instance["id"], settings)
            )
        elif (
            version.native_configuration is None
            or adapter.validate_configuration(version.native_configuration)
            != configuration
        ):
            binding = append_version(
                conn,
                bot_id,
                binding.id,
                PublishVersion(
                    **settings.model_dump(exclude={"native_configuration"}),
                    native_configuration=configuration,
                    expected_revision=version.version_number,
                ),
            )
        else:
            validate_native(
                conn, bot, instance["id"], configuration, body.confirm_high_permission
            )
        if current.default_binding_id != binding.id:
            save_preferences(
                conn,
                bot_id,
                SetPreferences(
                    purpose="chat",
                    default_binding_id=binding.id,
                    backup_binding_id=current.backup_binding_id,
                    expected_revision=current.revision,
                ),
            )
        return binding

    return db.once(conn, key, f"bot.dsh.configure/{bot_id}", body, save)


@router.delete("/agent-runtime-bindings/{binding_id}", response_model=BindingView)
def unbind(bot_id: UUID, binding_id: UUID, conn: Conn, key: RequiredKey):
    from . import agent_sessions

    def disable():
        require_editable(owned_bot(conn, bot_id))
        binding = require_binding(conn, bot_id, binding_id)
        if not binding.enabled:
            return binding
        sessions = conn.execute(
            """SELECT s.* FROM agent_sessions s JOIN agent_runtime_binding_versions v
               ON v.id=s.runtime_binding_version_id WHERE s.bot_id=%s AND v.binding_id=%s""",
            (bot_id, binding_id),
        ).fetchall()
        session_ids = [session["id"] for session in sessions]
        routes = routing_preferences(conn, bot_id)
        selecting = conn.execute(
            """SELECT 1 FROM agent_invocations a JOIN agent_sessions s ON s.id=a.agent_session_id
               WHERE s.owner_id=%s AND s.bot_id=%s AND s.selection IS NULL
                 AND a.status IN ('queued','running','unknown_outcome')
                 AND (a.request->>'explicit_binding_id'=%s OR
                      (a.request->>'explicit_binding_id' IS NULL AND
                       ((s.kind='chat' AND %s) OR (s.kind='task' AND %s)))) LIMIT 1""",
            (
                db.OWNER,
                bot_id,
                str(binding_id),
                binding_id
                in (routes.chat.default_binding_id, routes.chat.backup_binding_id),
                binding_id
                in (routes.task.default_binding_id, routes.task.backup_binding_id),
            ),
        ).fetchone()
        if selecting or runtime_registry.unsettled_sessions(conn, session_ids):
            raise HTTPException(409, "请先结束或核验此 Bot 使用该连接的会话")
        tasks = runtime_registry.unfinished_tasks(conn, [binding_id], session_ids)
        if tasks:
            raise HTTPException(
                409,
                "请先结束使用此绑定的任务："
                + "、".join(task["title"] for task in tasks),
            )
        for session in sessions:
            agent_sessions.record_close(conn, session, archive_native=False)
        for purpose, current in (("chat", routes.chat), ("task", routes.task)):
            if binding_id not in (
                current.default_binding_id,
                current.backup_binding_id,
            ):
                continue
            save_preferences(
                conn,
                bot_id,
                SetPreferences(
                    purpose=purpose,
                    default_binding_id=current.backup_binding_id
                    if binding_id == current.default_binding_id
                    else current.default_binding_id,
                    backup_binding_id=None,
                    expected_revision=current.revision,
                ),
            )
        conn.execute(
            "UPDATE agent_runtime_bindings SET enabled=false WHERE id=%s", (binding_id,)
        )
        return note_version(conn, "unbound", require_binding(conn, bot_id, binding_id))

    return db.once(
        conn, key, f"agent_runtime_binding.unbind/{bot_id}/{binding_id}", {}, disable
    )
