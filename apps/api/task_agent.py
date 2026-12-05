"""Task Run input and artifact delivery for the shared PAO Agent pipeline."""

from dataclasses import replace
from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, ValidationError

from apps.extensions import growth

from . import agent_sessions as sessions
from . import agent_worker, chat_prompt, core, db, gates
from . import execution_ledger as ledger
from .agent_execution import execution
from .profile_schema import profile_for
from .runtime import deliver_output, digest
from .runtime_binding_preflight import ExecutionRequest
from .runtime_contract import AdapterError, RuntimeInput, RuntimeResult

MODE = "agent_runtime"
RUN_ADAPTER = "pao-agent"


class Output(BaseModel):
    name: Literal["agent-result.md"] = "agent-result.md"
    mime_type: Literal["text/markdown"] = "text/markdown"
    source: Literal["PAO Agent"] = "PAO Agent"
    content: str = Field(min_length=1, max_length=24000)


def execution_snapshot(envelope, binding_id):
    envelope.pop("workspace_id")
    if binding_id:
        envelope["binding_id"] = str(binding_id)
    envelope["output_contract"] = Output.model_json_schema()
    envelope["budget"] = {
        "max_runtime_seconds": 120,
        "max_tool_calls": 0,
        "max_invocations": 1,
    }
    return envelope


def register(conn, task, run):
    envelope = run["input_snapshot"]
    binding_id = envelope.get("binding_id")
    binding_version_id = envelope.get("binding_version_id")
    request = ExecutionRequest(
        task["assignee_bot_id"],
        run["profile_version_id"],
        "task",
        task["project_id"],
        explicit_binding_id=UUID(binding_id) if binding_id else None,
        explicit_binding_version_id=UUID(binding_version_id)
        if binding_version_id
        else None,
        deadline=datetime.fromisoformat(envelope["deadline"]),
    )
    row = sessions.create(
        conn,
        request,
        title="任务 · " + task["title"],
        run_id=run["id"],
        context={
            key: envelope[key]
            for key in ("skill_version_ids", "knowledge_refs", "memory_refs")
        },
        context_id=envelope["context_snapshot_id"],
    )
    return execution.submit(
        conn, row, replace(request, pao_session_id=row["id"]), attempt=run["attempt"]
    )


def task_input(conn, item, row, selection, version):
    run = conn.execute(
        "SELECT * FROM task_runs WHERE id=%s", (row["task_run_id"],)
    ).fetchone()
    envelope = run["input_snapshot"]
    question = conn.execute(
        "SELECT input_answer FROM task_requirements WHERE task_id=%s",
        (run["task_id"],),
    ).fetchone()
    text = "\n".join(
        (envelope["objective"], "验收条件", *envelope["acceptance_criteria"])
    )
    if question and question["input_answer"]:
        text += "\n所有者补充\n" + question["input_answer"][:1000]
    profile = profile_for(version)
    builder = (
        chat_prompt.native_session_prompt
        if selection.declared_capabilities.get("native_session")
        else chat_prompt.prompt
    )
    prompt = builder(
        profile,
        text,
        project=row["project_id"],
        authorized_refs=row["context_snapshot"],
        include_project=True,
    )
    return RuntimeInput(
        text=prompt[-1]["content"],
        context=tuple(entry["content"] for entry in prompt[:-1]),
    )


def interrupt(conn, run):
    row = sessions.for_run(conn, run["id"])
    if row is None:
        return "cancelled"
    item = conn.execute(
        "SELECT id FROM agent_invocations WHERE agent_session_id=%s", (row["id"],)
    ).fetchone()
    if item is None:
        return "cancelled"
    status = ledger.cancel(conn, item["id"])
    if status == "completed":
        raise HTTPException(409, "原调用已结束，等待交付")
    return "unknown_outcome" if status == "unknown_outcome" else "cancelled"


def project_result(conn, invocation_id, *, redelivering=False):
    item, row = ledger.load(conn, invocation_id)
    if item["status"] in ("queued", "running"):
        return False
    run = core.row(conn, "task_runs", row["task_run_id"])
    task = core.row(conn, "tasks", run["task_id"], lock=True)
    permitted = ("failed",) if redelivering else ("running", "unknown_outcome")
    if task["attempt"] != run["attempt"] or task["status"] not in permitted:
        return False
    status = {"interrupted": "cancelled"}.get(item["status"], item["status"])
    if task["status"] == status:
        return False
    reason = (item["error"] or {}).get("message")
    if status == "completed":
        try:
            with conn.transaction():
                sessions.execution_request(conn, row, delivering=True)
                sessions.recheck_context(conn, row)
                result = RuntimeResult.model_validate(item["result"])
                deliver_output(
                    conn,
                    task,
                    run,
                    Output(content=result.text),
                    "agent_response",
                    str(item["id"]),
                    source_checksum=digest(result.text),
                )
        except (HTTPException, AdapterError, OSError, ValidationError):
            status, reason = (
                "failed",
                "Agent 已返回结果，工作区产物未通过提交或授权校验",
            )
    conn.execute(
        "UPDATE task_runs SET status=%s,output_summary=%s,cost_metadata=%s,updated_at=now() WHERE id=%s",
        (
            status,
            reason
            or ("PAO Agent · Markdown 交付物" if status == "completed" else None),
            Jsonb(item["usage_json"]),
            run["id"],
        ),
    )
    core.change_status(
        conn,
        task,
        status,
        "worker",
        reason=reason,
        retryable=status == "failed"
        and (item["status"] == "completed" or not item["dispatched_at"]),
    )
    core.sync_request(conn, task["request_id"])
    growth.reflect_task(conn, task, run, status, reason)
    return True


def redeliver(conn, task):
    result = conn.execute(
        """SELECT i.id FROM task_runs r JOIN agent_sessions s ON s.task_run_id=r.id
           JOIN agent_invocations i ON i.agent_session_id=s.id
           WHERE r.task_id=%s AND r.attempt=%s AND r.status='failed'
             AND i.status='completed' AND i.outcome_certainty='confirmed'""",
        (task["id"], task["attempt"]),
    ).fetchone()
    if result:
        project_result(conn, result["id"], redelivering=True)
        return core.row(conn, "tasks", task["id"])
    return None


def register_waiting_run():
    with db.command() as conn:
        task = conn.execute(
            """SELECT t.* FROM tasks t JOIN task_runs r ON r.task_id=t.id AND r.attempt=t.attempt
               WHERE t.execution_mode=%s AND t.status='running'
                 AND NOT EXISTS (SELECT 1 FROM agent_sessions s WHERE s.task_run_id=r.id)
               ORDER BY t.priority DESC,t.updated_at LIMIT 1 FOR UPDATE OF t""",
            (MODE,),
        ).fetchone()
        if task is None:
            return False
        if gates.refresh(conn, task):
            return True
        run = conn.execute(
            "SELECT * FROM task_runs WHERE task_id=%s AND attempt=%s",
            (task["id"], task["attempt"]),
        ).fetchone()
        try:
            with conn.transaction():
                register(conn, task, run)
        except AdapterError as error:
            conn.execute(
                "UPDATE task_runs SET status='failed',updated_at=now() WHERE id=%s",
                (run["id"],),
            )
            core.change_status(
                conn, task, "blocked", "worker", reason=error.error.message
            )
            core.sync_request(conn, task["request_id"])
        return True


def finish_one():
    if register_waiting_run():
        return True
    if candidate := agent_worker.candidate("task"):
        if claim := agent_worker.claim(candidate):
            agent_worker.run(claim, task_input)
        with db.command() as conn:
            project_result(conn, candidate["id"])
        return bool(claim) or terminal(candidate["id"])
    with db.transaction() as conn:
        recover = conn.execute(
            """SELECT i.id FROM agent_invocations i JOIN agent_sessions s ON s.id=i.agent_session_id
               JOIN task_runs r ON r.id=s.task_run_id JOIN tasks t ON t.id=r.task_id
               WHERE t.status='running' AND t.attempt=r.attempt AND i.status<>'queued'
                 AND (s.lease_id IS NULL OR s.lease_expires_at<=clock_timestamp())
               ORDER BY r.updated_at LIMIT 1"""
        ).fetchone()
    if recover and agent_worker.recover(recover["id"]):
        with db.command() as conn:
            return project_result(conn, recover["id"])
    return False


def terminal(invocation_id):
    with db.transaction() as conn:
        item, _ = ledger.load(conn, invocation_id)
        return item["status"] not in ("queued", "running")


def receipt_target(conn, task):
    return conn.execute(
        """SELECT i.id FROM task_runs r JOIN agent_sessions s ON s.task_run_id=r.id
           JOIN agent_invocations i ON i.agent_session_id=s.id
           WHERE r.task_id=%s AND r.attempt=%s""",
        (task["id"], task["attempt"]),
    ).fetchone()


def check_receipt(invocation_id, expected):
    try:
        result = execution.reconcile(
            invocation_id, verify=lambda result: digest(result.text) == expected
        )
    except AdapterError as error:
        raise HTTPException(409, error.error.message) from error
    if digest(result.text) != expected:
        raise HTTPException(409, "原调用回执指纹不匹配")
