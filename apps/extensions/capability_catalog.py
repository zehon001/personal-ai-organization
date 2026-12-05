"""Assembly for reusable organization services and optional data integrations."""

from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field

from apps.api import capabilities as cap
from apps.api import models as m
from apps.api.runtime import digest

from . import documents, project_qa


class Empty(m.Input):
    pass


class Source(m.Input):
    source_id: UUID | None = None
    source_digest: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")


class DocumentSource(Source):
    source_id: UUID


class Excerpt(cap.Artifact):
    name: Literal["source-excerpt.md"] = "source-excerpt.md"
    source: str = "local_record"


class ProgressResult(BaseModel):
    tasks: list[dict[str, str]]


class TextInput(m.Input):
    text: m.Text


class TextExcerpt(BaseModel):
    excerpt: str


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


def assemble():
    for spec in (
        cap.Capability(
            "project.qa.lookup",
            "项目问答",
            1,
            project_qa.Question,
            project_qa.QuestionResult,
            project_qa.lookup,
            ui_key="questions",
            tool_id="knowledge.lookup",
            evidence_kinds=("confirmed_answer", "knowledge_gap"),
            owner_action=True,
            match=project_qa.match_question,
            default_text_field="question",
            purposes=("owner", "chat", "task", "tool", "evaluation"),
        ),
        cap.Capability(
            "project.qa.confirm",
            "确认项目问答",
            1,
            project_qa.Answer,
            project_qa.RecordID,
            project_qa.confirm_answer,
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
