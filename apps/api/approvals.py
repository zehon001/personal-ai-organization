"""Organization tickets bind a decision to its exact scope and approved parameters."""

import hashlib
import json
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from psycopg.types.json import Jsonb
from pydantic import Field

from . import db
from . import models as m
from .dependencies import Conn, RequiredKey

router = APIRouter(prefix="/approvals", tags=["组织审批"])
SELECT = "SELECT * FROM approvals WHERE id=%s AND owner_id=%s"


class Ticket(m.Input):
    project_id: m.Project | None
    bot_id: UUID | None = None
    action: m.Short
    resource_type: m.Short
    resource_id: m.Short
    resource_version: m.Short | None = None
    parameters: dict = Field(default_factory=dict)
    summary: m.Short
    reason: m.Text
    risk: Literal["R0", "R1", "R2", "R3"]
    execute_after: datetime
    expires_at: datetime


class Decision(m.Input):
    decision: Literal["approved", "rejected", "deferred", "needs_input"]
    reason: m.Text
    digest: str = Field(pattern="^[0-9a-f]{64}$")


def get(conn, ident, *, lock=False):
    row = conn.execute(
        SELECT + (" FOR UPDATE" if lock else " FOR SHARE"), (ident, db.OWNER)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "未找到此审批票据")
    if row["project_id"] is not None:
        db.authorize_project(conn, row["project_id"])
    return row


def create(conn, body, *, ident=None, digest=None):
    from apps.extensions.assets import inspect_content

    if body.project_id is not None:
        db.authorize_project(conn, body.project_id, body.bot_id)
    if (
        body.bot_id is not None
        and not conn.execute(
            "SELECT 1 FROM bots WHERE id=%s AND lifecycle='active'", (body.bot_id,)
        ).fetchone()
    ):
        raise HTTPException(403, "审批主体不可用")
    if (
        body.execute_after.utcoffset() is None
        or body.expires_at.utcoffset() is None
        or body.expires_at <= max(datetime.now(UTC), body.execute_after)
    ):
        raise HTTPException(422, "审批须指定带时区的执行窗口和有效期")
    inspect_content(body.model_dump(mode="json"))
    scope = body.model_dump(mode="json", exclude={"summary", "reason"})
    digest = (
        digest
        or hashlib.sha256(
            json.dumps(scope, ensure_ascii=False, sort_keys=True).encode()
        ).hexdigest()
    )
    row = conn.execute(
        """INSERT INTO approvals(id,owner_id,bot_id,project_id,action,resource_type,resource_id,
               resource_version,parameters,summary,reason,risk,digest,status,execute_after,expires_at)
           VALUES(coalesce(%s,gen_random_uuid()),%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'pending',%s,%s)
           RETURNING *""",
        (
            ident,
            db.OWNER,
            body.bot_id,
            body.project_id,
            body.action,
            body.resource_type,
            body.resource_id,
            body.resource_version,
            Jsonb(body.parameters),
            body.summary,
            body.reason,
            body.risk,
            digest,
            body.execute_after,
            body.expires_at,
        ),
    ).fetchone()
    audit(conn, row, "requested", body.reason)
    return row


def audit(conn, row, decision, reason):
    conn.execute(
        "INSERT INTO approval_decisions(approval_id,actor,decision,reason,digest) VALUES(%s,%s,%s,%s,%s)",
        (row["id"], db.OWNER, decision, reason, row["digest"]),
    )
    db.emit(
        conn,
        "approval." + decision,
        "approval",
        row["id"],
        project=row["project_id"],
        payload={"action": row["action"], "digest": row["digest"]},
    )


def require_execution(
    conn,
    ident,
    *,
    project,
    bot_id,
    action,
    resource_type,
    resource_id,
    resource_version=None,
    parameters=None,
    risk=None,
):
    if ident is None:
        raise HTTPException(403, "能力动作需要有效审批")
    row = get(conn, ident, lock=True)
    if (
        row["project_id"] != project
        or row["bot_id"] != bot_id
        or row["action"] != action
        or row["resource_type"] != resource_type
        or row["resource_id"] != str(resource_id)
        or row["resource_version"] != resource_version
        or row["parameters"] != jsonable_encoder(parameters or {})
        or risk is not None
        and row["risk"] != risk
    ):
        raise HTTPException(403, "审批与本次主体、范围、资源或参数不符")
    if (
        row["status"] != "approved"
        or not row["execute_after"] <= datetime.now(UTC) < row["expires_at"]
    ):
        raise HTTPException(409, "审批未通过或不在执行窗口")
    return row


@router.get("")
def listing(conn: Conn, project_id: m.Project | None = None, status: str | None = None):
    if project_id is not None:
        db.authorize_project(conn, project_id)
    return conn.execute(
        """SELECT * FROM approvals a WHERE owner_id=%s AND (%s::text IS NULL OR project_id=%s)
           AND (a.project_id IS NULL OR EXISTS(SELECT 1 FROM current_owner_projects p
                WHERE p.owner_id=a.owner_id AND p.project_id=a.project_id))
           AND (%s::text IS NULL OR status=%s) ORDER BY created_at DESC,id LIMIT 100""",
        (db.OWNER, project_id, project_id, status, status),
    ).fetchall()


@router.get("/summary")
def summary(conn: Conn, project_id: m.Project | None = None):
    if project_id:
        db.authorize_project(conn, project_id)
    return conn.execute(
        """SELECT count(*) AS pending FROM approvals a WHERE owner_id=%s AND status='pending'
            AND (project_id IS NULL OR EXISTS(
                SELECT 1 FROM current_owner_projects p WHERE p.owner_id=a.owner_id AND p.project_id=a.project_id
            )) AND (%s::text IS NULL OR project_id=%s)""",
        (db.OWNER, project_id, project_id),
    ).fetchone()


@router.post("", status_code=201)
def request(body: Ticket, conn: Conn, key: RequiredKey):
    if body.project_id:
        db.authorize_project(conn, body.project_id, body.bot_id)
    return db.once(conn, key, "approval.create", body, lambda: create(conn, body))


@router.get("/{approval_id}")
def detail(approval_id: UUID, conn: Conn):
    row = get(conn, approval_id)
    return {
        **row,
        "decisions": conn.execute(
            "SELECT * FROM approval_decisions WHERE approval_id=%s ORDER BY created_at,id",
            (approval_id,),
        ).fetchall(),
    }


@router.post("/{approval_id}/decision")
def decide(approval_id: UUID, body: Decision, conn: Conn, key: RequiredKey):
    row = get(conn, approval_id, lock=True)

    def change():
        if row["project_id"] and row["bot_id"]:
            db.authorize_project(conn, row["project_id"], row["bot_id"])
        if (
            row["status"] not in ("pending", "deferred", "needs_input")
            or row["digest"] != body.digest
            or row["expires_at"] <= datetime.now(UTC)
        ):
            message = "审批状态、期限或摘要已变化"
            audit(conn, row, "denied", message)
            return {"detail": message}
        audit(conn, row, body.decision, body.reason)
        return conn.execute(
            "UPDATE approvals SET status=%s WHERE id=%s RETURNING *",
            (body.decision, approval_id),
        ).fetchone()

    result = db.once(conn, key, f"approval.decide/{approval_id}", body, change)
    return JSONResponse(result, status_code=409) if "detail" in result else result
