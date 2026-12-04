"""Run separately with python -m apps.api.worker. A committed run is its own recovery record."""

import logging
import time
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from apps.extensions import automation, growth

from . import agent_worker, core, gates, task_agent
from . import runtime_binding_preflight as preflight
from .db import authorize_project, command, transaction
from .runtime import adapter, deliver_output, demo_receipt, snapshot
from .runtime_contract import AdapterError

logger = logging.getLogger(__name__)


def claim_one():
    with transaction() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(71305)")
        task = conn.execute("""SELECT t.* FROM tasks t JOIN bots b ON b.id=t.assignee_bot_id
                               WHERE t.status IN ('queued','assigned','retrying') AND t.available_at<=now() AND b.lifecycle='active'
                               AND NOT EXISTS (SELECT 1 FROM task_dependencies d JOIN tasks p ON p.id=d.prerequisite_id
                                 WHERE d.task_id=t.id AND p.status NOT IN ('completed','cancelled','failed','unknown_outcome'))
                               ORDER BY t.priority DESC,t.created_at,t.id LIMIT 1 FOR UPDATE OF t SKIP LOCKED""").fetchone()
        if not task:
            return False
        try:
            authorize_project(conn, task["project_id"], task["assignee_bot_id"])
        except HTTPException:
            core.change_status(conn, task, "blocked", "worker", reason="项目授权已变更")
            core.sync_request(conn, task["request_id"])
            return True
        unmet = conn.execute(
            """SELECT 1 FROM task_dependencies d JOIN tasks p ON p.id=d.prerequisite_id
                                WHERE d.task_id=%s AND p.status<>'completed' LIMIT 1""",
            (task["id"],),
        ).fetchone()
        if unmet:
            core.change_status(conn, task, "blocked", "worker", reason="前置任务未完成")
            core.sync_request(conn, task["request_id"])
            return True
        if task["risk_level"] != "R0":
            core.change_status(
                conn,
                task,
                "blocked",
                "worker",
                reason="当前任务 Worker 仅执行 R0 只读任务",
            )
            core.sync_request(conn, task["request_id"])
            return True
        bot = core.row(conn, "bots", task["assignee_bot_id"])
        if task["execution_mode"] == task_agent.MODE:
            required, reason = gates.required_state(conn, task)
            if required != "running":
                core.change_status(conn, task, required, "worker", reason=reason)
                core.sync_request(conn, task["request_id"])
                return True
        if task["status"] != "assigned":
            task = core.change_status(conn, task, "assigned", "worker")
        run_id = uuid4()
        envelope = snapshot(task, bot["current_profile_version_id"], run_id)
        if task["execution_mode"] == task_agent.MODE:
            envelope = task_agent.execution_snapshot(envelope, task["binding_id"])
            try:
                request = preflight.ExecutionRequest(
                    bot["id"],
                    bot["current_profile_version_id"],
                    "task",
                    task["project_id"],
                    explicit_binding_id=task["binding_id"],
                )
                preflight.authorize(conn, request)
                if task["binding_id"]:
                    preflight.authorized_binding(conn, request, task["binding_id"])
            except AdapterError as error:
                core.change_status(
                    conn, task, "blocked", "worker", reason=error.error.message
                )
                core.sync_request(conn, task["request_id"])
                return True
        if conn.execute(
            "SELECT to_regclass('asset_adoptions') AS table_name"
        ).fetchone()["table_name"]:
            from apps.extensions.assets import pins, read_memories

            envelope.update(pins(conn, bot["id"], task["project_id"]))
            envelope["memory_refs"] = [
                str(m["id"])
                for m in read_memories(
                    conn, bot["id"], task["project_id"], task["objective"], limit=8
                )
            ]
        try:
            binding = (
                (task_agent.RUN_ADAPTER, None)
                if task["execution_mode"] == task_agent.MODE
                else automation.bind_snapshot(conn, task, envelope)
            )
        except HTTPException as error:
            core.change_status(
                conn, task, "blocked", "worker", reason=str(error.detail)
            )
            core.sync_request(conn, task["request_id"])
            return True
        name, ref = binding or (adapter.name, adapter.create_session(envelope))
        attempt = task["attempt"] + 1
        conn.execute(
            """INSERT INTO task_runs(id,task_id,attempt,runtime_adapter,runtime_session_ref,profile_version_id,input_snapshot,status)
                        VALUES(%s,%s,%s,%s,%s,%s,%s,'running')""",
            (
                run_id,
                task["id"],
                attempt,
                name,
                ref,
                bot["current_profile_version_id"],
                Jsonb(envelope),
            ),
        )
        conn.execute("UPDATE tasks SET attempt=%s WHERE id=%s", (attempt, task["id"]))
        running = core.change_status(conn, task, "running", "worker")
        gates.refresh(conn, running)
        return True


def finish_one():
    if task_agent.finish_one():
        return True
    with transaction() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(71305)")
        task = conn.execute(
            "SELECT * FROM tasks WHERE status='running' AND execution_mode<>'agent_runtime' ORDER BY updated_at,id LIMIT 1 FOR UPDATE SKIP LOCKED"
        ).fetchone()
        if not task:
            return False
        run = conn.execute(
            "SELECT * FROM task_runs WHERE task_id=%s AND attempt=%s FOR UPDATE",
            (task["id"], task["attempt"]),
        ).fetchone()
        if gates.refresh(conn, task):
            return True
        status, reason, retryable = "completed", None, False
        builtin = run and run["runtime_adapter"] in (
            "builtin.document_excerpt",
            "builtin.report_snapshot",
        )
        output = None
        elapsed = 0
        if not run or (run["runtime_adapter"] != adapter.name and not builtin):
            status, reason = (
                "unknown_outcome",
                "运行会话无法核验，等待所有者确认执行结果",
            )
        else:
            try:
                authorize_project(conn, task["project_id"], task["assignee_bot_id"])
                if datetime.fromisoformat(
                    run["input_snapshot"]["deadline"]
                ) <= datetime.now(UTC):
                    raise TimeoutError("任务快照已过期")
                started = time.monotonic()
                output = (
                    automation.execute(conn, task, run)
                    if builtin
                    else demo_receipt(conn, run)
                )
                elapsed = time.monotonic() - started
                if elapsed > run["input_snapshot"]["budget"]["max_runtime_seconds"]:
                    raise TimeoutError("超出运行预算")
                with conn.transaction():
                    deliver_output(
                        conn,
                        task,
                        run,
                        output,
                        "source_excerpt" if builtin else "demo_receipt",
                        str(output.source_id)
                        if builtin
                        else run["runtime_session_ref"],
                        output.source_digest if builtin else None,
                    )
                if not builtin:
                    adapter.close_session(run["runtime_session_ref"])
            except HTTPException:
                status, reason = "blocked", "交付前授权已变更"
            except TimeoutError:
                # This adapter has no external side effects. Networked adapters must reconcile first.
                status, reason, retryable = "failed", "本地演示运行超时", True
            except (OSError, ValueError, ValidationError):
                status, reason = "failed", "运行结果不符合输出契约"
        if run:
            conn.execute(
                "UPDATE task_runs SET status=%s,output_summary=%s,cost_metadata=%s,updated_at=now() WHERE id=%s",
                (
                    status,
                    reason or ("本地只读来源摘录" if builtin else "DEMO 交付回执"),
                    Jsonb(
                        {
                            "elapsed_ms": round(elapsed * 1000),
                            "tokens": 0,
                            "external_tool_calls": 0,
                            "cost": 0,
                        }
                    ),
                    run["id"],
                ),
            )
        next_status = status
        if retryable and task["attempt"] < 3:
            next_status = "retrying"
            conn.execute(
                "UPDATE tasks SET available_at=now()+make_interval(secs=>%s) WHERE id=%s",
                (2 ** task["attempt"], task["id"]),
            )
        core.change_status(
            conn, task, next_status, "worker", reason=reason, retryable=retryable
        )
        core.sync_request(conn, task["request_id"])
        growth.reflect_task(conn, task, run, status, reason)
        return True


def deliver_events():
    with transaction() as conn:
        events = conn.execute("""SELECT cursor,event_id,occurred_at FROM event_outbox WHERE delivered_at IS NULL AND NOT dead_letter
                                 AND available_at<=now() ORDER BY cursor LIMIT 64 FOR UPDATE SKIP LOCKED""").fetchall()
        for event in events:
            try:
                with conn.transaction():
                    conn.execute(
                        """INSERT INTO activities(event_id,occurred_at,cursor) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING""",
                        (event["event_id"], event["occurred_at"], event["cursor"]),
                    )
                    conn.execute(
                        "UPDATE event_outbox SET delivered_at=now() WHERE event_id=%s",
                        (event["event_id"],),
                    )
            except Exception:
                logger.exception("事件投递失败 event_id=%s", event["event_id"])
                conn.execute(
                    """UPDATE event_outbox SET attempts=attempts+1,dead_letter=(attempts+1>=5),
                                available_at=now()+make_interval(secs=>least(60,power(2,attempts)::int))
                                WHERE event_id=%s""",
                    (event["event_id"],),
                )
        return len(events)


def main():
    from .main import initialize
    from .managed_workspaces import reconcile_due

    initialize()
    checked = 0.0
    while True:
        try:
            with command() as conn:
                conn.execute("""INSERT INTO worker_liveness(name,last_seen) VALUES('task-worker',now()) ON CONFLICT(name)
                                DO UPDATE SET last_seen=EXCLUDED.last_seen WHERE worker_liveness.last_seen < now()-interval '10 seconds'""")
                if time.monotonic() - checked >= 15:
                    reconcile_due(conn)
                    checked = time.monotonic()
                triggered = automation.tick(conn)
                resumed = gates.resume_waiting(conn)
                reviewed = growth.tick(conn)
            archived = agent_worker.deliver_archive()
            work = finish_one()
            claimed = claim_one()
            delivered = deliver_events()
            if not (
                archived
                or reviewed
                or resumed
                or triggered
                or work
                or claimed
                or delivered
            ):
                time.sleep(1)
        except KeyboardInterrupt:
            return
        except Exception:
            logger.exception("Worker 循环出错")
            time.sleep(2)


if __name__ == "__main__":
    main()
