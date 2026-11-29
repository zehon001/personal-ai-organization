from typing import Annotated, Literal
from urllib.parse import quote
from uuid import UUID, uuid5

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Path,
    Query,
    UploadFile,
)
from fastapi.responses import Response

from . import db
from . import workspace_artifacts as artifacts
from . import workspace_gateway as gateway
from . import workspace_models as m
from .dependencies import Conn, RequiredKey

router = APIRouter(prefix="/bots/{bot_id}/workspace", tags=["工作区文件"])


def query_project(
    project_id: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    scope: Literal["organization", "project"] | None = None,
):
    if (scope == "organization" and project_id) or (
        scope == "project" and not project_id
    ):
        raise HTTPException(422, "工作区范围与项目参数不匹配")
    return project_id


WorkspaceProject = Annotated[str | None, Depends(query_project)]


def command(conn, bot, key, body, op, execute, *, suffix=""):
    with gateway.guarded(bot, op, body.project_id, body.session_id):
        scope = gateway.authorize(
            conn, bot, body.project_id, body.session_id, body.generation
        )
        return db.once(
            conn,
            key,
            f"workspace/{bot}/{op}/{suffix}",
            body,
            lambda: execute(scope),
            required=True,
        )


DOWNLOAD = {
    200: {
        "description": "经权限和 SHA-256 核验的附件",
        "content": {
            "application/octet-stream": {
                "schema": {"type": "string", "format": "binary"}
            }
        },
    }
}


@router.get("/files", response_model=list[m.Entry])
def files(
    bot_id: UUID,
    conn: Conn,
    path: str = Query("", max_length=512),
    project_id: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    session_id: UUID | None = None,
    scope: Literal["organization", "project"] | None = None,
):
    project_id = query_project(project_id, scope)
    if project_id is None and scope is None and session_id is None:
        default = conn.execute(
            """SELECT p.project_id FROM current_owner_projects p JOIN current_bot_memberships m USING(project_id)
                WHERE owner_id=%s AND bot_id=%s ORDER BY p.project_id LIMIT 1""",
            (db.OWNER, bot_id),
        ).fetchone()
        if default:
            project_id = default["project_id"]
    with gateway.guarded(bot_id, "list", project_id, session_id):
        return gateway.list_files(
            conn, gateway.authorize(conn, bot_id, project_id, session_id), path
        )


@router.get("/files/content", response_model=m.TextFile)
def content(
    bot_id: UUID,
    path: str,
    project_id: WorkspaceProject,
    conn: Conn,
    session_id: UUID | None = None,
):
    with gateway.guarded(bot_id, "read_text", project_id, session_id):
        _, info = gateway.read(
            conn,
            gateway.authorize(conn, bot_id, project_id, session_id),
            path,
            "read_text",
        )
        return info


@router.get("/files/stat", response_model=m.FileStat)
def stat_file(
    bot_id: UUID,
    path: str,
    project_id: WorkspaceProject,
    conn: Conn,
    session_id: UUID | None = None,
):
    with gateway.guarded(bot_id, "stat", project_id, session_id):
        return gateway.read(
            conn, gateway.authorize(conn, bot_id, project_id, session_id), path, "stat"
        )[1]


def attachment(data, name):
    return Response(
        data,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": "attachment; filename*=UTF-8''"
            + quote(name, safe=""),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox",
        },
    )


@router.get("/download", response_class=Response, responses=DOWNLOAD)
def download(
    bot_id: UUID,
    path: str,
    project_id: WorkspaceProject,
    conn: Conn,
    session_id: UUID | None = None,
):
    with gateway.guarded(bot_id, "download", project_id, session_id):
        data, info = gateway.read(
            conn,
            gateway.authorize(conn, bot_id, project_id, session_id),
            path,
            "download",
        )
        return attachment(data, info["name"])


@router.post("/files", response_model=m.StageReceipt)
def stage_text(bot_id: UUID, body: gateway.WriteInput, conn: Conn, key: RequiredKey):
    return command(
        conn,
        bot_id,
        key,
        body,
        "stage",
        lambda scope: gateway.stage(
            conn,
            scope,
            body.path,
            body.text.encode(),
            body.operation,
            body.expected_sha256,
        ),
    )


@router.post("/files/{ident}/commit", response_model=m.StageReceipt)
def commit(
    bot_id: UUID, ident: UUID, body: gateway.ScopeInput, conn: Conn, key: RequiredKey
):
    return command(
        conn,
        bot_id,
        key,
        body,
        "commit",
        lambda scope: gateway.commit(conn, scope, ident),
        suffix=str(ident),
    )


@router.post("/files/{ident}/cancel", response_model=m.StageReceipt)
def cancel(
    bot_id: UUID, ident: UUID, body: gateway.ScopeInput, conn: Conn, key: RequiredKey
):
    return command(
        conn,
        bot_id,
        key,
        body,
        "cancel",
        lambda scope: gateway.commit(conn, scope, ident, cancel=True),
        suffix=str(ident),
    )


@router.get("/file-operations/{operation_id}", response_model=m.StageReceipt | None)
def operation_receipt(
    bot_id: UUID,
    operation_id: Annotated[str, Path(min_length=1, max_length=160)],
    project_id: WorkspaceProject,
    conn: Conn,
    generation: int = Query(gt=0),
    session_id: UUID | None = None,
):
    with gateway.guarded(bot_id, "receipt", project_id, session_id):
        scope = gateway.authorize(conn, bot_id, project_id, session_id)
        return gateway.operation_receipt(conn, scope, operation_id, generation)


@router.post("/upload", response_model=m.StageReceipt)
def upload(
    bot_id: UUID,
    conn: Conn,
    key: RequiredKey,
    generation: Annotated[int, Form()],
    file: Annotated[UploadFile, File()],
    project_id: Annotated[str | None, Form(min_length=1, max_length=100)] = None,
):
    import hashlib

    with gateway.guarded(bot_id, "upload", project_id):
        scope = gateway.authorize(conn, bot_id, project_id, generation=generation)
        name = file.filename or ""
        if gateway.logical(name) != (name,):
            raise HTTPException(422, "文件名无效")
        data = file.file.read(gateway.fs.MAX_FILE + 1)
        if len(data) > gateway.fs.MAX_FILE:
            raise HTTPException(422, "上传文件超过大小限制")
        body = {
            "name": name,
            "sha256": hashlib.sha256(data).hexdigest(),
            "project": project_id,
            "generation": generation,
        }
        # Upload and commit are independent requests, so a lost response can resume the same stage.
        return db.once(
            conn,
            key,
            f"workspace/{bot_id}/upload",
            body,
            lambda: gateway.stage(conn, scope, "quarantine/" + name, data, "upload"),
            required=True,
        )


@router.post("/move", response_model=m.MoveReceipt)
def move(bot_id: UUID, body: gateway.MoveInput, conn: Conn, key: RequiredKey):
    return command(
        conn,
        bot_id,
        key,
        body,
        "move",
        lambda scope: gateway.relocate(
            conn,
            scope,
            body.path,
            body.destination,
            body.expected_sha256,
            "move",
            uuid5(bot_id, "move:" + key),
        ),
    )


@router.post("/trash", response_model=m.MoveReceipt)
def trash(bot_id: UUID, body: gateway.PathInput, conn: Conn, key: RequiredKey):
    return command(
        conn,
        bot_id,
        key,
        body,
        "trash",
        lambda scope: gateway.relocate(
            conn,
            scope,
            body.path,
            "",
            body.expected_sha256,
            "trash",
            uuid5(bot_id, "trash:" + key),
        ),
    )


@router.get("/trash", response_model=list[m.TrashEntry])
def trash_list(
    bot_id: UUID,
    project_id: WorkspaceProject,
    conn: Conn,
    session_id: UUID | None = None,
):
    return gateway.trash_rows(
        conn, gateway.authorize(conn, bot_id, project_id, session_id)
    )


@router.post("/trash/{ident}/restore", response_model=m.MoveReceipt)
def restore(
    bot_id: UUID, ident: UUID, body: gateway.ScopeInput, conn: Conn, key: RequiredKey
):
    def execute(scope):
        item = next(
            (i for i in gateway.trash_rows(conn, scope) if i["id"] == ident), None
        )
        if not item:
            raise HTTPException(404, "回收站条目不存在")
        return gateway.relocate(
            conn, scope, "", item["logical_path"], item["sha256"], "restore", ident
        )

    return command(conn, bot_id, key, body, "restore", execute, suffix=str(ident))


@router.get("/activity", response_model=list[m.Activity])
def activity(
    bot_id: UUID,
    project_id: WorkspaceProject,
    conn: Conn,
    session_id: UUID | None = None,
):
    scope = gateway.authorize(conn, bot_id, project_id, session_id)
    return conn.execute(
        """SELECT id,logical_path,operation,status,actor,sha256,byte_count,created_at FROM workspace_file_operations
        WHERE binding_id=%s AND project_id IS NOT DISTINCT FROM %s AND session_id IS NOT DISTINCT FROM %s AND operation!='list'
        UNION ALL SELECT event_id,'',event_type,'completed',actor,payload->>'manifest',NULL,occurred_at
        FROM event_outbox WHERE aggregate_type='bot' AND aggregate_id=%s AND %s::uuid IS NULL
        AND event_type IN ('workspace.migration_planned','workspace.migration_applied','workspace.migration_rolled_back')
        ORDER BY created_at DESC LIMIT 100""",
        (scope.row["id"], project_id, session_id, bot_id, session_id),
    ).fetchall()


@router.post("/artifacts", response_model=m.Artifact)
def promote(bot_id: UUID, body: artifacts.Promote, conn: Conn, key: RequiredKey):
    return command(
        conn,
        bot_id,
        key,
        body,
        "promote",
        lambda scope: artifacts.promote(
            conn, scope, body.stage_id, body.expected_sha256
        ),
    )


@router.get("/artifacts", response_model=list[m.Artifact])
def list_artifacts(
    bot_id: UUID,
    project_id: WorkspaceProject,
    conn: Conn,
    conversation_id: UUID | None = None,
    session_id: UUID | None = None,
):
    scope = gateway.authorize(conn, bot_id, project_id, session_id)
    if conversation_id:
        from . import core

        chat = core.conversation(conn, conversation_id)
        if chat["project_id"] != project_id:
            raise HTTPException(403, "会话项目不匹配")
    return conn.execute(
        artifacts.COLUMNS
        + """ WHERE s.binding_id=%s AND s.project_id IS NOT DISTINCT FROM %s AND s.owner_id=%s AND
        (%s::uuid IS NULL OR s.conversation_id=%s) AND (%s::uuid IS NULL OR s.session_id=%s) ORDER BY s.created_at DESC""",
        (
            scope.row["id"],
            project_id,
            db.OWNER,
            conversation_id,
            conversation_id,
            session_id,
            session_id,
        ),
    ).fetchall()


@router.get("/artifacts/history", response_model=list[m.HistoricalArtifact])
def historical_artifacts(bot_id: UUID, project_id: str, conn: Conn):
    scope = gateway.authorize(conn, bot_id, project_id)
    return conn.execute(
        """SELECT a.id,a.task_id,a.run_id,a.name,a.mime_type,a.created_at,octet_length(a.content) byte_count,
        a.checksum sha256,a.checksum=encode(sha256(convert_to(a.content,'UTF8')),'hex') verified
        FROM artifacts a JOIN tasks t ON t.id=a.task_id AND t.project_id=a.project_id
        JOIN task_runs r ON r.id=a.run_id AND r.task_id=t.id
        WHERE t.assignee_bot_id=%s AND a.project_id=%s AND NOT EXISTS (
        SELECT FROM artifact_sources s WHERE s.artifact_id=a.id) ORDER BY a.created_at DESC,a.id""",
        (scope.row["bot_id"], scope.project),
    ).fetchall()


@router.post(
    "/conversations/{chat_id}/messages/{message_id}/artifact", response_model=m.Artifact
)
def save_message(
    bot_id: UUID,
    chat_id: UUID,
    message_id: UUID,
    body: gateway.ScopeInput,
    conn: Conn,
    key: RequiredKey,
):
    return command(
        conn,
        bot_id,
        key,
        body,
        "save_message",
        lambda scope: artifacts.save_message(conn, bot_id, chat_id, message_id, body),
        suffix=str(chat_id) + "/" + str(message_id),
    )


@router.get("/artifacts/{ident}/download", response_class=Response, responses=DOWNLOAD)
def download_artifact(
    bot_id: UUID, ident: UUID, project_id: WorkspaceProject, conn: Conn
):
    with gateway.guarded(bot_id, "artifact_download", project_id):
        data, meta = artifacts.download(
            conn, gateway.authorize(conn, bot_id, project_id), ident
        )
        return attachment(data, meta["name"])


@router.get("/artifacts/{ident}/preview", response_model=m.Preview)
def preview_artifact(
    bot_id: UUID, ident: UUID, project_id: WorkspaceProject, conn: Conn
):
    with gateway.guarded(bot_id, "artifact_preview", project_id):
        data, meta = artifacts.download(
            conn, gateway.authorize(conn, bot_id, project_id), ident
        )
        return {"text": gateway.safe_text(data), "sha256": meta["sha256"]}


@router.post("/artifacts/{ident}/share", response_model=m.Artifact)
def share_artifact(
    bot_id: UUID, ident: UUID, body: gateway.ScopeInput, conn: Conn, key: RequiredKey
):
    def share(scope):
        if scope.project is None:
            raise HTTPException(422, "组织会话产物仅限 Bot 工作区")
        _, meta = artifacts.download(conn, scope, ident)
        conn.execute(
            "INSERT INTO workspace_artifact_shares(artifact_id,owner_id,project_id) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING",
            (ident, db.OWNER, scope.project),
        )
        gateway.audit(conn, scope, "share", meta["logical_path"], sha=meta["sha256"])
        return artifacts.one(conn, scope, ident)

    return command(conn, bot_id, key, body, "share", share, suffix=str(ident))
