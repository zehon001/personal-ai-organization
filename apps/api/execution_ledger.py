"""Invocation receipts and fences backed by the existing PAO ledger."""

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from . import agent_sessions as sessions
from . import db
from . import runtime_binding_preflight as preflight
from .runtime_contract import (
    AdapterError,
    ExecutionTarget,
    RuntimeInput,
    RuntimeInvocation,
    RuntimeResult,
    RuntimeSession,
    WorkspaceView,
)

COMMAND_VERSION = "pao-execution/1"


@dataclass(frozen=True)
class ExecutionClaim:
    invocation_id: UUID
    attempt: int
    token: UUID


class QueuedExecution(BaseModel):
    invocation_id: UUID
    selection: preflight.ExecutionSelectionSnapshot
    session: RuntimeSession
    payload: RuntimeInput

    def invocation(self, item):
        return RuntimeInvocation(
            **self.payload.model_dump(),
            id=self.invocation_id,
            attempt=item["attempt"],
            idempotency_key=item["idempotency_key"],
            target=ExecutionTarget(prepared=self.selection, session=self.session),
        )


def lock_scope(conn, session_id):
    scope = conn.execute(
        """SELECT id, bot_id, profile_version_id, kind, project_id, conversation_id,
                  task_run_id, status, closed_at, lease_id, lease_expires_at
           FROM agent_sessions WHERE id=%s AND owner_id=%s FOR UPDATE""",
        (session_id, db.OWNER),
    ).fetchone()
    if scope is None:
        raise AdapterError("permission_denied", "未找到已授权的 PAO 会话")
    return scope


def authorize_scope(conn, scope):
    request = preflight.ExecutionRequest(
        scope["bot_id"],
        scope["profile_version_id"],
        scope["kind"],
        scope["project_id"],
        conversation_id=scope["conversation_id"],
        pao_session_id=scope["id"],
    )
    preflight.authorize(conn, request)
    if (
        scope["task_run_id"]
        and not conn.execute(
            """SELECT 1 FROM task_runs r JOIN tasks t ON t.id=r.task_id
           JOIN requests q ON q.id=t.request_id
           WHERE r.id=%s AND r.profile_version_id=%s AND q.owner_id=%s
             AND t.assignee_bot_id=%s AND t.project_id=%s""",
            (
                scope["task_run_id"],
                request.profile_version_id,
                request.owner_id,
                request.bot_id,
                request.project_id,
            ),
        ).fetchone()
    ):
        raise AdapterError("permission_denied", "任务运行与本会话的授权不匹配")
    return request


def authorized_session(conn, session_id):
    scope = lock_scope(conn, session_id)
    request = authorize_scope(conn, scope)
    try:
        return sessions.session(conn, session_id), request
    except HTTPException as error:
        raise AdapterError("permission_denied", "会话授权已变化") from error


def runtime_session(row, snapshot):
    if (
        row["runtime_adapter"] != snapshot.adapter_id
        or row["workspace_binding_id"] != snapshot.workspace_binding_id
    ):
        raise AdapterError("configuration_error", "会话和固定的执行绑定不匹配")
    native = snapshot.declared_capabilities.get("native_session", False)
    workspace = None
    if snapshot.declared_capabilities.get("working_directory"):
        digest = row["runtime_config"].get("agents_md_sha256")
        if not digest:
            raise AdapterError("configuration_error", "会话缺少已登记的工作区指令摘要")
        workspace = WorkspaceView(
            binding_id=row["workspace_binding_id"],
            directory=row["working_directory"],
            instructions_sha256=digest,
            native_workspace_id=row["native_workspace_id"],
        )
    return RuntimeSession(
        pao_session_id=row["id"],
        native_session_id=row["runtime_session_ref"] if native else None,
        workspace=workspace,
        title=row["runtime_config"].get("title", "Agent 会话"),
    )


def receipt(conn, key):
    row = conn.execute(
        "SELECT response FROM command_receipts WHERE key=%s", (key,)
    ).fetchone()
    return row["response"] if row else None


def session_selection(conn, session_id):
    row = conn.execute(
        """SELECT idempotency_key FROM agent_invocations
           WHERE agent_session_id=%s AND runtime_command_version=%s LIMIT 1""",
        (session_id, COMMAND_VERSION),
    ).fetchone()
    if row is None:
        return None
    stored = receipt(conn, row["idempotency_key"])
    if not stored:
        raise AdapterError("configuration_error", "会话缺少已固定的执行选择")
    return preflight.ExecutionSelectionSnapshot.model_validate(stored["selection"])


def lock_invocation(conn, invocation_id):
    item = conn.execute(
        """SELECT i.* FROM agent_invocations i JOIN agent_sessions s ON s.id=i.agent_session_id
           WHERE i.id=%s AND i.runtime_command_version=%s AND s.owner_id=%s FOR UPDATE OF i""",
        (invocation_id, COMMAND_VERSION, db.OWNER),
    ).fetchone()
    if item is None:
        raise AdapterError("configuration_error", "调用不属于此执行服务")
    return item


def load(conn, invocation_id):
    item = lock_invocation(conn, invocation_id)
    session, request = authorized_session(conn, item["agent_session_id"])
    value = receipt(conn, item["idempotency_key"])
    if not value:
        raise AdapterError("configuration_error", "调用缺少固定执行回执")
    queued = QueuedExecution.model_validate(value)
    if (
        queued.invocation_id != item["id"]
        or queued.session.pao_session_id != session["id"]
    ):
        raise AdapterError("configuration_error", "固定执行回执与调用不匹配")
    return item, session, request, queued


def lease_live(session):
    return (
        session["lease_id"] is not None
        and session["lease_expires_at"] is not None
        and session["lease_expires_at"] > datetime.now(UTC)
    )


def require_fence(item, session, claim, *, status="running"):
    statuses = ("running", "unknown_outcome") if status == "reconciling" else (status,)
    if (
        item["id"] != claim.invocation_id
        or item["attempt"] != claim.attempt
        or item["status"] not in statuses
        or session["closed_at"] is not None
        or session["lease_id"] != claim.token
        or not lease_live(session)
    ):
        raise AdapterError("execution_failed", "原调用的执行租约已失效")


def assign_lease(conn, session, token):
    conn.execute(
        """UPDATE agent_sessions SET lease_id=%s,
                     lease_expires_at=clock_timestamp()+make_interval(secs=>%s)
           WHERE id=%s""",
        (token, sessions.LEASE_SECONDS, session["id"]),
    )


def finish(conn, item, claim, status, *, result=None, error=None):
    if not sessions.finish(
        conn,
        item,
        status,
        tokens=result.output_tokens if result else error.error.output_tokens,
        code=error.code if error else None,
        reconciled=item["status"] == "unknown_outcome",
        claim_token=claim.token,
    ):
        raise AdapterError("execution_failed", "原调用已结束或失去执行租约")
    if result is not None:
        conn.execute(
            "INSERT INTO command_receipts(key,signature,response) VALUES (%s,%s,%s)",
            (result_key(item), str(item["id"]), Jsonb(result.model_dump(mode="json"))),
        )


def result_key(item):
    return f"{item['idempotency_key']}:result"


def settled_result(conn, item):
    value = receipt(conn, result_key(item))
    if value is None:
        raise AdapterError("configuration_error", "已完成调用缺少原结果回执")
    return RuntimeResult.model_validate(value)
