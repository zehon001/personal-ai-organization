"""Resolve task inputs and version-bound approvals before dispatching a read-only follow-up."""

from datetime import UTC, datetime
from typing import NamedTuple
from uuid import UUID

from fastapi import HTTPException

from . import agent_runtime_bindings, approvals, capabilities, core, db


class RequiredState(NamedTuple):
    status: str
    reason: str | None = None
    binding_version_id: UUID | None = None


def check_approval(c, task, gate, *, snapshot=None):
    proposal = approvals.get(c, gate["approval_id"])
    if gate.get("approval_digest", proposal["digest"]) != proposal["digest"]:
        raise HTTPException(403, "审批摘要已变更")
    parameters = {
        "title": task["title"],
        "objective": task["objective"],
        "acceptance_criteria": task["acceptance_criteria"],
        "execution_mode": task["execution_mode"],
    }
    target = {}
    if task["execution_mode"] == "capability":
        grant, spec = capabilities.task_target(
            c,
            task["capability_binding_id"],
            project=task["project_id"],
            bot_id=task["assignee_bot_id"],
            action=task["capability_action"],
        )
        target["capability"] = capabilities.task_parameters(task, grant, spec)
    elif task["execution_mode"] == "agent_runtime" and task["binding_id"]:
        if snapshot is None:
            binding = agent_runtime_bindings.require_binding(
                c, task["assignee_bot_id"], task["binding_id"]
            )
            version = str(binding.version.id)
        else:
            version = snapshot.get("binding_version_id")
            if not version:
                raise HTTPException(403, "运行快照缺少获批的绑定版本")
        target.update(binding_id=str(task["binding_id"]), binding_version_id=version)
    else:
        raise HTTPException(403, "审批须对应明确的 Agent 绑定或能力授权")
    parameters.update(target)
    if gate["input_question"] is not None:
        # The owner can answer after attaching the ticket. Only the sealed answer
        # can unblock a task that will add this text to its execution input.
        answer = gate.get("input_answer")
        if answer is None:
            answer = proposal["parameters"].get("input_answer")
        if not isinstance(answer, str) or not answer.strip() or len(answer) > 1000:
            raise HTTPException(403, "审批须明确任务的补充输入")
        parameters.update(input_question=gate["input_question"], input_answer=answer)
    approvals.check_scope(
        proposal,
        project=task["project_id"],
        bot_id=task["assignee_bot_id"],
        action="task.execute",
        resource_type="request",
        resource_id=task["request_id"],
        risk=task["risk_level"],
        parameters=parameters,
    )
    if snapshot is not None:
        expected = {
            "request_id": str(task["request_id"]),
            "bot_id": str(task["assignee_bot_id"]),
            "risk_level": task["risk_level"],
            "scope": {"project_id": task["project_id"]},
            "objective": task["objective"],
            "acceptance_criteria": task["acceptance_criteria"],
            **target,
        }
        if any(snapshot.get(name) != value for name, value in expected.items()):
            raise HTTPException(403, "运行快照与获批参数不符")
    return proposal


def attach(c, task, question, approval_id):
    if not question and not approval_id:
        return
    digest = None
    if approval_id:
        proposal = check_approval(
            c, task, {"approval_id": approval_id, "input_question": question}
        )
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


def required_state(c, task, *, snapshot=None):
    if task["risk_level"] != "R0":
        return RequiredState("blocked", "当前任务 Worker 仅执行 R0 只读任务")
    gate = c.execute(
        "SELECT * FROM task_requirements WHERE task_id=%s", (task["id"],)
    ).fetchone()
    if not gate:
        return RequiredState("running")
    try:
        db.authorize_project(c, task["project_id"], task["assignee_bot_id"])
    except HTTPException:
        return RequiredState("blocked", "等待期间项目或成员授权已变化")
    binding_version_id = None
    if gate["approval_id"]:
        try:
            p = check_approval(c, task, gate, snapshot=snapshot)
        except HTTPException:
            return RequiredState("blocked", "当前审批与任务主体、范围或参数不符")
        now = datetime.now(UTC)
        if p["status"] in ("rejected", "rolled_back") or p["expires_at"] <= now:
            return RequiredState("blocked", "审批已拒绝、撤回或过期")
        if task["execution_mode"] == "agent_runtime":
            binding_version_id = UUID(p["parameters"]["binding_version_id"])
    if gate["input_question"] and gate["input_answer"] is None:
        return RequiredState("waiting_for_input", gate["input_question"])
    if gate["approval_id"] and (
        p["status"] not in ("approved", "executed") or p["execute_after"] > now
    ):
        return RequiredState("waiting_approval", "等待绑定审批与执行窗口")
    return RequiredState("running", binding_version_id=binding_version_id)


def check_answer(c, task, answer):
    gate = c.execute(
        "SELECT * FROM task_requirements WHERE task_id=%s", (task["id"],)
    ).fetchone()
    if gate and gate["approval_id"]:
        check_approval(c, task, {**gate, "input_answer": answer})


def refresh(c, task):
    run = c.execute(
        """SELECT id,input_snapshot FROM task_runs WHERE task_id=%s AND attempt=%s
           AND status IN ('running','waiting_for_input','waiting_approval')""",
        (task["id"], task["attempt"]),
    ).fetchone()
    state = required_state(c, task, snapshot=run["input_snapshot"] if run else None)
    status = state.status
    if (
        status == "running"
        and task["execution_mode"] in ("agent_runtime", "capability")
        and task["status"] in ("waiting_for_input", "waiting_approval")
        and run is None
    ):
        status = "queued"
    if task["status"] == status:
        return False
    if run:
        c.execute(
            "UPDATE task_runs SET status=%s,updated_at=now() WHERE id=%s",
            (status, run["id"]),
        )
    core.change_status(c, task, status, "worker", reason=state.reason)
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
