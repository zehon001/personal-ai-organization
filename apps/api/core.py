"""Core operations. Every caller supplies one transaction for state, links and outbox."""

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from psycopg import sql
from psycopg.types.json import Jsonb

from . import models as m
from .db import OWNER, authorize_project, emit
from .runtime import adapter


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


def organization_service_request(slug, text):
    from apps.extensions.assistant import REPORT_ID

    text = text.strip()
    qa = text.casefold().startswith(("qa ", "qa:", "qa：", "客服 ", "客服:", "客服："))
    if slug == "sdk-qa":
        return qa or "sdk" in text.casefold()
    if slug == "dolphin-investigator":
        return bool(REPORT_ID.search(text)) or text.startswith(
            ("排查：", "调查：", "排查:", "调查:")
        )
    if slug == "dolphin-reporter":
        return text in ("最近报表", "最新报表")
    if slug == "personal-assistant":
        return qa or any(
            word in text
            for word in ("报表", "错误率", "任务", "进度", "阻塞", "交付", "待办")
        )
    return False


def chat_reply(conn, bot, project, text, *, match_only=False):
    """In hybrid mode return None when the input does not select a business operation."""
    if project is None:
        if organization_service_request(bot["slug"], text):
            return {
                "text": "请先选择已授权项目，再在项目会话中查询报表、排查问题、使用 QA 或查看任务。",
                "source": "system",
            }
        return None
    if bot["slug"] == "personal-assistant":
        from apps.extensions.assistant import assistant_help, assistant_reply

        reply = assistant_reply(conn, project, text, deterministic_only=True)
        return reply if reply or match_only else assistant_help(project)
    if bot["slug"] == "sdk-qa":
        from apps.extensions.pilot import Question, lookup

        if len(text) > 600:
            return {
                "text": "请将单个 SDK 问题缩短至 600 字以内，便于匹配已确认记录。",
                "source": "system",
            }
        hit = lookup(conn, Question(project_id=project, question=text))
        label = {
            "unknown": "答案未知。",
            "confirmed": "项目记录已确认。",
            "needs_input": "",
        }[hit["status"]]
        details = " 来源：" + hit["source_ref"] if "source_ref" in hit else ""
        if "gap_id" in hit:
            details = " 缺口编号：" + str(hit["gap_id"])
        return {
            "text": label + hit["answer"] + details,
            "source": "project_records",
            "lookup": jsonable_encoder(hit),
        }
    if bot["slug"] == "dolphin-reporter":
        if text.strip() in ("最近报表", "最新报表"):
            report = conn.execute(
                """SELECT id,source_mode,platform,appname,begin_time,end_time,event_total,error_total
                                     FROM pilot_reports WHERE project_id=%s ORDER BY end_time DESC,imported_at DESC LIMIT 1""",
                (project,),
            ).fetchone()
            if report:
                return {
                    "text": f"已导入窗口 {report['begin_time']} 至 {report['end_time']}，{report['platform']} / {report['appname']}。"
                    f"共 {report['event_total']} 次事件、{report['error_total']} 次错误。来源编号 {report['id']}。根因未知。",
                    "source": "pilot_report",
                    "report": jsonable_encoder(report),
                }
            return {
                "text": "当前项目还没有已导入的报表。",
                "source": "pilot_report",
            }
        if match_only:
            return None
        return {
            "text": "发送“最近报表”可查已导入的最新窗口。指定平台、应用与时间窗可在知识进化的 Dolphin 试点中筛选。",
            "source": "system",
        }
    if bot["slug"] == "dolphin-investigator":
        from apps.extensions.assistant import REPORT_ID, investigation_reply

        if (
            match_only
            and not REPORT_ID.search(text)
            and not text.strip().startswith(("排查：", "调查："))
        ):
            return None

        return investigation_reply(conn, project, text)
    raise HTTPException(409, "该 Bot 没有内置业务服务")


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
    result = conn.execute(
        """INSERT INTO tasks(request_id,assignee_bot_id,project_id,title,objective,status,risk_level,priority,
                            acceptance_criteria,idempotency_key,execution_mode,binding_id)
           VALUES(%s,%s,%s,%s,%s,'queued','R0',%s,%s,%s,%s,%s) RETURNING *""",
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
            """SELECT r.*, s.id AS pao_session_id, i.id AS agent_invocation_id,
                      i.status AS agent_invocation_status, s.runtime_instance_id,
                      i.dispatched_at IS NOT NULL AS dispatched,
                      s.selection->'declared_capabilities'->'interrupt' AS interrupt_supported,
                      s.runtime_binding_version_id, s.selection->>'adapter_id' AS runtime_source
               FROM task_runs r LEFT JOIN agent_sessions s ON s.task_run_id=r.id
               LEFT JOIN agent_invocations i ON i.agent_session_id=s.id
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
            if not run and (
                current == "running" or task["execution_mode"] != "agent_runtime"
            ):
                raise HTTPException(409, "须先核对执行结果")
            if run and run["runtime_adapter"] not in (
                adapter.name,
                "pao-agent",
                "builtin.document_excerpt",
                "builtin.report_snapshot",
            ):
                raise HTTPException(409, "须先核对执行结果")
            if run and run["runtime_adapter"] == "pao-agent":
                from . import task_agent

                status = task_agent.interrupt(conn, run)
            if run and run["runtime_adapter"] == adapter.name:
                adapter.interrupt(run["runtime_session_ref"])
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
        conn.execute(
            "UPDATE tasks SET assignee_bot_id=%s,binding_id=%s WHERE id=%s",
            (body.assignee_bot_id, binding_id, task["id"]),
        )
        status = "assigned"
    else:
        if current != "unknown_outcome":
            raise HTTPException(409, "仅可核对未知执行结果")
        if task["execution_mode"] == "agent_runtime":
            raise HTTPException(409, "Agent 原调用需要可核验的原始回执")
        if body.outcome == "verified_receipt":
            from apps.extensions import automation

            from .runtime import demo_receipt, digest

            authorize_project(conn, task["project_id"], task["assignee_bot_id"])
            run = conn.execute(
                "SELECT * FROM task_runs WHERE task_id=%s AND attempt=%s",
                (task["id"], task["attempt"]),
            ).fetchone()
            if not run or not body.receipt_checksum:
                raise HTTPException(422, "需要当前 Run 与外部保存的回执校验和")
            if run["runtime_adapter"] == adapter.name:
                try:
                    output = demo_receipt(conn, run)
                except ValueError as e:
                    raise HTTPException(
                        409, "当前运行的固定会话或输出契约不可核验"
                    ) from e
            elif run["runtime_adapter"] in (
                "builtin.document_excerpt",
                "builtin.report_snapshot",
            ):
                output = automation.execute(conn, task, run)
            else:
                raise HTTPException(409, "当前 Runtime 缺少只读对账接口")
            if digest(output.content) != body.receipt_checksum:
                raise HTTPException(409, "回执与固定输入版本不符")
            emit(
                conn,
                "task.receipt_verified",
                "task",
                task["id"],
                project=task["project_id"],
                correlation=task["request_id"],
                payload={
                    "run_id": run["id"],
                    "receipt_checksum": body.receipt_checksum,
                },
            )
            # Only these replay-safe, read-only local adapters can resume a confirmed receipt.
            status = "running"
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
        retryable=action == "reconcile" and body.outcome == "no_effect",
    )
    sync_request(conn, task["request_id"])
    return changed
