"""Tool-free, local text generation with immutable profile binding and resumable message updates."""

import json
import time
from uuid import UUID

import httpx
from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from apps.api import db

from .assets import inspect_content

router = APIRouter(tags=["本机模型"])
MODEL = "Qwen2.5-0.5B-Instruct-Q4_K_M"
MODEL_HASH = "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"


def available(c):
    return bool(
        c.execute(
            "SELECT 1 FROM text_runtime_health WHERE model=%s AND last_seen>now()-interval '90 seconds'",
            (MODEL,),
        ).fetchone()
    )


def pending(c, text):
    if not available(c):
        return None
    inspect_content(text)
    if len(text) > 4000:
        return {
            "text": "请将单次自由讨论的输入缩短至 4000 字以内。",
            "source": "system",
        }
    return {
        "text": "等待本机模型…",
        "source": "local_model",
        "model": MODEL,
        "generation_state": "queued",
    }


def enqueue(c, bot, owner_message, reply):
    c.execute(
        "INSERT INTO text_jobs(message_id,user_message_id,profile_version_id,model) VALUES(%s,%s,%s,%s)",
        (reply["id"], owner_message["id"], bot["current_profile_version_id"], MODEL),
    )


class RuntimeInfo(BaseModel):
    model: str
    available: bool
    max_output_tokens: int
    tool_access: bool


@router.get("/runtime/local-text", response_model=RuntimeInfo)
def status():
    with db.transaction() as c:
        return {
            "model": MODEL,
            "available": available(c),
            "max_output_tokens": 240,
            "tool_access": False,
        }


def write_message(c, job, state, text, tokens=0):
    c.execute(
        """UPDATE text_jobs SET status=%s,generated_tokens=%s,
        completed_at=CASE WHEN %s IN ('completed','failed','cancelled') THEN now() ELSE NULL END WHERE message_id=%s""",
        (state, tokens, state, job["message_id"]),
    )
    content = {
        "text": text,
        "source": "local_model",
        "model": job["model"],
        "generation_state": state,
        "profile_version_id": str(job["profile_version_id"]),
        "candidate": True,
    }
    msg = c.execute(
        "UPDATE messages SET content=%s WHERE id=%s RETURNING conversation_id,sequence",
        (Jsonb(content), job["message_id"]),
    ).fetchone()
    db.emit(
        c,
        "message.updated",
        "conversation",
        msg["conversation_id"],
        actor="local_model",
        project=job["project_id"],
        payload={
            "message_id": job["message_id"],
            "sequence": msg["sequence"],
            "generation_state": state,
        },
    )


JOB_SELECT = """SELECT j.*,v.id AS conversation_id,v.owner_id,v.bot_id,v.project_id,m.sequence,b.lifecycle
 FROM text_jobs j JOIN messages m ON m.id=j.message_id JOIN conversations v ON v.id=m.conversation_id
 JOIN bots b ON b.id=v.bot_id"""


def authorized(c, job):
    if job["owner_id"] != db.OWNER or job["lifecycle"] != "active":
        raise HTTPException(403, "会话授权或成员状态已变化")
    db.authorize_project(c, job["project_id"], job["bot_id"])


class StopResult(BaseModel):
    status: str


@router.post("/messages/{message_id}/stop", response_model=StopResult)
def stop(message_id: UUID):
    with db.transaction() as c:
        job = c.execute(
            JOB_SELECT + " WHERE j.message_id=%s FOR UPDATE OF j", (message_id,)
        ).fetchone()
        if not job:
            raise HTTPException(404, "无此生成任务")
        authorized(c, job)
        if job["status"] in ("generating", "queued"):
            write_message(c, job, "cancelled", "已停止生成。", job["generated_tokens"])
            return {"status": "cancelled"}
        return {"status": job["status"]}


def claim():
    with db.transaction() as c:
        job = c.execute(
            JOB_SELECT
            + " WHERE j.status='queued' ORDER BY j.created_at LIMIT 1 FOR UPDATE OF j SKIP LOCKED"
        ).fetchone()
        if not job:
            return None
        try:
            authorized(c, job)
        except HTTPException:
            write_message(c, job, "failed", "会话范围已变化，生成已停止。")
            return None
        profile = c.execute(
            "SELECT profile FROM bot_profile_versions WHERE id=%s AND bot_id=%s",
            (job["profile_version_id"], job["bot_id"]),
        ).fetchone()["profile"]
        context = [
            {
                "role": "system",
                "content": "你是本机个人 AI 助手。使用中文回答。你只能生成文本。"
                + " 不声称已执行操作或查到项目事实。职责："
                + str(profile["role"]["responsibilities"])[:500]
                + "。语气："
                + str(profile["persona"]["tone"])[:120],
            }
        ]
        previous = c.execute(
            """SELECT sender_type,content FROM messages WHERE conversation_id=%s AND sequence<%s
          AND message_type='text' AND (sender_type='owner' OR content->>'generation_state'='completed')
          ORDER BY sequence DESC LIMIT 8""",
            (job["conversation_id"], job["sequence"]),
        ).fetchall()
        # Preserve the current request. Drop older turns first to fit the local context.
        remaining = 4200
        history = []
        for item in previous:
            value = item["content"].get("text", "")
            if not value or len(value) > remaining:
                break
            try:
                inspect_content(value)
            except HTTPException:
                break
            remaining -= len(value)
            history.append(
                {
                    "role": "user" if item["sender_type"] == "owner" else "assistant",
                    "content": value,
                }
            )
        if not history:
            write_message(c, job, "failed", "输入超出上下文预算或含有需要脱敏的内容。")
            return None
        context.extend(reversed(history))
        write_message(c, job, "generating", "正在本机生成…")
        return job["message_id"], context


def checkpoint(message_id, state, text, tokens):
    with db.transaction() as c:
        job = c.execute(
            JOB_SELECT + " WHERE j.message_id=%s FOR UPDATE OF j", (message_id,)
        ).fetchone()
        if job["status"] != "generating":
            return False
        try:
            authorized(c, job)
        except HTTPException:
            write_message(c, job, "failed", "会话范围已变化，生成已停止。")
            return False
        write_message(c, job, state, text, tokens)
        return True


def generate(client, job):
    message_id, prompt = job
    answer = ""
    last = time.monotonic()
    started = last
    parts = 0
    finished = False
    try:
        with client.stream(
            "POST",
            "/v1/chat/completions",
            json={
                "model": MODEL,
                "messages": prompt,
                "temperature": 0.3,
                "max_tokens": 240,
                "stream": True,
                "stream_options": {"include_usage": True},
            },
            timeout=30,
        ) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line.startswith("data: "):
                    continue
                packet = line[6:]
                if packet == "[DONE]":
                    break
                chunk = json.loads(packet)
                choices = chunk.get("choices") or []
                if choices:
                    answer += choices[0].get("delta", {}).get("content") or ""
                    finished = finished or choices[0].get("finish_reason") in (
                        "stop",
                        "length",
                    )
                parts = int(
                    (chunk.get("usage") or {}).get("completion_tokens") or parts
                )
                now = time.monotonic()
                if now - started > 65 or len(answer) > 12000:
                    raise TimeoutError
                if answer and now - last > 0.3:
                    if not checkpoint(message_id, "generating", answer, parts):
                        return
                    last = now
        if not finished or not answer.strip():
            raise ValueError("incomplete output")
        checkpoint(message_id, "completed", answer.strip(), parts)
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, TimeoutError):
        # Model transport responses can include excerpts. Keep diagnostics content-free.
        checkpoint(message_id, "failed", "本机模型未能完成回复，可重新发送。", parts)
