"""Owner-reviewed, redacted cross-project publications with project and audience checks."""

import hashlib
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from apps.api import db
from apps.api.models import Action, Input, Project, Short, Text

from . import assets

router = APIRouter(tags=["跨项目共享"])
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=160)]


def migrate(c):
    if not c.execute("SELECT 1 FROM pao_migrations WHERE version=42").fetchone():
        c.execute(Path(__file__).with_name("sharing.sql").read_text())
        c.execute("INSERT INTO pao_migrations(version) VALUES(42)")
    if not c.execute("SELECT 1 FROM pao_migrations WHERE version=43").fetchone():
        c.execute(
            "ALTER TABLE asset_share_requests ADD COLUMN source_excerpt text NOT NULL DEFAULT '', ADD COLUMN target_excerpt text NOT NULL DEFAULT ''"
        )
        c.execute("INSERT INTO pao_migrations(version) VALUES(43)")
    if not c.execute("SELECT 1 FROM pao_migrations WHERE version=44").fetchone():
        c.execute(Path(__file__).with_name("asset_scope.sql").read_text())
        c.execute("INSERT INTO pao_migrations(version) VALUES(44)")


class Member(Input):
    bot_id: UUID
    project_id: Project


class AudienceInput(Input):
    name: Short
    kind: Literal["organization", "team", "domain"]
    members: list[Member] = Field(max_length=200)


class Group(AudienceInput):
    id: UUID
    revision: int


class MembershipEdit(Input):
    expected_revision: int = Field(ge=1)
    members: list[Member] = Field(max_length=200)
    reason: Text


def put_members(c, group, members):
    for bot, project in {(m.bot_id, m.project_id) for m in members}:
        db.authorize_project(c, project, bot)
        c.execute(
            "INSERT INTO asset_audience_members VALUES(%s,%s,%s)", (group, bot, project)
        )


def group_record(c, group):
    row = c.execute(
        "SELECT * FROM asset_audiences WHERE id=%s FOR UPDATE", (group,)
    ).fetchone()
    if not row:
        raise HTTPException(404, "共享范围不存在")
    members = c.execute(
        """SELECT b.bot_id,b.project_id FROM asset_audience_members a JOIN current_bot_memberships b USING(bot_id,project_id)
                   JOIN current_owner_projects o ON o.project_id=a.project_id WHERE audience_id=%s AND o.owner_id=%s ORDER BY b.project_id,b.bot_id""",
        (group, db.OWNER),
    ).fetchall()
    return dict(row, members=members)


@router.get("/sharing/audiences", response_model=list[Group])
def audiences():
    with db.transaction() as c:
        return [
            group_record(c, r["id"])
            for r in c.execute(
                "SELECT id FROM asset_audiences ORDER BY name,id"
            ).fetchall()
        ]


@router.post("/sharing/audiences", response_model=Group, status_code=201)
def audience(body: AudienceInput, key: Key):
    with db.transaction() as c:

        def save():
            row = c.execute(
                "INSERT INTO asset_audiences(kind,name) VALUES(%s,%s) ON CONFLICT DO NOTHING RETURNING id",
                (body.kind, body.name),
            ).fetchone()
            if not row:
                raise HTTPException(409, "此类型下已有同名共享范围")
            put_members(c, row["id"], body.members)
            db.emit(c, "sharing.audience.created", "audience", row["id"])
            return group_record(c, row["id"])

        return db.once(c, key, "sharing.audience", body, save)


@router.put("/sharing/audiences/{audience_id}/members", response_model=Group)
def edit_members(audience_id: UUID, body: MembershipEdit, key: Key):
    with db.transaction() as c:

        def save():
            record = group_record(c, audience_id)
            if record["revision"] != body.expected_revision:
                raise HTTPException(409, "成员关系已更新，请重新读取")
            c.execute(
                "DELETE FROM asset_audience_members WHERE audience_id=%s",
                (audience_id,),
            )
            put_members(c, audience_id, body.members)
            c.execute(
                "UPDATE asset_audiences SET revision=revision+1 WHERE id=%s",
                (audience_id,),
            )
            assets.inspect_content(body.reason)
            db.emit(
                c,
                "sharing.audience.members.updated",
                "audience",
                audience_id,
                payload={"reason": body.reason},
            )
            return group_record(c, audience_id)

        return db.once(c, key, f"sharing.members/{audience_id}", body, save)


class PublicContent(Input):
    title: Short = Field(min_length=8)
    summary: Text
    applicability: list[Text] = Field(min_length=1, max_length=30)
    limitations: list[Text] = Field(max_length=30)
    steps: list[Text] = Field(min_length=1, max_length=30)
    # Explicitly re-author any intended field names and fixtures in the safe Skill.
    skill: assets.Skill | None = None


class ShareInput(Input):
    audience_id: UUID
    target_project: Project
    steward_bot_id: UUID
    snapshot: PublicContent
    source_artifact_id: UUID
    target_artifact_id: UUID
    source_excerpt: Text
    target_excerpt: Text
    source_result: Text
    target_result: Text
    reason: Text


class ShareRequest(ShareInput):
    id: UUID
    source_version_id: UUID
    status: str
    public_version_id: UUID | None
    decision_reason: str | None
    decided_at: datetime | None
    created_at: datetime


class Review(Action):
    decision: Literal["approve", "reject", "revoke"]


class ArtifactOption(BaseModel):
    id: UUID
    preview: str
    task_id: UUID
    name: str
    checksum: str
    created_at: datetime


ARTIFACTS = """SELECT a.id,a.task_id,a.name,a.checksum,a.created_at,a.content,left(a.content,1200) AS preview FROM artifacts a
    JOIN tasks t ON t.id=a.task_id AND t.project_id=a.project_id
    JOIN task_runs r ON r.id=a.run_id AND r.task_id=t.id
    JOIN run_evidence e ON e.artifact_id=a.id AND e.project_id=a.project_id
    WHERE a.project_id=%s AND r.status='completed' AND e.verification_status='verified_local'
    AND e.artifact_checksum=a.checksum AND e.source_checksum IS NOT NULL"""


@router.get("/sharing/validation-artifacts", response_model=list[ArtifactOption])
def validation_artifacts(project_id: Project):
    with db.transaction() as c:
        db.authorize_project(c, project_id)
        return c.execute(
            ARTIFACTS + " ORDER BY a.created_at DESC", (project_id,)
        ).fetchall()


def verify_scope(c, src, data):
    db.authorize_project(c, data["target_project"], data["steward_bot_id"])
    db.authorize_project(c, src["project_id"], src["author_bot_id"])
    assets.check_published(c, src)
    group = group_record(c, data["audience_id"])
    pairs = {(m["bot_id"], m["project_id"]) for m in group["members"]}
    if (
        src["project_id"] == data["target_project"]
        or (src["author_bot_id"], src["project_id"]) not in pairs
        or (data["steward_bot_id"], data["target_project"]) not in pairs
    ):
        raise HTTPException(403, "需要同一共享范围内分属两个项目的维护者")
    if c.execute(
        "SELECT 1 FROM asset_publications WHERE public_asset_id=%s", (src["asset_id"],)
    ).fetchone():
        raise HTTPException(409, "请从原维护版本申请新的共享范围")
    if (src["kind"] == "skill") != bool(data["snapshot"].get("skill")):
        raise HTTPException(422, "共享 Skill 须提交独立脱敏的清单和测试")
    for project, key in (
        (src["project_id"], "source_artifact_id"),
        (data["target_project"], "target_artifact_id"),
    ):
        item = c.execute(ARTIFACTS + " AND a.id=%s", (project, data[key])).fetchone()
        if (
            not item
            or hashlib.sha256(item["content"].encode()).hexdigest() != item["checksum"]
            or not data[key.replace("artifact_id", "excerpt")].strip()
            or data[key.replace("artifact_id", "excerpt")].strip()
            not in item["content"]
        ):
            raise HTTPException(422, "需要两项目各自可校验的已完成运行产物")


@router.post(
    "/assets/versions/{version_id}/sharing",
    response_model=ShareRequest,
    status_code=201,
)
def request_share(version_id: UUID, body: ShareInput, key: Key):
    with db.transaction() as c:
        src = assets.version_row(c, version_id)

        def save():
            verify_scope(c, src, body.model_dump())
            assets.inspect_content(
                body.snapshot.model_dump_json(),
                body.reason,
                body.source_result,
                body.target_result,
            )
            row = c.execute(
                """INSERT INTO asset_share_requests(audience_id,source_version_id,target_project,steward_bot_id,
                snapshot,source_artifact_id,target_artifact_id,source_result,target_result,reason,source_excerpt,target_excerpt)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                (
                    body.audience_id,
                    version_id,
                    body.target_project,
                    body.steward_bot_id,
                    Jsonb(body.snapshot.model_dump(mode="json")),
                    body.source_artifact_id,
                    body.target_artifact_id,
                    body.source_result,
                    body.target_result,
                    body.reason,
                    body.source_excerpt,
                    body.target_excerpt,
                ),
            ).fetchone()
            if src["kind"] == "skill":
                prepared = prepare(c, src, row)
                row = c.execute(
                    "UPDATE asset_share_requests SET public_version_id=%s WHERE id=%s RETURNING *",
                    (prepared, row["id"]),
                ).fetchone()
            db.emit(
                c,
                "sharing.requested",
                "share_request",
                row["id"],
                project=src["project_id"],
            )
            return row

        return db.once(c, key, f"sharing.request/{version_id}", body, save)


@router.get("/sharing/requests", response_model=list[ShareRequest])
def share_inbox(project_id: Project):
    # Full review record is an Owner view. Consumers receive only the approved publication DTO.
    with db.transaction() as c:
        db.authorize_project(c, project_id)
        return c.execute(
            """SELECT s.* FROM asset_share_requests s JOIN asset_versions v ON v.id=s.source_version_id
           JOIN org_assets a ON a.id=v.asset_id JOIN current_owner_projects g ON g.project_id=a.project_id
           JOIN current_owner_projects t ON t.project_id=s.target_project AND t.owner_id=g.owner_id
           WHERE g.owner_id=%s AND (a.project_id=%s OR s.target_project=%s) ORDER BY s.created_at DESC""",
            (db.OWNER, project_id, project_id),
        ).fetchall()


def prepare(c, src, req):
    pub = c.execute(
        """SELECT * FROM asset_publications WHERE audience_id=%s AND source_asset_id=%s AND target_project=%s
            FOR UPDATE""",
        (req["audience_id"], src["asset_id"], req["target_project"]),
    ).fetchone()
    if pub:
        asset_id = pub["public_asset_id"]
    else:
        asset_id = c.execute(
            "INSERT INTO org_assets(project_id,kind,author_bot_id) VALUES(%s,%s,%s) RETURNING id",
            (req["target_project"], src["kind"], req["steward_bot_id"]),
        ).fetchone()["id"]
        c.execute(
            "INSERT INTO asset_publications(audience_id,source_asset_id,target_project,public_asset_id) VALUES(%s,%s,%s,%s)",
            (req["audience_id"], src["asset_id"], req["target_project"], asset_id),
        )
    n = c.execute(
        "SELECT COALESCE(max(version_number),0)+1 AS n FROM asset_versions WHERE asset_id=%s",
        (asset_id,),
    ).fetchone()["n"]
    safe = req["snapshot"]
    summary = safe["summary"]
    if src["kind"] == "skill":
        content = safe["skill"]
        baseline = c.execute(
            assets.VERSIONS
            + " WHERE a.id=%s AND r.stage='released' ORDER BY v.version_number DESC LIMIT 1",
            (asset_id,),
        ).fetchone()
        checked = assets.test_skill(content, baseline)
        if not checked["passed"]:
            raise HTTPException(422, "脱敏 Skill 的契约或回归测试未通过")
    elif src["kind"] == "experience":
        content = {
            "kind": "experience",
            "problem_context": summary,
            "observations": ["发布时已核对两个项目的独立运行产物。"],
            "root_cause": {
                "statement": "仅共享已审批的方法与适用范围。",
                "certainty": "unknown",
            },
            "recommended_steps": safe["steps"],
            "applicability": safe["applicability"],
            "limitations": safe["limitations"],
            "risks": [],
            "source_refs": ["Owner 审批的脱敏版本"],
            "related_skill_version_ids": [],
        }
    else:
        content = {
            "kind": "knowledge",
            "knowledge_type": src["body"]["knowledge_type"],
            "content": "\n".join(safe["steps"]),
            "applicability": safe["applicability"],
            "limitations": safe["limitations"],
            "source_refs": ["Owner 审批的脱敏版本"],
        }
    vid = c.execute(
        "INSERT INTO asset_versions(asset_id,version_number,title,summary,body) VALUES(%s,%s,%s,%s,%s) RETURNING id",
        (asset_id, n, safe["title"], summary, Jsonb(content)),
    ).fetchone()["id"]
    if src["kind"] != "skill":
        evid = c.execute(
            """INSERT INTO asset_evidence(project_id,kind,source_ref,summary,observed_at,confirmed_by)
                         VALUES(%s,'case',%s,%s,now(),%s) RETURNING id""",
            (
                req["target_project"],
                f"publication:{vid}",
                "维护者与消费项目运行证据已由 Owner 核验。",
                db.OWNER,
            ),
        ).fetchone()["id"]
        c.execute("INSERT INTO asset_validation_evidence VALUES(%s,%s)", (vid, evid))
        assets.add_review(c, vid, "validated", "已核对两项目实际运行与脱敏正文")
    else:
        assets.add_review(c, vid, "sandbox_tested", "脱敏清单契约与回归测试", checked)
    return vid


@router.post("/sharing/requests/{request_id}/decision", response_model=ShareRequest)
def decide(request_id: UUID, body: Review, key: Key):
    with db.transaction() as c:
        req = c.execute(
            "SELECT * FROM asset_share_requests WHERE id=%s FOR UPDATE", (request_id,)
        ).fetchone()
        if not req:
            raise HTTPException(404, "找不到共享申请")
        db.authorize_project(c, req["target_project"])
        src = assets.version_row(c, req["source_version_id"])

        def write():
            assets.inspect_content(body.reason)
            public = req["public_version_id"]
            if body.decision == "revoke" and req["status"] == "approved":
                state = "revoked"
            elif body.decision in ("approve", "reject") and req["status"] == "pending":
                state = "approved" if body.decision == "approve" else "rejected"
                if state == "approved":
                    verify_scope(c, src, req)
                    public = public or prepare(c, src, req)
                    row = assets.version_row(c, public)
                    if src["kind"] == "skill":
                        from .growth import check_release_regression

                        check_release_regression(c, row)
                    assets.add_review(
                        c,
                        public,
                        "released" if src["kind"] == "skill" else "published",
                        "Owner 批准脱敏发布范围",
                    )
                elif public:
                    assets.add_review(c, public, "rejected", "Owner 拒绝此脱敏发布申请")
            else:
                raise HTTPException(409, "共享申请状态已变更")
            db.emit(
                c,
                "sharing." + state,
                "share_request",
                request_id,
                project=src["project_id"],
            )
            return c.execute(
                """UPDATE asset_share_requests SET status=%s,public_version_id=%s,decision_reason=%s,
                   decided_at=now() WHERE id=%s RETURNING *""",
                (state, public, body.reason, request_id),
            ).fetchone()

        return db.once(c, key, f"sharing.decide/{request_id}", body, write)


class MemberOption(Member):
    project_name: str
    display_name: str


@router.get("/sharing/membership-options", response_model=list[MemberOption])
def membership_options():
    with db.transaction() as c:
        return c.execute(
            """SELECT m.bot_id,m.project_id,p.title AS project_name,b.display_name FROM current_bot_memberships m
                 JOIN projects p ON p.id=m.project_id JOIN bots b ON b.id=m.bot_id JOIN current_owner_projects g ON g.project_id=p.id
                 WHERE g.owner_id=%s AND b.lifecycle<>'archived' ORDER BY p.title,b.display_name""",
            (db.OWNER,),
        ).fetchall()
