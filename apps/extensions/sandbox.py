"""Run Profile previews via the standard invocation queue and reconcile original attempts."""

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from apps.api import agent_sessions, agent_worker, chat_prompt, db, execution_ledger
from apps.api.profile_schema import profile_for
from apps.api.runtime_contract import RuntimeInput


def claim():
    candidate = agent_worker.candidate("preview")
    if candidate is None:
        return None
    claimed = agent_worker.claim(candidate)
    project_result(candidate["id"])
    return claimed


def build_input(conn, item, row, selection, version):
    preview = conn.execute(
        """SELECT input_text FROM profile_sandbox_tests
           WHERE id=%s AND invocation_id=%s AND bot_id=%s""",
        (row["preview_id"], item["id"], row["bot_id"]),
    ).fetchone()
    if preview is None:
        raise HTTPException(409, "预览请求与本次调用不匹配")
    profile = profile_for(version)
    context = tuple(
        chat_prompt.context_lines(profile, row["project_id"], None, True, {})
    )
    if not selection.declared_capabilities.get("native_session"):
        context = (version["instruction_markdown"], *context)
    return RuntimeInput(text=preview["input_text"], context=context)


def run(claimed):
    agent_worker.run(claimed, build_input)
    return project_result(claimed.invocation_id)


def project_result(invocation_id):
    with db.command() as conn:
        return project(conn, invocation_id)


def project(conn, invocation_id):
    item, row = execution_ledger.load(conn, invocation_id)
    if row["kind"] != "preview":
        raise HTTPException(409, "调用不属于 Profile 预览")
    error = (item["error"] or {}).get("message")
    text = (item["result"] or {}).get("text")
    if text is not None:
        text = text.strip()
    context = (item["runtime_input"] or {}).get("context")
    trial = conn.execute(
        """UPDATE profile_sandbox_tests SET status=%s,result=%s,context_preview=%s,completed_at=%s
           WHERE id=%s AND invocation_id=%s RETURNING id""",
        (
            item["status"],
            text if text is not None else error,
            Jsonb(context) if context else None,
            item["ended_at"],
            row["preview_id"],
            invocation_id,
        ),
    ).fetchone()
    if not trial:
        raise HTTPException(409, "调用没有关联的预览记录")
    if item["status"] in ("completed", "failed", "interrupted"):
        agent_sessions.record_close(conn, row)
    return item["status"] != "running"


def recover_execution(identity):
    invocation_id = identity["agent_invocation_id"]
    if not agent_worker.recover(invocation_id):
        return False
    return project_result(invocation_id)


def recover_jobs():
    with db.transaction() as conn:
        rows = conn.execute(
            """SELECT i.id FROM profile_sandbox_tests t JOIN agent_invocations i ON i.id=t.invocation_id
               WHERE t.status IN ('running','unknown_outcome') OR t.status<>i.status
                  OR t.completed_at IS DISTINCT FROM i.ended_at"""
        ).fetchall()
    pending = []
    for row in rows:
        identity = {"kind": "sandbox", "agent_invocation_id": row["id"]}
        if not recover_execution(identity):
            pending.append(identity)
    return pending
