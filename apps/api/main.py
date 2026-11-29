"""Local, single-owner organization API. Run from the repository root."""

import asyncio
import hashlib
import json
from contextlib import asynccontextmanager
from ipaddress import ip_address
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid5

from fastapi import (
    APIRouter,
    BackgroundTasks,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.concurrency import run_in_threadpool

from apps.extensions import router as extensions

from . import (
    agent_sessions,
    bot_workspaces,
    chat_attachments,
    chat_delivery,
    chat_images,
    chat_registry,
    core,
    db,
    dsh_agent,
    gates,
    managed_workspaces,
    plugins,
    profile_avatars,
    profile_polish,
)
from . import bot_studio as studio
from . import models as m
from . import (
    workspace_migration as migration,
)
from . import workspace_models as workspace_view
from .agent_adapter import Capabilities, desktop
from .dependencies import Conn, Key, RequiredKey
from .runtime import adapter
from .workspace_routes import router as file_router


def initialize():
    with db.transaction() as conn:
        db.migrate(conn)
        extensions.migrate(conn)
        gates.migrate(conn)
        for version, name in (
            (73, "bot_profile"),
            (74, "bot_drafts"),
            (75, "bot_publication"),
            (76, "provider_secrets"),
            (77, "chat_sessions"),
            (78, "chat_images"),
            (79, "chat_invocations"),
            (80, "chat_threads"),
            (81, "sandbox_context"),
            (82, "dsh_agent"),
            (83, "dsh_runtime"),
            (84, "unify_dsh_default"),
            (85, "bot_workspaces"),
            (86, "workspace_bindings"),
            (87, "agent_sessions"),
            (88, "task_agent"),
            (89, "session_history"),
        ):
            if not conn.execute(
                "SELECT 1 FROM pao_migrations WHERE version=%s", (version,)
            ).fetchone():
                conn.execute(
                    Path(__file__).with_name(f"{version:03d}_{name}.sql").read_text()
                )
                conn.execute(
                    "INSERT INTO pao_migrations(version) VALUES(%s)", (version,)
                )

        if not conn.execute("SELECT 1 FROM pao_migrations WHERE version=90").fetchone():
            studio.upgrade_service_seed(
                conn,
                "dolphin-investigator",
                "BWC：自由对话使用 DSH，报表调查沿用取证服务",
            )
            conn.execute("INSERT INTO pao_migrations(version) VALUES(90)")
        if not conn.execute("SELECT 1 FROM pao_migrations WHERE version=91").fetchone():
            conn.execute(
                Path(__file__).with_name("091_workspace_retention.sql").read_text()
            )
            conn.execute("INSERT INTO pao_migrations(version) VALUES(91)")
        if not conn.execute("SELECT 1 FROM pao_migrations WHERE version=92").fetchone():
            studio.upgrade_reporter_chat(conn)
            conn.execute("INSERT INTO pao_migrations(version) VALUES(92)")
        for version, name in (
            (93, "canonical_workspace"),
            (94, "workspace_migrations"),
            (95, "workspace_gateway"),
            (96, "workspace_artifacts"),
            (97, "workspace_source_modes"),
            (98, "conversation_scope"),
            (99, "workspace_organization"),
        ):
            if not conn.execute(
                "SELECT 1 FROM pao_migrations WHERE version=%s", (version,)
            ).fetchone():
                conn.execute(
                    Path(__file__).with_name(f"{version:03d}_{name}.sql").read_text()
                )
                conn.execute(
                    "INSERT INTO pao_migrations(version) VALUES(%s)", (version,)
                )


@asynccontextmanager
async def lifespan(app):
    await run_in_threadpool(initialize)
    yield


app = FastAPI(
    title="个人 AI 组织",
    version="0.2.0",
    lifespan=lifespan,
    description="本机单用户工作区，仅接受 loopback 客户端、Host 和 Origin。所有项目授权由服务端检查。",
)
DOMAIN_ERRORS = {
    403: {"description": "本机或项目访问限制", "model": m.DomainError},
    404: {"description": "资源不存在", "model": m.DomainError},
    409: {"description": "命令重放、修订或状态冲突", "model": m.DomainError},
}
router = APIRouter(responses=DOMAIN_ERRORS)


def loopback(value):
    if value == "localhost":
        return True
    try:
        return ip_address(value).is_loopback
    except ValueError:
        return False


def denied(method, template, policy):
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO core_access_audit(method,route_template,decision,policy) VALUES(%s,%s,'deny',%s)",
            (method[:12], template, policy),
        )


@app.middleware("http")
async def local_owner(request, next_handler):
    origin = request.headers.get("origin")
    try:
        valid_origin = not origin or (
            urlsplit(origin).scheme in ("http", "https")
            and loopback(urlsplit(origin).hostname)
        )
        valid_host = loopback(urlsplit("//" + request.headers.get("host", "")).hostname)
    except ValueError:
        valid_host = valid_origin = False
    if not (
        request.client and loopback(request.client.host) and valid_host and valid_origin
    ):
        await run_in_threadpool(
            denied, request.method, "<local-boundary>", "loopback-only"
        )
        return JSONResponse({"detail": "仅允许本机工作区访问"}, status_code=403)
    if request.url.path == "/api/v1/attachments/images" and request.method == "POST":
        length = request.headers.get("content-length")
        if (
            length
            and length.isdecimal()
            and int(length) > chat_images.byte_limit() + 65536
        ):
            return JSONResponse(
                {"detail": [{"path": "file", "message": "图片超过上传大小上限"}]},
                status_code=422,
            )
    response = await next_handler(request)
    if response.status_code == 403:
        route = request.scope.get("route")
        await run_in_threadpool(
            denied,
            request.method,
            getattr(route, "path", "<unknown>"),
            "resource-access",
        )
    return response


@app.exception_handler(RequestValidationError)
async def redact_studio_input(request: Request, error: RequestValidationError):
    if request.url.path.startswith(("/api/v1/providers", "/api/v1/bots")):
        return JSONResponse(
            {
                "detail": [
                    {"loc": item["loc"], "msg": item["msg"], "type": item["type"]}
                    for item in error.errors()
                ]
            },
            status_code=422,
        )
    return await request_validation_exception_handler(request, error)


router.include_router(file_router)


@router.get("/health", response_model=m.Health)
def health(conn: Conn):
    counts = conn.execute(
        """SELECT count(*) FILTER(WHERE delivered_at IS NULL AND NOT dead_letter) AS pending_events,
                             count(*) FILTER(WHERE dead_letter) AS dead_letters FROM event_outbox e WHERE """
        + EVENT_ACL,
        (db.OWNER,),
    ).fetchone()
    pulse = conn.execute("""SELECT last_seen AS worker_last_seen,
                          CASE WHEN last_seen>now()-interval '45 seconds' THEN 'ready' ELSE 'stale' END AS worker
                          FROM worker_liveness WHERE name='task-worker'""").fetchone()
    task_counts = conn.execute(
        """SELECT count(*) FILTER(WHERE t.status='running') AS running_tasks,
                         count(*) FILTER(WHERE t.status IN ('blocked','unknown_outcome')) AS blocked_tasks
                         FROM tasks t JOIN current_owner_projects p USING(project_id) WHERE p.owner_id=%s""",
        (db.OWNER,),
    ).fetchone()
    return {
        **(pulse or {"worker_last_seen": None, "worker": "not_started"}),
        **task_counts,
        "api": "ready",
        "db": "postgresql",
        "runtime": adapter.health_check(),
        **counts,
    }


@router.get("/providers", response_model=list[chat_registry.ProviderView])
def providers(conn: Conn):
    return chat_registry.providers(conn)


@router.post("/providers", status_code=201, response_model=chat_registry.ProviderView)
def add_provider(body: chat_registry.ProviderCreate, conn: Conn, key: RequiredKey):
    # A secret is write-only and excluded from both the receipt payload and digest.
    return db.once(
        conn,
        key,
        "provider_create",
        body.model_dump(mode="json", exclude={"api_key"}),
        lambda: chat_registry.ProviderView.model_validate(
            chat_registry.create_provider(conn, body)
        ),
    )


@router.post("/providers/{provider_id}/test", response_model=chat_registry.ProviderView)
def test_provider(provider_id: str, conn: Conn):
    return chat_registry.probe(conn, provider_id)


@router.get("/models", response_model=list[chat_registry.ModelView])
def models(conn: Conn):
    return chat_registry.models(conn)


@router.get("/runtime/adapters", response_model=list[chat_registry.RuntimeView])
def organization_runtime_adapters(conn: Conn):
    from apps.extensions import text_runtime

    return [
        *chat_registry.runtimes(conn),
        {
            "id": "local-text",
            "adapter_id": "llama.cpp",
            "display_name": "Local Text",
            "provider_type": "local",
            "enabled": True,
            "health": "ready" if text_runtime.available(conn) else "unavailable",
        },
        {
            "id": "demo-local",
            "adapter_id": "demo-local",
            "display_name": "DEMO",
            "provider_type": None,
            "enabled": True,
            "health": "ready",
        },
    ]


@router.get("/runtime-adapters", response_model=list[chat_registry.RuntimeView])
def runtimes(conn: Conn):
    return chat_registry.runtimes(conn)


@router.post(
    "/runtime-adapters/{adapter_id}/health-check",
    response_model=list[chat_registry.RuntimeView],
)
def runtime_health(adapter_id: str, conn: Conn):
    items = [r for r in chat_registry.runtimes(conn) if r["adapter_id"] == adapter_id]
    if not items:
        raise HTTPException(404, "Runtime 适配器不存在")
    return items


plugins_api = APIRouter(prefix="/plugins", tags=["插件"])


@plugins_api.get("/dsh-agent", response_model=dsh_agent.Status)
def dsh_settings(conn: Conn):
    return dsh_agent.status(conn)


@plugins_api.put("/dsh-agent", response_model=dsh_agent.Status)
def save_dsh_settings(body: dsh_agent.Settings, conn: Conn):
    return dsh_agent.save(conn, body)


@plugins_api.get("/sources", response_model=list[plugins.Source])
def plugin_sources(conn: Conn):
    return conn.execute("SELECT * FROM plugin_sources ORDER BY title,id").fetchall()


@plugins_api.post("/sources", status_code=201, response_model=plugins.Source)
def add_plugin_source(body: plugins.SourceInput):
    address, title, entries = plugins.discover(body.url)
    with db.transaction() as conn:
        return plugins.save_source(conn, address, title, entries)


@plugins_api.post("/sources/{source_id}/refresh", response_model=plugins.Source)
def refresh_plugin_source(source_id: UUID):
    with db.transaction() as conn:
        source = core.row(conn, "plugin_sources", source_id)
    _, title, entries = plugins.discover(source["url"])
    with db.transaction() as conn:
        return plugins.refresh_source(conn, source_id, title, entries)


@plugins_api.delete("/sources/{source_id}", response_model=plugins.Removal)
def delete_plugin_source(source_id: UUID, conn: Conn):
    if not conn.execute(
        "DELETE FROM plugin_sources WHERE id=%s RETURNING id", (source_id,)
    ).fetchone():
        raise HTTPException(404, "插件来源不存在")
    return {"status": "removed"}


@plugins_api.get("/bundles", response_model=list[plugins.Bundle])
def plugin_bundles(conn: Conn):
    return plugins.bundles(conn)


@plugins_api.post("/bundles/install", response_model=plugins.Change)
def install_plugin(body: plugins.Install):
    return plugins.install(body)


@plugins_api.post("/bundles/manage", response_model=plugins.Change)
def manage_plugin(body: plugins.BundleAction):
    return plugins.manage(body)


router.include_router(plugins_api)


@router.get("/projects", response_model=list[m.ProjectView])
def projects(conn: Conn, bot_id: UUID | None = None):
    if bot_id:
        core.row(conn, "bots", bot_id)
    return conn.execute(
        """SELECT p.id,p.title FROM projects p JOIN current_owner_projects o ON p.id=o.project_id
                           WHERE o.owner_id=%s AND (%s::uuid IS NULL OR EXISTS(
                             SELECT 1 FROM current_bot_memberships b WHERE b.bot_id=%s AND b.project_id=p.id)) ORDER BY p.title""",
        (db.OWNER, bot_id, bot_id),
    ).fetchall()


@router.get(
    "/projects/{project_id}/workspace-artifacts",
    response_model=list[workspace_view.Artifact],
)
def project_workspace_artifacts(project_id: str, conn: Conn):
    from . import workspace_artifacts

    return workspace_artifacts.project_shared(conn, project_id)


@router.get("/bots", response_model=list[m.Bot])
def bots(conn: Conn, include_archived: bool = False):
    return studio.registry(conn, include_archived=include_archived)


@router.get("/bots/mention-picker", response_model=list[m.Recipient])
def mention_picker(conversation_id: UUID, conn: Conn, thread_id: UUID | None = None):
    chat = core.conversation(conn, conversation_id)
    topic = chat_delivery.thread(conn, chat, thread_id) if thread_id else None
    return chat_delivery.picker(conn, chat, topic)


@router.get("/bots/{bot_id}", response_model=m.Bot)
def bot(bot_id: UUID, conn: Conn):
    return studio.registry_bot(conn, bot_id)


@router.patch("/bots/{bot_id}", response_model=studio.DraftView)
def bot_metadata(bot_id: UUID, body: studio.EditMetadata, conn: Conn):
    return studio.metadata(conn, core.row(conn, "bots", bot_id, lock=True), body)


@router.post(
    "/bots/{bot_id}/profile/avatar",
    status_code=201,
    response_model=profile_avatars.AvatarUpload,
    max_body_size=profile_avatars.MAX_BYTES + 65536,
)
def upload_profile_avatar(
    bot_id: UUID, conn: Conn, file: Annotated[UploadFile, File()]
):
    studio.editable(core.row(conn, "bots", bot_id))
    source = file.file.read(profile_avatars.byte_limit() + 1)
    return profile_avatars.store(bot_id, source, file.content_type)


@router.get(
    "/bots/{bot_id}/profile/avatar/{asset_id}",
    response_class=Response,
    responses={
        200: {
            "description": "该成员的头像 PNG",
            "content": {
                "image/png": {"schema": {"type": "string", "format": "binary"}}
            },
        }
    },
)
def profile_avatar(bot_id: UUID, asset_id: str, conn: Conn):
    core.row(conn, "bots", bot_id)
    return profile_avatars.download(bot_id, asset_id)


@router.get(
    "/organization/agent-activity", response_model=list[agent_sessions.ActivityView]
)
def agent_activity(conn: Conn):
    return agent_sessions.activity(conn)


@router.get(
    "/bots/{bot_id}/runtime-bindings",
    response_model=list[agent_sessions.RuntimeBindingView],
)
def bot_runtime_bindings(bot_id: UUID, conn: Conn):
    core.row(conn, "bots", bot_id)
    return conn.execute(
        "SELECT * FROM bot_runtime_bindings WHERE bot_id=%s AND created_by=%s ORDER BY version_number DESC LIMIT 100",
        (bot_id, db.OWNER),
    ).fetchall()


@router.get(
    "/conversations/{chat_id}/linked-tasks",
    response_model=list[agent_sessions.LinkedTask],
)
def linked_tasks(chat_id: UUID, conn: Conn):
    chat = core.conversation(conn, chat_id)
    if chat["project_id"] is None:
        return []
    return conn.execute(
        """SELECT t.id,t.title,t.status,r.source_message_id,ARRAY(SELECT a.name FROM artifacts a
            WHERE a.task_id=t.id AND a.project_id=t.project_id ORDER BY a.created_at) AS artifact_names
            FROM requests r JOIN tasks t ON t.request_id=r.id JOIN current_bot_memberships m ON t.project_id=m.project_id
            AND t.assignee_bot_id=m.bot_id WHERE r.source_conversation_id=%s AND r.project_id=%s AND r.owner_id=%s ORDER BY t.created_at""",
        (chat_id, chat["project_id"], db.OWNER),
    ).fetchall()


@router.get("/runtime/dsh/capabilities", response_model=Capabilities)
def dsh_capabilities():
    return desktop.capabilities()


@router.get("/runtime/dsh/health", response_model=dsh_agent.Status)
def dsh_health():
    return desktop.health_check()


@router.get("/bots/{bot_id}/sessions", response_model=list[agent_sessions.SessionView])
def bot_sessions(
    bot_id: UUID, conn: Conn, kind: str | None = None, status: str | None = None
):
    return agent_sessions.list_sessions(conn, bot_id, kind, status)


@router.get("/agent-sessions/{session_id}", response_model=agent_sessions.SessionView)
def get_agent_session(session_id: UUID, conn: Conn):
    return agent_sessions.reconcile(conn, agent_sessions.session(conn, session_id))


@router.get(
    "/agent-sessions/{session_id}/events", response_model=list[agent_sessions.EventView]
)
def agent_session_events(
    session_id: UUID, conn: Conn, after: int = Query(default=0, ge=0)
):
    agent_sessions.session(conn, session_id)
    return conn.execute(
        "SELECT * FROM agent_runtime_events WHERE agent_session_id=%s AND sequence>%s ORDER BY sequence LIMIT 200",
        (session_id, after),
    ).fetchall()


@router.get(
    "/agent-invocations/{invocation_id}", response_model=agent_sessions.InvocationView
)
def agent_invocation(invocation_id: UUID, conn: Conn):
    return agent_sessions.invocation(conn, invocation_id)


@router.post(
    "/agent-sessions/{session_id}/resume", response_model=agent_sessions.SessionView
)
def resume_agent_session(session_id: UUID, conn: Conn):
    row = agent_sessions.reconcile(
        conn, agent_sessions.session(conn, session_id, lock=True)
    )
    if row["status"] in ("archived", "missing") or (
        row["status"] == "runtime_unavailable" and row["native_workspace_id"]
    ):
        return row
    if row["lease_id"] or row["closed_at"] or row["status"] == "unknown_outcome":
        raise HTTPException(409, "当前会话不可恢复，请查看执行状态")
    agent_sessions.runnable(conn, row)
    if row["native_workspace_id"] and agent_sessions.chat_permission_pending(conn, row):
        raise HTTPException(409, "正在同步此会话的已发布权限")
    return agent_sessions.provision(conn, row)


@router.post(
    "/agent-invocations/{invocation_id}/cancel",
    response_model=agent_sessions.InvocationView,
)
def cancel_agent_invocation(invocation_id: UUID, conn: Conn):
    from apps.extensions import text_runtime

    item = agent_sessions.invocation(conn, invocation_id)
    if item["assistant_message_id"]:
        job = conn.execute(
            text_runtime.JOB_SELECT + " WHERE j.message_id=%s FOR UPDATE OF j",
            (item["assistant_message_id"],),
        ).fetchone()
        if job["agent_invocation_id"] == item["id"]:
            text_runtime.stop_job(conn, job)
    elif item["status"] in ("queued", "running"):
        row = agent_sessions.session(conn, item["agent_session_id"])
        run = core.row(conn, "task_runs", row["task_run_id"])
        task = core.row(conn, "tasks", run["task_id"], lock=True)
        core.apply_action(
            conn, task, "cancel", m.Action(reason="所有者停止 Agent 调用")
        )
    return agent_sessions.invocation(conn, invocation_id)


@router.post(
    "/agent-sessions/{session_id}/interrupt", response_model=agent_sessions.SessionView
)
def interrupt_agent_session(session_id: UUID, conn: Conn):
    row = agent_sessions.session(conn, session_id)
    if row["lease_id"]:
        cancel_agent_invocation(row["lease_id"], conn)
    return agent_sessions.session(conn, session_id)


@router.post(
    "/agent-sessions/{session_id}/close", response_model=agent_sessions.SessionView
)
def close_agent_session(session_id: UUID, conn: Conn):
    return agent_sessions.close(
        conn, agent_sessions.session(conn, session_id, lock=True)
    )


@router.get("/bots/{bot_id}/workspace", response_model=bot_workspaces.WorkspaceView)
def bot_workspace(bot_id: UUID, conn: Conn):
    core.row(conn, "bots", bot_id)
    return bot_workspaces.view(conn, bot_id)


@router.post(
    "/bots/{bot_id}/workspace/provision", response_model=managed_workspaces.Binding
)
def provision_workspace(bot_id: UUID, conn: Conn, key: RequiredKey):
    return db.once(
        conn,
        key,
        f"workspace/{bot_id}/provision",
        {},
        lambda: managed_workspaces.reconcile(conn, bot_id),
    )


@router.post(
    "/bots/{bot_id}/workspace/repair", response_model=managed_workspaces.Binding
)
def repair_workspace(bot_id: UUID, conn: Conn, key: RequiredKey):
    return db.once(
        conn,
        key,
        f"workspace/{bot_id}/repair",
        {},
        lambda: managed_workspaces.reconcile(conn, bot_id, repair=True),
    )


@router.post(
    "/bots/{bot_id}/workspace/archive", response_model=managed_workspaces.Binding
)
def archive_workspace(bot_id: UUID, conn: Conn, key: RequiredKey):
    return db.once(
        conn,
        key,
        f"workspace/{bot_id}/archive",
        {},
        lambda: managed_workspaces.archive(conn, bot_id),
    )


@router.post(
    "/bots/{bot_id}/workspace/cleanup", response_model=managed_workspaces.CleanupResult
)
def clean_workspace(bot_id: UUID, conn: Conn, key: RequiredKey, apply: bool = False):
    return db.once(
        conn,
        key,
        f"workspace/{bot_id}/cleanup",
        {"apply": apply},
        lambda: managed_workspaces.cleanup(conn, bot_id, apply),
    )


@router.patch("/bots/{bot_id}/workspace", response_model=bot_workspaces.WorkspaceView)
def save_bot_workspace(
    bot_id: UUID, body: bot_workspaces.WorkspaceSettings, conn: Conn, key: RequiredKey
):
    def save():
        view = bot_workspaces.view(conn, bot_id)
        if "directory" in body.model_fields_set and body.directory != view.directory:
            plan = migration.checked(migration.plan, conn, bot_id, body.directory)
            prefs = body.model_dump(exclude_unset=True, exclude={"directory"})
            view = bot_workspaces.save(
                conn,
                core.row(conn, "bots", bot_id),
                bot_workspaces.WorkspaceSettings(**prefs),
            )
            view.pending_migration_id = plan.id
            return view
        return bot_workspaces.save(conn, core.row(conn, "bots", bot_id), body)

    return db.once(
        conn,
        key,
        f"workspace/{bot_id}/preferences",
        body.model_dump(exclude_unset=True),
        save,
    )


@router.post(
    "/bots/{bot_id}/workspace/directory", response_model=bot_workspaces.DirectoryChoice
)
def choose_bot_workspace_directory(bot_id: UUID, conn: Conn, key: RequiredKey):
    studio.editable(core.row(conn, "bots", bot_id))
    return db.once(
        conn, key, f"workspace/{bot_id}/directory", {}, bot_workspaces.choose_directory
    )


@router.post(
    "/bots/{bot_id}/workspace/build", response_model=bot_workspaces.WorkspaceView
)
def build_bot_workspace(bot_id: UUID, conn: Conn, key: RequiredKey):
    return db.once(
        conn,
        key,
        f"workspace/{bot_id}/build",
        {},
        lambda: bot_workspaces.build(conn, core.row(conn, "bots", bot_id)),
    )


@router.post(
    "/bots/{bot_id}/workspace/reset", response_model=bot_workspaces.WorkspaceView
)
def reset_bot_workspace(bot_id: UUID, conn: Conn, key: RequiredKey):
    return db.once(
        conn,
        key,
        f"workspace/{bot_id}/reset",
        {},
        lambda: bot_workspaces.reset(conn, core.row(conn, "bots", bot_id)),
    )


@router.post(
    "/bots/{bot_id}/workspace/migrations/plan", response_model=migration.Receipt
)
def plan_migration(
    bot_id: UUID, body: migration.PlanInput, conn: Conn, key: RequiredKey
):
    return db.once(
        conn,
        key,
        f"workspace/{bot_id}/migrations",
        body,
        lambda: migration.checked(migration.plan, conn, bot_id, body.directory),
    )


@router.get(
    "/bots/{bot_id}/workspace/migrations/{ident}", response_model=migration.Receipt
)
def read_migration(bot_id: UUID, ident: UUID, conn: Conn):
    return migration.receipt(migration.get(conn, bot_id, ident))


@router.get(
    "/bots/{bot_id}/workspace/migrations/{ident}/manifest",
    response_model=dict[str, dict[str, dict] | None],
)
def migration_manifest(bot_id: UUID, ident: UUID, conn: Conn):
    return migration.public_manifest(migration.get(conn, bot_id, ident))


@router.post(
    "/bots/{bot_id}/workspace/migrations/{ident}/apply",
    response_model=migration.Receipt,
)
def apply_migration(bot_id: UUID, ident: UUID, conn: Conn, key: RequiredKey):
    return db.once(
        conn,
        key,
        f"workspace/{bot_id}/migrations/{ident}/apply",
        {},
        lambda: migration.checked(migration.apply, conn, bot_id, ident),
    )


@router.post(
    "/bots/{bot_id}/workspace/migrations/{ident}/rollback",
    response_model=migration.Receipt,
)
def rollback_migration(bot_id: UUID, ident: UUID, conn: Conn, key: RequiredKey):
    return db.once(
        conn,
        key,
        f"workspace/{bot_id}/migrations/{ident}/rollback",
        {},
        lambda: migration.checked(migration.rollback, conn, bot_id, ident),
    )


@router.post(
    "/bots/{bot_id}/workspace/verify", response_model=managed_workspaces.Binding
)
def verify_workspace(bot_id: UUID, conn: Conn, key: RequiredKey):
    return db.once(
        conn,
        key,
        f"workspace/{bot_id}/verify",
        {},
        lambda: migration.checked(migration.verify, conn, bot_id),
    )


@router.get(
    "/bots/{bot_id}/profile-versions",
    response_model=list[m.ProfileVersion],
    deprecated=True,
)
def versions(bot_id: UUID, conn: Conn):
    bot = core.row(conn, "bots", bot_id)
    rows = conn.execute(
        "SELECT * FROM bot_profile_versions WHERE bot_id=%s ORDER BY version_number DESC",
        (bot_id,),
    )
    return [{**v, "profile": studio.to_legacy(bot, v)} for v in rows]


@router.patch(
    "/bots/{bot_id}/profile", response_model=m.ProfileVersion, deprecated=True
)
def profile(bot_id: UUID, body: m.ProfileEdit, conn: Conn, key: Key = None):
    bot = core.row(conn, "bots", bot_id, lock=True)
    return db.once(
        conn,
        key,
        f"profile/{bot_id}",
        body,
        lambda: studio.legacy_write(
            conn, bot, body.expected_version, body.change_reason, value=body.profile
        ),
    )


@router.get("/bots/{bot_id}/profile", response_model=studio.VersionView)
def published_profile(bot_id: UUID, conn: Conn, version_id: UUID | None = None):
    bot = core.row(conn, "bots", bot_id)
    version = (
        studio.lookup_version(conn, bot, version_id)
        if version_id
        else studio.current(conn, bot)
    )
    if not version:
        raise HTTPException(404, "该成员尚未发布 Profile")
    return studio.version_view(
        bot,
        version,
        default_conversation_id=studio.default_conversation_id(conn, bot_id),
    )


@router.get("/bots/{bot_id}/profile/versions", response_model=list[studio.VersionView])
def published_versions(bot_id: UUID, conn: Conn):
    bot = core.row(conn, "bots", bot_id)
    default_chat = studio.default_conversation_id(conn, bot_id)
    return [
        studio.version_view(bot, v, default_conversation_id=default_chat)
        for v in conn.execute(
            "SELECT * FROM bot_profile_versions WHERE bot_id=%s ORDER BY version_number DESC",
            (bot_id,),
        )
    ]


@router.get("/bots/{bot_id}/profile/draft", response_model=studio.DraftView)
def profile_draft(bot_id: UUID, conn: Conn):
    return studio.draft(conn, core.row(conn, "bots", bot_id))


@router.put("/bots/{bot_id}/profile/draft", response_model=studio.DraftView)
def save_profile_draft(
    bot_id: UUID, body: studio.SaveDraft, conn: Conn, key: Key = None
):
    bot = core.row(conn, "bots", bot_id, lock=True)
    return db.once(
        conn,
        key,
        f"profile_draft/{bot_id}",
        studio.profile_receipt_body(body),
        lambda: studio.save_draft(
            conn,
            bot,
            body.expected_revision,
            body.profile,
            confirm_danger_full_access=body.confirm_danger_full_access,
        ),
    )


@router.post("/bots/{bot_id}/profile/validate", response_model=studio.Validation)
def validate_profile(bot_id: UUID, body: studio.DraftRevision, conn: Conn):
    bot = core.row(conn, "bots", bot_id)
    saved = studio.check_revision(conn, bot, body.expected_revision)
    return studio.validate(
        conn, bot, studio.BotProfile.model_validate(saved["profile"]), saved["revision"]
    )[0]


@router.post(
    "/bots/{bot_id}/profile/test", status_code=202, response_model=studio.SandboxResult
)
def test_profile(
    bot_id: UUID, body: studio.SandboxRequest, conn: Conn, key: RequiredKey
):
    bot = core.row(conn, "bots", bot_id)
    return db.once(
        conn,
        key,
        f"profile_test/{bot_id}",
        body,
        lambda: studio.SandboxResult.model_validate(
            studio.enqueue_sandbox(conn, bot, body)
        ),
    )


@router.get("/bots/{bot_id}/profile/tests", response_model=list[studio.SandboxResult])
def profile_tests(bot_id: UUID, conn: Conn):
    core.row(conn, "bots", bot_id)
    return conn.execute(
        "SELECT * FROM profile_sandbox_tests WHERE bot_id=%s ORDER BY created_at DESC,id LIMIT 20",
        (bot_id,),
    ).fetchall()


@router.post(
    "/bots/{bot_id}/profile/polish", response_model=profile_polish.PolishResult
)
def polish_profile(bot_id: UUID, body: profile_polish.PolishRequest):
    return profile_polish.polish(bot_id, body)


@router.post("/bots/{bot_id}/profile/publish", response_model=studio.VersionView)
def publish_profile(
    bot_id: UUID,
    body: studio.Publish,
    conn: Conn,
    key: RequiredKey,
    background: BackgroundTasks,
):
    bot = core.row(conn, "bots", bot_id, lock=True)
    result = db.once(
        conn,
        key,
        f"profile_publish/{bot_id}",
        body,
        lambda: studio.VersionView.model_validate(
            studio.confirm_publication(conn, bot, body)
        ),
    )
    if default_chat := result.get("default_conversation_id"):
        background.add_task(studio.provision_default_conversation, default_chat)
    return result


@router.post(
    "/bots/{bot_id}/profile/rollback/{version_id}", response_model=studio.VersionView
)
def restore_profile(
    bot_id: UUID,
    version_id: UUID,
    body: studio.Publish,
    conn: Conn,
    key: RequiredKey,
    background: BackgroundTasks,
):
    bot = core.row(conn, "bots", bot_id, lock=True)
    result = db.once(
        conn,
        key,
        f"profile_restore/{bot_id}/{version_id}",
        body,
        lambda: studio.VersionView.model_validate(
            studio.confirm_publication(conn, bot, body, version_id)
        ),
    )
    if default_chat := result.get("default_conversation_id"):
        background.add_task(studio.provision_default_conversation, default_chat)
    return result


@router.get("/bots/{bot_id}/profile/diff", response_model=list[studio.Difference])
def profile_diff(
    bot_id: UUID,
    conn: Conn,
    left: Annotated[UUID, Query(alias="from")],
    right: Annotated[UUID, Query(alias="to")],
):
    bot = core.row(conn, "bots", bot_id)
    a = studio.profile_for(bot, studio.lookup_version(conn, bot, left))
    b = studio.profile_for(bot, studio.lookup_version(conn, bot, right))
    derived = {"role_card": {"identity": {"description", "tags"}}}
    return studio.diff(
        a.model_dump(mode="json", exclude=derived),
        b.model_dump(mode="json", exclude=derived),
    )


@router.post("/bots/{bot_id}/lifecycle", response_model=m.Bot)
def lifecycle(
    bot_id: UUID,
    body: m.Lifecycle,
    conn: Conn,
    key: RequiredKey,
    background: BackgroundTasks,
):
    bot = core.row(conn, "bots", bot_id, lock=True)

    result = db.once(
        conn,
        key,
        f"lifecycle/{bot_id}",
        body,
        lambda: studio.change_lifecycle(conn, bot, body),
    )
    if body.lifecycle == "active" and (
        default_chat := result.get("default_conversation_id")
    ):
        background.add_task(studio.provision_default_conversation, default_chat)
    return result


@router.get("/conversations", response_model=list[m.Conversation])
def conversations(conn: Conn):
    return conn.execute(
        """SELECT c.*, CASE WHEN latest.activity_at IS NULL THEN NULL ELSE COALESCE(NULLIF(left(latest.content->>'text',120),''),latest.attachment_name,'图片消息') END AS latest_message,
                  GREATEST(c.created_at,latest.activity_at) AS last_activity_at
           FROM conversations c
           LEFT JOIN LATERAL (
               SELECT m.content,GREATEST(m.created_at,i.completed_at) activity_at,
                   (SELECT a.name FROM message_attachments a WHERE a.message_id=m.id ORDER BY a.scanned_at,a.id LIMIT 1) attachment_name
               FROM messages m LEFT JOIN chat_invocations i ON i.reply_message_id=m.id
               WHERE m.conversation_id=c.id AND m.delivery_status NOT IN ('queued','running')
               ORDER BY GREATEST(m.created_at,i.completed_at) DESC,m.sequence DESC LIMIT 1
           ) latest ON true
           WHERE c.owner_id=%s AND (c.project_id IS NULL OR EXISTS (
               SELECT 1 FROM current_owner_projects p JOIN current_bot_memberships m USING(project_id)
               WHERE p.owner_id=c.owner_id AND m.bot_id=c.bot_id AND p.project_id=c.project_id
           )) ORDER BY last_activity_at DESC,c.id""",
        (db.OWNER,),
    ).fetchall()


@router.post("/conversations", status_code=201, response_model=m.Conversation)
def new_conversation(body: m.ConversationCreate, conn: Conn, key: Key = None):
    if body.project_id is not None:
        db.authorize_project(conn, body.project_id, body.bot_id)
    if key is None:
        raise HTTPException(422, "创建 DSH 会话需要 Idempotency-Key")

    def create():
        bot = core.active_bot(conn, body.bot_id, body.project_id)
        version = studio.current(conn, bot)
        if not version:
            raise HTTPException(409, "Bot 尚未发布 Profile")
        profile = studio.profile_for(bot, version)
        if not chat_delivery.profile_allowed(profile, body.project_id):
            raise HTTPException(403, "此会话未获 Bot Profile 授权")
        ident = uuid5(db.OWNER, f"dsh-chat:{key}:{body.bot_id}:{body.project_id}")
        return core.new_conversation(
            conn,
            bot,
            version,
            profile,
            ident=ident,
            title=body.title,
            project=body.project_id,
        )

    return db.once(
        conn,
        key,
        "conversations",
        body.model_dump(exclude_none=True, exclude={"scope"}),
        create,
    )


@router.get(
    "/conversations/{chat_id}/agent-session",
    response_model=agent_sessions.SessionView | None,
)
def conversation_agent_session(chat_id: UUID, conn: Conn):
    chat = core.conversation(conn, chat_id)
    return agent_sessions.observe_chat(conn, chat)


@router.post(
    "/conversations/{chat_id}/agent-session", response_model=agent_sessions.SessionView
)
def provision_chat_session(chat_id: UUID, conn: Conn):
    return change_chat_session(conn, chat_id, reset=False)


@router.post(
    "/conversations/{chat_id}/reset-agent-context",
    response_model=agent_sessions.SessionView,
)
def reset_chat_session(chat_id: UUID, conn: Conn, key: RequiredKey):
    core.conversation(conn, chat_id)
    return db.once(
        conn,
        key,
        f"reset-agent/{chat_id}",
        {},
        lambda: agent_sessions.SessionView.model_validate(
            change_chat_session(conn, chat_id, reset=True)
        ),
    )


def change_chat_session(conn, chat_id, *, reset):
    chat = core.conversation(conn, chat_id, lock=True)
    chat_delivery.require_open(chat)
    bot = core.active_bot(conn, chat["bot_id"], chat["project_id"])
    version = studio.lookup_version(conn, bot, chat["profile_version_id"])
    published = studio.current(conn, bot)
    if not all(
        chat_delivery.profile_allowed(studio.profile_for(bot, v), chat["project_id"])
        for v in (version, published)
    ):
        raise HTTPException(403, "聊天授权已变更")
    selected = published if reset else version
    try:
        row = agent_sessions.chat_anchor(
            conn, chat, bot, selected, studio.profile_for(bot, selected), reset=reset
        )
    except dsh_agent.DSHErr:
        previous = agent_sessions.latest_external(conn, chat_id, bot["id"])
        if reset or previous is None:
            raise
        return previous
    if selected["id"] != version["id"]:
        conn.execute(
            "UPDATE conversations SET profile_version_id=%s WHERE id=%s",
            (selected["id"], chat_id),
        )
        db.emit(
            conn,
            "conversation.profile.upgraded",
            "conversation",
            chat_id,
            project=chat["project_id"],
            payload={
                "previous_profile_version_id": version["id"],
                "profile_version_id": selected["id"],
            },
        )
    return row


@router.get("/conversations/{chat_id}/messages", response_model=list[m.Message])
def messages(
    chat_id: UUID,
    conn: Conn,
    after: int = Query(default=0, ge=0),
    after_sequence: int | None = Query(default=None, ge=0),
    limit: int = Query(default=500, ge=1, le=500),
    scope: Literal["all", "main"] = "all",
    before: int | None = Query(default=None, gt=0),
    latest: bool = False,
    client_message_id: UUID | None = None,
):
    chat = core.conversation(conn, chat_id, lock=client_message_id is not None)
    if client_message_id:
        known = conn.execute(
            "SELECT id FROM messages WHERE conversation_id=%s AND client_message_id=%s",
            (chat_id, client_message_id),
        ).fetchone()
        return (
            [chat_delivery.readable_message(conn, chat, known["id"])] if known else []
        )
    return chat_delivery.messages(
        conn,
        chat_id,
        after_sequence if after_sequence is not None else after,
        limit,
        main=scope == "main",
        before=before,
        latest=latest,
    )


@router.get("/conversations/{chat_id}/messages/{message_id}", response_model=m.Message)
def conversation_message(chat_id: UUID, message_id: UUID, conn: Conn):
    chat = core.conversation(conn, chat_id)
    return chat_delivery.readable_message(conn, chat, message_id)


@router.post(
    "/conversations/{chat_id}/messages", status_code=201, response_model=m.Message
)
def new_message(chat_id: UUID, body: m.MessageCreate, conn: Conn, key: Key = None):
    chat = core.conversation(conn, chat_id, lock=True)
    if body.client_message_id:
        key = f"chat:{chat_id}:{body.client_message_id}"
    if (body.attachments or body.attachment_refs) and not key:
        raise HTTPException(
            422, "含附件的消息需要 client_message_id 或 Idempotency-Key"
        )
    return db.once(
        conn,
        key,
        f"message/{chat_id}",
        body.model_dump(mode="json", exclude_none=True),
        lambda: chat_delivery.send(conn, chat, body),
    )


@router.post(
    "/conversations/{chat_id}/attachment-references/check",
    response_model=list[m.AttachmentInput],
)
def check_attachment_references(
    chat_id: UUID, body: m.AttachmentReferenceCheck, conn: Conn
):
    chat = core.conversation(conn, chat_id)
    topic = chat_delivery.thread(conn, chat, body.thread_id) if body.thread_id else None
    recipients = body.bot_ids or [chat["bot_id"]]
    for bot_id in recipients:
        chat_delivery.recipient(conn, chat, bot_id, topic, mention=bool(body.bot_ids))
    return chat_attachments.resolve_refs(
        conn, chat, body.thread_id, recipients, body.references
    )


@router.post(
    "/conversations/{chat_id}/invocations/{invocation_id}/retry",
    response_model=m.Message,
)
def retry_invocation(chat_id: UUID, invocation_id: UUID, conn: Conn, key: RequiredKey):
    chat = core.conversation(conn, chat_id, lock=True)
    return db.once(
        conn,
        key,
        f"chat_retry/{invocation_id}",
        {"chat": chat_id},
        lambda: chat_delivery.retry(conn, chat, invocation_id),
    )


@router.post(
    "/messages/{message_id}/threads", status_code=201, response_model=m.ThreadView
)
def open_thread(message_id: UUID, conn: Conn):
    msg = core.row(conn, "messages", message_id)
    chat = core.conversation(conn, msg["conversation_id"], lock=True)
    return chat_delivery.start_thread(conn, chat, msg)


def thread_chat(conn, thread_id, conversation_id=None):
    if conversation_id is None:
        topic = core.row(conn, "chat_threads", thread_id)
        chat = core.conversation(conn, topic["conversation_id"])
    else:
        chat = core.conversation(conn, conversation_id)
        topic = chat_delivery.thread(conn, chat, thread_id)
    return chat, topic


@router.get("/threads/{thread_id}", response_model=m.ThreadDetail)
def read_thread(
    thread_id: UUID,
    conn: Conn,
    after: int = Query(default=0, ge=0),
    limit: int = Query(default=500, ge=1, le=500),
    conversation_id: UUID | None = None,
    before: int | None = Query(default=None, gt=0),
    latest: bool = False,
):
    chat, topic = thread_chat(conn, thread_id, conversation_id)
    root = chat_delivery.readable_message(conn, chat, topic["root_message_id"])
    state, session = chat_delivery.thread_state(conn, chat, topic)
    return {
        **topic,
        "root": root,
        "messages": chat_delivery.messages(
            conn,
            chat["id"],
            after,
            limit,
            thread_id=thread_id,
            before=before,
            latest=latest,
        ),
        "summary": root["thread_summary"],
        "runtime_state": state,
        "agent_session": session,
        "agent_sessions": [
            s
            for s in chat_delivery.thread_sessions(conn, chat, topic)
            if not s["closed_at"]
        ],
    }


@router.post(
    "/threads/{thread_id}/reset-agent-context",
    response_model=agent_sessions.SessionView,
)
def reset_thread_session(
    thread_id: UUID, body: m.ThreadReset, conn: Conn, key: RequiredKey
):
    chat, _topic = thread_chat(conn, thread_id)
    chat = core.conversation(conn, chat["id"], lock=True)
    chat_delivery.require_open(chat)

    def reset():
        bot = core.active_bot(conn, body.bot_id, chat["project_id"])
        previous = agent_sessions.current(
            conn, chat["id"], bot["id"], f"thread:{thread_id}"
        )
        if not previous or previous["id"] != body.session_id:
            raise HTTPException(409, "分支 Session 已变化，请重新读取后选择目标")
        version = studio.current(conn, bot)
        pinned = studio.lookup_version(conn, bot, previous["profile_version_id"])
        if not all(
            chat_delivery.profile_allowed(
                studio.profile_for(bot, v), chat["project_id"]
            )
            for v in (version, pinned)
        ):
            raise HTTPException(403, "分支 Bot 的聊天授权已变化")
        row = agent_sessions.chat_anchor(
            conn,
            chat,
            bot,
            version,
            studio.profile_for(bot, version),
            reset=True,
            key=f"thread:{thread_id}",
        )
        if bot["id"] == chat["bot_id"]:
            conn.execute(
                "UPDATE chat_threads SET profile_version_id=%s WHERE id=%s",
                (version["id"], thread_id),
            )
        else:
            conn.execute(
                """INSERT INTO chat_recipient_sessions(conversation_id,bot_id,session_id,profile_version_id)
                VALUES(%s,%s,%s,%s) ON CONFLICT(conversation_id,bot_id,session_id)
                DO UPDATE SET profile_version_id=excluded.profile_version_id""",
                (chat["id"], bot["id"], thread_id, version["id"]),
            )
        return agent_sessions.SessionView.model_validate(row)

    return db.once(conn, key, f"reset-thread/{thread_id}", body, reset, required=True)


@router.get(
    "/conversations/{chat_id}/context-boundaries",
    response_model=list[m.ContextBoundary],
)
def context_boundaries(chat_id: UUID, conn: Conn, thread_id: UUID | None = None):
    chat = core.conversation(conn, chat_id)
    if thread_id:
        chat_delivery.thread(conn, chat, thread_id)
    rows = conn.execute(
        """SELECT s.id,s.bot_id,b.display_name,s.profile_version_id,e.summary,e.created_at,e.sequence
           FROM agent_runtime_events e JOIN agent_sessions s ON s.id=e.agent_session_id
           JOIN bots b ON b.id=s.bot_id LEFT JOIN current_bot_memberships m ON m.bot_id=s.bot_id AND m.project_id=s.project_id
           WHERE s.owner_id=%s AND s.conversation_id=%s AND e.event_type='session.created'
             AND ((%s::text IS NULL AND s.scope_key NOT LIKE 'thread:%%') OR s.scope_key=%s)
             AND (s.project_id IS NULL OR m.bot_id IS NOT NULL)
             AND e.summary->>'previous_session_id' IS NOT NULL ORDER BY e.created_at,e.sequence""",
        (
            db.OWNER,
            chat_id,
            str(thread_id) if thread_id else None,
            f"thread:{thread_id}",
        ),
    ).fetchall()
    return [
        {
            "id": f"{r['id']}:{r['sequence']}",
            "start_sequence": r["summary"]["context_start_sequence"],
            "bot_id": r["bot_id"],
            "bot_name": r["display_name"],
            "profile_version_id": r["profile_version_id"],
            "profile_version_number": r["summary"]["profile_version_number"],
            "reason": r["summary"]["reason"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]


@router.post(
    "/attachments/images",
    status_code=201,
    response_model=chat_images.ImageUpload,
    max_body_size=10 * 1024 * 1024 + 65536,
)
def add_image(
    conn: Conn,
    conversation_id: Annotated[UUID, Form()],
    file: Annotated[UploadFile, File()],
    key: Key = None,
):
    chat = core.conversation(conn, conversation_id)
    chat_delivery.require_open(chat)
    size = chat_images.byte_limit()
    source = file.file.read(size + 1)
    if len(source) > size:
        raise chat_images.invalid("图片超过上传大小上限")
    mime = file.content_type
    signature = {
        "chat": conversation_id,
        "mime": mime,
        "sha256": hashlib.sha256(source).hexdigest(),
    }
    return db.once(
        conn,
        key,
        "chat_image_upload",
        signature,
        lambda: chat_images.store(conn, chat, source, mime),
    )


@router.get(
    "/attachments/images/{attachment_id}",
    response_class=Response,
    responses={
        200: {
            "description": "已授权的图片字节",
            "content": {
                mime: {"schema": {"type": "string", "format": "binary"}}
                for mime in chat_images.FORMATS
            },
        }
    },
)
def download_image(
    attachment_id: UUID, conn: Conn, conversation_id: UUID | None = None
):
    return chat_images.download(conn, attachment_id, conversation_id)


@router.get(
    "/attachments/images/{attachment_id}/availability",
    response_model=chat_images.ImageUpload,
)
def draft_image(attachment_id: UUID, conversation_id: UUID, conn: Conn):
    return chat_images.pending(conn, attachment_id, conversation_id)


def quote(message_id, body, conn, key, with_task):
    message = core.row(conn, "messages", message_id)
    core.conversation(conn, message["conversation_id"])
    return db.once(
        conn,
        key,
        f"quote/{message_id}/{with_task}",
        body,
        lambda: core.quoted(conn, message_id, body, key, with_task),
    )


@router.post(
    "/messages/{message_id}/quote-to-request",
    status_code=201,
    response_model=m.RequestView,
)
def quote_request(message_id: UUID, body: m.FromQuote, conn: Conn, key: RequiredKey):
    return quote(message_id, body, conn, key, False)


@router.post(
    "/messages/{message_id}/create-task", status_code=201, response_model=m.TaskView
)
def quote_task(message_id: UUID, body: m.FromQuote, conn: Conn, key: RequiredKey):
    return quote(message_id, body, conn, key, True)


@router.get("/requests", response_model=list[m.RequestView])
def requests(conn: Conn):
    return conn.execute(
        """SELECT r.* FROM requests r JOIN current_owner_projects p USING(owner_id,project_id)
                           WHERE owner_id=%s ORDER BY created_at DESC,r.id""",
        (db.OWNER,),
    ).fetchall()


@router.post("/requests", status_code=201, response_model=m.RequestView)
def new_request(body: m.RequestCreate, conn: Conn, key: RequiredKey):
    db.authorize_project(conn, body.project_id)
    return db.once(conn, key, "requests", body, lambda: core.new_request(conn, body))


@router.get("/tasks", response_model=list[m.TaskView])
def tasks(conn: Conn):
    return conn.execute(
        """SELECT t.* FROM tasks t JOIN current_owner_projects p USING(project_id) JOIN requests r ON r.id=t.request_id AND r.owner_id=p.owner_id
                           WHERE p.owner_id=%s ORDER BY t.created_at DESC,t.id""",
        (db.OWNER,),
    ).fetchall()


@router.post("/tasks", status_code=201, response_model=m.TaskView)
def new_task(body: m.TaskCreate, conn: Conn, key: RequiredKey):
    req = core.row(conn, "requests", body.request_id)
    db.authorize_project(conn, req["project_id"], body.assignee_bot_id)
    return db.once(conn, key, "tasks", body, lambda: core.new_task(conn, body, key))


@router.get("/tasks/{task_id}", response_model=m.TaskDetail)
def task(task_id: UUID, conn: Conn):
    return core.task_detail(conn, core.row(conn, "tasks", task_id))


@router.post("/tasks/{task_id}/dependencies", response_model=m.TaskDetail)
def link(task_id: UUID, body: m.Dependencies, conn: Conn, key: RequiredKey):
    task = core.row(conn, "tasks", task_id, lock=True)

    def create():
        core.dependency(conn, task, body.prerequisite_id)
        return core.task_detail(conn, task)

    return db.once(conn, key, f"dependency/{task_id}", body, create)


def action(conn, task_id, name, body, key):
    task = core.row(conn, "tasks", task_id, lock=True)
    return db.once(
        conn,
        key,
        f"{name}/{task_id}",
        body,
        lambda: core.apply_action(conn, task, name, body),
    )


@router.post("/tasks/{task_id}/cancel", response_model=m.TaskView)
def cancel(task_id: UUID, body: m.Action, conn: Conn, key: RequiredKey):
    return action(conn, task_id, "cancel", body, key)


@router.post("/tasks/{task_id}/retry", response_model=m.TaskView)
def retry(task_id: UUID, body: m.Action, conn: Conn, key: RequiredKey):
    return action(conn, task_id, "retry", body, key)


@router.post("/tasks/{task_id}/assign", response_model=m.TaskView)
def assign(task_id: UUID, body: m.Assign, conn: Conn, key: RequiredKey):
    return action(conn, task_id, "assign", body, key)


@router.post("/tasks/{task_id}/reopen", response_model=m.TaskView)
def reopen(task_id: UUID, body: m.Action, conn: Conn, key: RequiredKey):
    return action(conn, task_id, "reopen", body, key)


@router.post("/tasks/{task_id}/reconcile", response_model=m.TaskView)
def reconcile(task_id: UUID, body: m.Reconcile, conn: Conn, key: RequiredKey):
    return action(conn, task_id, "reconcile", body, key)


@router.get("/tasks/{task_id}/timeline", response_model=list[m.Event])
def timeline(task_id: UUID, conn: Conn):
    core.row(conn, "tasks", task_id)
    return conn.execute(
        "SELECT * FROM event_outbox WHERE aggregate_type='task' AND aggregate_id=%s ORDER BY cursor",
        (task_id,),
    ).fetchall()


EVENT_ACL = """(SELECT (
       (e.project_id IS NULL AND e.scope->>'owner_id'=actor.id::text) OR EXISTS (
           SELECT 1 FROM current_owner_projects p WHERE p.project_id=e.project_id AND p.owner_id=actor.id
       )
    ) AND (e.aggregate_type<>'conversation' OR EXISTS (
       SELECT 1 FROM conversations c WHERE c.id=e.aggregate_id AND c.owner_id=actor.id
       AND c.project_id IS NOT DISTINCT FROM e.project_id
       AND (c.project_id IS NULL OR EXISTS (SELECT 1 FROM current_bot_memberships m
           WHERE m.bot_id=c.bot_id AND m.project_id=c.project_id))
    )) FROM (SELECT %s::uuid AS id) actor)"""


@router.get("/events", response_model=list[m.Event])
def recent_events(
    conn: Conn,
    limit: int = Query(default=50, ge=1, le=200),
    after_cursor: int | None = Query(default=None, ge=0),
    conversation_id: UUID | None = None,
):
    if conversation_id:
        core.conversation(conn, conversation_id)
    ordering = "DESC" if after_cursor is None else "ASC"
    return conn.execute(
        "SELECT * FROM event_outbox e WHERE "
        + EVENT_ACL
        + """ AND e.cursor>%s AND (%s::uuid IS NULL OR (aggregate_type='conversation' AND aggregate_id=%s))
              ORDER BY cursor """
        + ordering
        + " LIMIT %s",
        (db.OWNER, after_cursor or 0, conversation_id, conversation_id, limit),
    ).fetchall()


def read_events(cursor, chat, topic=None):
    with db.transaction() as conn:
        if chat:
            conversation = core.conversation(conn, chat)
        scope = ""
        params = [db.OWNER, cursor, chat, chat]
        if topic:
            chat_delivery.thread(conn, conversation, topic)
            # Events persisted before thread_id was added still resolve through their message.
            scope = """ AND (e.payload->>'thread_id'=%s OR (
                NOT (e.payload ? 'thread_id') AND EXISTS (
                    SELECT 1 FROM messages m WHERE m.thread_id=%s AND m.id::text=e.payload->>'message_id'
                )
            ))"""
            params.extend((str(topic), topic))
        rows = conn.execute(
            "SELECT * FROM event_outbox e WHERE "
            + EVENT_ACL
            + " AND e.cursor>%s AND (%s::uuid IS NULL OR (e.aggregate_type='conversation' AND e.aggregate_id=%s))"
            + scope
            + " ORDER BY e.cursor LIMIT 100",
            params,
        ).fetchall()
        return [m.Event.model_validate(row).model_dump(mode="json") for row in rows]


def stream(request, cursor, last, chat=None, topic=None):
    if last is not None:
        try:
            cursor = max(cursor, int(last))
            if not 0 <= int(last) <= 2**63 - 1:
                raise ValueError
        except ValueError:
            raise HTTPException(422, "无效的 Last-Event-ID")

    async def generate():
        nonlocal cursor
        idle = 0
        while not await request.is_disconnected():
            try:
                batch = await run_in_threadpool(read_events, cursor, chat, topic)
            except HTTPException:
                return
            for event in batch:
                cursor = event["cursor"]
                yield f"id: {cursor}\nevent: {event['event_type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
            if not batch:
                if idle % 20 == 0:
                    yield ": keepalive\n\n"
                idle += 1
                await asyncio.sleep(0.5)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


Cursor = Annotated[int, Query(ge=0, le=2**63 - 1)]
LastEvent = Annotated[str | None, Header(alias="Last-Event-ID")]
SSE_RESULT = {
    200: {
        "description": "通过 id 游标续传已提交事件",
        "content": {"text/event-stream": {"schema": {"type": "string"}}},
    }
}


@router.get("/events/stream", response_class=StreamingResponse, responses=SSE_RESULT)
def all_events(request: Request, cursor: Cursor = 0, last: LastEvent = None):
    return stream(request, cursor, last)


@router.get(
    "/conversations/{chat_id}/stream",
    response_class=StreamingResponse,
    responses=SSE_RESULT,
)
def chat_events(
    chat_id: UUID,
    request: Request,
    conn: Conn,
    cursor: Cursor = 0,
    last: LastEvent = None,
):
    core.conversation(conn, chat_id)
    return stream(request, cursor, last, chat_id)


@router.get(
    "/threads/{thread_id}/stream",
    response_class=StreamingResponse,
    responses=SSE_RESULT,
)
def thread_events(
    thread_id: UUID,
    request: Request,
    conn: Conn,
    cursor: Cursor = 0,
    last: LastEvent = None,
    conversation_id: UUID | None = None,
):
    chat, topic = thread_chat(conn, thread_id, conversation_id)
    return stream(request, cursor, last, chat["id"], topic["id"])


@router.post("/bots", status_code=201, response_model=m.Bot)
def draft_bot(body: studio.CreateBot, conn: Conn, key: RequiredKey):
    return db.once(
        conn,
        key,
        "bot_draft",
        studio.profile_receipt_body(body),
        lambda: studio.new_bot(conn, body),
    )


@router.post("/bots/{bot_id}/duplicate", status_code=201, response_model=m.Bot)
def copy_bot(bot_id: UUID, body: studio.CopyBot, conn: Conn, key: RequiredKey):
    bot = core.row(conn, "bots", bot_id)
    return db.once(
        conn,
        key,
        f"bot_duplicate/{bot_id}",
        body,
        lambda: studio.duplicate(conn, bot, body),
    )


@router.post(
    "/bots/{bot_id}/profile-rollback", response_model=m.ProfileVersion, deprecated=True
)
def rollback(bot_id: UUID, body: m.Rollback, conn: Conn, key: RequiredKey):
    bot = core.row(conn, "bots", bot_id, lock=True)
    return db.once(
        conn,
        key,
        f"rollback/{bot_id}",
        body,
        lambda: studio.legacy_write(
            conn, bot, body.expected_version, body.reason, restore_id=body.version_id
        ),
    )


@router.post(
    "/requests/{request_id}/decompose", status_code=201, response_model=list[m.TaskView]
)
def decompose(request_id: UUID, body: m.Decompose, conn: Conn, key: RequiredKey):
    req = core.row(conn, "requests", request_id, lock=True)
    for t in body.tasks:
        db.authorize_project(conn, req["project_id"], t.assignee_bot_id)

    def create():
        return [
            core.new_task(
                conn,
                m.TaskCreate(request_id=request_id, **t.model_dump()),
                f"decompose/{request_id}/{key}/{i}",
            )
            for i, t in enumerate(body.tasks)
        ]

    return db.once(conn, key, f"decompose/{request_id}", body, create)


@router.post("/tasks/{task_id}/input", response_model=m.TaskView)
def answer(task_id: UUID, body: m.MessageCreate, conn: Conn, key: RequiredKey):
    task = core.row(conn, "tasks", task_id, lock=True)

    def save():
        if task["status"] != "waiting_for_input":
            raise HTTPException(409, "该任务当前未等待输入")
        db.authorize_project(conn, task["project_id"], task["assignee_bot_id"])
        changed = conn.execute(
            """UPDATE task_requirements SET input_answer=%s,answered_at=now()
                                WHERE task_id=%s AND input_question IS NOT NULL AND input_answer IS NULL RETURNING task_id""",
            (body.text, task_id),
        ).fetchone()
        if not changed:
            raise HTTPException(409, "该问题已回答")
        db.emit(
            conn,
            "task.input_received",
            "task",
            task_id,
            project=task["project_id"],
            correlation=task["request_id"],
        )
        gates.refresh(conn, task)
        return core.row(conn, "tasks", task_id)

    return db.once(conn, key, f"task.input/{task_id}", body, save)


@router.post("/tasks/{task_id}/report-unknown", response_model=m.TaskView)
def report_unknown(task_id: UUID, body: m.EvidenceNote, conn: Conn, key: RequiredKey):
    task = core.row(conn, "tasks", task_id, lock=True)

    def park():
        if task["status"] != "running":
            raise HTTPException(409, "只可报告当前运行的未知结果")
        conn.execute(
            "UPDATE task_runs SET status='unknown_outcome',updated_at=now() WHERE task_id=%s AND attempt=%s",
            (task_id, task["attempt"]),
        )
        db.emit(
            conn,
            "task.reconciliation_requested",
            "task",
            task_id,
            project=task["project_id"],
            correlation=task["request_id"],
            payload={"evidence_ref": body.evidence_ref, "attempt": task["attempt"]},
        )
        result = core.change_status(
            conn, task, "unknown_outcome", "owner", reason=body.reason
        )
        core.sync_request(conn, task["request_id"])
        return result

    return db.once(conn, key, f"task.unknown/{task_id}", body, park)


@router.get("/messages/{message_id}/attachments", response_model=list[m.Attachment])
def attachments(message_id: UUID, conn: Conn):
    msg = core.row(conn, "messages", message_id)
    core.conversation(conn, msg["conversation_id"])
    return conn.execute(
        "SELECT * FROM message_attachments WHERE message_id=%s ORDER BY scanned_at",
        (message_id,),
    ).fetchall()


@router.get("/attachments/{attachment_id}", response_model=m.AttachmentContent)
def attachment(attachment_id: UUID, conn: Conn):
    item = core.row(conn, "message_attachments", attachment_id)
    msg = core.row(conn, "messages", item["message_id"])
    core.conversation(conn, msg["conversation_id"])
    return item


app.include_router(router, prefix="/api/v1")
app.include_router(extensions.router, prefix="/api/v1", responses=DOMAIN_ERRORS)
