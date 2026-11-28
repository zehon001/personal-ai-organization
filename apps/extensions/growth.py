"""Independent, owner-labeled evaluation cases. Run evidence and candidates are retained separately."""

import json
from datetime import datetime
from pathlib import Path
from time import monotonic
from typing import Annotated, Any, Literal
from uuid import UUID, uuid5

from fastapi import APIRouter, Header, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from apps.api import core, db
from apps.api import models as m
from apps.api.runtime import digest

from .assets import apply_skill, inspect_content, version_row
from .automation import excerpt
from .pilot import Question, lookup

router = APIRouter(tags=["成长评估"])
Suite = Literal["sdk_qa", "document_excerpt", "skill_regression"]
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=160)]


def migrate(c):
    if not c.execute("SELECT 1 FROM pao_migrations WHERE version=6").fetchone():
        c.execute(Path(__file__).with_name("growth.sql").read_text())
        c.execute("INSERT INTO pao_migrations(version) VALUES(6)")
    if not c.execute("SELECT 1 FROM pao_migrations WHERE version=61").fetchone():
        c.execute(Path(__file__).with_name("growth_followup.sql").read_text())
        c.execute("INSERT INTO pao_migrations(version) VALUES(61)")


class Case(m.Input):
    asset_id: UUID | None = None
    project_id: m.Project
    bot_id: UUID
    suite: Suite
    name: m.Short
    input: dict[str, JsonValue] = Field(max_length=40)
    expected: dict[str, JsonValue] = Field(max_length=40)
    source_ref: m.Short

    @model_validator(mode="after")
    def external_expectation(self):
        if self.suite == "sdk_qa":
            if (
                set(self.input) != {"question"}
                or not isinstance(self.input["question"], str)
                or not (1 <= len(self.input["question"]) <= 600)
            ):
                raise ValueError("QA 样本需指定一个有效问题")
            if set(self.expected) - {
                "status",
                "answer",
                "source_ref",
            } or self.expected.get("status") not in ("confirmed", "unknown"):
                raise ValueError("请提供独立的 confirmed/unknown 预期")
            if self.expected["status"] == "confirmed" and not (
                self.expected.get("answer") and self.expected.get("source_ref")
            ):
                raise ValueError("已确认样本需有参考答案和独立证据引用")
        elif self.suite == "document_excerpt":
            if (
                set(self.input) != {"text"}
                or not isinstance(self.input["text"], str)
                or not self.input["text"].strip()
            ):
                raise ValueError("文档样本缺少正文")
            if set(self.expected) != {"excerpt"} or not isinstance(
                self.expected["excerpt"], str
            ):
                raise ValueError("请提供独立标注的摘录")
        elif set(self.expected) != {"output"} or not (
            self.expected["output"] is None or isinstance(self.expected["output"], dict)
        ):
            raise ValueError("Skill 样本需提供预期输出，预期拒绝时 output 为 null")
        if len(json.dumps([self.input, self.expected], ensure_ascii=False)) > 20000:
            raise ValueError("样本超过 20000 字符")
        return self


class CaseView(Case):
    model_config = ConfigDict(extra="ignore")
    id: UUID
    created_at: datetime


class Eval(m.Input):
    project_id: m.Project
    bot_id: UUID
    suite: Suite
    skill_version_id: UUID | None = None


class EvalSummary(BaseModel):
    id: UUID
    project_id: str
    bot_id: UUID
    suite: Suite
    profile_version_id: UUID
    skill_version_id: UUID | None
    signature: str
    sample_count: int
    pass_count: int
    created_at: datetime


class CaseResult(BaseModel):
    case_id: UUID
    name: str
    source_ref: str
    expected: dict[str, Any]
    actual: dict[str, Any]
    passed: bool
    evidence_match: bool
    duration_ms: int


class EvalDetail(EvalSummary):
    results: list[CaseResult]


class Reflection(BaseModel):
    id: UUID
    project_id: str
    bot_id: UUID
    task_id: UUID | None
    run_id: UUID | None
    stage: str
    summary: str
    expected_actual: str
    limits: str
    evidence_refs: list[str]
    created_at: datetime


def check_suite(c, project, bot, suite):
    db.authorize_project(c, project, bot)
    if suite == "document_excerpt" and (
        project != "documents" or bot != uuid5(db.OWNER, "personal-assistant")
    ):
        raise HTTPException(403, "该成员没有文档评估范围")
    if suite == "sdk_qa" and bot != uuid5(db.OWNER, "sdk-qa"):
        raise HTTPException(403, "该评估套件需要 SDK 客服角色")


@router.post("/evaluation/cases", status_code=201, response_model=CaseView)
def add_case(body: Case, key: Key):
    with db.transaction() as c:
        check_suite(c, body.project_id, body.bot_id, body.suite)

        def add():
            inspect_content(body.name, body.input, body.expected, body.source_ref)
            if body.suite == "skill_regression":
                if not body.asset_id:
                    raise HTTPException(422, "Skill 的独立样本需要绑定稳定资产")
                asset = core.row(c, "org_assets", body.asset_id, lock=True)
                if asset["project_id"] != body.project_id or asset["kind"] != "skill":
                    raise HTTPException(403, "该资产不在评估范围")
            elif body.asset_id:
                raise HTTPException(422, "该套件不使用 Skill 资产")
            # Repeated labels of the same input cannot inflate a trend's sample count.
            signature = json.dumps(
                [
                    str(body.bot_id),
                    body.project_id,
                    body.suite,
                    str(body.asset_id),
                    body.input,
                ],
                sort_keys=True,
                ensure_ascii=False,
            )
            c.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 72))", (signature,)
            )
            previous = c.execute(
                """SELECT id FROM evaluation_cases WHERE project_id=%s AND bot_id=%s AND suite=%s
                                  AND asset_id IS NOT DISTINCT FROM %s AND input=%s""",
                (
                    body.project_id,
                    body.bot_id,
                    body.suite,
                    body.asset_id,
                    Jsonb(body.input),
                ),
            ).fetchone()
            if previous:
                raise HTTPException(409, "该套件已登记相同输入")
            return c.execute(
                """INSERT INTO evaluation_cases(domain,project_id,bot_id,suite,name,input,expected,source_ref,created_by,asset_id)
                                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                (
                    "documents" if body.project_id == "documents" else "engineering",
                    body.project_id,
                    body.bot_id,
                    body.suite,
                    body.name,
                    Jsonb(body.input),
                    Jsonb(body.expected),
                    body.source_ref,
                    db.OWNER,
                    body.asset_id,
                ),
            ).fetchone()

        return db.once(c, key, "evaluation.case", body, add)


@router.get("/evaluation/cases", response_model=list[CaseView])
def cases(project_id: m.Project):
    with db.transaction() as c:
        db.authorize_project(c, project_id)
        return c.execute(
            "SELECT * FROM evaluation_cases WHERE project_id=%s ORDER BY created_at DESC",
            (project_id,),
        ).fetchall()


def actual(c, case, skill):
    params = case["input"]
    if case["suite"] == "document_excerpt":
        return {"excerpt": excerpt(params["text"])}
    if case["suite"] == "sdk_qa":
        # A missed lookup creates a gap in normal operation. Roll back that side effect for evaluation.
        with c.transaction(force_rollback=True):
            answer = lookup(
                c, Question(project_id=case["project_id"], question=params["question"])
            )
        return {key: answer.get(key) for key in case["expected"]}
    try:
        return {"output": apply_skill(skill, params)}
    except ValueError:
        return {"output": None}


def detail(c, record):
    rows = c.execute(
        """SELECT r.*,v.name,v.source_ref,v.expected FROM evaluation_results r JOIN evaluation_cases v ON v.id=r.case_id
                      WHERE run_id=%s ORDER BY passed,v.created_at,v.id""",
        (record["id"],),
    ).fetchall()
    return {**record, "results": rows}


@router.post("/evaluation/runs", status_code=201, response_model=EvalDetail)
def run_suite(body: Eval, key: Key):
    with db.transaction() as c:
        check_suite(c, body.project_id, body.bot_id, body.suite)
        bot = core.active_bot(c, body.bot_id, body.project_id)

        def evaluate():
            skill = None
            if body.suite == "skill_regression":
                if not body.skill_version_id:
                    raise HTTPException(422, "请选择确切的 Skill 版本")
                version = version_row(c, body.skill_version_id)
                if (
                    version["kind"] != "skill"
                    or version["project_id"] != body.project_id
                ):
                    raise HTTPException(403, "Skill 不在评估项目范围")
                skill = version["body"]
            elif body.skill_version_id:
                raise HTTPException(422, "此套件不使用 Skill 版本")
            rows = c.execute(
                """SELECT * FROM evaluation_cases WHERE suite=%s AND bot_id=%s AND project_id=%s AND asset_id IS NOT DISTINCT FROM %s ORDER BY id LIMIT 201""",
                (
                    body.suite,
                    body.bot_id,
                    body.project_id,
                    version["asset_id"] if skill else None,
                ),
            ).fetchall()
            if not rows or len(rows) > 200:
                raise HTTPException(409, "套件需要 1 至 200 个独立标注样本")
            values = []
            for case in rows:
                start = monotonic()
                result = actual(c, case, skill)
                match = result == case["expected"]
                source_match = (
                    result.get("source_ref") == case["expected"].get("source_ref")
                    if "source_ref" in case["expected"]
                    else bool(case["source_ref"])
                )
                values.append(
                    (
                        case["id"],
                        match,
                        Jsonb(result),
                        int((monotonic() - start) * 1000),
                        source_match,
                    )
                )
            record = c.execute(
                """INSERT INTO evaluation_runs(project_id,bot_id,suite,skill_version_id,profile_version_id,signature,sample_count,pass_count)
                                VALUES(%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                (
                    body.project_id,
                    body.bot_id,
                    body.suite,
                    body.skill_version_id,
                    bot["current_profile_version_id"],
                    digest(",".join(str(x["id"]) for x in rows)),
                    len(rows),
                    sum(x[1] for x in values),
                ),
            ).fetchone()
            for v in values:
                c.execute(
                    "INSERT INTO evaluation_results(run_id,case_id,passed,actual,duration_ms,evidence_match) VALUES(%s,%s,%s,%s,%s,%s)",
                    (record["id"], *v),
                )
            failing = [str(v[0]) for v in values if not v[1]]
            c.execute(
                """INSERT INTO reflections(project_id,bot_id,run_id,trigger_key,summary,expected_actual,limits,evidence_refs)
                         VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    body.project_id,
                    body.bot_id,
                    record["id"],
                    "evaluation:" + str(record["id"]),
                    "复核失败样本" if failing else "复核本次套件覆盖范围",
                    f"{len(values)} 个独立标注样本中 {len(failing)} 个与预期不符",
                    "样本集与固定版本限定本次结论，推广前需要所有者验证。",
                    Jsonb(failing or [str(x[0]) for x in values]),
                ),
            )
            db.emit(
                c,
                "evaluation.completed",
                "evaluation",
                record["id"],
                project=body.project_id,
                payload={"sample_count": len(values), "failures": len(failing)},
            )
            return detail(c, record)

        return db.once(c, key, "evaluation.run", body, evaluate)


@router.get("/evaluation/runs", response_model=list[EvalSummary])
def history(project_id: m.Project):
    with db.transaction() as c:
        db.authorize_project(c, project_id)
        return c.execute(
            "SELECT * FROM evaluation_runs WHERE project_id=%s ORDER BY created_at DESC LIMIT 100",
            (project_id,),
        ).fetchall()


@router.get("/evaluation/runs/{run_id}", response_model=EvalDetail)
def result(run_id: UUID):
    with db.transaction() as c:
        return detail(c, core.row(c, "evaluation_runs", run_id))


@router.get("/growth/reflections", response_model=list[Reflection])
def reflections(project_id: m.Project):
    with db.transaction() as c:
        db.authorize_project(c, project_id)
        return c.execute(
            """SELECT id,project_id,bot_id,task_id,run_id,stage,summary,expected_actual,limits,evidence_refs,created_at FROM reflections WHERE project_id=%s
               UNION ALL SELECT id,project_id,bot_id,NULL::uuid,NULL::uuid,'candidate',summary,expected_actual,limits,evidence_refs,created_at
               FROM reflection_reviews WHERE project_id=%s ORDER BY created_at DESC LIMIT 100""",
            (project_id, project_id),
        ).fetchall()


def reflect_task(c, task, run, status, reason):
    if not run:
        return
    ids = [
        str(x["id"])
        for x in c.execute("SELECT id FROM artifacts WHERE run_id=%s", (run["id"],))
    ]
    c.execute(
        """INSERT INTO reflections(project_id,bot_id,task_id,trigger_key,summary,expected_actual,limits,evidence_refs)
                 VALUES(%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(trigger_key) DO NOTHING""",
        (
            task["project_id"],
            task["assignee_bot_id"],
            task["id"],
            "task_run:" + str(run["id"]),
            "任务运行复盘候选",
            reason or f"已按运行输出契约交付 {len(ids)} 个产物",
            "此记录只反映当前运行，业务结论与专业能力需独立评估。",
            Jsonb([str(run["id"]), *ids]),
        ),
    )


def check_release_regression(c, version):
    """Require passing fixed-version runs for every independently labeled suite for this asset."""
    suites = c.execute(
        """SELECT bot_id,array_agg(id ORDER BY id) AS ids FROM evaluation_cases
                        WHERE asset_id=%s AND project_id=%s GROUP BY bot_id""",
        (version["asset_id"], version["project_id"]),
    ).fetchall()
    for suite in suites:
        signature = digest(",".join(str(x) for x in suite["ids"]))
        latest = c.execute(
            """SELECT sample_count,pass_count FROM evaluation_runs WHERE suite='skill_regression' AND bot_id=%s
                            AND project_id=%s AND skill_version_id=%s AND signature=%s ORDER BY created_at DESC LIMIT 1""",
            (suite["bot_id"], version["project_id"], version["version_id"], signature),
        ).fetchone()
        if not latest or latest["pass_count"] != len(suite["ids"]):
            raise HTTPException(409, "此版本仍需通过该资产全部独立回归样本")


def tick(c):
    clock = c.execute(
        "SELECT * FROM reflection_schedule WHERE id FOR UPDATE"
    ).fetchone()
    events = c.execute(
        """SELECT e.* FROM event_outbox e JOIN current_owner_projects p USING(project_id)
                        WHERE p.owner_id=%s AND e.cursor>%s AND e.event_type IN ('change.rejected','change.denied','skill.test.failed','task.unknown_outcome')
                        ORDER BY e.cursor LIMIT 40""",
        (db.OWNER, clock["event_cursor"]),
    ).fetchall()
    for event in events:
        c.execute(
            """INSERT INTO reflection_reviews(project_id,bot_id,trigger_key,summary,expected_actual,limits,evidence_refs)
                     VALUES(%s,%s,%s,'重大事件复核候选',%s,'核对原事件与资源，需 Owner 复核后才能提炼共享知识。',%s)
                     ON CONFLICT(trigger_key) DO NOTHING""",
            (
                event["project_id"],
                uuid5(db.OWNER, "personal-assistant"),
                "event:" + str(event["event_id"]),
                event["event_type"],
                Jsonb([str(event["event_id"]), str(event["aggregate_id"])]),
            ),
        )
        c.execute(
            "UPDATE reflection_schedule SET event_cursor=%s WHERE id",
            (event["cursor"],),
        )
    due = c.execute(
        "SELECT now()>=consolidate_after AS due FROM reflection_schedule WHERE id"
    ).fetchone()["due"]
    if due:
        # A missed day is caught up on restart. Keep links to all source candidates.
        c.execute(
            """WITH daily AS (
              SELECT r.project_id,r.bot_id,(r.created_at AT TIME ZONE 'UTC')::date AS day,
                     count(*) AS n,jsonb_agg(r.id ORDER BY r.created_at) AS refs
              FROM reflections r JOIN current_owner_projects p USING(project_id)
              WHERE p.owner_id=%s AND (r.created_at AT TIME ZONE 'UTC')::date<(now() AT TIME ZONE 'UTC')::date
              GROUP BY r.project_id,r.bot_id,day)
            INSERT INTO reflection_reviews(project_id,bot_id,trigger_key,summary,expected_actual,limits,evidence_refs)
            SELECT project_id,bot_id,'daily:'||project_id||':'||bot_id||':'||day,'每日复盘整理候选',
            day||' UTC 共 '||n||' 条运行或评估反思待核对','汇总仅记录当日候选及其来源。',refs FROM daily
            ON CONFLICT(trigger_key) DO NOTHING""",
            (db.OWNER,),
        )
        c.execute(
            "UPDATE reflection_schedule SET consolidate_after=now()+interval '1 hour' WHERE id"
        )
    return bool(events)
