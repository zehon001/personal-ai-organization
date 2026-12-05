"""Core operations. Every caller supplies one transaction for state, links and outbox."""

from fastapi import HTTPException
from psycopg import sql
from psycopg.types.json import Jsonb

from . import capabilities
from . import models as m
from .db import OWNER, authorize_project, emit


def row(conn, table, ident, *, lock=False):
    suffix = " FOR UPDATE" if lock else ""
    result = conn.execute(
        sql.SQL("SELECT * FROM {} WHERE id=%s" + suffix).format(sql.Identifier(table)),
        (ident,),
    ).fetchone()
    if not result:
        raise HTTPException(404, "资源不存在")
    if "owner_id" in result and result["owner_id"] != OWNER:
        raise HTTPException(403, "无权访问该资源")
    if "project_id" in result and (
        result["project_id"] is not None
        or table not in ("conversations", "image_attachments")
    ):
        authorize_project(conn, result["project_id"])
    return result


def authorized_bot(conn, bot_id, project):
    bot = row(conn, "bots", bot_id)
    if project is not None:
        authorize_project(conn, project, bot_id)
    return bot


def active_bot(conn, bot_id, project):
    bot = authorized_bot(conn, bot_id, project)
    if bot["lifecycle"] != "active":
        raise HTTPException(409, "成员目前不接收新工作")
    return bot


def conversation(conn, ident, *, lock=False):
    chat = row(conn, "conversations", ident, lock=lock)
    if chat["project_id"] is not None:
        authorize_project(conn, chat["project_id"], chat["bot_id"])
    return chat


def new_conversation(conn, bot, version, *, ident, title, project, is_default=False):
    conn.execute(
        """INSERT INTO conversations(id,bot_id,owner_id,title,project_id,profile_version_id,is_default)
           VALUES(%s,%s,%s,%s,%s,%s,%s)""",
        (ident, bot["id"], OWNER, title, project, version["id"], is_default),
    )
    emit(conn, "conversation.created", "conversation", ident, project=project)
    return conversation(conn, ident)


def new_request(conn, data, source=None, message_id=None):
    authorize_project(conn, data.project_id)
    result = conn.execute(
        """INSERT INTO requests(owner_id,project_id,title,objective,priority,source_conversation_id,source_message_id)
                            VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (
            OWNER,
            data.project_id,
            data.title,
            data.objective,
            data.priority,
            source,
            message_id,
        ),
    ).fetchone()
    emit(
        conn,
        "request.created",
        "request",
        result["id"],
        project=data.project_id,
        payload={"source_message_id": message_id},
    )
    return result


def dependency(conn, task, prerequisite_id):
    if task["status"] not in ("queued", "draft"):
        raise HTTPException(409, "只有排队或草稿任务可修改依赖")
    # Serialize DAG edits, including inserts on different tasks.
    conn.execute("SELECT pg_advisory_xact_lock(71306)")
    other = row(conn, "tasks", prerequisite_id)
    if other["project_id"] != task["project_id"]:
        raise HTTPException(403, "依赖须在相同项目授权范围内")
    cycle = conn.execute(
        """WITH RECURSIVE ancestors(id) AS (
                             SELECT %s::uuid UNION SELECT d.prerequisite_id FROM task_dependencies d JOIN ancestors a ON d.task_id=a.id
                           ) SELECT 1 FROM ancestors WHERE id=%s""",
        (prerequisite_id, task["id"]),
    ).fetchone()
    if cycle:
        raise HTTPException(409, "依赖会产生环")
    created = conn.execute(
        """INSERT INTO task_dependencies VALUES(%s,%s) ON CONFLICT DO NOTHING RETURNING task_id""",
        (task["id"], prerequisite_id),
    ).fetchone()
    if created:
        emit(
            conn,
            "task.dependency_added",
            "task",
            task["id"],
            project=task["project_id"],
            correlation=task["request_id"],
            payload={"prerequisite_id": prerequisite_id},
        )


def authorize_task_binding(conn, bot, project, mode, binding_id):
    if binding_id is None:
        return
    if mode != "agent_runtime":
        raise HTTPException(422, "运行绑定适用于 Agent 任务")
    from . import runtime_binding_preflight as preflight

    request = preflight.ExecutionRequest(
        bot["id"],
        bot["current_profile_version_id"],
        "task",
        project,
        explicit_binding_id=binding_id,
    )
    preflight.authorize(conn, request)
    preflight.authorized_binding(conn, request, binding_id)


def new_task(conn, data, key):
    req = row(conn, "requests", data.request_id, lock=True)
    if req["status"] in ("completed", "cancelled"):
        raise HTTPException(409, "该目标已结束")
    bot = active_bot(conn, data.assignee_bot_id, req["project_id"])
    authorize_task_binding(
        conn, bot, req["project_id"], data.execution_mode, data.binding_id
    )
    capability_binding_id = capability_action = capability_input = None
    if data.capability:
        capability_binding_id, capability_action = (
            data.capability.binding_id,
            data.capability.action,
        )
        _, spec = capabilities.task_target(
            conn,
            capability_binding_id,
            project=req["project_id"],
            bot_id=bot["id"],
            action=capability_action,
        )
        value = capabilities.validate_input(spec, data.capability.input)
        if spec.pin:
            value = spec.pin(conn, req["project_id"], value)
        capability_input = Jsonb(value.model_dump(mode="json"))
    result = conn.execute(
        """INSERT INTO tasks(request_id,assignee_bot_id,project_id,title,objective,status,risk_level,priority,
                            acceptance_criteria,idempotency_key,execution_mode,binding_id,
                            capability_binding_id,capability_action,capability_input)
           VALUES(%s,%s,%s,%s,%s,'queued','R0',%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (
            req["id"],
            data.assignee_bot_id,
            req["project_id"],
            data.title,
            data.objective,
            req["priority"],
            Jsonb(
                ["按目标生成有来源的 Agent 交付物"]
                if data.execution_mode == "agent_runtime"
                and "acceptance_criteria" not in data.model_fields_set
                else data.acceptance_criteria
            ),
            key,
            data.execution_mode,
            data.binding_id,
            capability_binding_id,
            capability_action,
            capability_input,
        ),
    ).fetchone()
    from .gates import attach

    attach(conn, result, data.input_question, data.approval_id)
    for dep_id in dict.fromkeys(data.dependency_ids):
        dependency(conn, result, dep_id)
    conn.execute(
        "UPDATE requests SET status='active', updated_at=now() WHERE id=%s",
        (req["id"],),
    )
    emit(
        conn,
        "task.queued",
        "task",
        result["id"],
        project=req["project_id"],
        correlation=req["id"],
        payload={"source_message_id": req["source_message_id"]},
    )
    return result


def quoted(conn, msg, chat, body, key, with_task):
    if chat["project_id"] is None:
        raise HTTPException(403, "引用创建请求或任务需要项目会话")
    objective = body.objective or msg["content"].get("text")
    if not objective:
        raise HTTPException(422, "图片消息创建请求时需要填写目的")
    title = body.title or objective[:60]
    req = new_request(
        conn,
        m.RequestCreate(
            title=title, objective=objective, project_id=chat["project_id"]
        ),
        chat["id"],
        msg["id"],
    )
    if with_task:
        return new_task(
            conn,
            m.TaskCreate(
                request_id=req["id"],
                assignee_bot_id=chat["bot_id"],
                execution_mode=body.execution_mode,
                binding_id=body.binding_id,
                capability=body.capability,
                title=title,
                objective=objective,
            ),
            key,
        )
    return req


def task_detail(conn, task):
    ident = task["id"]
    return {
        **task,
        "requirements": conn.execute(
            "SELECT * FROM task_requirements WHERE task_id=%s", (ident,)
        ).fetchone(),
        "dependency_ids": [
            r["prerequisite_id"]
            for r in conn.execute(
                "SELECT prerequisite_id FROM task_dependencies WHERE task_id=%s ORDER BY prerequisite_id",
                (ident,),
            )
        ],
        "runs": conn.execute(
            """SELECT r.*, s.id AS pao_session_id, i.id AS agent_invocation_id, c.id AS capability_invocation_id,
                      i.status AS agent_invocation_status, s.runtime_instance_id,
                      i.dispatched_at IS NOT NULL AS dispatched,
                      s.selection->'declared_capabilities'->'interrupt' AS interrupt_supported,
                      s.runtime_binding_version_id, s.selection->>'adapter_id' AS runtime_source
               FROM task_runs r LEFT JOIN agent_sessions s ON s.task_run_id=r.id
               LEFT JOIN agent_invocations i ON i.agent_session_id=s.id
               LEFT JOIN capability_invocations c ON c.task_run_id=r.id
               WHERE r.task_id=%s ORDER BY r.attempt""",
            (ident,),
        ).fetchall(),
        "artifacts": conn.execute(
            "SELECT * FROM artifacts WHERE task_id=%s ORDER BY created_at,id", (ident,)
        ).fetchall(),
    }


def change_status(conn, task, status, actor, *, reason=None, retryable=False):
    changed = conn.execute(
        """UPDATE tasks SET status=%s,retryable=%s,error_message=%s,updated_at=now() WHERE id=%s RETURNING *""",
        (status, retryable, reason, task["id"]),
    ).fetchone()
    emit(
        conn,
        "task." + status,
        "task",
        task["id"],
        actor=actor,
        project=task["project_id"],
        correlation=task["request_id"],
        payload={"from": task["status"], "to": status, "reason": reason},
    )
    return changed


def sync_request(conn, request_id):
    conn.execute("SELECT id FROM requests WHERE id=%s FOR UPDATE", (request_id,))
    states = [
        r["status"]
        for r in conn.execute(
            "SELECT status FROM tasks WHERE request_id=%s", (request_id,)
        )
    ]
    if all(s == "completed" for s in states):
        status = "completed"
    elif all(s == "cancelled" for s in states):
        status = "cancelled"
    elif any(
        s
        in (
            "failed",
            "unknown_outcome",
            "blocked",
            "waiting_for_input",
            "waiting_approval",
        )
        for s in states
    ) or all(s in ("completed", "cancelled") for s in states):
        status = "waiting_owner"
    else:
        status = "active"
    conn.execute(
        "UPDATE requests SET status=%s,updated_at=now() WHERE id=%s",
        (status, request_id),
    )


def apply_action(conn, task, action, body):
    current = task["status"]
    if task["execution_mode"] == "historical" and action in (
        "retry",
        "reopen",
        "assign",
    ):
        raise HTTPException(409, "历史任务只能查看及核对已保存的原始回执")
    if (
        action in ("reopen", "assign")
        and conn.execute(
            "SELECT 1 FROM automation_runs WHERE task_id=%s", (task["id"],)
        ).fetchone()
    ):
        raise HTTPException(
            409, "该任务由固定规则管理。请通过规则触发，以重新检查预算与成员授权。"
        )
    if action == "cancel":
        status = "cancelled"
        if current in ("completed", "failed", "cancelled", "unknown_outcome"):
            raise HTTPException(409, "该状态无法取消")
        if current in ("running", "waiting_for_input", "waiting_approval"):
            run = conn.execute(
                "SELECT * FROM task_runs WHERE task_id=%s AND attempt=%s",
                (task["id"], task["attempt"]),
            ).fetchone()
            if not run and (current == "running"):
                raise HTTPException(409, "须先核对执行结果")
            if run and run["runtime_adapter"] not in (
                "pao-agent",
                "pao-capability",
            ):
                raise HTTPException(409, "须先核对执行结果")
            if run and run["runtime_adapter"] == "pao-agent":
                from . import task_agent

                status = task_agent.interrupt(conn, run)
            if run:
                conn.execute(
                    "UPDATE task_runs SET status=%s,updated_at=now() WHERE id=%s",
                    (status, run["id"]),
                )
    elif action == "retry":
        if current != "failed" or not task["retryable"]:
            raise HTTPException(409, "仅可重试尚未达到上限的可恢复故障")
        active_bot(conn, task["assignee_bot_id"], task["project_id"])
        if task["execution_mode"] == "agent_runtime":
            from . import task_agent

            if delivered := task_agent.redeliver(conn, task):
                return delivered
        if task["attempt"] >= 3:
            raise HTTPException(409, "已达到重新执行上限")
        status = "retrying"
    elif action == "reopen":
        if current not in ("completed", "failed", "cancelled"):
            raise HTTPException(409, "重开仅适用于已结束任务")
        active_bot(conn, task["assignee_bot_id"], task["project_id"])
        status = "queued"
    elif action == "assign":
        if current not in ("draft", "queued", "assigned", "blocked"):
            raise HTTPException(409, "该状态无法重新分派")
        bot = active_bot(conn, body.assignee_bot_id, task["project_id"])
        binding_id = (
            body.binding_id
            if "binding_id" in body.model_fields_set
            else task["binding_id"]
        )
        authorize_task_binding(
            conn, bot, task["project_id"], task["execution_mode"], binding_id
        )
        cap_binding = (
            body.capability_binding_id
            if "capability_binding_id" in body.model_fields_set
            else task["capability_binding_id"]
        )
        if task["execution_mode"] == "capability":
            _, spec = capabilities.task_target(
                conn,
                cap_binding,
                project=task["project_id"],
                bot_id=bot["id"],
                action=task["capability_action"],
            )
            original = conn.execute(
                "SELECT capability_id,version FROM capability_bindings WHERE id=%s",
                (task["capability_binding_id"],),
            ).fetchone()
            if (spec.id, spec.version) != (
                original["capability_id"],
                original["version"],
            ):
                raise HTTPException(409, "重新分派须沿用任务的固定能力版本")
        elif cap_binding is not None:
            raise HTTPException(422, "此任务使用 Agent 绑定")
        conn.execute(
            "UPDATE tasks SET assignee_bot_id=%s,binding_id=%s,capability_binding_id=%s WHERE id=%s",
            (body.assignee_bot_id, binding_id, cap_binding, task["id"]),
        )
        status = "assigned"
    else:
        if current != "unknown_outcome":
            raise HTTPException(409, "仅可核对未知执行结果")
        if task["execution_mode"] == "agent_runtime":
            raise HTTPException(409, "Agent 原调用需要可核验的原始回执")
        if body.outcome == "verified_receipt":
            authorize_project(conn, task["project_id"], task["assignee_bot_id"])
            if not body.receipt_checksum:
                raise HTTPException(422, "请输入原交付物的校验和")
            receipt = conn.execute(
                """SELECT r.id FROM task_runs r JOIN artifacts a ON a.run_id=r.id
                   JOIN run_evidence e ON e.artifact_id=a.id
                   WHERE r.task_id=%s AND r.attempt=%s AND a.checksum=%s
                     AND e.artifact_checksum=a.checksum AND e.verification_status='verified_local'""",
                (task["id"], task["attempt"], body.receipt_checksum),
            ).fetchone()
            if receipt is None:
                raise HTTPException(409, "未找到已验证的原执行回执")
            emit(
                conn,
                "task.receipt_verified",
                "task",
                task["id"],
                project=task["project_id"],
                correlation=task["request_id"],
                payload={
                    "run_id": receipt["id"],
                    "receipt_checksum": body.receipt_checksum,
                },
            )
            status = "completed"
        else:
            status = "cancelled" if body.outcome == "cancelled" else "failed"
        conn.execute(
            "UPDATE task_runs SET status=%s,updated_at=now() WHERE task_id=%s AND attempt=%s",
            (status, task["id"], task["attempt"]),
        )
    changed = change_status(
        conn,
        task,
        status,
        "owner",
        reason=body.reason,
        retryable=action == "reconcile"
        and body.outcome == "no_effect"
        and task["execution_mode"] != "historical",
    )
    sync_request(conn, task["request_id"])
    return changed
