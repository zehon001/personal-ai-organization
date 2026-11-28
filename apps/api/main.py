"""Local, single-owner organization API. Run from the repository root."""

import asyncio
import json
from contextlib import asynccontextmanager
from ipaddress import ip_address
from typing import Annotated
from urllib.parse import urlsplit
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from psycopg.types.json import Jsonb
from starlette.concurrency import run_in_threadpool

from apps.extensions import router as extensions

from . import core, db, gates
from . import models as m
from .runtime import adapter


def initialize():
    with db.transaction() as conn:
        db.migrate(conn)
        extensions.migrate(conn)
        gates.migrate(conn)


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


def connection(request: Request):
    with db.transaction() as conn:
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            # This single-owner application serializes related write decisions.
            conn.execute("SELECT pg_advisory_xact_lock(71305)")
        yield conn


Conn = Annotated[psycopg.Connection, Depends(connection, scope="function")]
Key = Annotated[
    str | None, Header(alias="Idempotency-Key", max_length=160, min_length=1)
]
RequiredKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=160)
]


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


@router.get("/bots", response_model=list[m.Bot])
def bots(conn: Conn):
    return conn.execute(
        "SELECT * FROM bots ORDER BY created_at,display_name"
    ).fetchall()


@router.get("/bots/{bot_id}", response_model=m.Bot)
def bot(bot_id: UUID, conn: Conn):
    return core.row(conn, "bots", bot_id)


@router.get("/bots/{bot_id}/profile-versions", response_model=list[m.ProfileVersion])
def versions(bot_id: UUID, conn: Conn):
    core.row(conn, "bots", bot_id)
    return conn.execute(
        "SELECT * FROM bot_profile_versions WHERE bot_id=%s ORDER BY version_number DESC",
        (bot_id,),
    ).fetchall()


@router.patch("/bots/{bot_id}/profile", response_model=m.ProfileVersion)
def profile(bot_id: UUID, body: m.ProfileEdit, conn: Conn, key: Key = None):
    bot = core.row(conn, "bots", bot_id, lock=True)

    def edit():
        if bot["lifecycle"] in ("retired", "archived"):
            raise HTTPException(409, "退役或归档成员的历史只读")
        previous = core.row(
            conn, "bot_profile_versions", bot["current_profile_version_id"]
        )
        if previous["version_number"] != body.expected_version:
            raise HTTPException(409, "Profile 版本已变更")
        for project in body.profile.expertise.project_ids:
            db.authorize_project(conn, project, bot_id)
        latest = conn.execute(
            """INSERT INTO bot_profile_versions(bot_id,version_number,profile,change_reason,created_by)
                                 VALUES(%s,%s,%s,%s,%s) RETURNING *""",
            (
                bot_id,
                body.expected_version + 1,
                Jsonb(body.profile.model_dump()),
                body.change_reason,
                db.OWNER,
            ),
        ).fetchone()
        identity = body.profile.identity
        conn.execute(
            "UPDATE bots SET current_profile_version_id=%s,display_name=%s,description=%s,updated_at=now() WHERE id=%s",
            (latest["id"], identity.display_name, identity.description, bot_id),
        )
        db.emit(
            conn,
            "bot.profile.updated",
            "bot",
            bot_id,
            payload={"profile_version_id": latest["id"]},
        )
        return latest

    return db.once(conn, key, f"profile/{bot_id}", body, edit)


@router.post("/bots/{bot_id}/lifecycle", response_model=m.Bot)
def lifecycle(bot_id: UUID, body: m.Lifecycle, conn: Conn, key: RequiredKey):
    bot = core.row(conn, "bots", bot_id, lock=True)

    def change():
        allowed = {
            "draft": ["configured"],
            "configured": ["active", "retired"],
            "active": ["paused", "retired"],
            "paused": ["active", "retired"],
            "retired": ["archived"],
            "archived": [],
        }
        if body.lifecycle not in allowed[bot["lifecycle"]]:
            raise HTTPException(409, "成员状态转换无效")
        changed = conn.execute(
            "UPDATE bots SET lifecycle=%s,updated_at=now() WHERE id=%s RETURNING *",
            (body.lifecycle, bot_id),
        ).fetchone()
        db.emit(conn, "bot.lifecycle.updated", "bot", bot_id, payload=body.model_dump())
        return changed

    return db.once(conn, key, f"lifecycle/{bot_id}", body, change)


@router.get("/conversations", response_model=list[m.Conversation])
def conversations(conn: Conn):
    return conn.execute(
        """SELECT c.* FROM conversations c JOIN current_owner_projects p USING(owner_id,project_id)
                           JOIN current_bot_memberships b USING(bot_id,project_id) WHERE c.owner_id=%s
                           ORDER BY updated_at DESC,c.id""",
        (db.OWNER,),
    ).fetchall()


@router.post("/conversations", status_code=201, response_model=m.Conversation)
def new_conversation(body: m.ConversationCreate, conn: Conn, key: Key = None):
    core.active_bot(conn, body.bot_id, body.project_id)

    def create():
        chat = conn.execute(
            """INSERT INTO conversations(bot_id,owner_id,title,project_id) VALUES(%s,%s,%s,%s) RETURNING *""",
            (body.bot_id, db.OWNER, body.title, body.project_id),
        ).fetchone()
        db.emit(
            conn,
            "conversation.created",
            "conversation",
            chat["id"],
            project=body.project_id,
        )
        return chat

    return db.once(conn, key, "conversations", body, create)


@router.get("/conversations/{chat_id}/messages", response_model=list[m.Message])
def messages(
    chat_id: UUID,
    conn: Conn,
    after: int = Query(default=0, ge=0),
    limit: int = Query(default=500, ge=1, le=500),
):
    core.conversation(conn, chat_id)
    return conn.execute(
        "SELECT * FROM messages WHERE conversation_id=%s AND sequence>%s ORDER BY sequence LIMIT %s",
        (chat_id, after, limit),
    ).fetchall()


@router.post(
    "/conversations/{chat_id}/messages", status_code=201, response_model=m.Message
)
def new_message(chat_id: UUID, body: m.MessageCreate, conn: Conn, key: Key = None):
    chat = core.conversation(conn, chat_id, lock=True)
    return db.once(
        conn,
        key,
        f"message/{chat_id}",
        body,
        lambda: core.message_pair(conn, chat, body.text),
    )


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


EVENT_ACL = """(e.project_id IS NULL OR EXISTS (SELECT 1 FROM current_owner_projects p WHERE e.project_id=p.project_id AND p.owner_id=%s))"""


@router.get("/events", response_model=list[m.Event])
def recent_events(conn: Conn, limit: int = Query(default=50, ge=1, le=200)):
    return conn.execute(
        "SELECT * FROM event_outbox e WHERE "
        + EVENT_ACL
        + " ORDER BY cursor DESC LIMIT %s",
        (db.OWNER, limit),
    ).fetchall()


def read_events(cursor, chat):
    with db.transaction() as conn:
        if chat:
            core.conversation(conn, chat)
        rows = conn.execute(
            "SELECT * FROM event_outbox e WHERE "
            + EVENT_ACL
            + """ AND e.cursor>%s AND (%s::uuid IS NULL OR (e.aggregate_type='conversation' AND e.aggregate_id=%s))
                                ORDER BY e.cursor LIMIT 100""",
            (db.OWNER, cursor, chat, chat),
        ).fetchall()
        return [m.Event.model_validate(row).model_dump(mode="json") for row in rows]


def stream(request, cursor, last, chat=None):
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
            batch = await run_in_threadpool(read_events, cursor, chat)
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


@router.post("/bots", status_code=201, response_model=m.Bot)
def draft_bot(body: m.DraftBot, conn: Conn, key: RequiredKey):
    def create():
        if conn.execute("SELECT 1 FROM bots WHERE slug=%s", (body.slug,)).fetchone():
            raise HTTPException(409, "成员标识已存在")
        identity = body.profile.identity
        # New draft identities do not inherit grants, sessions, adoption or private memory.
        record = conn.execute(
            "INSERT INTO bots(slug,display_name,description,lifecycle) VALUES(%s,%s,%s,'draft') RETURNING id",
            (body.slug, identity.display_name, identity.description),
        ).fetchone()
        profile_id = conn.execute(
            """INSERT INTO bot_profile_versions(bot_id,version_number,profile,change_reason,created_by)
                                   VALUES(%s,1,%s,%s,%s) RETURNING id""",
            (
                record["id"],
                Jsonb(body.profile.model_dump()),
                body.change_reason,
                db.OWNER,
            ),
        ).fetchone()["id"]
        result = conn.execute(
            "UPDATE bots SET current_profile_version_id=%s WHERE id=%s RETURNING *",
            (profile_id, record["id"]),
        ).fetchone()
        db.emit(
            conn,
            "bot.created",
            "bot",
            record["id"],
            payload={"profile_version_id": profile_id},
        )
        return result

    return db.once(conn, key, "bot_draft", body, create)


@router.post("/bots/{bot_id}/profile-rollback", response_model=m.ProfileVersion)
def rollback(bot_id: UUID, body: m.Rollback, conn: Conn, key: RequiredKey):
    previous = core.row(conn, "bot_profile_versions", body.version_id)
    if previous["bot_id"] != bot_id:
        raise HTTPException(404, "此成员没有该版本")

    def apply():
        return profile(
            bot_id,
            m.ProfileEdit(
                expected_version=body.expected_version,
                profile=previous["profile"],
                change_reason=body.reason,
            ),
            conn,
            None,
        )

    return db.once(conn, key, f"rollback/{bot_id}", body, apply)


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


@router.post(
    "/messages/{message_id}/attachments", status_code=201, response_model=m.Attachment
)
def add_attachment(
    message_id: UUID, body: m.AttachmentInput, conn: Conn, key: RequiredKey
):
    from .runtime import digest

    msg = core.row(conn, "messages", message_id)
    chat = core.conversation(conn, msg["conversation_id"], lock=True)
    if msg["sender_type"] != "owner":
        raise HTTPException(403, "附件仅可附至所有者的消息")
    encoded = body.content.encode("utf-8")
    suffix = ".md" if body.mime_type == "text/markdown" else ".txt"
    if (
        not body.name.endswith(suffix)
        or len(encoded) > 65536
        or any(ord(x) < 32 and x not in "\n\t\r" for x in body.content)
    ):
        raise HTTPException(422, "只支持 64 KiB 以内的 UTF-8 纯文本或 Markdown")
    if (
        "EICAR-STANDARD-ANTIVIRUS-TEST-FILE" in body.content
        or "<script" in body.content.lower()
    ):
        raise HTTPException(422, "文本附件未通过内容检查")

    def attach():
        item = conn.execute(
            """INSERT INTO message_attachments(message_id,name,mime_type,content,byte_size,checksum)
                             VALUES(%s,%s,%s,%s,%s,%s) RETURNING *""",
            (
                message_id,
                body.name,
                body.mime_type,
                body.content,
                len(encoded),
                digest(body.content),
            ),
        ).fetchone()
        db.emit(
            conn,
            "message.attachment_added",
            "conversation",
            chat["id"],
            project=chat["project_id"],
            payload={"attachment_id": item["id"], "message_id": message_id},
        )
        return m.Attachment.model_validate(item)

    return db.once(conn, key, f"attachment/{message_id}", body, attach)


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
