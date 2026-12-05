"""Resolve task inputs and version-bound approvals before dispatching a read-only follow-up."""

from datetime import UTC, datetime

from fastapi import HTTPException

from . import approvals, core, db


def attach(c, task, question, approval_id):
    if not question and not approval_id:
        return
    digest = None
    if approval_id:
        proposal = approvals.get(c, approval_id)
        if (
            proposal["project_id"] != task["project_id"]
            or proposal["bot_id"] not in (None, task["assignee_bot_id"])
            or proposal["action"] != "task.execute"
            or proposal["resource_type"] != "request"
            or proposal["resource_id"] != str(task["request_id"])
        ):
            raise HTTPException(403, "审批与任务主体、项目或请求不一致")
        if proposal["status"] in ("rejected", "rolled_back") or proposal[
            "expires_at"
        ] <= datetime.now(UTC):
            raise HTTPException(409, "审批已终止或过期")
        digest = proposal["digest"]
    c.execute(
        """INSERT INTO task_requirements(task_id,input_question,approval_id,approval_digest)
                 VALUES(%s,%s,%s,%s)""",
        (task["id"], question, approval_id, digest),
    )


def required_state(c, task):
    gate = c.execute(
        "SELECT * FROM task_requirements WHERE task_id=%s", (task["id"],)
    ).fetchone()
    if not gate:
        return "running", None
    try:
        db.authorize_project(c, task["project_id"], task["assignee_bot_id"])
    except HTTPException:
        return "blocked", "等待期间项目或成员授权已变化"
    if gate["approval_id"]:
        try:
            p = approvals.get(c, gate["approval_id"])
        except HTTPException:
            return "blocked", "当前审批不可访问"
        if (
            p["digest"] != gate["approval_digest"]
            or p["project_id"] != task["project_id"]
            or p["bot_id"] not in (None, task["assignee_bot_id"])
        ):
            return "blocked", "审批的项目、动作或参数已变更"
        if p["status"] in ("rejected", "rolled_back") or p[
            "expires_at"
        ] <= datetime.now(UTC):
            return "blocked", "审批已拒绝、撤回或过期"
    if gate["input_question"] and gate["input_answer"] is None:
        return "waiting_for_input", gate["input_question"]
    if gate["approval_id"] and (
        p["status"] not in ("approved", "executed")
        or p["execute_after"] > datetime.now(UTC)
    ):
        return "waiting_approval", "等待绑定审批与执行窗口"
    return "running", None


def refresh(c, task):
    status, reason = required_state(c, task)
    if (
        status == "running"
        and task["execution_mode"] in ("agent_runtime", "capability")
        and task["status"] in ("waiting_for_input", "waiting_approval")
        and not c.execute(
            "SELECT 1 FROM task_runs WHERE task_id=%s AND attempt=%s",
            (task["id"], task["attempt"]),
        ).fetchone()
    ):
        status = "queued"
    if task["status"] == status:
        return False
    c.execute(
        "UPDATE task_runs SET status=%s,updated_at=now() WHERE task_id=%s AND attempt=%s",
        (status, task["id"], task["attempt"]),
    )
    core.change_status(c, task, status, "worker", reason=reason)
    core.sync_request(c, task["request_id"])
    return True


def resume_waiting(c):
    # Scan each pending gate once per poll so one unanswered question cannot starve later approvals.
    c.execute("SELECT pg_advisory_xact_lock(71305)")
    waiting = c.execute("""SELECT t.* FROM tasks t JOIN task_requirements g ON t.id=g.task_id
                         WHERE t.status IN ('waiting_for_input','waiting_approval') ORDER BY t.updated_at FOR UPDATE OF t""").fetchall()
    resumed = False
    for task in waiting:
        if refresh(c, task):
            resumed = True
    return resumed
