"""Independent, tool-free DSH Task Runs with durable dispatch and result reconciliation."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from apps.extensions import growth

from . import agent_sessions as ledger
from . import bot_studio, chat_prompt, core, db, dsh_agent, gates, managed_workspaces
from . import workspace_domain as domain
from .agent_adapter import desktop
from .runtime import deliver_output


class Output(BaseModel):
    name: Literal["agent-result.md"] = "agent-result.md"
    mime_type: Literal["text/markdown"] = "text/markdown"
    source: Literal["DSH Agent"] = "DSH Agent"
    content: str = Field(min_length=1, max_length=dsh_agent.MAX_OUTPUT_CHARACTERS)


@dataclass(frozen=True)
class TaskSessionPlan:
    version: dict
    config: dict
    workspace: dict


def plan(c, task, bot, envelope, run_id):
    version = bot_studio.current(c, bot)
    profile = bot_studio.profile_for(version)
    if task["project_id"] not in profile.permissions.project_allowlist:
        raise HTTPException(403, "任务项目授权已变更")
    config = dsh_agent.session_configuration(
        desktop.health_check(),
        # Native Task Runs currently accept only R0. Their read-only scope is independent of chat.
        profile.model.model_copy(update={"dsh_permission": dsh_agent.PERMISSION}),
    )
    workspace = managed_workspaces.reconcile(c, bot["id"])
    domain.writable(workspace)
    binding = ledger.bind(
        c,
        workspace,
        config["selection"],
        profile.model.dsh_permission or dsh_agent.PERMISSION,
    )
    envelope.update(
        {
            "workspace_id": str(workspace["id"]),
            "working_scope": "/".join(managed_workspaces.session_parts("task", run_id)),
            "runtime_binding_version_id": str(binding),
            "model": config["selection"],
            "permission_snapshot": ledger.permission_snapshot(config["permission"]),
            "agent_session_id": str(run_id),
            "output_contract": Output.model_json_schema(),
            "budget": {
                "max_runtime_seconds": 120,
                "max_tool_calls": 0,
                "max_tokens": dsh_agent.MAX_OUTPUT_TOKENS,
                "max_invocations": 1,
                "max_cost": None,
                "billing_mode": "desktop_account",
            },
        }
    )
    return TaskSessionPlan(
        version,
        {**config, "timeout": 120, "vision": False, "runtime_adapter_id": "dsh"},
        workspace,
    )


def register(c, task, bot, envelope, run_id, plan: TaskSessionPlan, attempt):
    context = {
        key: envelope[key]
        for key in ("skill_version_ids", "knowledge_refs", "memory_refs")
    }
    row = ledger.allocate(
        c,
        bot=bot,
        project=task["project_id"],
        version=plan.version,
        config=plan.config,
        workspace_binding=plan.workspace,
        run_id=run_id,
        title="任务 · " + task["title"],
        context=context,
        context_id=envelope["context_snapshot_id"],
        runtime_binding_id=envelope["runtime_binding_version_id"],
    )
    ledger.new_invocation(c, row, task["objective"], attempt=attempt)


def interrupt(c, run):
    row = c.execute(
        "SELECT * FROM agent_sessions WHERE task_run_id=%s FOR UPDATE", (run["id"],)
    ).fetchone()
    item = c.execute(
        "SELECT * FROM agent_invocations WHERE agent_session_id=%s", (row["id"],)
    ).fetchone()
    if item["dispatched_at"] and item["status"] == "running":
        try:
            desktop.interrupt(row["runtime_config"])
        except dsh_agent.DSHErr:
            ledger.finish(c, item, "unknown_outcome", code="cancel-unconfirmed")
            return "unknown_outcome"
    ledger.finish(c, item, "interrupted")
    return "cancelled"


def acquire_job():
    with db.command() as c:
        task = c.execute("""SELECT t.* FROM tasks t JOIN task_runs r ON r.task_id=t.id AND r.attempt=t.attempt
             JOIN agent_sessions s ON s.task_run_id=r.id WHERE t.status='running' AND t.execution_mode='dsh_agent'
             AND (s.lease_id IS NULL OR s.lease_expires_at<now()) ORDER BY t.updated_at LIMIT 1 FOR UPDATE OF t SKIP LOCKED""").fetchone()
        if not task:
            return None
        if gates.refresh(c, task):
            return True
        run = c.execute(
            "SELECT * FROM task_runs WHERE task_id=%s AND attempt=%s",
            (task["id"], task["attempt"]),
        ).fetchone()
        row = c.execute(
            "SELECT * FROM agent_sessions WHERE task_run_id=%s FOR UPDATE", (run["id"],)
        ).fetchone()
        item = c.execute(
            "SELECT * FROM agent_invocations WHERE agent_session_id=%s", (row["id"],)
        ).fetchone()
        try:
            ledger.runnable(c, row)
            if datetime.fromisoformat(
                run["input_snapshot"]["deadline"]
            ) <= datetime.now(UTC):
                raise HTTPException(409, "任务快照已过期")
            if item["status"] == "running":
                status, text, tokens = ledger.recover(row, item)
                finalize(c, task, run, row, item, status, text, tokens)
                return True
            if not row["native_workspace_id"]:
                row = ledger.provision(c, row)
                if row["status"] != "ready":
                    raise HTTPException(409, "原生任务 Session 创建失败")
            if not ledger.acquire(c, item):
                return None
            bot = core.row(c, "bots", row["bot_id"])
            version = bot_studio.lookup_version(c, bot, row["profile_version_id"])
            question = c.execute(
                "SELECT input_answer FROM task_requirements WHERE task_id=%s",
                (task["id"],),
            ).fetchone()
            text = (
                task["objective"]
                + "\n验收条件\n"
                + "\n".join(task["acceptance_criteria"])
            )
            if question and question["input_answer"]:
                text += "\n所有者补充\n" + question["input_answer"][:1000]
            prompt = chat_prompt.dsh_prompt(
                bot_studio.profile_for(version),
                text,
                project=row["project_id"],
                authorized_refs=row["context_snapshot"],
                include_project=True,
            )
        except HTTPException as exc:
            finalize(
                c,
                task,
                run,
                row,
                item,
                "unknown_outcome" if item["dispatched_at"] else "failed",
                str(exc.detail),
                0,
            )
            return True
        return task, run, row, item, prompt


def finalize(c, task, run, row, item, status, text, tokens, *, reconciled=False):
    try:
        with c.transaction():
            if not ledger.finish(
                c,
                item,
                status,
                tokens=tokens,
                code=None if status == "completed" else status,
                reconciled=reconciled,
            ):
                return
            if status == "completed":
                deliver_output(
                    c,
                    task,
                    run,
                    Output(content=text),
                    "agent_response",
                    row["runtime_session_ref"],
                )
    except (OSError, ValueError, HTTPException):
        status, text = "failed", "工作区产物未通过提交与来源校验"
        if not ledger.finish(
            c,
            item,
            status,
            tokens=tokens,
            code="artifact-rejected",
            reconciled=reconciled,
        ):
            return
    reason = None if status == "completed" else text
    c.execute(
        "UPDATE task_runs SET status=%s,output_summary=%s,cost_metadata=%s,updated_at=now() WHERE id=%s",
        (
            status,
            reason or "DSH Agent · Markdown 交付物",
            Jsonb({"output_tokens": tokens, "tool_calls": 0}),
            run["id"],
        ),
    )
    core.change_status(
        c,
        task,
        status,
        "worker",
        reason=reason,
        retryable=status == "failed" and not item["dispatched_at"],
    )
    core.sync_request(c, task["request_id"])
    growth.reflect_task(c, task, run, status, reason)


def finish_one():
    job = acquire_job()
    if not isinstance(job, tuple):
        return bool(job)
    task, run, row, item, prompt = job

    def observe(kind):
        with db.command() as c:
            ledger.observe(c, item, kind)

    def active():
        with db.command() as c:
            ledger.runnable(c, row)
            if gates.required_state(c, task)[0] != "running":
                raise HTTPException(409, "任务审批或范围已变化")
            return ledger.heartbeat(c, item)

    try:
        result = desktop.invoke(
            {**row["runtime_config"], "observe": observe},
            item["idempotency_key"],
            prompt,
            active,
        )
        if not result:
            return True
        text, tokens = result
        status = "completed"
    except (HTTPException, ValueError, TypeError, KeyError):
        with db.command() as c:
            fresh = c.execute(
                "SELECT * FROM agent_invocations WHERE id=%s", (item["id"],)
            ).fetchone()
            status, text, tokens = ledger.recover(row, fresh)
    with db.command() as c:
        latest = core.row(c, "tasks", task["id"], lock=True)
        if latest["status"] != "running" or latest["attempt"] != run["attempt"]:
            return True
        try:
            ledger.runnable(c, row)
            if gates.required_state(c, latest)[0] != "running":
                raise HTTPException(409, "任务审批或授权已变化")
        except HTTPException:
            status, text, tokens = (
                "unknown_outcome",
                "授权已变更，原生任务结果待核验。",
                0,
            )
        finalize(c, latest, run, row, item, status, text, tokens)
    return True


def reconcile_receipt(c, task, run, expected):
    from .runtime import digest

    row = ledger.session(c, run["id"], lock=True)
    ledger.runnable(c, row)
    if gates.required_state(c, task)[0] != "running":
        raise HTTPException(409, "任务审批或输入仍待核验")
    item = c.execute(
        "SELECT * FROM agent_invocations WHERE agent_session_id=%s", (row["id"],)
    ).fetchone()
    outcome, text, tokens = ledger.recover(row, item)
    if outcome != "completed" or digest(text) != expected:
        raise HTTPException(409, "原生结束事件或回执指纹不匹配")
    finalize(c, task, run, row, item, "completed", text, tokens, reconciled=True)
    return core.row(c, "tasks", task["id"])
