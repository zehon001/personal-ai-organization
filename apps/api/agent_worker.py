"""Shared Worker entry points for both product queues."""

import logging

from . import agent_sessions as sessions
from . import db
from . import execution_ledger as ledger
from . import runtime_binding_preflight as preflight
from .agent_execution import execution, saved_request, verify_execution_scope
from .runtime_contract import AdapterError

LOG = logging.getLogger(__name__)


def candidate(kind):
    with db.transaction() as conn:
        return conn.execute(
            """SELECT i.id,i.attempt,i.assistant_message_id FROM agent_invocations i
               JOIN agent_sessions s ON s.id=i.agent_session_id
               LEFT JOIN task_runs r ON r.id=s.task_run_id LEFT JOIN tasks t ON t.id=r.task_id
               WHERE s.owner_id=%s AND s.kind=%s AND i.status='queued' AND s.lease_id IS NULL
                 AND (i.chat_invocation_id IS NOT NULL OR s.preview_id IS NOT NULL
                      OR (t.status='running' AND t.attempt=r.attempt))
                 AND (SELECT count(*) FROM agent_sessions active
                      WHERE active.owner_id=s.owner_id AND active.bot_id=s.bot_id
                        AND active.lease_expires_at>clock_timestamp()) < %s
                 AND NOT EXISTS (SELECT 1 FROM agent_invocations older WHERE older.agent_session_id=s.id
                     AND (older.status IN ('running','unknown_outcome')
                          OR (older.status='queued' AND (older.created_at,older.id)<(i.created_at,i.id))))
               ORDER BY t.priority DESC NULLS LAST,i.created_at,i.id LIMIT 1""",
            (db.OWNER, kind, ledger.MAX_BOT_RUNNING),
        ).fetchone()


def claim(candidate):
    try:
        return execution.claim(candidate["id"], candidate["attempt"])
    except AdapterError as error:
        with db.command() as conn:
            item, row = ledger.load(conn, candidate["id"])
            if item["status"] == "queued" and item["attempt"] == candidate["attempt"]:
                ledger.finish(conn, item, row, "failed", error=error)
        return None


def run(claim, build, *, stage=None):
    try:
        execution.execute(claim, build=build, stage=stage)
    except AdapterError:
        # Only the ledger decides what can be delivered or reconciled.
        pass


def recover(invocation_id):
    with db.transaction() as conn:
        item, row = ledger.load(conn, invocation_id)
        if item["status"] == "running" and ledger.lease_live(row):
            return False
        if item["status"] not in ("running", "unknown_outcome"):
            return True
    try:
        execution.reconcile(invocation_id)
    except AdapterError as error:
        # Revocation or a disabled instance can prevent lookup even before a
        # reconciliation lease was taken. Preserve the original dispatch intent.
        with db.command() as conn:
            item, row = ledger.load(conn, invocation_id)
            if item["status"] == "running" and not ledger.lease_live(row):
                if item["dispatched_at"]:
                    uncertain = AdapterError(
                        "unknown_outcome", "请核验原调用，禁止重放"
                    )
                    ledger.finish(conn, item, row, "unknown_outcome", error=uncertain)
                else:
                    ledger.finish(conn, item, row, "failed", error=error)
    return True


def deliver_archive():
    with db.command() as conn:
        row = conn.execute(
            """SELECT s.* FROM agent_session_archives a JOIN agent_sessions s ON s.id=a.agent_session_id
               JOIN runtime_instances i ON i.id=s.runtime_instance_id AND i.removed_at IS NULL
               WHERE s.closed_at IS NOT NULL AND a.acknowledged_at IS NULL AND a.next_attempt_at<=now()
                 AND s.selection IS NOT NULL AND s.native_session_id IS NOT NULL
               ORDER BY a.requested_at LIMIT 1 FOR UPDATE OF a SKIP LOCKED"""
        ).fetchone()
        if not row:
            return False
        conn.execute(
            """UPDATE agent_session_archives SET attempts=attempts+1,next_attempt_at=now()+interval '30 seconds'
               WHERE agent_session_id=%s""",
            (row["id"],),
        )
        target = sessions.target(row)
        selection = preflight.ExecutionSelectionSnapshot.model_validate(
            row["selection"]
        )
        try:
            adapter = preflight.pinned_adapter(conn, selection)
        except AdapterError:
            return True
    try:
        adapter.close_session(target)
    except AdapterError:
        return True
    with db.command() as conn:
        conn.execute(
            "UPDATE agent_session_archives SET acknowledged_at=now() WHERE agent_session_id=%s",
            (row["id"],),
        )
        sessions.event(conn, row["id"], "archive.confirmed")
    return True


def release_inputs(invocation_id):
    with db.transaction() as conn:
        item, row = ledger.load(conn, invocation_id)
        if (
            item["status"]
            not in ("completed", "failed", "interrupted", "unknown_outcome")
            or not item["runtime_input"]
        ):
            return False
        if item["inputs_released_at"]:
            return True
        invocation = ledger.runtime_invocation(item, row)
        if not invocation.attachments or not row["native_session_id"]:
            return False
        if item["status"] == "unknown_outcome":
            # Denied continuations must release the exact native grant while the
            # caller retains the local projection for possible reconciliation.
            try:
                verify_execution_scope(
                    conn, row, saved_request(conn, item, row), continuing=True
                )
            except AdapterError as error:
                if error.code != "permission_denied":
                    return False
            else:
                return False
        try:
            adapter = preflight.pinned_adapter(conn, invocation.target.prepared)
        except AdapterError:
            return False
    try:
        adapter.release_inputs(invocation)
    except AdapterError:
        LOG.warning("运行实例尚未确认释放本轮附件 | invocation_id=%s", invocation_id)
        return False
    with db.command() as conn:
        conn.execute(
            "UPDATE agent_invocations SET inputs_released_at=now() WHERE id=%s",
            (invocation_id,),
        )
    return True
