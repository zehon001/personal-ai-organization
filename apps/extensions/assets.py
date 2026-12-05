"""Local Owner controls for private memory, project-scoped versions, adoption and feedback."""

import json
import re
from datetime import UTC, datetime
from time import monotonic
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException
from jsonschema import Draft202012Validator, ValidationError
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, BaseModel, Field, JsonValue, StringConstraints

from apps.api import core, db
from apps.api.models import Action, Input, Project, Short, Text

from .skill_markdown import preview_markdown

router = APIRouter(tags=["Knowledge and memory"])
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=160)]
Kind = Literal["experience", "knowledge", "skill"]
EvidenceKind = Literal["case", "authoritative_source"]
Operation = Literal[
    "validate",
    "propose",
    "approve",
    "publish",
    "test",
    "review",
    "release",
    "reject",
    "deprecate",
    "withdraw",
]
Outcome = Literal["success", "partial", "failed", "outdated", "not_applicable"]
Name = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z][a-zA-Z0-9_]{0,63}$")]
SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:password|passwd|token|api[_-]?key|密钥|密码)\s*[:=]\s*\S+|\b(?:sk-[A-Za-z0-9_-]{18,}|gh[pousr]_[A-Za-z0-9]{18,})",
    re.IGNORECASE,
)


def inspect_content(*values):
    for value in values:
        if SECRET.search(str(value)):
            raise HTTPException(422, "内容中含有疑似凭据，请脱敏后重试")


class MemoryInput(Input):
    bot_id: UUID
    project_id: Project
    statement: Text
    source_ref: Text
    memory_type: Literal[
        "working", "episodic", "semantic", "procedural", "relationship"
    ] = "semantic"
    epistemic_status: Literal["user_asserted", "observed", "external", "inferred"] = (
        "user_asserted"
    )
    confidence: float = Field(default=1, ge=0, le=1)
    valid_until: AwareDatetime | None = None


class MemoryView(MemoryInput):
    id: UUID
    status: str
    scope: Literal["private_bot"]
    supersedes_id: UUID | None
    created_at: datetime


class MemorySearch(Input):
    bot_id: UUID
    project_id: Project
    query: str = Field(default="", max_length=500)
    limit: int = Field(default=8, ge=1, le=50)


def read_memories(conn, bot_id, project_id, query, limit=8):
    db.authorize_project(conn, project_id, bot_id)
    return conn.execute(
        """SELECT * FROM private_memories WHERE bot_id=%s AND project_id=%s AND status='active'
         AND (valid_until IS NULL OR valid_until>now()) AND strpos(lower(statement),lower(%s))>0
         ORDER BY confidence DESC,created_at DESC LIMIT %s""",
        (bot_id, project_id, query, limit),
    ).fetchall()


def new_memory(conn, data, predecessor=None):
    inspect_content(data.statement, data.source_ref)
    if data.valid_until and data.valid_until <= datetime.now(UTC):
        raise HTTPException(422, "记忆有效期已结束")
    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s,41))",
        (f"{data.bot_id}/{data.project_id}",),
    )
    duplicate = conn.execute(
        """SELECT id FROM private_memories WHERE bot_id=%s AND project_id=%s
            AND lower(statement)=lower(%s) AND status IN ('candidate','active') AND (valid_until IS NULL OR valid_until>now())
            AND id IS DISTINCT FROM %s""",
        (data.bot_id, data.project_id, data.statement, predecessor),
    ).fetchone()
    if duplicate:
        raise HTTPException(409, "已有相同范围及内容的记忆，可复核原记录")
    return conn.execute(
        """INSERT INTO private_memories(bot_id,project_id,statement,source_ref,memory_type,
             epistemic_status,confidence,valid_until,supersedes_id) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (
            data.bot_id,
            data.project_id,
            data.statement,
            data.source_ref,
            data.memory_type,
            data.epistemic_status,
            data.confidence,
            data.valid_until,
            predecessor,
        ),
    ).fetchone()


@router.post("/memory/candidates", response_model=MemoryView, status_code=201)
def create_memory(body: MemoryInput, key: Key):
    with db.transaction() as c:
        db.authorize_project(c, body.project_id, body.bot_id)

        def write():
            row = new_memory(c, body)
            db.emit(c, "memory.captured", "memory", row["id"], project=body.project_id)
            return row

        return db.once(c, key, "memory.candidates", body, write, True)


@router.get("/bots/{bot_id}/memories", response_model=list[MemoryView])
def list_memories(bot_id: UUID, project_id: Project):
    with db.transaction() as c:
        db.authorize_project(c, project_id, bot_id)
        return c.execute(
            "SELECT * FROM private_memories WHERE bot_id=%s AND project_id=%s ORDER BY created_at DESC",
            (bot_id, project_id),
        ).fetchall()


@router.post("/memory/retrieve", response_model=list[MemoryView])
def retrieve_memory(body: MemorySearch):
    with db.transaction() as c:
        return read_memories(c, **body.model_dump())


def memory_row(c, memory_id):
    row = c.execute(
        "SELECT * FROM private_memories WHERE id=%s FOR UPDATE", (memory_id,)
    ).fetchone()
    if not row:
        raise HTTPException(404, "找不到记忆")
    db.authorize_project(c, row["project_id"], row["bot_id"])
    return row


@router.post(
    "/memories/{memory_id}/correct", response_model=MemoryView, status_code=201
)
def correct_memory(memory_id: UUID, body: MemoryInput, key: Key):
    with db.transaction() as c:
        old = memory_row(c, memory_id)

        def write():
            if (body.bot_id, body.project_id) != (old["bot_id"], old["project_id"]):
                raise HTTPException(403, "纠正须保留原记忆归属")
            if old["status"] != "active":
                raise HTTPException(409, "仅可纠正生效中的记忆")
            changed = new_memory(c, body, memory_id)
            c.execute(
                "UPDATE private_memories SET status='superseded' WHERE id=%s",
                (memory_id,),
            )
            db.emit(
                c, "memory.corrected", "memory", changed["id"], project=body.project_id
            )
            return changed

        return db.once(c, key, f"memory.correct/{memory_id}", body, write, True)


@router.post("/memories/{memory_id}/{command}", response_model=MemoryView)
def review_memory(
    memory_id: UUID,
    command: Literal["promote", "reject", "expire"],
    body: Action,
    key: Key,
):
    with db.transaction() as c:
        row = memory_row(c, memory_id)

        def write():
            source, target = {
                "promote": ("candidate", "active"),
                "reject": ("candidate", "rejected"),
                "expire": ("active", "expired"),
            }[command]
            if row["status"] != source or (
                command == "promote"
                and row["valid_until"]
                and row["valid_until"] <= datetime.now(UTC)
            ):
                raise HTTPException(409, "当前记忆状态或有效期不允许此操作")
            inspect_content(body.reason)
            db.emit(
                c,
                "memory." + target,
                "memory",
                memory_id,
                project=row["project_id"],
                payload={"reason": body.reason},
            )
            return c.execute(
                "UPDATE private_memories SET status=%s WHERE id=%s RETURNING *",
                (target, memory_id),
            ).fetchone()

        return db.once(c, key, f"memory.{command}/{memory_id}", body, write, True)


class EvidenceInput(Input):
    project_id: Project
    kind: EvidenceKind
    source_ref: Text
    summary: Text
    observed_at: AwareDatetime
    valid_until: AwareDatetime | None = None


class EvidenceView(EvidenceInput):
    id: UUID
    confirmed_by: UUID


@router.post("/assets/evidence", response_model=EvidenceView, status_code=201)
def confirm_evidence(body: EvidenceInput, key: Key):
    with db.transaction() as c:
        db.authorize_project(c, body.project_id)

        def write():
            if body.observed_at > datetime.now(UTC) or (
                body.valid_until and body.valid_until <= body.observed_at
            ):
                raise HTTPException(422, "请核对观察时间和有效区间")
            inspect_content(body.summary, body.source_ref)
            return c.execute(
                """INSERT INTO asset_evidence(project_id,kind,source_ref,summary,observed_at,valid_until,confirmed_by)
                          VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                (
                    body.project_id,
                    body.kind,
                    body.source_ref,
                    body.summary,
                    body.observed_at,
                    body.valid_until,
                    db.OWNER,
                ),
            ).fetchone()

        return db.once(c, key, "evidence.confirm", body, write, True)


@router.get("/assets/evidence", response_model=list[EvidenceView])
def list_asset_evidence(project_id: Project):
    with db.transaction() as c:
        db.authorize_project(c, project_id)
        return c.execute(
            "SELECT * FROM asset_evidence WHERE project_id=%s ORDER BY observed_at DESC",
            (project_id,),
        ).fetchall()


class Cause(Input):
    statement: Text
    certainty: Literal["confirmed", "probable", "hypothesis", "unknown"]


class Experience(Input):
    kind: Literal["experience"]
    problem_context: Text
    observations: list[Text] = Field(min_length=1, max_length=50)
    root_cause: Cause
    recommended_steps: list[Text] = Field(min_length=1, max_length=50)
    applicability: list[Text] = Field(min_length=1, max_length=50)
    limitations: list[Text] = Field(max_length=50)
    risks: list[Text] = Field(max_length=50)
    source_refs: list[Text] = Field(min_length=1, max_length=30)
    related_skill_version_ids: list[UUID] = Field(default_factory=list, max_length=15)


Scalar = Literal["string", "integer", "number", "boolean"]


class ScalarField(Input):
    type: Scalar


class RecordSchema(Input):
    type: Literal["object"]
    properties: dict[Name, ScalarField] = Field(min_length=1, max_length=30)
    required: list[Name] = Field(min_length=1, max_length=30)
    additionalProperties: Literal[False]


class SkillCase(Input):
    name: Short
    input: dict[Name, JsonValue] = Field(max_length=40)
    expected: dict[Name, JsonValue] | None = None


class Knowledge(Input):
    kind: Literal["knowledge"]
    knowledge_type: Literal["fact", "reference", "decision", "guide"]
    content: Text
    applicability: list[Text] = Field(min_length=1, max_length=30)
    limitations: list[Text] = Field(max_length=30)
    source_refs: list[Text] = Field(min_length=1, max_length=30)


class SkillSource(Input):
    name: Literal["SKILL.md"]
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class SkillImport(Input):
    project_id: Project
    markdown: str = Field(min_length=1, max_length=100000)


class SkillImportPreview(BaseModel):
    source: SkillSource
    title: str
    summary: str
    mapped: dict[str, list[str]]
    missing: list[str]
    unsupported: list[str]


@router.post("/assets/skills/import-preview", response_model=SkillImportPreview)
def preview_skill_import(body: SkillImport):
    with db.transaction() as conn:
        db.authorize_project(conn, body.project_id)
    inspect_content(body.markdown)
    try:
        return preview_markdown(body.markdown)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


class Skill(Input):
    kind: Literal["skill"]
    source: SkillSource | None = None
    migration_notes: Text | None = None
    applicability: list[Text] = Field(min_length=1, max_length=30)
    limitations: list[Text] = Field(max_length=30)
    preconditions: list[Text] = Field(max_length=30)
    steps: list[Text] = Field(min_length=1, max_length=30)
    stop_conditions: list[Text] = Field(min_length=1, max_length=30)
    error_handling: Text
    risk: Literal["R0"]
    dependencies: Literal["builtin.select_fields@1"]
    tools: list[Literal["builtin.select_fields"]] = Field(min_length=1, max_length=1)
    projection: dict[Name, Name] = Field(min_length=1, max_length=30)
    input_schema: RecordSchema
    output_schema: RecordSchema
    tests: list[SkillCase] = Field(min_length=2, max_length=32)


class VersionInput(Input):
    project_id: Project
    author_bot_id: UUID
    title: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=8, max_length=200)
    ]
    summary: Text
    body: Annotated[Experience | Knowledge | Skill, Field(discriminator="kind")]
    asset_id: UUID | None = None
    expected_version: int = Field(default=0, ge=0)


class VersionView(BaseModel):
    asset_id: UUID
    version_id: UUID
    version_number: int
    author_bot_id: UUID
    project_id: str
    kind: Kind
    title: str
    summary: str
    body: Experience | Knowledge | Skill
    stage: str
    created_at: datetime


VERSIONS = """SELECT a.id AS asset_id,a.kind,a.project_id,a.author_bot_id,v.id AS version_id,v.version_number,v.title,
    v.summary,v.body,v.created_at,r.stage FROM org_assets a JOIN asset_versions v ON v.asset_id=a.id
    JOIN LATERAL (SELECT stage FROM asset_reviews WHERE version_id=v.id ORDER BY id DESC LIMIT 1) r ON true"""


def version_row(c, version_id, *, bot_id=None):
    # Acquire the asset lock in a separate statement to read the latest review after a concurrent commit.
    scope = c.execute(
        "SELECT a.project_id FROM org_assets a JOIN asset_versions v ON a.id=v.asset_id WHERE v.id=%s FOR UPDATE OF a",
        (version_id,),
    ).fetchone()
    if not scope:
        raise HTTPException(404, "找不到版本")
    db.authorize_project(c, scope["project_id"], bot_id)
    return c.execute(VERSIONS + " WHERE v.id=%s", (version_id,)).fetchone()


def add_review(c, version_id, stage, reason, detail=None):
    c.execute(
        "INSERT INTO asset_reviews(version_id,stage,reason,reviewer,detail) VALUES(%s,%s,%s,%s,%s)",
        (version_id, stage, reason, db.OWNER, Jsonb(detail or {})),
    )


@router.post("/assets/versions", response_model=VersionView, status_code=201)
def create_version(body: VersionInput, key: Key):
    with db.transaction() as c:
        db.authorize_project(c, body.project_id, body.author_bot_id)

        def write():
            content = body.body.model_dump(mode="json")
            inspect_content(
                body.title, body.summary, json.dumps(content, ensure_ascii=False)
            )
            if isinstance(body.body, Experience):
                for ref in body.body.related_skill_version_ids:
                    linked = version_row(c, ref)
                    if (
                        linked["kind"] != "skill"
                        or linked["project_id"] != body.project_id
                    ):
                        raise HTTPException(422, "关联 Skill 必须为本项目版本")
            asset_id = body.asset_id
            if asset_id is None:
                if body.expected_version:
                    raise HTTPException(409, "新资产的起始版本应为 0")
                asset_id = c.execute(
                    "INSERT INTO org_assets(kind,project_id,author_bot_id) VALUES(%s,%s,%s) RETURNING id",
                    (body.body.kind, body.project_id, body.author_bot_id),
                ).fetchone()["id"]
            else:
                asset = c.execute(
                    "SELECT * FROM org_assets WHERE id=%s FOR UPDATE", (asset_id,)
                ).fetchone()
                if not asset or (
                    asset["project_id"],
                    asset["kind"],
                    asset["author_bot_id"],
                ) != (body.project_id, body.body.kind, body.author_bot_id):
                    raise HTTPException(404, "找不到此范围内的资产")
                if c.execute(
                    "SELECT 1 FROM asset_publications WHERE public_asset_id=%s",
                    (asset_id,),
                ).fetchone():
                    raise HTTPException(
                        409, "共享快照的新版本需经原维护者重新申请并核对两项目证据"
                    )
                latest = c.execute(
                    "SELECT max(version_number) AS n FROM asset_versions WHERE asset_id=%s",
                    (asset_id,),
                ).fetchone()["n"]
                if latest != body.expected_version:
                    raise HTTPException(409, "版本已更新，请重新读取")
            vid = c.execute(
                "INSERT INTO asset_versions(asset_id,version_number,title,summary,body) VALUES(%s,%s,%s,%s,%s) RETURNING id",
                (
                    asset_id,
                    1 + body.expected_version,
                    body.title,
                    body.summary,
                    Jsonb(content),
                ),
            ).fetchone()["id"]
            add_review(
                c,
                vid,
                "drafted" if body.body.kind == "skill" else "candidate",
                "创建版本",
            )
            db.emit(
                c,
                body.body.kind + ".version.created",
                "asset_version",
                vid,
                project=body.project_id,
            )
            return version_row(c, vid)

        return db.once(c, key, "assets.versions", body, write, True)


@router.get("/assets/versions", response_model=list[VersionView])
def list_versions(project_id: Project):
    with db.transaction() as c:
        db.authorize_project(c, project_id)
        return c.execute(
            VERSIONS + " WHERE a.project_id=%s ORDER BY v.created_at DESC,v.id",
            (project_id,),
        ).fetchall()


@router.post("/knowledge/retrieve", response_model=list[VersionView])
def retrieve_knowledge(body: MemorySearch):
    with db.transaction() as c:
        db.authorize_project(c, body.project_id, body.bot_id)
        return c.execute(
            VERSIONS
            + """ WHERE asset_visible_to(v.id,%s,%s) AND r.stage IN ('published','released')
            AND NOT EXISTS (SELECT 1 FROM asset_validation_evidence l JOIN asset_evidence e ON e.id=l.evidence_id
            WHERE l.version_id=v.id AND e.valid_until<=now())
            AND strpos(lower(concat_ws(' ',v.title,v.summary,v.body->>'content')),lower(%s))>0
            ORDER BY v.created_at DESC LIMIT %s""",
            (body.bot_id, body.project_id, body.query, body.limit),
        ).fetchall()


def apply_skill(skill, value):
    try:
        Draft202012Validator(skill["input_schema"]).validate(value)
        output = {
            target: value[source] for target, source in skill["projection"].items()
        }
        Draft202012Validator(skill["output_schema"]).validate(output)
        return output
    except (ValidationError, KeyError):
        raise ValueError("输入或输出不满足固定版本的字段契约") from None


def test_skill(skill, baseline=None):
    if not any(item["expected"] is None for item in skill["tests"]) or not any(
        item["expected"] is not None for item in skill["tests"]
    ):
        raise HTTPException(422, "需要正向用例和应拒绝的边界用例")
    if set(skill["projection"].values()) - set(skill["input_schema"]["required"]):
        raise HTTPException(422, "投影涉及非必填输入字段")
    if set(skill["projection"]) != set(skill["output_schema"]["properties"]):
        raise HTTPException(422, "投影必须覆盖输出 Schema")
    for schema in (skill["input_schema"], skill["output_schema"]):
        if not set(schema["required"]) <= set(schema["properties"]):
            raise HTTPException(422, "必填字段缺少类型声明")
    regression = [] if baseline is None else baseline["body"]["tests"]
    results = []
    cases = [("current", item) for item in skill["tests"]] + [
        ("regression", item) for item in regression
    ]
    for suite, item in cases:
        try:
            actual = apply_skill(skill, item["input"])
        except ValueError:
            actual = None
        expected = item["expected"]
        valid_expected = expected is None or Draft202012Validator(
            skill["output_schema"]
        ).is_valid(expected)
        results.append(
            {
                "name": item["name"],
                "suite": suite,
                "passed": valid_expected and actual == expected,
            }
        )
    return {
        "tests": results,
        "passed": all(x["passed"] for x in results if x["suite"] == "current")
        and (
            all(x["passed"] for x in results if x["suite"] == "regression")
            or bool(skill.get("migration_notes"))
        ),
        "baseline_version_id": str(baseline["version_id"]) if baseline else None,
        "migration_notes": skill.get("migration_notes"),
        "dependency": "builtin.select_fields@1",
        "static_scan": "只读内置投影，声明式白名单通过",
        "permissions": ["builtin.select_fields"],
    }


class ReviewInput(Action):
    action: Operation
    evidence_ids: list[UUID] = Field(default_factory=list, max_length=30)


def usable_evidence(c, project, ids):
    rows = c.execute(
        """SELECT * FROM asset_evidence WHERE project_id=%s AND id=ANY(%s) AND
                     (valid_until IS NULL OR valid_until>now())""",
        (project, ids),
    ).fetchall()
    if len(rows) != len(set(ids)) or not rows:
        raise HTTPException(422, "需要本项目有效且经 Owner 确认的证据")
    return rows


@router.post("/assets/versions/{version_id}/review", response_model=VersionView)
def review_version(version_id: UUID, body: ReviewInput, key: Key):
    with db.transaction() as c:
        row = version_row(c, version_id)

        def write():
            stage = row["stage"]
            flow = {
                "validate": ("candidate", "validated"),
                "propose": ("validated", "proposed_for_sharing"),
                "approve": ("proposed_for_sharing", "approved"),
                "publish": ("approved", "published"),
                "test": ("drafted", "sandbox_tested"),
                "review": ("sandbox_tested", "reviewed"),
                "release": ("reviewed", "released"),
            }
            inspect_content(body.reason)
            detail = {}
            if body.action in flow:
                prior, after = flow[body.action]
                if stage != prior:
                    raise HTTPException(409, "当前版本阶段不允许此操作")
            elif body.action == "deprecate" and stage in ("released", "published"):
                after = "deprecated"
            elif body.action in ("withdraw", "reject") and stage not in (
                "published",
                "released",
                "deprecated",
                "rejected",
                "withdrawn",
            ):
                after = "withdrawn" if body.action == "withdraw" else "rejected"
            else:
                raise HTTPException(409, "当前版本阶段不允许此操作")
            if c.execute(
                "SELECT 1 FROM asset_publications WHERE public_asset_id=%s",
                (row["asset_id"],),
            ).fetchone():
                raise HTTPException(409, "请在跨项目共享申请上处理审批或撤回")
            if body.action == "release":
                from .growth import check_release_regression

                check_release_regression(c, row)
            if body.action == "validate":
                rows = usable_evidence(c, row["project_id"], body.evidence_ids)
                for ev in rows:
                    c.execute(
                        "INSERT INTO asset_validation_evidence VALUES(%s,%s)",
                        (version_id, ev["id"]),
                    )
                detail = {"evidence_ids": [str(ev["id"]) for ev in rows]}
            if body.action in ("propose", "approve", "publish"):
                links = c.execute(
                    "SELECT evidence_id FROM asset_validation_evidence WHERE version_id=%s",
                    (version_id,),
                ).fetchall()
                usable_evidence(c, row["project_id"], [v["evidence_id"] for v in links])
            if body.action == "test":
                baseline = c.execute(
                    VERSIONS
                    + """ WHERE a.id=%s AND v.version_number<%s
                    AND r.stage='released' ORDER BY v.version_number DESC LIMIT 1""",
                    (row["asset_id"], row["version_number"]),
                ).fetchone()
                detail = test_skill(row["body"], baseline)
                if not detail["passed"]:
                    # Persist the failed test report in the draft history.
                    add_review(c, version_id, "drafted", body.reason, detail)
                    db.emit(
                        c,
                        "skill.test.failed",
                        "asset_version",
                        version_id,
                        project=row["project_id"],
                    )
                    return version_row(c, version_id)
            add_review(c, version_id, after, body.reason, detail)
            db.emit(
                c,
                row["kind"] + "." + after,
                "asset_version",
                version_id,
                project=row["project_id"],
            )
            return version_row(c, version_id)

        return db.once(c, key, f"assets.review/{version_id}", body, write, True)


class AdoptionInput(Input):
    bot_id: UUID
    reason: Text
    expected_adoption_id: UUID | None = None


class AdoptionRequestView(BaseModel):
    id: UUID
    asset_id: UUID
    version_id: UUID
    bot_id: UUID
    project_id: str
    reason: str
    status: str
    expected_adoption_id: UUID | None
    decision_reason: str | None
    created_at: datetime


class AdoptionView(BaseModel):
    id: UUID
    asset_id: UUID
    version_id: UUID
    bot_id: UUID
    project_id: str
    reason: str
    replaces_id: UUID | None
    adopted_at: datetime
    ended_at: datetime | None


class ImpactSession(BaseModel):
    conversation_id: UUID
    thread_id: UUID | None
    title: str


class VersionImpact(BaseModel):
    count: int
    sessions: list[ImpactSession]


@router.get("/assets/versions/{version_id}/impact", response_model=VersionImpact)
def version_impact(version_id: UUID, bot_id: UUID | None = None):
    with db.transaction() as conn:
        version = version_row(conn, version_id, bot_id=bot_id)
        rows = conn.execute(
            """SELECT s.conversation_id,
               CASE WHEN s.scope_key LIKE 'thread:%%' THEN substring(s.scope_key FROM 8)::uuid END AS thread_id,
               c.title,count(*) OVER () AS count
               FROM agent_sessions s JOIN conversations c ON c.id=s.conversation_id
               JOIN current_bot_memberships b ON b.bot_id=s.bot_id AND b.project_id=s.project_id
               WHERE s.owner_id=%s AND s.project_id=%s AND s.kind='chat'
               AND s.status NOT IN ('closed','archived') AND c.status='open'
               AND (%s::uuid IS NULL OR s.bot_id=%s) AND s.context_snapshot->'skill_version_ids' ? %s
               ORDER BY s.last_activity_at DESC LIMIT 30""",
            (db.OWNER, version["project_id"], bot_id, bot_id, str(version_id)),
        ).fetchall()
    return VersionImpact(
        count=rows[0]["count"] if rows else 0,
        sessions=[ImpactSession(**row) for row in rows],
    )


def assert_visible(c, vid, bot, project):
    if not c.execute(
        "SELECT asset_visible_to(%s,%s,%s) AS allowed", (vid, bot, project)
    ).fetchone()["allowed"]:
        raise HTTPException(403, "没有此发布范围的成员权限")


def check_published(c, row):
    if row["stage"] not in ("published", "released"):
        raise HTTPException(409, "此版本还不能采用或已废弃")
    if row["kind"] != "skill":
        links = c.execute(
            "SELECT evidence_id FROM asset_validation_evidence WHERE version_id=%s",
            (row["version_id"],),
        ).fetchall()
        usable_evidence(c, row["project_id"], [x["evidence_id"] for x in links])


@router.post(
    "/assets/versions/{version_id}/adoptions",
    response_model=AdoptionRequestView,
    status_code=201,
)
def request_adoption(version_id: UUID, body: AdoptionInput, key: Key):
    with db.command() as c:
        row = version_row(c, version_id, bot_id=body.bot_id)
        assert_visible(c, version_id, body.bot_id, row["project_id"])

        def write():
            check_published(c, row)
            inspect_content(body.reason)
            current = c.execute(
                """SELECT id,version_id FROM asset_adoptions WHERE asset_id=%s AND bot_id=%s
                 AND project_id=%s AND ended_at IS NULL""",
                (row["asset_id"], body.bot_id, row["project_id"]),
            ).fetchone()
            if (current and current["id"]) != body.expected_adoption_id or (
                current and current["version_id"] == version_id
            ):
                raise HTTPException(409, "当前采用已变化或已指向该版本")
            pending = c.execute(
                """SELECT * FROM adoption_requests WHERE version_id=%s AND bot_id=%s AND project_id=%s
                   AND expected_adoption_id IS NOT DISTINCT FROM %s AND status='pending'
                   ORDER BY created_at LIMIT 1""",
                (version_id, body.bot_id, row["project_id"], body.expected_adoption_id),
            ).fetchone()
            if pending:
                return pending
            req = c.execute(
                """INSERT INTO adoption_requests(asset_id,version_id,bot_id,project_id,expected_adoption_id,reason)
                  VALUES(%s,%s,%s,%s,%s,%s) RETURNING *""",
                (
                    row["asset_id"],
                    version_id,
                    body.bot_id,
                    row["project_id"],
                    body.expected_adoption_id,
                    body.reason,
                ),
            ).fetchone()
            db.emit(
                c,
                "adoption.requested",
                "adoption_request",
                req["id"],
                project=row["project_id"],
            )
            return req

        return db.once(c, key, f"adoption.request/{version_id}", body, write, True)


class AdoptionDecision(Action):
    decision: Literal["approve", "reject"]


@router.post(
    "/assets/adoption-requests/{request_id}/decide", response_model=AdoptionRequestView
)
def decide_adoption(request_id: UUID, body: AdoptionDecision, key: Key):
    with db.command() as c:
        req = c.execute(
            "SELECT * FROM adoption_requests WHERE id=%s FOR UPDATE", (request_id,)
        ).fetchone()
        if not req:
            raise HTTPException(404, "找不到采用申请")
        db.authorize_project(c, req["project_id"], req["bot_id"])

        def write():
            if req["status"] != "pending":
                raise HTTPException(409, "申请已有决定")
            inspect_content(body.reason)
            if body.decision == "approve":
                row = version_row(c, req["version_id"], bot_id=req["bot_id"])
                assert_visible(c, req["version_id"], req["bot_id"], req["project_id"])
                check_published(c, row)
                previous = c.execute(
                    """SELECT id FROM asset_adoptions WHERE asset_id=%s AND bot_id=%s
                    AND project_id=%s AND ended_at IS NULL FOR UPDATE""",
                    (req["asset_id"], req["bot_id"], req["project_id"]),
                ).fetchone()
                if (previous and previous["id"]) != req["expected_adoption_id"]:
                    raise HTTPException(409, "批准前采用已变化，请重新申请")
                if previous:
                    c.execute(
                        "UPDATE asset_adoptions SET ended_at=now() WHERE id=%s",
                        (previous["id"],),
                    )
                c.execute(
                    """INSERT INTO asset_adoptions(asset_id,version_id,bot_id,project_id,replaces_id,reason)
                          VALUES(%s,%s,%s,%s,%s,%s)""",
                    (
                        req["asset_id"],
                        req["version_id"],
                        req["bot_id"],
                        req["project_id"],
                        req["expected_adoption_id"],
                        body.reason,
                    ),
                )
            status = "approved" if body.decision == "approve" else "rejected"
            db.emit(
                c,
                "adoption." + status,
                "adoption_request",
                request_id,
                project=req["project_id"],
            )
            return c.execute(
                "UPDATE adoption_requests SET status=%s,decision_reason=%s,decided_at=now() WHERE id=%s RETURNING *",
                (status, body.reason, request_id),
            ).fetchone()

        return db.once(c, key, f"adoption.decide/{request_id}", body, write, True)


@router.get("/assets/adoption-requests", response_model=list[AdoptionRequestView])
def list_requests(project_id: Project):
    with db.transaction() as c:
        db.authorize_project(c, project_id)
        return c.execute(
            "SELECT * FROM adoption_requests WHERE project_id=%s ORDER BY created_at DESC",
            (project_id,),
        ).fetchall()


@router.get("/assets/adoptions", response_model=list[AdoptionView])
def list_adoptions(project_id: Project):
    with db.transaction() as c:
        db.authorize_project(c, project_id)
        return c.execute(
            "SELECT * FROM asset_adoptions WHERE project_id=%s ORDER BY adopted_at DESC",
            (project_id,),
        ).fetchall()


@router.post("/assets/adoptions/{adoption_id}/revoke", response_model=AdoptionView)
def revoke_adoption(adoption_id: UUID, body: Action, key: Key):
    with db.command() as c:
        row = core.row(c, "asset_adoptions", adoption_id, lock=True)

        def write():
            inspect_content(body.reason)
            updated = c.execute(
                """UPDATE asset_adoptions SET ended_at=now() WHERE id=%s AND ended_at IS NULL
                   RETURNING *""",
                (adoption_id,),
            ).fetchone()
            if not updated:
                raise HTTPException(409, "采用已结束")
            db.emit(
                c,
                "adoption.revoked",
                "adoption",
                adoption_id,
                project=row["project_id"],
                payload={
                    "bot_id": row["bot_id"],
                    "version_id": row["version_id"],
                    "reason": body.reason,
                },
            )
            return updated

        return db.once(c, key, f"adoption.revoke/{adoption_id}", body, write)


def pins(conn, bot_id, project_id):
    db.authorize_project(conn, project_id, bot_id)
    rows = conn.execute(
        """SELECT a.kind,ad.version_id FROM asset_adoptions ad JOIN org_assets a ON a.id=ad.asset_id
        JOIN LATERAL (SELECT stage FROM asset_reviews WHERE version_id=ad.version_id ORDER BY id DESC LIMIT 1) r ON true
        WHERE ad.bot_id=%s AND ad.project_id=%s AND asset_visible_to(ad.version_id,ad.bot_id,ad.project_id) AND ad.ended_at IS NULL AND r.stage IN ('published','released')
        AND NOT EXISTS (SELECT 1 FROM asset_validation_evidence l JOIN asset_evidence e ON e.id=l.evidence_id
        WHERE l.version_id=ad.version_id AND e.valid_until<=now()) ORDER BY ad.asset_id""",
        (bot_id, project_id),
    ).fetchall()
    return {
        "skill_version_ids": [
            str(r["version_id"]) for r in rows if r["kind"] == "skill"
        ],
        "knowledge_refs": [str(r["version_id"]) for r in rows if r["kind"] != "skill"],
    }


class UsageInput(Input):
    task_id: UUID
    input: dict[Name, JsonValue] = Field(default_factory=dict, max_length=40)


class UsageView(BaseModel):
    id: UUID
    adoption_id: UUID
    task_id: UUID | None = None
    message_id: UUID | None = None
    conversation_id: UUID | None = None
    thread_id: UUID | None = None
    version_id: UUID
    version_number: int
    title: str
    project_id: str
    bot_id: UUID
    outcome: str
    output: dict[str, Any] | None
    duration_ms: int
    created_at: datetime
    agent_invocation_id: UUID | None = None
    agent_status: str | None = None
    agent_received_projection: bool = False


USAGES = """SELECT iv.*,ad.version_id,ad.bot_id,ad.project_id,v.version_number,v.title,
          m.conversation_id,m.thread_id, a.id AS agent_invocation_id,
          COALESCE(a.status, ci.status) AS agent_status,
          COALESCE(a.runtime_input->>'skill_receipt_id'=iv.id::text AND a.dispatched_at IS NOT NULL,false)
              AS agent_received_projection
          FROM asset_invocations iv JOIN asset_adoptions ad ON ad.id=iv.adoption_id
          JOIN asset_versions v ON v.id=ad.version_id
          LEFT JOIN messages m ON m.id=iv.message_id
          LEFT JOIN chat_invocations ci ON ci.user_message_id=iv.message_id AND ci.bot_id=ad.bot_id
          LEFT JOIN LATERAL (
            SELECT i.id, i.status, i.runtime_input, i.dispatched_at
            FROM agent_invocations i JOIN agent_sessions s ON s.id=i.agent_session_id
            WHERE i.user_message_id=iv.message_id AND s.bot_id=ad.bot_id AND s.project_id=ad.project_id
            ORDER BY (i.status='completed') DESC, i.attempt DESC LIMIT 1
          ) a ON true"""


def usage_row(conn, ident):
    row = conn.execute(USAGES + " WHERE iv.id=%s", (ident,)).fetchone()
    if not row:
        raise HTTPException(404, "找不到使用回执")
    db.authorize_project(conn, row["project_id"], row["bot_id"])
    return row


@router.get("/assets/invocations/{invocation_id}", response_model=UsageView)
def usage_receipt(invocation_id: UUID):
    with db.transaction() as conn:
        return usage_row(conn, invocation_id)


def record_use(conn, adoption_id, row, values, *, task_id=None, message_id=None):
    start = monotonic()
    outcome = "success"
    inspect_content(*(f"{name}={value}" for name, value in values.items()))
    if row["kind"] == "skill":
        try:
            output = apply_skill(row["body"], values)
        except ValueError:
            output, outcome = None, "failed"
    elif row["kind"] == "knowledge":
        output = {"summary": row["summary"], "content": row["body"]["content"]}
    else:
        output = {
            "summary": row["summary"],
            "recommended_steps": row["body"]["recommended_steps"],
        }
    invocation = conn.execute(
        """INSERT INTO asset_invocations(adoption_id,task_id,message_id,outcome,output,duration_ms)
           VALUES(%s,%s,%s,%s,%s,%s) RETURNING id""",
        (
            adoption_id,
            task_id,
            message_id,
            outcome,
            Jsonb(output) if output is not None else None,
            int((monotonic() - start) * 1000),
        ),
    ).fetchone()
    db.emit(
        conn,
        "adoption.used",
        "asset_invocation",
        invocation["id"],
        project=row["project_id"],
        correlation=task_id or message_id,
        payload={"version_id": row["version_id"], "outcome": outcome},
    )
    return usage_row(conn, invocation["id"])


def require_chat_skill(conn, adoption_id, bot_id, project_id, session):
    if project_id is None:
        raise HTTPException(422, "Skill 需要项目聊天")
    db.authorize_project(conn, project_id, bot_id)
    adopted = conn.execute(
        """SELECT version_id FROM asset_adoptions WHERE id=%s AND bot_id=%s AND project_id=%s
           AND ended_at IS NULL""",
        (adoption_id, bot_id, project_id),
    ).fetchone()
    if not adopted:
        raise HTTPException(403, "此 Bot 在当前项目没有有效的 Skill 采用")
    version = adopted["version_id"]
    if str(version) not in pins(conn, bot_id, project_id)["skill_version_ids"]:
        raise HTTPException(403, "此 Skill 版本已停用或超出授权范围")
    if session and str(version) not in session["context_snapshot"].get(
        "skill_version_ids", ()
    ):
        raise HTTPException(409, "当前会话未固定此版本，请重置 Agent 上下文")
    return version_row(conn, version, bot_id=bot_id)


class ChatSkill(BaseModel):
    adoption_id: UUID
    version_id: UUID
    version_number: int
    title: str
    input_schema: RecordSchema
    fixed: bool


def chat_choices(conn, bot_id, project_id, session):
    if project_id is None:
        return []
    versions = pins(conn, bot_id, project_id)["skill_version_ids"]
    if not versions:
        return []
    fixed = (
        session["context_snapshot"].get("skill_version_ids", ())
        if session
        else versions
    )
    return [
        ChatSkill(**row, fixed=str(row["version_id"]) in fixed)
        for row in conn.execute(
            """SELECT a.id AS adoption_id, v.id AS version_id,v.version_number,v.title,
                      v.body->'input_schema' AS input_schema
               FROM asset_adoptions a JOIN asset_versions v ON v.id=a.version_id
               WHERE a.bot_id=%s AND a.project_id=%s AND a.ended_at IS NULL AND v.id=ANY(%s::uuid[])
               ORDER BY v.title,v.id""",
            (bot_id, project_id, versions),
        )
    ]


@router.post(
    "/assets/adoptions/{adoption_id}/use", response_model=UsageView, status_code=201
)
def use_asset(adoption_id: UUID, body: UsageInput, key: Key):
    with db.command() as c:
        record = c.execute(
            """SELECT ad.* FROM asset_adoptions ad JOIN tasks t ON t.assignee_bot_id=ad.bot_id
           AND t.project_id=ad.project_id WHERE ad.id=%s AND t.id=%s""",
            (adoption_id, body.task_id),
        ).fetchone()
        if not record:
            raise HTTPException(404, "找不到本任务可使用的采用记录")
        db.authorize_project(c, record["project_id"], record["bot_id"])
        row = version_row(c, record["version_id"])
        assert_visible(c, record["version_id"], record["bot_id"], record["project_id"])

        def write():
            if record["ended_at"]:
                raise HTTPException(409, "采用已变更")
            check_published(c, row)
            return record_use(c, adoption_id, row, body.input, task_id=body.task_id)

        return db.once(c, key, f"adoption.use/{adoption_id}", body, write, True)


class FeedbackInput(Input):
    outcome: Outcome
    notes: Text
    evidence_id: UUID | None = None


class FeedbackView(FeedbackInput):
    id: UUID
    invocation_id: UUID
    created_at: datetime


@router.post(
    "/assets/invocations/{invocation_id}/feedback",
    response_model=FeedbackView,
    status_code=201,
)
def record_feedback(invocation_id: UUID, body: FeedbackInput, key: Key):
    with db.transaction() as c:
        ctx = c.execute(
            """SELECT ad.project_id,ad.bot_id,iv.task_id FROM asset_invocations iv JOIN asset_adoptions ad
                 ON ad.id=iv.adoption_id WHERE iv.id=%s FOR UPDATE OF iv""",
            (invocation_id,),
        ).fetchone()
        if not ctx:
            raise HTTPException(404, "找不到使用记录")
        db.authorize_project(c, ctx["project_id"], ctx["bot_id"])

        def write():
            inspect_content(body.notes)
            if c.execute(
                "SELECT 1 FROM asset_feedback WHERE invocation_id=%s", (invocation_id,)
            ).fetchone():
                raise HTTPException(409, "本次使用已有反馈")
            if body.evidence_id:
                usable_evidence(c, ctx["project_id"], [body.evidence_id])
            fb = c.execute(
                "INSERT INTO asset_feedback(invocation_id,outcome,notes,evidence_id) VALUES(%s,%s,%s,%s) RETURNING *",
                (invocation_id, body.outcome, body.notes, body.evidence_id),
            ).fetchone()
            db.emit(
                c,
                "adoption.feedback.created",
                "feedback",
                fb["id"],
                project=ctx["project_id"],
                correlation=ctx["task_id"],
            )
            return fb

        return db.once(c, key, f"feedback/{invocation_id}", body, write, True)


class ReviewView(BaseModel):
    stage: str
    reason: str
    reviewer: UUID
    detail: dict[str, Any]
    created_at: datetime


class VersionHistory(BaseModel):
    reviews: list[ReviewView]
    evidence: list[EvidenceView]
    adoptions: list[AdoptionView]
    feedback: list[FeedbackView]
    invocations: list[UsageView]


@router.get("/assets/versions/{version_id}/history", response_model=VersionHistory)
def version_history(version_id: UUID):
    with db.transaction() as c:
        version_row(c, version_id)
        return {
            "reviews": c.execute(
                "SELECT * FROM asset_reviews WHERE version_id=%s ORDER BY id",
                (version_id,),
            ).fetchall(),
            "evidence": c.execute(
                """SELECT e.* FROM asset_evidence e JOIN asset_validation_evidence l ON l.evidence_id=e.id
                      WHERE l.version_id=%s ORDER BY e.observed_at""",
                (version_id,),
            ).fetchall(),
            "adoptions": c.execute(
                "SELECT * FROM asset_adoptions WHERE version_id=%s ORDER BY adopted_at",
                (version_id,),
            ).fetchall(),
            "feedback": c.execute(
                """SELECT f.* FROM asset_feedback f JOIN asset_invocations i ON f.invocation_id=i.id
                      JOIN asset_adoptions a ON a.id=i.adoption_id WHERE a.version_id=%s ORDER BY f.created_at""",
                (version_id,),
            ).fetchall(),
            "invocations": c.execute(
                USAGES
                + """ WHERE ad.version_id=%s AND EXISTS (
                    SELECT 1 FROM current_bot_memberships b WHERE b.bot_id=ad.bot_id AND b.project_id=ad.project_id
                ) ORDER BY iv.created_at DESC LIMIT 100""",
                (version_id,),
            ).fetchall(),
        }


class CardRecord(BaseModel):
    kind: EvidenceKind
    project_id: str
    result: Literal["success"]
    evidence_refs: list[UUID]
    validated_at: datetime


class ExperienceCard(BaseModel):
    id: UUID
    version_id: UUID
    version: str
    title: str
    summary: str
    problem_context: str
    observations: list[str]
    evidence_refs: list[UUID]
    root_cause: Cause
    recommended_steps: list[str]
    applicability: list[str]
    limitations: list[str]
    risks: list[str]
    validation_records: list[CardRecord]
    source_refs: list[str]
    contributor_ids: list[UUID]
    maintainer_id: UUID
    related_skill_version_ids: list[UUID]
    scope: Literal["private_bot", "project"]
    scope_id: str
    status: str


@router.get("/knowledge/experience-cards", response_model=list[ExperienceCard])
def experience_cards(project_id: Project):
    with db.transaction() as c:
        db.authorize_project(c, project_id)
        rows = c.execute(
            VERSIONS
            + " WHERE a.kind='experience' AND a.project_id=%s ORDER BY v.created_at DESC",
            (project_id,),
        ).fetchall()
        results = []
        for row in rows:
            evidence = c.execute(
                """SELECT e.id,e.kind,e.project_id,r.created_at FROM asset_validation_evidence l
                 JOIN asset_evidence e ON e.id=l.evidence_id
                 JOIN asset_reviews r ON r.version_id=l.version_id AND r.stage='validated'
                 WHERE l.version_id=%s ORDER BY e.id""",
                (row["version_id"],),
            ).fetchall()
            published = row["stage"] in ("published", "deprecated")
            results.append(
                dict(
                    row["body"],
                    id=row["asset_id"],
                    version_id=row["version_id"],
                    version=str(row["version_number"]),
                    title=row["title"],
                    summary=row["summary"],
                    status=row["stage"],
                    scope="project" if published else "private_bot",
                    scope_id=project_id if published else str(row["author_bot_id"]),
                    contributor_ids=[row["author_bot_id"]],
                    maintainer_id=row["author_bot_id"],
                    evidence_refs=[e["id"] for e in evidence],
                    validation_records=[
                        {
                            "kind": e["kind"],
                            "project_id": project_id,
                            "result": "success",
                            "evidence_refs": [e["id"]],
                            "validated_at": e["created_at"],
                        }
                        for e in evidence
                    ],
                )
            )
        return results
