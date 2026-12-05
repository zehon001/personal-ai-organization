"""Project-scoped confirmed answers and knowledge gaps."""

import json
import re
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from apps.api import capabilities as cap
from apps.api import models as m
from apps.api.db import OWNER, emit

from .assets import inspect_content


class RecordID(BaseModel):
    id: UUID


class Question(m.Input):
    # Serialize v1 requests under their original key for approval and retry digests.
    model_config = ConfigDict(serialize_by_alias=True)

    question: str = Field(min_length=1, max_length=600)
    platform: Literal["ios", "android"] | None = None
    target_version: str = Field(
        default="",
        max_length=64,
        validation_alias=AliasChoices("sdk_version", "target_version"),
        serialization_alias="sdk_version",
    )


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


def write_answer(conn, project, body):
    inspect_content(body.question, body.answer, body.source_ref)
    if not body.valid_until.tzinfo or body.valid_until <= datetime.now(UTC):
        raise HTTPException(422, "请提供未来的带时区复核期限")
    scope = question_scope(conn, project, body)
    prior = conn.execute(
        """SELECT id,valid_until,revision FROM project_answers
        WHERE project_id=%s AND project_question_key(question)=%s AND platform=%s AND target_version=%s
        ORDER BY confirmed_at DESC,revision DESC LIMIT 1""",
        scope,
    ).fetchone()
    if body.supersedes_id and (not prior or prior["id"] != body.supersedes_id):
        raise HTTPException(409, "确认记录版本已变化")
    if prior and prior["valid_until"] > datetime.now(UTC) and not body.supersedes_id:
        raise HTTPException(409, "请先查询当前确认记录，再提交修订")
    row = conn.execute(
        """INSERT INTO project_answers(project_id,question,platform,target_version,answer,source_ref,confirmed_by,valid_until,revision,supersedes_id)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (
            project,
            body.question,
            body.platform or "",
            body.target_version,
            body.answer,
            body.source_ref,
            OWNER,
            body.valid_until,
            prior["revision"] + 1 if prior else 1,
            prior["id"] if prior else None,
        ),
    ).fetchone()
    emit(conn, "qa.record.confirmed", "record", row["id"], project=project)
    return row


def question_scope(conn, project, body):
    key = conn.execute(
        "SELECT project_question_key(%s) AS key", (body.question,)
    ).fetchone()["key"]
    scope = (project, key, body.platform or "", body.target_version)
    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s,76))", (json.dumps(scope),)
    )
    return scope


def lookup_record(conn, project, body, *, record_gap):
    inspect_content(body.question)
    args = question_scope(conn, project, body)
    hit = conn.execute(
        """SELECT id,answer,source_ref,confirmed_at,valid_until FROM project_answers
        WHERE project_id=%s AND project_question_key(question)=%s AND platform IN ('',%s) AND target_version IN ('',%s)
        AND valid_until>now() AND NOT EXISTS (SELECT 1 FROM project_answers newer WHERE newer.supersedes_id=project_answers.id) ORDER BY (platform<>'')::int+(target_version<>'')::int DESC,confirmed_at DESC LIMIT 1""",
        args,
    ).fetchone()
    if hit:
        return {"status": "confirmed", "certainty": "owner_confirmed", **hit}
    if not record_gap:
        return {"status": "unknown", "answer": "该项目范围内暂无匹配的已确认记录。"}
    gap = conn.execute(
        """SELECT id FROM project_questions_gaps WHERE project_id=%s AND project_question_key(question)=%s
           AND platform=%s AND target_version=%s ORDER BY id LIMIT 1""",
        args,
    ).fetchone()
    if gap is None:
        gap = conn.execute(
            "INSERT INTO project_questions_gaps(project_id,question,platform,target_version) VALUES(%s,%s,%s,%s) RETURNING id",
            (project, body.question, body.platform or "", body.target_version),
        ).fetchone()
        emit(conn, "qa.gap.created", "gap", gap["id"], project=project)
    return {
        "status": "unknown",
        "answer": "该项目范围内暂无匹配的已确认记录。已登记知识缺口。",
        "gap_id": gap["id"],
    }


def lookup(conn, context, body):
    row = lookup_record(
        conn, context.project_id, body, record_gap=context.actor != "evaluation"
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
    row = write_answer(conn, context.project_id, body)
    return cap.Result(
        status="handled",
        text="已保存项目确认记录。",
        data=row,
        evidence=[cap.Evidence(kind="confirmed_answer", source_ref=str(row["id"]))],
    )


def match_question(text):
    match = re.match(r"^(?:qa|问答|客服)[ :：]+(.+)$", text.strip(), re.IGNORECASE)
    return {"question": match[1]} if match else None
