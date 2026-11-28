"""Human decisions and a transactional write gateway confined to development data."""

import hashlib
import json
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException
from psycopg.types.json import Jsonb
from pydantic import Field

from apps.api.db import OWNER, authorize_project, emit, once, transaction

from . import responses as response
from .pilot import Body

router = APIRouter(tags=["变更治理"])


class Proposal(Body):
    finding_id: UUID
    project_id: str
    summary: str = Field(min_length=1, max_length=400)
    reason: str = Field(min_length=1, max_length=500)
    validation_plan: str = Field(min_length=1, max_length=500)
    rollback_plan: str = Field(min_length=1, max_length=500)
    sandbox_label: str = Field(min_length=1, max_length=80)
    execute_after: datetime
    expires_at: datetime


def bind(project, target, params, window, expiry):
    value = [
        project,
        "sandbox.set_label",
        "R2",
        str(target),
        params,
        window.astimezone(UTC).isoformat(),
        expiry.astimezone(UTC).isoformat(),
    ]
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def audit(c, p, decision, reason):
    c.execute(
        "INSERT INTO change_actions(proposal_id,project_id,actor,decision,reason,digest) VALUES(%s,%s,%s,%s,%s,%s)",
        (p["id"], p["project_id"], OWNER, decision, reason, p["digest"]),
    )
    emit(
        c,
        "change." + decision,
        "proposal",
        p["id"],
        project=p["project_id"],
        payload={"reason": reason},
    )


@router.post("/changes", status_code=201, response_model=response.ProposalRecord)
def propose(
    body: Proposal,
    key: str = Header(alias="Idempotency-Key", min_length=1, max_length=160),
):
    with transaction() as c:
        authorize_project(c, body.project_id)
        return once(
            c, key, "changes.propose", body, lambda: create_proposal(c, body), True
        )


def create_proposal(c, body: Proposal):
    if (
        not body.execute_after.tzinfo
        or not body.expires_at.tzinfo
        or body.expires_at <= max(datetime.now(UTC), body.execute_after)
    ):
        raise HTTPException(
            422, "窗口与有效期需带时区，截止时间须晚于执行窗口与当前时间"
        )
    authorize_project(c, body.project_id)
    if not c.execute(
        "SELECT id FROM pilot_findings WHERE id=%s AND project_id=%s",
        (body.finding_id, body.project_id),
    ).fetchone():
        raise HTTPException(404, "未找到该项目调查")
    params = {"label": body.sandbox_label}
    digest = bind(
        body.project_id,
        body.finding_id,
        params,
        body.execute_after,
        body.expires_at,
    )
    row = c.execute(
        """INSERT INTO change_proposals(finding_id,project_id,summary,reason,validation_plan,rollback_plan,risk,action,
      target,parameters,digest,expires_at,execute_after) VALUES(%s,%s,%s,%s,%s,%s,'R2','sandbox.set_label',%s,%s,%s,%s,%s)
      RETURNING *""",
        (
            body.finding_id,
            body.project_id,
            body.summary,
            body.reason,
            body.validation_plan,
            body.rollback_plan,
            body.finding_id,
            Jsonb(params),
            digest,
            body.expires_at,
            body.execute_after,
        ),
    ).fetchone()
    record_decision(c, body.finding_id, body.project_id, "propose_change", body.reason)
    audit(c, row, "requested", body.reason)
    return row


@router.get("/approvals", response_model=list[response.ProposalRecord])
def approvals(project_id: str, status: str | None = None):
    with transaction() as c:
        authorize_project(c, project_id)
        return c.execute(
            "SELECT * FROM change_proposals WHERE project_id=%s AND (%s::text IS NULL OR status=%s) ORDER BY created_at DESC LIMIT 100",
            (project_id, status, status),
        ).fetchall()


class ApprovalSummary(Body):
    pending: int


@router.get("/approvals/summary", response_model=ApprovalSummary)
def summary(project_id: str):
    with transaction() as c:
        authorize_project(c, project_id)
        return c.execute(
            "SELECT count(*) AS pending FROM change_proposals WHERE project_id=%s AND status='pending'",
            (project_id,),
        ).fetchone()


class Decision(Body):
    decision: Literal["approved", "rejected", "deferred", "needs_input"]
    reason: str = Field(min_length=1, max_length=500)
    digest: str = Field(pattern="^[0-9a-f]{64}$")


class Ticket(Body):
    digest: str = Field(pattern="^[0-9a-f]{64}$")


def locked(c, pid):
    p = c.execute(
        """SELECT p.* FROM change_proposals p JOIN current_owner_projects g USING(project_id)
      WHERE p.id=%s AND g.owner_id=%s FOR UPDATE OF p""",
        (pid, OWNER),
    ).fetchone()
    if not p:
        raise HTTPException(404, "无此审批")
    return p


@router.post("/approvals/{pid}/decision", response_model=response.ChangeDecision)
def decide(pid: UUID, body: Decision):
    with transaction() as c:
        p = locked(c, pid)
        if (
            p["status"] not in {"pending", "deferred", "needs_input"}
            or p["digest"] != body.digest
            or p["expires_at"] <= datetime.now(UTC)
        ):
            error = "审批状态、期限或绑定摘要已变化"
            audit(c, p, "denied", error)
        else:
            c.execute(
                "UPDATE change_proposals SET status=%s WHERE id=%s",
                (body.decision, pid),
            )
            audit(c, p, body.decision, body.reason)
            return {"status": body.decision}
    raise HTTPException(409, error)


@router.post("/changes/{pid}/execute", response_model=response.ChangeReceipt)
def execute(pid: UUID, body: Ticket):
    with transaction() as c:
        p = locked(c, pid)
        now = datetime.now(UTC)
        digest = bind(
            p["project_id"],
            p["target"],
            p["parameters"],
            p["execute_after"],
            p["expires_at"],
        )
        if body.digest != digest or p["digest"] != digest:
            error = "审批票据与动作参数不一致"
        elif p["status"] == "executed":
            return {"status": "executed", "replay": True}
        elif (
            p["status"] != "approved" or not p["execute_after"] <= now < p["expires_at"]
        ):
            error = "需要有效的 Owner 批准和执行窗口"
        else:
            c.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 61))",
                (str(p["target"]),),
            )
            old = (
                c.execute(
                    "SELECT * FROM sandbox_labels WHERE target=%s", (p["target"],)
                ).fetchone()
                or {}
            )
            row = c.execute(
                """INSERT INTO sandbox_labels(target,label,proposal_id) VALUES(%s,%s,%s)
              ON CONFLICT(target) DO UPDATE SET label=excluded.label,proposal_id=excluded.proposal_id RETURNING label""",
                (p["target"], p["parameters"]["label"], pid),
            ).fetchone()
            if row["label"] != p["parameters"]["label"]:
                raise RuntimeError("开发库写后校验失败")
            c.execute(
                "INSERT INTO change_results(proposal_id,previous_label,previous_proposal,verified_value) VALUES(%s,%s,%s,%s)",
                (pid, old.get("label"), old.get("proposal_id"), row["label"]),
            )
            c.execute(
                "UPDATE change_proposals SET status='executed' WHERE id=%s", (pid,)
            )
            audit(c, p, "executed", "开发库标签写后复核")
            return {"status": "executed", "replay": False}
        audit(c, p, "denied", error)
    raise HTTPException(403, error)


@router.post("/changes/{pid}/rollback", response_model=response.ChangeReceipt)
def rollback(pid: UUID, body: Ticket):
    with transaction() as c:
        p = locked(c, pid)
        c.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 61))",
            (str(p["target"]),),
        )
        if p["status"] == "rolled_back" and body.digest == p["digest"]:
            return {"status": "rolled_back", "replay": True}
        current = c.execute(
            "SELECT proposal_id FROM sandbox_labels WHERE target=%s", (p["target"],)
        ).fetchone()
        if (
            p["status"] != "executed"
            or p["digest"] != body.digest
            or not current
            or current["proposal_id"] != pid
        ):
            error = "当前资源版本与回滚票据不符"
            audit(c, p, "denied", error)
        else:
            before = c.execute(
                "SELECT * FROM change_results WHERE proposal_id=%s", (pid,)
            ).fetchone()
            if before["previous_label"] is None:
                c.execute("DELETE FROM sandbox_labels WHERE target=%s", (p["target"],))
            else:
                c.execute(
                    "UPDATE sandbox_labels SET label=%s,proposal_id=%s WHERE target=%s",
                    (
                        before["previous_label"],
                        before["previous_proposal"],
                        p["target"],
                    ),
                )
            c.execute(
                "UPDATE change_proposals SET status='rolled_back' WHERE id=%s", (pid,)
            )
            audit(c, p, "rolled_back", "Owner 回滚开发库标签")
            return {"status": "rolled_back"}
    raise HTTPException(409, error)


Intent = Literal[
    "no_change", "monitor", "need_more_evidence", "propose_change", "unknown"
]


class FindingDecision(Body):
    project_id: str
    decision: Intent
    reason: str = Field(min_length=1, max_length=500)


class DecisionRecord(FindingDecision):
    id: UUID
    finding_id: UUID
    decider: UUID
    created_at: datetime


def get_finding(c, finding_id, project, lock=False):
    authorize_project(c, project)
    row = c.execute(
        "SELECT id,finding FROM pilot_findings WHERE id=%s AND project_id=%s"
        + (" FOR UPDATE" if lock else ""),
        (finding_id, project),
    ).fetchone()
    if not row:
        raise HTTPException(404, "当前项目无此调查")
    return {"id": row["id"], **row["finding"]}


@router.get("/pilot/investigations/{finding_id}", response_model=response.Finding)
def investigation_record(finding_id: UUID, project_id: str):
    with transaction() as c:
        return get_finding(c, finding_id, project_id)


@router.get(
    "/pilot/investigations/{finding_id}/decisions", response_model=list[DecisionRecord]
)
def decision_history(finding_id: UUID, project_id: str):
    with transaction() as c:
        get_finding(c, finding_id, project_id)
        return c.execute(
            """SELECT * FROM finding_decisions WHERE finding_id=%s AND project_id=%s
          ORDER BY created_at DESC,id""",
            (finding_id, project_id),
        ).fetchall()


def record_decision(c, finding_id, project, intent, reason):
    row = c.execute(
        """INSERT INTO finding_decisions(finding_id,project_id,decider,decision,reason)
        VALUES(%s,%s,%s,%s,%s) RETURNING *""",
        (finding_id, project, OWNER, intent, reason),
    ).fetchone()
    emit(
        c,
        "investigation.decision.recorded",
        "finding",
        finding_id,
        project=project,
        payload={"decision": intent, "id": row["id"]},
    )
    return row


@router.post(
    "/pilot/investigations/{finding_id}/decisions",
    response_model=DecisionRecord,
    status_code=201,
)
def finding_decision(
    finding_id: UUID,
    body: FindingDecision,
    key: str = Header(alias="Idempotency-Key", min_length=1, max_length=160),
):
    with transaction() as c:
        get_finding(c, finding_id, body.project_id, lock=True)
        return once(
            c,
            key,
            "finding.decision/" + str(finding_id),
            body,
            lambda: record_decision(
                c, finding_id, body.project_id, body.decision, body.reason
            ),
            True,
        )
