"""Run separately with python -m apps.api.worker. A committed run is its own recovery record."""

import logging
import time
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from apps.extensions import automation, growth

from . import (
    agent_runtime_bindings,
    agent_worker,
    capabilities,
    core,
    gates,
    task_agent,
)
from . import runtime_binding_preflight as preflight
from .db import authorize_project, command, transaction
from .runtime import deliver_output, snapshot
from .runtime_contract import AdapterError

logger = logging.getLogger(__name__)


def claim_one():
    with transaction() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(71305)")
        task = conn.execute("""SELECT t.* FROM tasks t JOIN bots b ON b.id=t.assignee_bot_id
                               WHERE t.execution_mode IN ('agent_runtime','capability') AND t.status IN ('queued','assigned','retrying') AND t.available_at<=now() AND b.lifecycle='active'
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
                preferences = agent_runtime_bindings.preferences(conn, bot["id"])
                if not (task["binding_id"] or preferences.default_binding_id):
                    raise AdapterError(
                        "configuration_error", "成员尚未配置 Agent 任务运行绑定"
                    )
                if task["binding_id"]:
                    preflight.authorized_binding(conn, request, task["binding_id"])
            except AdapterError as error:
                core.change_status(
                    conn, task, "blocked", "worker", reason=error.error.message
                )
                core.sync_request(conn, task["request_id"])
                return True
            from apps.extensions.assets import pins, read_memories

            envelope.update(pins(conn, bot["id"], task["project_id"]))
            envelope["memory_refs"] = [
                str(item["id"])
                for item in read_memories(
                    conn, bot["id"], task["project_id"], task["objective"], limit=8
                )
            ]
            name = task_agent.RUN_ADAPTER
        else:
            try:
                grant, spec = capabilities.task_target(
                    conn,
                    task["capability_binding_id"],
                    project=task["project_id"],
                    bot_id=bot["id"],
                    action=task["capability_action"],
                )
                rule = automation.guard_task(conn, task["id"])
            except HTTPException as error:
                core.change_status(
                    conn, task, "blocked", "worker", reason=str(error.detail)
                )
                core.sync_request(conn, task["request_id"])
                return True
            envelope["capability"] = {
                "id": spec.id,
                "version": spec.version,
                "binding_id": str(grant["id"]),
                "action": task["capability_action"],
                "input": task["capability_input"],
            }
            envelope["output_contract"] = spec.output_model.model_json_schema()
            if rule:
                envelope["budget"]["max_runtime_seconds"] = rule["runtime_seconds"]
            name = "pao-capability"
        attempt = task["attempt"] + 1
        conn.execute(
            """INSERT INTO task_runs(id,task_id,attempt,runtime_adapter,runtime_session_ref,profile_version_id,input_snapshot,status)
                        VALUES(%s,%s,%s,%s,%s,%s,%s,'running')""",
            (
                run_id,
                task["id"],
                attempt,
                name,
                None,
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
            "SELECT * FROM tasks WHERE status='running' AND execution_mode='capability' ORDER BY updated_at,id LIMIT 1 FOR UPDATE SKIP LOCKED"
        ).fetchone()
        if not task:
            return False
        run = conn.execute(
            "SELECT * FROM task_runs WHERE task_id=%s AND attempt=%s FOR UPDATE",
            (task["id"], task["attempt"]),
        ).fetchone()
        if gates.refresh(conn, task):
            return True
        status, reason, elapsed = "completed", None, 0.0
        if not run or run["runtime_adapter"] != "pao-capability":
            status, reason = "unknown_outcome", "执行记录缺失，请核对原运行"
        else:
            started = time.monotonic()
            try:
                with conn.transaction():
                    envelope = run["input_snapshot"]
                    pinned = envelope["capability"]
                    if datetime.fromisoformat(envelope["deadline"]) <= datetime.now(
                        UTC
                    ):
                        raise TimeoutError("任务快照已过期")
                    grant, spec = capabilities.task_target(
                        conn,
                        pinned["binding_id"],
                        project=task["project_id"],
                        bot_id=task["assignee_bot_id"],
                        action=pinned["action"],
                    )
                    if (spec.id, spec.version) != (pinned["id"], pinned["version"]):
                        raise HTTPException(409, "能力版本与任务快照不符")
                    automation.guard_task(conn, task["id"])
                    approval = conn.execute(
                        "SELECT approval_id FROM task_requirements WHERE task_id=%s",
                        (task["id"],),
                    ).fetchone()
                    item = capabilities.execute(
                        conn,
                        spec,
                        pinned["input"],
                        key=f"task:{run['id']}",
                        actor="task",
                        project=task["project_id"],
                        action=pinned["action"],
                        grant=grant,
                        attempt=run["attempt"],
                        task_run_id=run["id"],
                        approval_id=approval["approval_id"] if approval else None,
                    )
                    result = capabilities.Result.model_validate(item["result"])
                    if result.status == "handled" and result.artifact:
                        output = result.artifact
                        deliver_output(
                            conn,
                            task,
                            run,
                            output,
                            "capability_result",
                            str(output.source_id),
                            source_checksum=output.source_digest,
                        )
                    if (
                        time.monotonic() - started
                        > envelope["budget"]["max_runtime_seconds"]
                    ):
                        raise TimeoutError("超出任务运行预算")
                    status = {
                        "handled": "completed",
                        "blocked": "blocked",
                        "needs_input": "blocked",
                        "not_applicable": "failed",
                        "failed": "failed",
                    }[result.status]
                    reason = result.text[:500] or None
            except HTTPException as error:
                status, reason = (
                    "blocked",
                    error.detail
                    if isinstance(error.detail, str)
                    else "能力输入未通过校验",
                )
            except TimeoutError as error:
                status, reason = "failed", str(error)
            except (OSError, ValueError, ValidationError):
                status, reason = "failed", "能力交付未通过提交或输出校验"
            elapsed = time.monotonic() - started
        if run:
            conn.execute(
                "UPDATE task_runs SET status=%s,output_summary=%s,cost_metadata=%s,updated_at=now() WHERE id=%s",
                (
                    status,
                    reason,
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
        core.change_status(
            conn,
            task,
            status,
            "worker",
            reason=None if status == "completed" else reason,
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
