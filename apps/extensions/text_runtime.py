"""Scoped DSH and local text generation with pinned Profiles and resumable message updates."""

import json
import logging
import time
from uuid import UUID

import httpx
from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from apps.api import (
    agent_sessions,
    bot_studio,
    bot_workspaces,
    chat_attachments,
    chat_delivery,
    chat_images,
    chat_prompt,
    chat_registry,
    db,
    dsh_agent,
)
from apps.api.agent_adapter import desktop
from apps.api.profile_schema import profile_for

from .assets import inspect_content

router = APIRouter(tags=["本机模型"])
LOG = logging.getLogger(__name__)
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


def enqueue(c, invocation, config):
    c.execute(
        """INSERT INTO text_jobs(message_id,user_message_id,profile_version_id,model,invocation_id)
           VALUES(%s,%s,%s,%s,%s) ON CONFLICT(message_id) DO UPDATE SET model=excluded.model,
           status='queued',generated_tokens=0,completed_at=NULL""",
        (
            invocation["reply_message_id"],
            invocation["user_message_id"],
            invocation["profile_version_id"],
            config["model"],
            invocation["id"],
        ),
    )


class RuntimeInfo(BaseModel):
    model: str
    available: bool
    max_output_tokens: int
    tool_access: bool


@router.get("/runtime/local-text", response_model=RuntimeInfo)
def status():
    with db.command() as c:
        return {
            "model": MODEL,
            "available": available(c),
            "max_output_tokens": 240,
            "tool_access": False,
        }


def write_message(
    c,
    job,
    state,
    text,
    tokens=0,
    *,
    outcome=None,
    runtime_failure=None,
    reconciled=False,
):
    managed = job.get("agent_invocation_id")
    if managed and state in ("completed", "failed", "cancelled"):
        item = c.execute(
            "SELECT * FROM agent_invocations WHERE id=%s", (managed,)
        ).fetchone()
        terminal = outcome or ("interrupted" if state == "cancelled" else state)
        if not agent_sessions.finish(
            c,
            item,
            terminal,
            tokens=tokens,
            code=runtime_failure or (terminal if terminal != "completed" else None),
            reconciled=reconciled,
        ):
            return
        if terminal != "unknown_outcome":
            clear_attachment_inputs(c, job, item)
    c.execute(
        """UPDATE text_jobs SET status=%s,generated_tokens=%s,
        completed_at=CASE WHEN %s IN ('completed','failed','cancelled') THEN now() ELSE NULL END WHERE message_id=%s""",
        (state, tokens, state, job["message_id"]),
    )
    delivery = "running" if state == "generating" else state
    c.execute(
        """UPDATE chat_invocations SET status=%s,failure_reason=CASE WHEN %s='failed' THEN %s ELSE NULL END,
           runtime_snapshot=runtime_snapshot || %s,
           completed_at=CASE WHEN %s IN ('completed','failed','cancelled') THEN now() ELSE NULL END WHERE id=%s""",
        (
            delivery,
            state,
            text,
            Jsonb(
                {"runtime_unavailable": True}
                if runtime_failure == "runtime_unavailable"
                else {}
            ),
            state,
            job["invocation_id"],
        ),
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
        """UPDATE messages SET content=(content - 'blocks') || %s,delivery_status=%s WHERE id=%s RETURNING *""",
        (Jsonb(content), delivery, job["message_id"]),
    ).fetchone()
    chat_delivery.event(
        c,
        {"id": msg["conversation_id"], "project_id": job["project_id"]},
        msg,
        "message.updated",
        job["invocation_id"],
    )


def clear_attachment_inputs(c, job, item, *, cleanup=True):
    if not c.execute(
        "SELECT 1 FROM message_attachments WHERE message_id=%s LIMIT 1",
        (job["user_message_id"],),
    ).fetchone():
        return
    row = c.execute(
        "SELECT * FROM agent_sessions WHERE id=%s", (item["agent_session_id"],)
    ).fetchone()
    try:
        dsh_agent.release_attachments(
            agent_sessions.launch_config(row),
            f"{job['invocation_id']}:{job['attempt']}",
        )
    except HTTPException:
        LOG.warning("原生附件授权撤销未确认 | invocation_id=%s", item["id"])
    if cleanup:
        try:
            chat_attachments.cleanup_inputs(c, job, row)
        except (HTTPException, OSError, ValueError):
            LOG.warning("附件临时副本清理未完成 | invocation_id=%s", item["id"])


JOB_SELECT = """SELECT j.*,v.id AS conversation_id,v.owner_id,v.bot_id AS primary_bot,v.project_id,
 m.sequence,m.thread_id,b.id AS bot_id,b.lifecycle,i.runtime_snapshot,i.attempt,i.agent_invocation_id
 FROM text_jobs j JOIN messages m ON m.id=j.message_id JOIN conversations v ON v.id=m.conversation_id
 JOIN bots b ON b.id=m.sender_id LEFT JOIN chat_invocations i ON i.id=j.invocation_id"""
BUILTIN = (
    """COALESCE(i.runtime_snapshot->>'runtime_adapter_id','llama.cpp')='llama.cpp'"""
)
LEGACY_CONFIG = {
    "runtime_adapter_id": "llama.cpp",
    "model": MODEL,
    "temperature": 0.3,
    "top_p": 1.0,
    "max_tokens": 240,
    "timeout": 65,
    "vision": False,
}


def authorized(c, job, *, stopping=False):
    if job["owner_id"] != db.OWNER:
        raise HTTPException(403, "会话授权已变化")
    if job["project_id"] is not None:
        db.authorize_project(c, job["project_id"], job["primary_bot"])
        db.authorize_project(c, job["project_id"], job["bot_id"])
    bot = c.execute("SELECT * FROM bots WHERE id=%s", (job["bot_id"],)).fetchone()
    profile = profile_for(bot_studio.lookup_version(c, bot, job["profile_version_id"]))
    if stopping:
        return profile
    if (job["runtime_snapshot"] or {}).get(
        "runtime_adapter_id"
    ) == "dsh" and not dsh_agent.enabled(c):
        raise HTTPException(409, "DSHAgent 已停用")
    finish = (
        job["status"] == "generating"
        and profile.behavior.interruption_policy == "finish_running"
    )
    if bot["lifecycle"] != "active" and not (bot["lifecycle"] == "paused" and finish):
        raise HTTPException(403, "成员已暂停或退役")
    current_id = bot["current_profile_version_id"]
    policy = profile
    if current_id and current_id != job["profile_version_id"]:
        policy = profile_for(bot_studio.current(c, bot))
    if not current_id or not chat_delivery.profile_allowed(policy, job["project_id"]):
        raise HTTPException(403, "聊天许可已变化")
    return profile


class StopResult(BaseModel):
    status: str


@router.post("/messages/{message_id}/stop", response_model=StopResult)
def stop(message_id: UUID):
    with db.command() as c:
        job = c.execute(
            JOB_SELECT + " WHERE j.message_id=%s FOR UPDATE OF j", (message_id,)
        ).fetchone()
        if not job:
            raise HTTPException(404, "无此生成任务")
        return stop_job(c, job)


def stop_job(c, job):
    authorized(c, job, stopping=True)
    if job["status"] not in ("generating", "queued"):
        return {"status": job["status"]}
    outcome = None
    if job["agent_invocation_id"]:
        item = agent_sessions.invocation(c, job["agent_invocation_id"])
        if item["dispatched_at"] and item["status"] == "running":
            agent_sessions.reconcile(
                c, agent_sessions.session(c, item["agent_session_id"])
            )
            item = agent_sessions.invocation(c, item["id"])
            if item["status"] != "running":
                return {"status": item["status"]}
            try:
                desktop.interrupt(job["runtime_snapshot"])
            except dsh_agent.DSHErr:
                outcome = "unknown_outcome"
    write_message(
        c,
        job,
        "cancelled",
        "停止回执待核验。" if outcome else "已停止生成。",
        job["generated_tokens"],
        outcome=outcome,
    )
    return {"status": outcome or "cancelled"}


def quoted_text(c, job, user, *, include_thread_root=True):
    ids = []
    if job["thread_id"] and include_thread_root:
        root = c.execute(
            "SELECT root_message_id FROM chat_threads WHERE id=%s AND conversation_id=%s",
            (job["thread_id"], job["conversation_id"]),
        ).fetchone()
        ids.append(root["root_message_id"])
    if user["reply_to_message_id"] and user["reply_to_message_id"] not in ids:
        ids.append(user["reply_to_message_id"])
    result = []
    for ident in ids:
        item = c.execute(
            "SELECT content FROM messages WHERE id=%s AND conversation_id=%s",
            (ident, job["conversation_id"]),
        ).fetchone()
        if not item:
            continue
        value = item["content"].get("text")
        if not value and any(
            block["type"] == "image" for block in item["content"].get("blocks", [])
        ):
            value = "（图片消息）"
        if value:
            inspect_content(value)
            result.append({"role": "user", "content": "显式引用：" + value})
    return result


def prior_history(c, job, user, profile):
    limit = profile.context.max_history_messages
    if "recent_messages" not in profile.context.context_sections or not limit:
        return []
    if job["thread_id"]:
        rows = c.execute(
            """SELECT id,sender_type,sender_id,content,delivery_status FROM messages
               WHERE conversation_id=%s AND thread_id=%s AND sequence<%s
               ORDER BY sequence DESC LIMIT %s""",
            (
                job["conversation_id"],
                job["thread_id"],
                user["sequence"],
                min(limit * 4, 400),
            ),
        ).fetchall()
    else:
        rows = c.execute(
            """SELECT id,sender_type,sender_id,content FROM messages
               WHERE conversation_id=%s AND thread_id IS NULL AND sequence<%s
               ORDER BY sequence DESC LIMIT %s""",
            (job["conversation_id"], user["sequence"], min(limit * 4, 400)),
        ).fetchall()
    history = []
    for item in rows:
        if item["id"] == user["reply_to_message_id"]:
            continue
        refs = {
            block["bot_id"]
            for block in item["content"].get("blocks", [])
            if block["type"] == "mention"
        }
        if item["sender_type"] == "owner":
            if (refs and str(job["bot_id"]) not in refs) or (
                not refs and job["bot_id"] != job["primary_bot"]
            ):
                continue
        elif item["sender_id"] != job["bot_id"] or (
            item["delivery_status"] != "completed"
            if job["thread_id"]
            else item["content"].get("generation_state") != "completed"
        ):
            continue
        if value := item["content"].get("text"):
            inspect_content(value)
            history.append(
                {
                    "role": "user" if item["sender_type"] == "owner" else "assistant",
                    "content": value,
                }
            )
    return history[:limit]


def project_context(c, job, profile):
    if (
        job["project_id"] is None
        or not profile.context.include_tool_results
        or "project_context" not in profile.context.context_sections
    ):
        return None
    pinned = profile.permissions
    bot = c.execute("SELECT * FROM bots WHERE id=%s", (job["bot_id"],)).fetchone()
    live = profile_for(bot_studio.current(c, bot)).permissions
    for permission in (pinned, live):
        if (
            "project.read" not in permission.action_allowlist
            or "project.context" not in permission.tool_grants
            or {"project.read", "read"} & set(permission.action_denylist)
        ):
            return None
    tool = next(
        (t for t in profile.tools if t.tool_id == "project.context" and t.enabled), None
    )
    if not tool or tool.execution_mode != "live" or not tool.max_calls_per_session:
        return None
    scope = job["thread_id"] or job["conversation_id"]
    c.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s,23))",
        (f"{scope}:{job['bot_id']}",),
    )
    uses = c.execute(
        """SELECT count(*) AS used FROM chat_invocations i JOIN messages m ON m.id=i.reply_message_id
           WHERE i.conversation_id=%s AND i.bot_id=%s AND i.runtime_snapshot->>'project_context_used'='true'
           AND m.thread_id IS NOT DISTINCT FROM %s::uuid""",
        (
            job["conversation_id"],
            job["bot_id"],
            job["thread_id"],
        ),
    ).fetchone()["used"]
    if uses >= tool.max_calls_per_session:
        return None
    c.execute(
        """UPDATE chat_invocations SET runtime_snapshot=runtime_snapshot||'{"project_context_used":true}'::jsonb WHERE id=%s""",
        (job["invocation_id"],),
    )
    data = {"id": job["project_id"]}
    if tool.parameter_overrides.include_title:
        data["title"] = c.execute(
            "SELECT title FROM projects WHERE id=%s", (job["project_id"],)
        ).fetchone()["title"]
    return data


def rebind_queued(c, job, user, item, row):
    if item["status"] != "queued" or item["dispatched_at"]:
        raise HTTPException(409, "原生请求已派发，需要核验")
    chat = c.execute(
        "SELECT * FROM conversations WHERE id=%s", (job["conversation_id"],)
    ).fetchone()
    topic = (
        chat_delivery.thread(c, chat, job["thread_id"]) if job["thread_id"] else None
    )
    bot, version, profile, routes = chat_delivery.recipient(
        c, chat, job["bot_id"], topic, existing_version=job["profile_version_id"]
    )
    if not routes:
        raise dsh_agent.DSHErr("桌面 DSH 暂不可用，可在恢复后重试")
    new_row = agent_sessions.for_message(
        c, chat, user, bot, version, profile, routes[0], job["attempt"] + 1
    )
    agent_sessions.finish(c, item, "failed", code=row["status"])
    settings = {
        **agent_sessions.launch_config(new_row),
        "agent_session_id": str(new_row["id"]),
    }
    invocation = c.execute(
        """UPDATE chat_invocations SET runtime_snapshot=%s,attempt=attempt+1
           WHERE id=%s RETURNING *""",
        (Jsonb(settings), job["invocation_id"]),
    ).fetchone()
    new_item = agent_sessions.new_invocation(
        c,
        new_row,
        user["content"]["text"],
        chat=invocation,
        attempt=invocation["attempt"],
    )
    c.execute(
        "UPDATE text_jobs SET model=%s WHERE message_id=%s",
        (settings["model"], job["message_id"]),
    )
    job.update(
        attempt=invocation["attempt"],
        runtime_snapshot=settings,
        agent_invocation_id=new_item["id"],
        model=settings["model"],
    )
    return new_item, new_row, settings


def claim(*, compatible=False, identity=None):
    with db.command() as c:
        skipped = []
        while True:
            job = c.execute(
                JOB_SELECT
                + f""" WHERE j.status='queued' AND ({BUILTIN})=%s AND NOT EXISTS (
                     SELECT 1 FROM agent_invocations ai JOIN agent_sessions s ON ai.agent_session_id=s.id
                     WHERE ai.id=i.agent_invocation_id AND (s.lease_id IS NOT NULL OR s.id=ANY(%s::uuid[])))
                     AND ((SELECT count(*) FROM agent_sessions running WHERE running.bot_id=i.bot_id AND running.lease_id IS NOT NULL)
                       + (SELECT count(*) FROM profile_sandbox_tests p WHERE p.bot_id=i.bot_id AND p.status='running'))<{agent_sessions.MAX_BOT_RUNNING}
                     AND ((SELECT count(*) FROM agent_sessions running WHERE running.owner_id=v.owner_id AND running.lease_id IS NOT NULL)
                       + (SELECT count(*) FROM profile_sandbox_tests p WHERE p.status='running'))<{agent_sessions.MAX_OWNER_RUNNING}
                     ORDER BY j.created_at,m.sequence LIMIT 1 FOR UPDATE OF j SKIP LOCKED""",
                (not compatible, skipped),
            ).fetchone()
            if not job:
                return None
            result = claim_job(c, job, identity)
            if result:
                return result
            if job.get("deferred_session"):
                skipped.append(job["deferred_session"])


def claim_job(c, job, identity):
    try:
        profile = authorized(c, job)
        user = c.execute(
            "SELECT * FROM messages WHERE id=%s", (job["user_message_id"],)
        ).fetchone()
        chat_attachments.recheck_sources(c, job, user)
        blocks = user["content"].get("blocks", [])
        explicit = any(item["type"] == "mention" for item in blocks)
        current = user["content"].get("text", "")
        inspect_content(current)
        attachments = c.execute(
            """SELECT a.id,a.name,a.mime_type,a.content,a.byte_size,a.checksum FROM message_attachments a
               JOIN messages m ON m.id=a.message_id
               WHERE a.message_id=%s AND m.conversation_id=%s
               ORDER BY a.scanned_at,a.id""",
            (user["id"], job["conversation_id"]),
        ).fetchall()
        for attachment in attachments:
            inspect_content(attachment["content"])
        settings = job["runtime_snapshot"] or LEGACY_CONFIG
        native = settings["runtime_adapter_id"] == "dsh"
        row = None
        if job["agent_invocation_id"]:
            item = agent_sessions.invocation(c, job["agent_invocation_id"])
            row = agent_sessions.reconcile(
                c, agent_sessions.session(c, item["agent_session_id"])
            )
            if row["status"] in dsh_agent.SESSION_UNAVAILABLE:
                item, row, settings = rebind_queued(c, job, user, item, row)
            job["deferred_session"] = row["id"]
            agent_sessions.runnable(c, row)
            if row["status"] in ("unknown_outcome", "closed"):
                raise HTTPException(409, "当前 Agent 会话无法继续")
            if row["status"] == "runtime_unavailable":
                raise dsh_agent.DSHErr(row["failure_summary"] or "桌面 DSH 暂不可用")
            if agent_sessions.chat_permission_pending(c, row):
                return None
            if (
                job["runtime_snapshot"].get("permission")
                != agent_sessions.launch_config(row)["permission"]
            ):
                raise HTTPException(409, "排队调用的权限与原生会话不同步，请重试")
            if not agent_sessions.acquire(c, item):
                return None
        if native:
            first_turn = (
                not row
                or not c.execute(
                    "SELECT 1 FROM agent_invocations WHERE agent_session_id=%s AND status='completed' LIMIT 1",
                    (row["id"],),
                ).fetchone()
            )
            context = chat_prompt.dsh_prompt(
                profile,
                current,
                project=job["project_id"],
                quoted=quoted_text(c, job, user, include_thread_root=first_turn),
                authorized_refs=row["context_snapshot"] if row else None,
                include_project=True,
                attachments=attachments,
            )
            if attachments:
                if not row:
                    raise HTTPException(409, "当前 Agent 会话没有隔离的附件输入目录")
                prior = c.execute(
                    """SELECT i.idempotency_key FROM agent_invocations i
                       WHERE i.agent_session_id=%s AND i.id<>%s
                       AND i.status IN ('completed','failed','interrupted')
                       AND EXISTS (SELECT 1 FROM message_attachments a WHERE a.message_id=i.user_message_id)
                       ORDER BY i.ended_at DESC LIMIT 1""",
                    (row["id"], job["agent_invocation_id"]),
                ).fetchone()
                if prior:
                    # Retry a previous confirmed turn's revocation before granting new inputs.
                    dsh_agent.release_attachments(
                        agent_sessions.launch_config(row), prior["idempotency_key"]
                    )
                context[-1]["attachment_files"] = chat_attachments.stage_inputs(
                    c, job, row
                )
        else:
            context = chat_prompt.prompt(
                profile,
                current,
                project=job["project_id"],
                project_context={"id": job["project_id"]}
                if explicit and job["project_id"] is not None
                else project_context(c, job, profile),
                history=prior_history(
                    c,
                    job,
                    user,
                    profile,
                )
                if job["thread_id"] or not explicit
                else [],
                quoted=quoted_text(c, job, user),
                include_project=bool(job["thread_id"]),
                attachments=attachments,
                images=chat_images.vision_input(c, blocks)
                if settings["vision"]
                else [],
            )
    except HTTPException as exc:
        reason = (
            exc.detail
            if isinstance(exc.detail, str)
            else "授权或输入已变化，请检查项目和上下文预算。"
        )
        write_message(
            c,
            job,
            "failed",
            reason,
            runtime_failure="runtime_unavailable" if exc.status_code == 503 else None,
        )
        return None
    write_message(c, job, "generating", "DSH 正在回复…" if native else "正在本机生成…")
    if identity is not None:
        identity.update(
            message_id=job["message_id"],
            invocation_id=job["invocation_id"],
            attempt=job["attempt"],
            agent_invocation_id=job["agent_invocation_id"],
        )
    return job["message_id"], context


def checkpoint(
    message_id, state, text, tokens, *, attempt=None, outcome=None, runtime_failure=None
):
    with db.command() as c:
        job = c.execute(
            JOB_SELECT + " WHERE j.message_id=%s FOR UPDATE OF j", (message_id,)
        ).fetchone()
        if job["status"] != "generating" or (
            attempt is not None and job["attempt"] != attempt
        ):
            return False
        try:
            authorized(c, job)
        except HTTPException:
            fail_authorization(c, job)
            return False
        write_message(
            c,
            job,
            state,
            text,
            tokens,
            outcome=outcome,
            runtime_failure=runtime_failure,
        )
        return True


def fail_authorization(c, job):
    dispatched = (
        job["agent_invocation_id"]
        and c.execute(
            "SELECT dispatched_at FROM agent_invocations WHERE id=%s",
            (job["agent_invocation_id"],),
        ).fetchone()["dispatched_at"]
    )
    if dispatched:
        item = c.execute(
            "SELECT * FROM agent_invocations WHERE id=%s", (job["agent_invocation_id"],)
        ).fetchone()
        clear_attachment_inputs(c, job, item, cleanup=False)
    write_message(
        c,
        job,
        "failed",
        "会话范围已变化，生成已停止。",
        outcome="unknown_outcome" if dispatched else None,
    )


INFERENCE_ERRORS = (
    httpx.HTTPError,
    ValueError,
    KeyError,
    IndexError,
    TypeError,
    TimeoutError,
)


def infer(client, prompt, config, update=None):
    answer = ""
    started = last = time.monotonic()
    parts = 0
    finished = False
    with client.stream(
        "POST",
        "chat/completions",
        json={
            "model": config["model"],
            "messages": prompt,
            "temperature": config["temperature"],
            "top_p": config["top_p"],
            "max_tokens": config["max_tokens"],
            "stream": True,
        },
        timeout=min(config["timeout"], 30),
    ) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            now = time.monotonic()
            if now - started > config["timeout"] or len(answer) > 12000:
                raise TimeoutError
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
            parts = int((chunk.get("usage") or {}).get("completion_tokens") or parts)
            if update and now - last > 0.3:
                if not update(answer, parts):
                    return None, parts
                last = now
    if not finished or not answer.strip():
        raise ValueError("incomplete output")
    return answer.strip(), parts


def generate(client, job, *, identity=None):
    message_id, prompt = job
    with db.command() as c:
        job = c.execute(JOB_SELECT + " WHERE j.message_id=%s", (message_id,)).fetchone()
    if identity is not None and (
        not job
        or job["status"] != "generating"
        or any(
            job[key] != identity[key]
            for key in ("invocation_id", "attempt", "agent_invocation_id")
        )
    ):
        return
    config = job["runtime_snapshot"] or LEGACY_CONFIG
    if config["runtime_adapter_id"] == "dsh":
        generate_dsh(job, prompt, config)
        return
    try:
        with chat_registry.model_client(client, config) as transport:
            answer, parts = infer(
                transport,
                prompt,
                config,
                lambda text, tokens: checkpoint(
                    message_id, "generating", text or "正在本机生成…", tokens
                ),
            )
        if answer:
            checkpoint(message_id, "completed", answer, parts)
    except (*INFERENCE_ERRORS, HTTPException):
        checkpoint(message_id, "failed", "本机模型未能完成回复，可重新发送。", 0)


def generate_dsh(job, prompt, config):
    message_id = job["message_id"]

    def native_event(kind):
        if job["agent_invocation_id"]:
            with db.command() as c:
                item = agent_sessions.invocation(c, job["agent_invocation_id"])
                agent_sessions.observe(c, item, kind)

    def active():
        with db.command() as c:
            current = c.execute(
                JOB_SELECT + " WHERE j.message_id=%s FOR UPDATE OF j", (message_id,)
            ).fetchone()
            if (
                current["status"] != "generating"
                or current["attempt"] != job["attempt"]
            ):
                return False
            try:
                authorized(c, current)
                if current["agent_invocation_id"]:
                    item = agent_sessions.invocation(c, current["agent_invocation_id"])
                    row = agent_sessions.session(c, item["agent_session_id"])
                    agent_sessions.runnable(c, row, invocation=item)
                    if not agent_sessions.heartbeat(c, item):
                        return False
            except HTTPException:
                fail_authorization(c, current)
                return False
            return True

    try:
        result = desktop.invoke(
            {
                **config,
                "observe": native_event,
                "message_id": str(job["user_message_id"]),
            },
            f"{job['invocation_id']}:{job['attempt']}",
            prompt,
            active,
        )
        if result:
            answer, tokens = result
            if checkpoint(
                message_id, "completed", answer, tokens, attempt=job["attempt"]
            ):
                bot_workspaces.record_run(job["bot_id"], config, "对话执行完成")
    except dsh_agent.DSHErr as error:
        outcome = None
        runtime_failure = None
        detail, tokens = error.detail, error.output_tokens
        if job["agent_invocation_id"]:
            with db.command() as c:
                item = c.execute(
                    "SELECT * FROM agent_invocations WHERE id=%s",
                    (job["agent_invocation_id"],),
                ).fetchone()
                if item["status"] != "running":
                    return
                row = agent_sessions.session(c, item["agent_session_id"])
                if error.code in dsh_agent.SESSION_UNAVAILABLE:
                    row = reconcile_session_turn(c, row, lost=error.code)
                    if row["status"] == "unknown_outcome":
                        agent_sessions.remember_external(c, row, error.code)
                    elif not row["closed_at"]:
                        agent_sessions.retire_external(c, row, error.code)
                    return
                if item["dispatched_at"] and error.code != "turn-failed":
                    outcome, detail, tokens = agent_sessions.recover(row, item)
                if error.code == "bridge/session-scope":
                    agent_sessions.reconcile(c, row)
        if outcome is None:
            if error.code in ("scope-changed", "bridge/session-scope"):
                runtime_failure = "scope-changed"
            elif error.status_code == 503 or error.code == "bridge/model-unavailable":
                runtime_failure = "runtime_unavailable"
        checkpoint(
            message_id,
            "completed" if outcome == "completed" else "failed",
            detail,
            tokens,
            attempt=job["attempt"],
            outcome=outcome,
            runtime_failure=runtime_failure,
        )
    except INFERENCE_ERRORS:
        checkpoint(
            message_id,
            "failed",
            "DSH 返回了无法读取的回复，结果待核验。",
            0,
            attempt=job["attempt"],
            outcome="unknown_outcome",
        )


def reconcile_session_turn(c, row, *, lost=None):
    from_unknown = row["status"] == "unknown_outcome"
    item = c.execute(
        """SELECT * FROM agent_invocations WHERE agent_session_id=%s
           AND (id=%s OR (%s AND status='unknown_outcome')) ORDER BY ended_at DESC LIMIT 1""",
        (row["id"], row["lease_id"], from_unknown),
    ).fetchone()
    if not item:
        return row
    job = c.execute(
        JOB_SELECT + " WHERE j.message_id=%s FOR UPDATE OF j",
        (item["assistant_message_id"],),
    ).fetchone()
    if not job or job["agent_invocation_id"] != item["id"]:
        return row
    try:
        authorized(c, job)
    except HTTPException:
        clear_attachment_inputs(c, job, item, cleanup=False)
        return row
    if not item["dispatched_at"] and lost:
        c.execute(
            "UPDATE agent_invocations SET status='queued',started_at=NULL WHERE id=%s",
            (item["id"],),
        )
        c.execute(
            "UPDATE agent_sessions SET lease_id=NULL,lease_expires_at=NULL WHERE id=%s",
            (row["id"],),
        )
        write_message(c, job, "queued", "正在恢复 DSH 会话…")
        return agent_sessions.session(c, row["id"])
    outcome, text, tokens = agent_sessions.recover(row, item)
    if outcome == "unknown_outcome" and not lost:
        return row
    write_message(
        c,
        job,
        "completed" if outcome == "completed" else "failed",
        text,
        tokens,
        outcome=outcome,
        runtime_failure=lost,
        reconciled=from_unknown,
    )
    return agent_sessions.session(c, row["id"])


def recover_execution(identity):
    """Reconcile one stopped execution, never dispatching it again or touching a newer attempt."""
    with db.command() as c:
        job = c.execute(
            JOB_SELECT + " WHERE j.message_id=%s FOR UPDATE OF j",
            (identity["message_id"],),
        ).fetchone()
        if not job or any(
            job[key] != identity[key]
            for key in ("invocation_id", "attempt", "agent_invocation_id")
        ):
            return True
        item = (
            c.execute(
                "SELECT * FROM agent_invocations WHERE id=%s",
                (job["agent_invocation_id"],),
            ).fetchone()
            if job["agent_invocation_id"]
            else None
        )
        uncertain = item and item["status"] == "unknown_outcome"
        if job["status"] != "generating" and not uncertain:
            return True
        if not item:
            write_message(
                c, job, "failed", "执行已退出，无法确认原生结果，请核验原请求。"
            )
            c.execute(
                "UPDATE chat_invocations SET runtime_snapshot=runtime_snapshot || %s WHERE id=%s",
                (Jsonb({"outcome_uncertain": True}), job["invocation_id"]),
            )
            return True
        try:
            authorized(c, job)
            row = agent_sessions.session(c, item["agent_session_id"])
            outcome, text, tokens = agent_sessions.recover(row, item)
        except HTTPException:
            clear_attachment_inputs(c, job, item, cleanup=False)
            outcome, text, tokens = "unknown_outcome", "授权已变更，结果待核验。", 0
        if uncertain and outcome == "unknown_outcome":
            return False
        write_message(
            c,
            job,
            "completed" if outcome == "completed" else "failed",
            text,
            tokens,
            outcome=outcome,
            reconciled=uncertain,
        )
        return outcome != "unknown_outcome"


def recover_native_jobs():
    with db.transaction() as c:
        jobs = c.execute(
            JOB_SELECT
            + """ LEFT JOIN agent_invocations a ON a.id=i.agent_invocation_id
                 WHERE i.runtime_snapshot->>'runtime_adapter_id'='dsh'
                 AND (j.status='generating' OR a.status='unknown_outcome')"""
        ).fetchall()
    pending = []
    for job in jobs:
        identity = {
            key: job[key]
            for key in ("message_id", "invocation_id", "attempt", "agent_invocation_id")
        }
        identity["kind"] = "chat"
        if not recover_execution(identity):
            pending.append(identity)
    return pending
