"""A separate Owner ticket for an R3 release rehearsal. Only writes an internal manifest."""

import hashlib
import json
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException
from pydantic import AwareDatetime, BaseModel, Field

from apps.api import approvals
from apps.api.db import command, emit, once

from .governance import Ticket, locked
from .pilot import Body

router = APIRouter(tags=["沙盒发布演练"])


class Rehearsal(Body):
    reason: str = Field(min_length=1, max_length=500)
    expires_at: AwareDatetime


class Release(BaseModel):
    id: UUID
    proposal_id: UUID
    project_id: str
    digest: str
    reason: str
    status: Literal[
        "pending", "approved", "rejected", "deferred", "needs_input", "executed"
    ]
    expires_at: datetime
    created_at: datetime
    recorded_at: datetime | None


def manifest(c, p):
    row = c.execute(
        """SELECT r.verified_value,l.label FROM change_results r JOIN sandbox_labels l ON l.proposal_id=r.proposal_id
      WHERE r.proposal_id=%s""",
        (p["id"],),
    ).fetchone()
    if p["status"] != "executed" or not row or row["verified_value"] != row["label"]:
        raise HTTPException(409, "已验证的沙盒资源版本已变化")
    return {
        "action": "sandbox.record_release",
        "risk": "R3",
        "environment": "development",
        "project": p["project_id"],
        "target": str(p["target"]),
        "proposal_id": str(p["id"]),
        "approved_change": p["digest"],
        "verified_label": row["verified_value"],
    }


def fingerprint(data, expiry):
    return hashlib.sha256(
        json.dumps(
            [data, expiry.astimezone(UTC).isoformat()],
            sort_keys=True,
            ensure_ascii=False,
        ).encode()
    ).hexdigest()


SELECT = """SELECT a.*,r.proposal_id,r.recorded_at FROM sandbox_releases r JOIN approvals a USING(id)"""


@router.get(
    "/extensions/dolphin-data/changes/{pid}/release-tickets",
    response_model=list[Release],
)
def tickets(pid: UUID):
    with command() as c:
        locked(c, pid, require_enabled=False)
        return c.execute(
            SELECT + " WHERE r.proposal_id=%s ORDER BY a.created_at DESC,a.id", (pid,)
        ).fetchall()


@router.post(
    "/extensions/dolphin-data/changes/{pid}/release-tickets",
    status_code=201,
    response_model=Release,
)
def request(
    pid: UUID,
    body: Rehearsal,
    key: str = Header(alias="Idempotency-Key", min_length=1, max_length=160),
):
    with command() as c:
        p = locked(c, pid)

        def write():
            data = manifest(c, p)
            now = datetime.now(UTC)
            for prior in c.execute(
                SELECT
                + " WHERE r.proposal_id=%s AND a.status NOT IN ('rejected','rolled_back')",
                (pid,),
            ).fetchall():
                if prior["status"] == "executed" or prior["expires_at"] > now:
                    raise HTTPException(409, "该资源已有票据或演练清单")
                c.execute(
                    "UPDATE approvals SET status='rejected' WHERE id=%s", (prior["id"],)
                )
                approvals.audit(c, prior, "rejected", "票据到期")
            row = approvals.create(
                c,
                approvals.Ticket(
                    project_id=p["project_id"],
                    action="sandbox.record_release",
                    resource_type="change",
                    resource_id=str(pid),
                    resource_version=p["digest"],
                    parameters=data,
                    summary="本地发布演练",
                    reason=body.reason,
                    risk="R3",
                    execute_after=now,
                    expires_at=body.expires_at,
                ),
                digest=fingerprint(data, body.expires_at),
            )
            c.execute(
                "INSERT INTO sandbox_releases(id,proposal_id) VALUES(%s,%s)",
                (row["id"], pid),
            )
            emit(
                c,
                "sandbox_release.requested",
                "release",
                row["id"],
                project=p["project_id"],
                correlation=pid,
            )
            return {**row, "proposal_id": pid, "recorded_at": None}

        return once(c, key, "release.request/" + str(pid), body, write, True)


@router.post(
    "/extensions/dolphin-data/release-tickets/{rid}/record", response_model=Release
)
def record(rid: UUID, body: Ticket):
    with command() as c:
        current = approvals.get(c, rid, lock=True)
        if (
            current["digest"] != body.digest
            or current["action"] != "sandbox.record_release"
        ):
            raise HTTPException(403, "发布演练需要独立且有效的票据")
        row = c.execute(SELECT + " WHERE r.id=%s", (rid,)).fetchone()
        if not row:
            raise HTTPException(404, "无此发布演练票据")
        if row["status"] == "executed":
            return row
        if row["status"] != "approved" or row["expires_at"] <= datetime.now(UTC):
            raise HTTPException(403, "需要独立的 Owner 发布演练批准")
        parent = locked(c, row["proposal_id"])
        data = manifest(c, parent)
        if fingerprint(data, row["expires_at"]) != body.digest:
            raise HTTPException(409, "票据绑定资源已经变化")
        approvals.require_execution(
            c,
            rid,
            project=row["project_id"],
            bot_id=None,
            action="sandbox.record_release",
            resource_type="change",
            resource_id=str(row["proposal_id"]),
            resource_version=parent["digest"],
            parameters=data,
            risk="R3",
        )
        c.execute(
            "INSERT INTO sandbox_release_manifests(release_id,manifest) VALUES(%s,%s::jsonb)",
            (rid, json.dumps(data)),
        )
        c.execute("UPDATE sandbox_releases SET recorded_at=now() WHERE id=%s", (rid,))
        c.execute("UPDATE approvals SET status='executed' WHERE id=%s", (rid,))
        approvals.audit(c, row, "executed", "开发库发布演练清单已核验")
        emit(
            c,
            "sandbox_release.recorded",
            "release",
            rid,
            project=row["project_id"],
            correlation=row["proposal_id"],
        )
        return c.execute(SELECT + " WHERE r.id=%s", (rid,)).fetchone()
