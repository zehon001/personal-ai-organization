"""Project-scoped read models for Dolphin reports and SDK support."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from apps.api import capabilities
from apps.api.db import OWNER, authorize_project, emit, transaction

from . import responses as response

router = APIRouter(tags=["Dolphin 与 SDK QA"])
Platform = Literal["ios", "android"]
GROUPS = {"RTC 异常", "网络异常", "轮唱流程异常"}


EXTENSION = "dolphin-data"


def projection(raw):
    """Copy only scope, checked counts and category totals. Exclude row-level evidence."""
    app = raw.get("appname")
    if not isinstance(app, str) or not app.strip():
        raise ValueError("missing_appname")
    if raw["platform"] not in ("android", "ios") or not raw.get("app_label"):
        raise ValueError("invalid_scope")
    start, end = [
        datetime.strptime(t, "%Y-%m-%d %H:%M:%S") for t in raw["period"].split(" ~ ")
    ]
    if start > end or raw["validation"]["all_pass"] is not True:
        raise ValueError("invalid_quality_or_window")
    if set(raw["breakdown"]) != GROUPS:
        raise ValueError("unknown_breakdown")
    dist = {k: v["total"] for k, v in raw["breakdown"].items()}
    total = raw["overview"]["event_total"]
    errors = raw["overview"]["error_total"]
    if (
        any(type(n) is not int or n < 0 for n in [*dist.values(), total, errors])
        or sum(dist.values()) != errors
    ):
        raise ValueError("unbalanced")
    expected = f"{errors / total * 100:.2f}%" if total else "—"
    if raw["overview"]["error_rate"] != expected:
        raise ValueError("rate_mismatch")
    return (app, raw["app_label"], raw["platform"], start, end, total, errors, dist)


def import_report(
    conn,
    path: Path,
    mode: Literal["archive", "live"],
    expected_scope=None,
    *,
    project_id,
):
    authorize_project(conn, project_id)
    capabilities.require_enabled(conn, EXTENSION)
    raw = path.read_bytes()
    app, label, platform, start, end, total, errors, dist = projection(json.loads(raw))
    if expected_scope and (app, label, platform, start, end) != expected_scope:
        raise ValueError("source_scope_mismatch")
    digest = hashlib.sha256(raw).hexdigest()
    row = conn.execute(
        """INSERT INTO pilot_reports(project_id,appname,app_label,platform,begin_time,end_time,
      event_total,error_total,distribution,source_digest,source_mode,collected_at)
      VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
      ON CONFLICT(project_id,source_digest) DO NOTHING RETURNING id""",
        (
            project_id,
            app,
            label,
            platform,
            start,
            end,
            total,
            errors,
            Jsonb(dist),
            digest,
            mode,
            datetime.fromtimestamp(path.stat().st_mtime, UTC),
        ),
    ).fetchone()
    if row:
        emit(
            conn,
            "dolphin.report.imported",
            "report",
            row["id"],
            project=project_id,
            payload={"source_mode": mode},
        )
    return bool(row)


@router.get("/extensions/dolphin-data/reports", response_model=list[response.Report])
def reports(
    project_id: str,
    platform: Platform | None = None,
    appname: str | None = None,
    begin: datetime | None = None,
    end: datetime | None = None,
):
    with transaction() as conn:
        authorize_project(conn, project_id)
        capabilities.require_enabled(conn, EXTENSION)
        return filtered_reports(conn, project_id, platform, appname, begin, end)


@router.get(
    "/extensions/dolphin-data/reports/{report_id}", response_model=response.Report
)
def saved_report(report_id: UUID, project_id: str):
    with transaction() as conn:
        authorize_project(conn, project_id)
        capabilities.require_schema(conn, EXTENSION)
        row = conn.execute(
            "SELECT * FROM pilot_reports WHERE id=%s AND project_id=%s",
            (report_id, project_id),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "当前项目没有此来源报表")
        return row


def filtered_reports(
    conn, project_id, platform=None, appname=None, begin=None, end=None, limit=200
):
    if begin and end and (begin.tzinfo != end.tzinfo or begin > end):
        raise HTTPException(422, "请使用相同的来源时区和有效时间范围")
    if (begin and begin.tzinfo) or (end and end.tzinfo):
        raise HTTPException(422, "请按原始时间窗筛选历史报表")
    return conn.execute(
        """SELECT * FROM pilot_reports WHERE project_id=%s
          AND (%s::text IS NULL OR platform=%s) AND (%s::text IS NULL OR appname=%s)
          AND (%s::timestamp IS NULL OR begin_time>=%s) AND (%s::timestamp IS NULL OR end_time<=%s)
          ORDER BY end_time DESC,appname,platform,imported_at DESC LIMIT %s""",
        (
            project_id,
            platform,
            platform,
            appname,
            appname,
            begin,
            begin,
            end,
            end,
            limit,
        ),
    ).fetchall()


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Question(Body):
    project_id: str | None = None
    question: str = Field(min_length=1, max_length=600)
    platform: Platform | None = None
    sdk_version: str = Field(default="", max_length=64)


class Answer(Question):
    project_id: str
    answer: str = Field(min_length=1, max_length=2000)
    source_ref: str = Field(min_length=1, max_length=250)
    valid_until: datetime
    supersedes_id: UUID | None = None


def write_answer(conn, body):
    from .assets import inspect_content

    inspect_content(body.question, body.answer, body.source_ref)
    if not body.valid_until.tzinfo or body.valid_until <= datetime.now(UTC):
        raise HTTPException(422, "请提供未来的带时区复核期限")
    scope = question_scope(conn, body)
    prior = conn.execute(
        """SELECT id,valid_until,revision FROM project_answers
        WHERE project_id=%s AND qa_question_key(question)=%s AND platform=%s AND sdk_version=%s
        ORDER BY confirmed_at DESC,revision DESC LIMIT 1""",
        scope,
    ).fetchone()
    if body.supersedes_id and (not prior or prior["id"] != body.supersedes_id):
        raise HTTPException(409, "确认记录版本已变化")
    if prior and prior["valid_until"] > datetime.now(UTC) and not body.supersedes_id:
        raise HTTPException(409, "请先查询当前确认记录，再提交修订")
    row = conn.execute(
        """INSERT INTO project_answers(project_id,question,platform,sdk_version,answer,source_ref,confirmed_by,valid_until,revision,supersedes_id)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (
            body.project_id,
            body.question,
            body.platform or "",
            body.sdk_version,
            body.answer,
            body.source_ref,
            OWNER,
            body.valid_until,
            prior["revision"] + 1 if prior else 1,
            prior["id"] if prior else None,
        ),
    ).fetchone()
    emit(conn, "qa.record.confirmed", "record", row["id"], project=body.project_id)
    return row


def question_scope(conn, body):
    key = conn.execute(
        "SELECT qa_question_key(%s) AS key", (body.question,)
    ).fetchone()["key"]
    scope = (body.project_id, key, body.platform or "", body.sdk_version)
    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s,76))", (json.dumps(scope),)
    )
    return scope


def lookup(conn, body: Question, *, record_gap=True):
    if not body.project_id:
        return {"status": "needs_input", "answer": "请选择 SDK 项目。"}
    from .assets import inspect_content

    inspect_content(body.question)
    args = question_scope(conn, body)
    hit = conn.execute(
        """SELECT id,answer,source_ref,confirmed_at,valid_until FROM project_answers
        WHERE project_id=%s AND qa_question_key(question)=%s AND platform IN ('',%s) AND sdk_version IN ('',%s)
        AND valid_until>now() AND NOT EXISTS (SELECT 1 FROM project_answers newer WHERE newer.supersedes_id=project_answers.id) ORDER BY (platform<>'')::int+(sdk_version<>'')::int DESC,confirmed_at DESC LIMIT 1""",
        args,
    ).fetchone()
    if hit:
        return {"status": "confirmed", "certainty": "owner_confirmed", **hit}
    if not record_gap:
        return {"status": "unknown", "answer": "该项目范围内暂无匹配的已确认记录。"}
    gap = conn.execute(
        """SELECT id FROM project_questions_gaps WHERE project_id=%s AND qa_question_key(question)=%s
           AND platform=%s AND sdk_version=%s ORDER BY id LIMIT 1""",
        args,
    ).fetchone()
    if gap is None:
        gap = conn.execute(
            "INSERT INTO project_questions_gaps(project_id,question,platform,sdk_version) VALUES(%s,%s,%s,%s) RETURNING id",
            (body.project_id, body.question, body.platform or "", body.sdk_version),
        ).fetchone()
        emit(conn, "qa.gap.created", "gap", gap["id"], project=body.project_id)
    return {
        "status": "unknown",
        "answer": "该项目范围内暂无匹配的已确认记录。已登记知识缺口。",
        "gap_id": gap["id"],
    }


class Investigation(Body):
    project_id: str
    report_id: UUID
    issue: str = Field(min_length=1, max_length=600)


def finding_from_report(conn, body: Investigation):
    r = conn.execute(
        "SELECT * FROM pilot_reports WHERE id=%s AND project_id=%s",
        (body.report_id, body.project_id),
    ).fetchone()
    if not r:
        raise HTTPException(404, "该范围无此报表")
    finding = {
        "issue": body.issue,
        "scope": {
            "project": body.project_id,
            "platform": r["platform"],
            "appname": r["appname"],
            "begin_time": str(r["begin_time"]),
            "end_time": str(r["end_time"]),
        },
        "symptoms": f"窗口内共 {r['event_total']} 次事件、{r['error_total']} 次错误。",
        "evidence_refs": [str(r["id"]), r["source_digest"]],
        "steps": ["核对应用、平台和时间窗口", "核对分类之和与总错误数"],
        "certainty": "unknown",
        "root_cause": None,
        "ruled_out": [],
        "unknowns": ["单个问题与汇总统计之间的因果关系"],
        "recommendation": "补充同一时间窗的脱敏日志和版本信息",
        "repair_needed": "unknown",
        "decision": "need_more_evidence",
    }
    row = conn.execute(
        """INSERT INTO pilot_findings(report_id,project_id,issue,finding) VALUES(%s,%s,%s,%s)
        ON CONFLICT(report_id,issue) DO NOTHING RETURNING id""",
        (body.report_id, body.project_id, body.issue, Jsonb(finding)),
    ).fetchone()
    if row:
        emit(
            conn,
            "investigation.finding.created",
            "finding",
            row["id"],
            project=body.project_id,
        )
    else:
        row = conn.execute(
            "SELECT id FROM pilot_findings WHERE report_id=%s AND project_id=%s AND issue=%s",
            (body.report_id, body.project_id, body.issue),
        ).fetchone()
    return {**row, **finding}
