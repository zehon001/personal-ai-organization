"""Promote committed output bytes into the existing Artifact registry."""

import hashlib
import json
from uuid import UUID, uuid5

from fastapi import HTTPException
from pydantic import Field

from . import (
    core,
    db,
)
from . import (
    managed_workspaces as work,
)
from . import (
    workspace_domain as domain,
)
from . import (
    workspace_files as fs,
)
from . import (
    workspace_gateway as gate,
)


class Promote(gate.ScopeInput):
    stage_id: UUID
    expected_sha256: str = Field(pattern="^[0-9a-f]{64}$")


COLUMNS = """SELECT a.id,a.name,a.mime_type,a.artifact_type,s.bot_id,b.display_name AS bot_name,
       s.project_id,s.binding_id,s.generation,s.session_id,s.task_run_id,s.invocation_id,s.conversation_id,s.message_id,
       s.logical_path,s.operation_id,s.sha256,s.byte_count,s.version,s.validation_status,s.actor,s.reason,
       s.supersedes_artifact_id,s.created_at,CASE WHEN sh.artifact_id IS NULL THEN 'bot_private' ELSE 'project' END visibility
       FROM artifact_sources s JOIN artifacts a ON a.id=s.artifact_id JOIN bots b ON b.id=s.bot_id
       LEFT JOIN workspace_artifact_shares sh ON sh.artifact_id=a.id"""


def one(conn, scope, ident):
    item = conn.execute(
        COLUMNS
        + " WHERE s.artifact_id=%s AND s.binding_id=%s AND s.project_id IS NOT DISTINCT FROM %s AND s.owner_id=%s",
        (ident, scope.row["id"], scope.project, db.OWNER),
    ).fetchone()
    if not item:
        raise HTTPException(404, "没有可访问的工作区产物")
    return item


def promote(
    conn,
    scope,
    stage_id,
    sha,
    *,
    kind="workspace_file",
    reason="Owner 提交会话输出",
    message=None,
    conversation=None,
):
    record = conn.execute(
        """SELECT * FROM workspace_file_stages WHERE id=%s AND binding_id=%s AND generation=%s AND state='committed'
           AND session_id IS NOT DISTINCT FROM %s AND project_id IS NOT DISTINCT FROM %s""",
        (stage_id, scope.row["id"], scope.row["generation"], scope.sid, scope.project),
    ).fetchone()
    if (
        not record
        or not (scope.sid or scope.run_id)
        or not record["logical_path"].startswith("output/")
    ):
        raise HTTPException(403, "仅可登记本次会话的已提交输出")
    run = (scope.session or {}).get("task_run_id") or scope.run_id
    if record["task_run_id"] != run:
        raise HTTPException(403, "Task Run 归属不匹配")
    path = record["logical_path"]
    data, info = gate.load(scope, path)
    if (
        info["sha256"] != sha
        or sha != record["sha256"]
        or len(data) != record["byte_count"]
    ):
        raise HTTPException(409, "文件与提交回执指纹不符")
    # A prior stage with identical bytes does not supersede a newer source operation.
    latest = conn.execute(
        """SELECT id FROM workspace_file_stages WHERE binding_id=%s AND project_id IS NOT DISTINCT FROM %s AND
       session_id IS NOT DISTINCT FROM %s AND task_run_id IS NOT DISTINCT FROM %s AND logical_path=%s AND state='committed'
       ORDER BY version DESC LIMIT 1""",
        (scope.row["id"], scope.project, scope.sid, run, path),
    ).fetchone()
    if latest["id"] != stage_id:
        raise HTTPException(409, "文件已有新的提交版本")
    ident = uuid5(stage_id, "artifact")
    if conn.execute(
        "SELECT 1 FROM artifact_sources WHERE artifact_id=%s", (ident,)
    ).fetchone():
        return one(conn, scope, ident)
    prior = conn.execute(
        """SELECT artifact_id,version FROM artifact_sources WHERE binding_id=%s AND project_id IS NOT DISTINCT FROM %s
       AND session_id IS NOT DISTINCT FROM %s AND task_run_id IS NOT DISTINCT FROM %s AND logical_path=%s ORDER BY version DESC LIMIT 1""",
        (scope.row["id"], scope.project, scope.sid, run, path),
    ).fetchone()
    version = prior["version"] + 1 if prior else 1
    manifest = json.dumps(
        {
            "artifact": str(ident),
            "binding": str(scope.row["id"]),
            "generation": scope.row["generation"],
            "operation": str(record["receipt_id"]),
            "sha256": sha,
            "bytes": len(data),
            "mime": record["mime"],
            "version": version,
        },
        sort_keys=True,
    ).encode()
    with domain.bot_directory(scope.row) as (root, _):
        prefix = "artifacts/" + str(ident)
        fs.reserve(
            root,
            scope.row["quota_bytes"],
            {prefix + "/content": len(data), prefix + "/manifest.json": len(manifest)},
        )
        with fs.directory(root, ("artifacts", str(ident)), create=True) as dest:
            fs.immutable_file(dest, "content", data)
            fs.immutable_file(dest, "manifest.json", manifest)
    task = (
        conn.execute("SELECT task_id FROM task_runs WHERE id=%s", (run,)).fetchone()
        if run
        else None
    )
    chat = conversation or (scope.session or {}).get("conversation_id")
    if task:
        linked = conn.execute(
            """SELECT r.source_conversation_id,r.source_message_id FROM tasks t JOIN requests r ON r.id=t.request_id
               WHERE t.id=%s AND t.project_id=%s""",
            (task["task_id"], scope.project),
        ).fetchone()
        chat, message = linked["source_conversation_id"], linked["source_message_id"]
    conn.execute(
        """INSERT INTO artifacts(id,task_id,run_id,name,mime_type,content,checksum,artifact_type,project_id,scope)
              VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,'bot_private')""",
        (
            ident,
            task["task_id"] if task else None,
            run,
            info["name"],
            record["mime"],
            gate.safe_text(data),
            sha,
            kind,
            scope.project,
        ),
    )
    conn.execute(
        """INSERT INTO artifact_sources(artifact_id,owner_id,bot_id,project_id,binding_id,generation,root_snapshot,logical_path,
        operation_id,session_id,invocation_id,task_run_id,conversation_id,message_id,sha256,byte_count,mime,version,validation_status,
        actor,reason,supersedes_artifact_id) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'verified_local',%s,%s,%s)""",
        (
            ident,
            db.OWNER,
            scope.row["bot_id"],
            scope.project,
            scope.row["id"],
            scope.row["generation"],
            str(domain.location(scope.row)),
            path,
            record["receipt_id"],
            scope.sid,
            scope.invocation or record["invocation_id"],
            run,
            chat,
            message,
            sha,
            len(data),
            record["mime"],
            version,
            scope.actor,
            reason,
            prior["artifact_id"] if prior else None,
        ),
    )
    gate.audit(conn, scope, "promote", path, size=len(data), sha=sha)
    return one(conn, scope, ident)


def deliver(conn, task, run, output, kind):
    bot = task["assignee_bot_id"]
    session = conn.execute(
        "SELECT * FROM agent_sessions WHERE task_run_id=%s", (run["id"],)
    ).fetchone()
    working_session = session and session["working_directory"]
    if not working_session:
        work.execution_directory(conn, bot, task["project_id"], "task", run["id"])
    scope = gate.authorize(
        conn, bot, task["project_id"], session["id"] if working_session else None
    )
    scope.actor, scope.run_id, scope.session = "worker", run["id"], session
    if session:
        invocation = conn.execute(
            """SELECT id FROM agent_invocations WHERE agent_session_id=%s AND status='completed' AND outcome_certainty='confirmed'""",
            (scope.sid,),
        ).fetchone()
        if not invocation:
            raise HTTPException(409, "缺少已确认 Agent 调用")
        scope.invocation = invocation["id"]
    return commit_output(
        conn,
        scope,
        output.name,
        output.content,
        run["id"],
        kind=kind,
        reason=output.source,
    )


def commit_output(conn, scope, name, text, source, **metadata):
    ident = uuid5(source, "workspace-file:" + name)
    stage = conn.execute(
        "SELECT sha256 FROM workspace_file_stages WHERE id=%s", (ident,)
    ).fetchone()
    if not stage:
        stage = gate.stage(
            conn, scope, "output/" + name, text.encode(), "create_text", ident=ident
        )
    if stage["sha256"] != hashlib.sha256(text.encode()).hexdigest():
        raise HTTPException(409, "源回执与原提交不一致")
    gate.commit(conn, scope, ident)
    return promote(conn, scope, ident, stage["sha256"], **metadata)


def download(conn, scope, ident):
    meta = one(conn, scope, ident)
    src = conn.execute(
        "SELECT root_snapshot FROM artifact_sources WHERE artifact_id=%s", (ident,)
    ).fetchone()
    # An explicitly rolled-back generation still owns its immutable promoted content.
    with fs.absolute_directory(src["root_snapshot"]) as fd:
        import os

        fs.check(os.fstat(fd), folder=True)
        with fs.directory(fd, ("artifacts", str(ident))) as at:
            data, _ = fs.regular(at, "content")
            manifest = json.loads(fs.regular(at, "manifest.json")[0])
    if (
        hashlib.sha256(data).hexdigest() != meta["sha256"]
        or len(data) != meta["byte_count"]
        or manifest
        != {
            "artifact": str(ident),
            "binding": str(meta["binding_id"]),
            "generation": meta["generation"],
            "operation": str(meta["operation_id"]),
            "sha256": meta["sha256"],
            "bytes": len(data),
            "mime": meta["mime_type"],
            "version": meta["version"],
        }
    ):
        raise HTTPException(409, "Artifact 实体与登记指纹不符")
    gate.audit(
        conn,
        scope,
        "artifact_read",
        meta["logical_path"],
        size=len(data),
        sha=meta["sha256"],
    )
    return data, meta


def save_message(conn, bot, chat_id, message, body):
    chat = core.conversation(conn, chat_id)
    if chat["project_id"] != body.project_id or chat["status"] != "open":
        raise HTTPException(403, "会话已归档或项目不匹配")
    row = conn.execute(
        """SELECT i.id invocation,s.id session,m.content->>'text' content FROM agent_invocations i
       JOIN agent_sessions s ON s.id=i.agent_session_id JOIN messages m ON m.id=i.assistant_message_id
       WHERE m.id=%s AND m.conversation_id=%s AND m.sender_type='bot' AND m.sender_id=%s AND s.bot_id=%s
       AND s.conversation_id=m.conversation_id AND i.status='completed' AND i.outcome_certainty='confirmed'""",
        (message, chat_id, bot, bot),
    ).fetchone()
    if not row or not row["content"]:
        raise HTTPException(409, "消息缺少已确认的原生回执")
    if body.session_id and row["session"] != body.session_id:
        raise HTTPException(403, "消息来源会话与授权不符")
    scope = gate.authorize(conn, bot, body.project_id, row["session"], body.generation)
    scope.invocation = row["invocation"]
    return commit_output(
        conn,
        scope,
        f"reply-{message}.md",
        row["content"],
        message,
        reason="Owner 保存已完成的聊天回复",
        message=message,
    )


def project_shared(conn, project):
    db.authorize_project(conn, project)
    return conn.execute(
        COLUMNS
        + """ JOIN current_bot_memberships m ON m.bot_id=s.bot_id AND m.project_id=s.project_id
           WHERE s.owner_id=%s AND sh.project_id=%s ORDER BY sh.created_at DESC""",
        (db.OWNER, project),
    ).fetchall()
