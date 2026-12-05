"""Assembly for reusable organization services and optional data integrations."""

import re
from datetime import datetime
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field

from apps.api import capabilities as cap
from apps.api import models as m
from apps.api.runtime import digest

from . import documents, pilot, responses


class Empty(m.Input):
    pass


class ReportQuery(m.Input):
    platform: pilot.Platform | None = None
    appname: m.Short | None = None
    begin: datetime | None = None
    end: datetime | None = None
    limit: int = Field(default=20, ge=1, le=200)


class ReportResult(BaseModel):
    reports: list[responses.Report]


class Source(m.Input):
    source_id: UUID | None = None
    source_digest: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")


class DocumentSource(Source):
    source_id: UUID


class Excerpt(cap.Artifact):
    name: Literal["source-excerpt.md"] = "source-excerpt.md"
    source: str = "local_record"


class Investigation(m.Input):
    report_id: UUID
    issue: str = Field(min_length=1, max_length=600)


class Question(m.Input):
    question: str = Field(min_length=1, max_length=600)
    platform: pilot.Platform | None = None
    sdk_version: str = Field(default="", max_length=64)


class Answer(Question):
    answer: str = Field(min_length=1, max_length=2000)
    source_ref: str = Field(min_length=1, max_length=250)
    valid_until: datetime
    supersedes_id: UUID | None = None


class QuestionResult(BaseModel):
    status: str
    answer: str
    id: UUID | None = None
    gap_id: UUID | None = None
    source_ref: str | None = None
    certainty: str | None = None
    confirmed_at: datetime | None = None
    valid_until: datetime | None = None


class ProgressResult(BaseModel):
    tasks: list[dict[str, str]]


class TextInput(m.Input):
    text: m.Text


class TextExcerpt(BaseModel):
    excerpt: str


def report_list(conn, context, body):
    rows = pilot.filtered_reports(
        conn,
        context.project_id,
        body.platform,
        body.appname,
        body.begin,
        body.end,
        body.limit,
    )
    lines = [
        f"{row['appname']} · {row['platform']} · {row['begin_time']} 至 {row['end_time']}。"
        f"共 {row['event_total']} 次事件，{row['error_total']} 次错误。来源 {row['id']}。根因未知。"
        for row in rows
    ]
    return cap.Result(
        status="handled",
        text="\n".join(lines) or "当前项目暂无符合条件的报表。",
        data={"reports": rows},
        evidence=[
            cap.Evidence(
                kind="report", source_ref=str(row["id"]), sha256=row["source_digest"]
            )
            for row in rows
        ],
    )


def scoped_report(conn, project, source_id):
    row = conn.execute(
        """SELECT * FROM pilot_reports WHERE project_id=%s AND (%s::uuid IS NULL OR id=%s)
           ORDER BY end_time DESC,imported_at DESC LIMIT 1""",
        (project, source_id, source_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "当前项目暂无该报表")
    return row


def pin_report(conn, project, body):
    row = scoped_report(conn, project, body.source_id)
    if body.source_digest and body.source_digest != row["source_digest"]:
        raise HTTPException(409, "报表来源版本已变化")
    return Source(source_id=row["id"], source_digest=row["source_digest"])


def report_snapshot(conn, context, body):
    row = scoped_report(conn, context.project_id, body.source_id)
    if body.source_digest and body.source_digest != row["source_digest"]:
        raise ValueError("报表来源校验和变化")
    text = f"# {row['appname']} / {row['platform']}\n\n窗口 {row['begin_time']} 至 {row['end_time']}。事件 {row['event_total']} 次，错误 {row['error_total']} 次。根因未知。"
    excerpt = Excerpt(
        content=text + f"\n\n来源：{row['id']}",
        source_id=row["id"],
        source_digest=row["source_digest"],
    )
    return cap.Result(
        status="handled",
        text=text,
        data=excerpt.model_dump(mode="json"),
        artifact=excerpt,
        evidence=[
            cap.Evidence(
                kind="report", source_ref=str(row["id"]), sha256=row["source_digest"]
            )
        ],
    )


def investigation(conn, context, body):
    row = pilot.finding_from_report(
        conn, pilot.Investigation(project_id=context.project_id, **body.model_dump())
    )
    return cap.Result(
        status="handled",
        text=f"{row['symptoms']} 根因未知。{row['recommendation']}。调查编号 {row['id']}。",
        data=responses.Finding.model_validate(row).model_dump(mode="json"),
        evidence=[
            cap.Evidence(kind="report", source_ref=str(body.report_id)),
            cap.Evidence(kind="finding", source_ref=str(row["id"])),
        ],
    )


def lookup(conn, context, body):
    row = pilot.lookup(
        conn,
        pilot.Question(project_id=context.project_id, **body.model_dump()),
        record_gap=context.actor != "evaluation",
    )
    evidence = []
    suffix = ""
    if row.get("id"):
        evidence.append(
            cap.Evidence(kind="confirmed_answer", source_ref=str(row["id"]))
        )
        suffix = f" 来源：{row['source_ref']}。"
    if row.get("gap_id"):
        evidence.append(
            cap.Evidence(kind="knowledge_gap", source_ref=str(row["gap_id"]))
        )
        suffix = f" 缺口编号：{row['gap_id']}。"
    return cap.Result(
        status="handled",
        text=row["answer"] + suffix,
        data=QuestionResult.model_validate(row).model_dump(mode="json"),
        evidence=evidence,
    )


def confirm_answer(conn, context, body):
    row = pilot.write_answer(
        conn, pilot.Answer(project_id=context.project_id, **body.model_dump())
    )
    return cap.Result(
        status="handled",
        text="已保存项目确认记录。",
        data=row,
        evidence=[cap.Evidence(kind="confirmed_answer", source_ref=str(row["id"]))],
    )


def scoped_document(conn, project, source_id):
    row = conn.execute(
        "SELECT * FROM reading_documents WHERE id=%s AND project_id=%s AND owner_id=%s",
        (source_id, project, cap.db.OWNER),
    ).fetchone()
    if not row:
        raise HTTPException(404, "当前项目暂无该文档版本")
    return row


def pin_document(conn, project, body):
    row = scoped_document(conn, project, body.source_id)
    if body.source_digest and body.source_digest != row["checksum"]:
        raise HTTPException(409, "文档来源版本已变化")
    return DocumentSource(source_id=row["id"], source_digest=row["checksum"])


def document_excerpt(conn, context, body):
    row = scoped_document(conn, context.project_id, body.source_id)
    if (
        digest(row["body"]) != row["checksum"]
        or body.source_digest
        and body.source_digest != row["checksum"]
    ):
        raise ValueError("文档源校验和变化")
    text = f"# {row['title']}\n\n" + documents.excerpt(row["body"])
    output = Excerpt(
        content=text + f"\n\n来源：{row['id']}",
        source_id=row["id"],
        source_digest=row["checksum"],
    )
    return cap.Result(
        status="handled",
        text=text,
        data=output.model_dump(mode="json"),
        artifact=output,
        evidence=[
            cap.Evidence(
                kind="document", source_ref=str(row["id"]), sha256=row["checksum"]
            )
        ],
    )


def text_excerpt(conn, context, body):
    text = documents.excerpt(body.text)
    return cap.Result(status="handled", text=text, data={"excerpt": text})


def progress(conn, context, body):
    rows = conn.execute(
        "SELECT title,status FROM tasks WHERE project_id=%s ORDER BY updated_at DESC LIMIT 8",
        (context.project_id,),
    ).fetchall()
    return cap.Result(
        status="handled",
        data={"tasks": rows},
        text="\n".join(f"• {row['title']} · {row['status']}" for row in rows)
        or "当前项目暂无任务。",
    )


def match_investigation(text):
    match = re.match(r"^(?:排查|调查)[ :：]+([0-9a-fA-F-]{36})\s+(.+)$", text.strip())
    return {"report_id": match[1], "issue": match[2]} if match else None


def match_question(text):
    match = re.match(r"^(?:qa|客服)[ :：]+(.+)$", text.strip(), re.IGNORECASE)
    return (
        {"question": (match[1] if match else text.strip())}
        if match or "sdk" in text.casefold()
        else None
    )


def install_dolphin_schema(conn):
    conn.execute((Path(__file__).with_name("schema") / "dolphin-data.sql").read_text())


def assemble():
    cap.EXTENSIONS[pilot.EXTENSION] = cap.Extension(
        "Dolphin 数据接入", 1, install_dolphin_schema
    )
    for spec in (
        cap.Capability(
            "dolphin.reports.latest",
            "查询报表",
            1,
            ReportQuery,
            ReportResult,
            report_list,
            extension=pilot.EXTENSION,
            ui_key="reports",
            tool_id="reports.read",
            evidence_kinds=("report",),
            owner_action=True,
            match=lambda text: {} if text.strip() in ("最近报表", "最新报表") else None,
        ),
        cap.Capability(
            "dolphin.reports.snapshot",
            "报表摘录",
            1,
            Source,
            Excerpt,
            report_snapshot,
            extension=pilot.EXTENSION,
            tool_id="reports.snapshot",
            evidence_kinds=("report",),
            owner_action=True,
            purposes=("owner", "chat", "task", "tool", "automation", "evaluation"),
            source_events=("dolphin.report.imported",),
            event_input="source_id",
            pin=pin_report,
        ),
        cap.Capability(
            "dolphin.investigations.from_report",
            "按报表调查",
            1,
            Investigation,
            responses.Finding,
            investigation,
            extension=pilot.EXTENSION,
            ui_key="investigation",
            tool_id="reports.investigate",
            evidence_kinds=("report", "finding"),
            owner_action=True,
            match=match_investigation,
        ),
        cap.Capability(
            "project.qa.lookup",
            "项目问答",
            1,
            Question,
            QuestionResult,
            lookup,
            ui_key="questions",
            tool_id="knowledge.lookup",
            evidence_kinds=("confirmed_answer", "knowledge_gap"),
            owner_action=True,
            match=match_question,
            default_text_field="question",
            purposes=("owner", "chat", "task", "tool", "evaluation"),
        ),
        cap.Capability(
            "project.qa.confirm",
            "确认项目问答",
            1,
            Answer,
            responses.RecordID,
            confirm_answer,
            purposes=("owner",),
            evidence_kinds=("confirmed_answer",),
            owner_action=True,
            ui_key="questions",
        ),
        cap.Capability(
            "document.excerpt",
            "文档摘录",
            1,
            DocumentSource,
            Excerpt,
            document_excerpt,
            ui_key="documents",
            tool_id="documents.excerpt",
            evidence_kinds=("document",),
            owner_action=True,
            purposes=("owner", "chat", "task", "tool", "automation", "evaluation"),
            source_events=("document.saved",),
            event_input="source_id",
            pin=pin_document,
        ),
        cap.Capability(
            "document.text_excerpt",
            "文本摘录",
            1,
            TextInput,
            TextExcerpt,
            text_excerpt,
            owner_action=True,
            purposes=("owner", "chat", "task", "evaluation"),
        ),
        cap.Capability(
            "project.progress",
            "项目任务进度",
            1,
            Empty,
            ProgressResult,
            progress,
            tool_id="projects.progress",
            owner_action=True,
            match=lambda text: (
                {}
                if any(word in text for word in ("任务进度", "待办", "任务状态"))
                else None
            ),
        ),
    ):
        cap.register(spec)
