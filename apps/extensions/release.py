"""A separate Owner ticket for an R3 release rehearsal. Only writes an internal manifest."""

import hashlib
import json
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException
from pydantic import AwareDatetime, Field

from apps.api.db import OWNER, emit, once, transaction

from .governance import Ticket, locked
from .pilot import Body

router = APIRouter(tags=["沙盒发布演练"])


class Rehearsal(Body):
    reason: str = Field(min_length=1, max_length=500)
    expires_at: AwareDatetime


class Release(Body):
    id: UUID
    proposal_id: UUID
    project_id: str
    digest: str
    reason: str
    status: Literal["pending", "approved", "rejected", "recorded"]
    expires_at: datetime
    created_at: datetime
    decided_by: UUID | None
    decision_reason: str | None
    recorded_at: datetime | None


class Review(Ticket):
    decision: Literal["approved", "rejected"]
    reason: str = Field(min_length=1, max_length=500)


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


@router.get("/changes/{pid}/release-tickets", response_model=list[Release])
def tickets(pid: UUID):
    with transaction() as c:
        locked(c, pid)
        return c.execute(
            "SELECT * FROM sandbox_releases WHERE proposal_id=%s ORDER BY created_at DESC",
            (pid,),
        ).fetchall()


@router.post("/changes/{pid}/release-tickets", status_code=201, response_model=Release)
def request(
    pid: UUID,
    body: Rehearsal,
    key: str = Header(alias="Idempotency-Key", min_length=1, max_length=160),
):
    with transaction() as c:
        p = locked(c, pid)

        def write():
            if body.expires_at <= datetime.now(UTC):
                raise HTTPException(422, "有效期已结束")
            data = manifest(c, p)
            c.execute(
                "UPDATE sandbox_releases SET status='rejected',decision_reason='票据到期' WHERE proposal_id=%s AND status IN ('pending','approved') AND expires_at<=now()",
                (pid,),
            )
            row = c.execute(
                """INSERT INTO sandbox_releases(proposal_id,project_id,digest,reason,status,expires_at)
                VALUES(%s,%s,%s,%s,'pending',%s) ON CONFLICT DO NOTHING RETURNING *""",
                (
                    pid,
                    p["project_id"],
                    fingerprint(data, body.expires_at),
                    body.reason,
                    body.expires_at,
                ),
            ).fetchone()
            if not row:
                raise HTTPException(409, "该资源已有票据，或已生成演练清单")
            emit(
                c,
                "sandbox_release.requested",
                "release",
                row["id"],
                project=p["project_id"],
                correlation=pid,
            )
            return row

        return once(c, key, "release.request/" + str(pid), body, write, True)


def verify(c, rid, digest):
    parent = c.execute(
        """SELECT r.proposal_id FROM sandbox_releases r JOIN current_owner_projects g USING(project_id)
      WHERE r.id=%s AND g.owner_id=%s""",
        (rid, OWNER),
    ).fetchone()
    if not parent:
        raise HTTPException(404, "无此发布演练票据")
    p = locked(c, parent["proposal_id"])
    r = c.execute(
        "SELECT * FROM sandbox_releases WHERE id=%s FOR UPDATE", (rid,)
    ).fetchone()
    if digest != r["digest"] or r["expires_at"] <= datetime.now(UTC):
        raise HTTPException(403, "发布演练需要独立且有效的票据")
    data = manifest(c, p)
    if fingerprint(data, r["expires_at"]) != digest:
        raise HTTPException(409, "票据绑定资源已经变化")
    return r, data


@router.post("/release-tickets/{rid}/review", response_model=Release)
def review(rid: UUID, body: Review):
    with transaction() as c:
        r, _ = verify(c, rid, body.digest)
        if r["status"] != "pending":
            raise HTTPException(409, "票据不处于待审状态")
        result = c.execute(
            "UPDATE sandbox_releases SET status=%s,decided_by=%s,decision_reason=%s WHERE id=%s RETURNING *",
            (body.decision, OWNER, body.reason, rid),
        ).fetchone()
        emit(
            c,
            "sandbox_release." + body.decision,
            "release",
            rid,
            project=r["project_id"],
            correlation=r["proposal_id"],
        )
        return result


@router.post("/release-tickets/{rid}/record", response_model=Release)
def record(rid: UUID, body: Ticket):
    with transaction() as c:
        r, data = verify(c, rid, body.digest)
        if r["status"] == "recorded":
            return r
        if r["status"] != "approved" or r["decided_by"] != OWNER:
            raise HTTPException(403, "需要独立的 Owner 发布演练批准")
        c.execute(
            "INSERT INTO sandbox_release_manifests(release_id,manifest) VALUES(%s,%s::jsonb)",
            (rid, json.dumps(data)),
        )
        result = c.execute(
            "UPDATE sandbox_releases SET status='recorded',recorded_at=now() WHERE id=%s RETURNING *",
            (rid,),
        ).fetchone()
        emit(
            c,
            "sandbox_release.recorded",
            "release",
            rid,
            project=r["project_id"],
            correlation=r["proposal_id"],
        )
        return result
