"""Chat delivery and context assembly for the shared Agent Worker and local text."""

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
    agent_worker,
    bot_studio,
    bot_workspaces,
    chat_attachments,
    chat_delivery,
    chat_images,
    chat_prompt,
    chat_registry,
    db,
    execution_ledger,
)
from apps.api.profile_schema import profile_for
from apps.api.runtime_contract import (
    AdapterError,
    AttachmentView,
    RuntimeInput,
    RuntimeResult,
)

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


def write_message(c, job, state, text, tokens=0, *, runtime_failure=None):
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
        **({"runtime": "agent"} if job["agent_invocation_id"] else {}),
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


JOB_SELECT = """SELECT j.*,v.id AS conversation_id,v.owner_id,v.bot_id AS primary_bot,v.project_id,
 m.sequence,m.thread_id,b.id AS bot_id,b.lifecycle,i.runtime_snapshot,i.attempt,i.agent_invocation_id,i.failure_reason
 FROM text_jobs j JOIN messages m ON m.id=j.message_id JOIN conversations v ON v.id=m.conversation_id
 JOIN bots b ON b.id=m.sender_id LEFT JOIN chat_invocations i ON i.id=j.invocation_id"""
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
    finish = (
        job["status"] == "generating"
        and profile.behavior_norms.policy.interruption_policy == "finish_running"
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
    if job["agent_invocation_id"]:
        original = execution_ledger.cancel(c, job["agent_invocation_id"])
        project_agent_result(c, job["agent_invocation_id"])
        if original == "unknown_outcome":
            return {"status": "requested", "message_id": job["message_id"]}
    else:
        write_message(c, job, "cancelled", "已停止生成。", job["generated_tokens"])
    return {"status": "cancelled", "message_id": job["message_id"]}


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


def prior_history(c, job, user, profile, *, boundary=0):
    limit = profile.organization_context.max_history_messages
    if (
        "recent_messages" not in profile.organization_context.context_sections
        or not limit
    ):
        return []
    rows = c.execute(
        """SELECT m.id,m.sender_type,m.sender_id,m.content,m.delivery_status,
                  i.result->>'text' AS confirmed_text
           FROM messages m LEFT JOIN chat_invocations reply ON reply.reply_message_id=m.id
           LEFT JOIN agent_invocations i ON i.id=reply.agent_invocation_id AND i.outcome_certainty='confirmed'
           WHERE m.conversation_id=%s AND m.thread_id IS NOT DISTINCT FROM %s::uuid
             AND m.sequence>=%s AND m.sequence<%s ORDER BY m.sequence DESC LIMIT %s""",
        (
            job["conversation_id"],
            job["thread_id"],
            boundary,
            user["sequence"],
            min(limit * 4, 400),
        ),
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
            item["confirmed_text"] is None
            and (
                item["delivery_status"] != "completed"
                if job["thread_id"]
                else item["content"].get("generation_state") != "completed"
            )
        ):
            continue
        if value := item["confirmed_text"] or item["content"].get("text"):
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
        or not profile.organization_context.include_tool_results
        or "project_context" not in profile.organization_context.context_sections
    ):
        return None
    pinned = profile.organization_permissions
    bot = c.execute("SELECT * FROM bots WHERE id=%s", (job["bot_id"],)).fetchone()
    live = profile_for(bot_studio.current(c, bot)).organization_permissions
    for permission in (pinned, live):
        if (
            "project.read" not in permission.action_allowlist
            or "project.context" not in permission.tool_grants
            or {"project.read", "read"} & set(permission.action_denylist)
        ):
            return None
    tool = next(
        (
            t
            for t in profile.organization_permissions.tools
            if t.tool_id == "project.context" and t.enabled
        ),
        None,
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


def job_for_invocation(c, invocation_id):
    return c.execute(
        JOB_SELECT + " WHERE i.agent_invocation_id=%s", (invocation_id,)
    ).fetchone()


def chat_input(c, item, row, selection, version):
    job = job_for_invocation(c, item["id"])
    if job is None:
        raise HTTPException(409, "聊天投递与当前 Agent 调用不匹配")
    profile = profile_for(version)
    user = c.execute(
        "SELECT * FROM messages WHERE id=%s AND conversation_id=%s",
        (item["user_message_id"], row["conversation_id"]),
    ).fetchone()
    chat_attachments.recheck_sources(c, job, user)
    current = user["content"].get("text", "")
    inspect_content(current)
    attachments = c.execute(
        """SELECT id,name,mime_type,content,byte_size,checksum AS sha256 FROM message_attachments
           WHERE message_id=%s ORDER BY scanned_at,id""",
        (user["id"],),
    ).fetchall()
    for attachment in attachments:
        inspect_content(attachment["content"])
    native = selection.declared_capabilities.get("native_session", False)
    first = (
        row["generation"] == 1
        and not c.execute(
            "SELECT 1 FROM agent_invocations WHERE agent_session_id=%s AND status='completed' LIMIT 1",
            (row["id"],),
        ).fetchone()
    )
    quoted = quoted_text(
        c,
        job,
        user,
        include_thread_root=first or (not native and row["generation"] == 1),
    )
    if native:
        prompt = chat_prompt.native_session_prompt(
            profile,
            current,
            project=row["project_id"],
            quoted=quoted,
            authorized_refs=row["context_snapshot"],
            include_project=True,
            attachments=attachments,
        )
    else:
        prompt = chat_prompt.prompt(
            profile,
            current,
            project=row["project_id"],
            project_context=project_context(c, job, profile),
            history=prior_history(
                c, job, user, profile, boundary=row["context_start_sequence"]
            ),
            quoted=quoted,
            include_project=True,
            attachments=attachments,
            authorized_refs=row["context_snapshot"],
        )
    inline_context = tuple(
        (f"{entry['role']}: " if not native else "") + entry["content"]
        for entry in prompt[:-1]
    )
    return RuntimeInput(
        text=prompt[-1]["content"],
        context=inline_context,
        message_id=user["id"],
        attachments=tuple(AttachmentView.model_validate(entry) for entry in attachments)
        if selection.declared_capabilities.get("native_attachments")
        else (),
    )


def stage_agent_inputs(c, item, row, invocation):
    chat_attachments.stage_inputs(c, job_for_invocation(c, item["id"]), row)


def project_agent_result(c, invocation_id):
    job = job_for_invocation(c, invocation_id)
    if job is None:
        return
    item, row = execution_ledger.load(c, invocation_id)
    if item["status"] in ("queued", "running"):
        return
    if item["status"] == "completed":
        try:
            agent_sessions.execution_request(c, row)
            agent_sessions.recheck_context(c, row)
        except AdapterError:
            state, text, tokens = "failed", "聊天授权已变化，结果未投递。", 0
        else:
            result = RuntimeResult.model_validate(item["result"])
            state, text, tokens = "completed", result.text, result.output_tokens or 0
    elif item["status"] == "interrupted":
        state, text, tokens = "cancelled", "已停止生成。", 0
    else:
        state = "failed"
        text = (item["error"] or {}).get("message") or "原调用结果待核验。"
        tokens = 0
    # A subsequent reconciliation can replace a failed delivery with the confirmed result.
    if job["status"] == state and (
        state != "failed" or job.get("failure_reason") == text
    ):
        return
    selection = row["selection"] or {}
    config = selection.get("native_configuration", {}).get("selection", {})
    job["model"] = config.get("model") or selection.get("agent_type_id") or "Agent"
    write_message(c, job, state, text, tokens, runtime_failure=item["failure_code"])
    if state == "completed" and row["working_directory"]:
        return row["bot_id"], row["working_directory"]
    return None


def deliver_agent_result(invocation_id):
    released = agent_worker.release_inputs(invocation_id)
    with db.command() as c:
        if released:
            job = job_for_invocation(c, invocation_id)
            _, row = execution_ledger.load(c, invocation_id)
            if job:
                try:
                    chat_attachments.cleanup_inputs(c, job, row)
                except (HTTPException, OSError, ValueError):
                    LOG.warning(
                        "附件临时副本清理未完成 | invocation_id=%s", invocation_id
                    )
        progress = project_agent_result(c, invocation_id)
    if progress:
        bot_workspaces.record_run(*progress, "对话执行完成")


def claim(*, compatible=False, identity=None):
    candidate = agent_worker.candidate("chat")
    if candidate:
        acquired = agent_worker.claim(candidate)
        if acquired is None:
            with db.command() as c:
                project_agent_result(c, candidate["id"])
            return None
        with db.command() as c:
            job = job_for_invocation(c, acquired.invocation_id)
            item, _ = execution_ledger.load(c, acquired.invocation_id)
            if item["status"] != "running":
                return None
            write_message(c, job, "generating", "Agent 正在回复…")
            if identity is not None:
                identify(identity, job)
        return job["message_id"], acquired
    if compatible:
        return None
    with db.command() as c:
        job = c.execute(
            JOB_SELECT
            + """ WHERE j.status='queued' AND i.agent_invocation_id IS NULL
                 AND coalesce(i.runtime_snapshot->>'runtime_adapter_id','llama.cpp')='llama.cpp'
                 ORDER BY j.created_at,j.message_id LIMIT 1 FOR UPDATE OF j SKIP LOCKED"""
        ).fetchone()
        if job:
            return claim_local(c, job, identity)
    return None


def identify(identity, job):
    for key in ("message_id", "invocation_id", "attempt", "agent_invocation_id"):
        identity[key] = job[key]


def claim_local(c, job, identity):
    try:
        profile = authorized(c, job)
        user = c.execute(
            "SELECT * FROM messages WHERE id=%s", (job["user_message_id"],)
        ).fetchone()
        chat_attachments.recheck_sources(c, job, user)
        blocks = user["content"].get("blocks", [])
        current = user["content"].get("text", "")
        inspect_content(current)
        attachments = c.execute(
            "SELECT name,mime_type,content FROM message_attachments WHERE message_id=%s ORDER BY scanned_at,id",
            (user["id"],),
        ).fetchall()
        settings = job["runtime_snapshot"] or LEGACY_CONFIG
        explicit = any(item["type"] == "mention" for item in blocks)
        prompt = chat_prompt.prompt(
            profile,
            current,
            project=job["project_id"],
            project_context={"id": job["project_id"]}
            if explicit and job["project_id"] is not None
            else project_context(c, job, profile),
            history=prior_history(c, job, user, profile)
            if job["thread_id"] or not explicit
            else [],
            quoted=quoted_text(c, job, user),
            include_project=bool(job["thread_id"]),
            attachments=attachments,
            images=chat_images.vision_input(c, blocks) if settings["vision"] else [],
        )
    except HTTPException as error:
        write_message(c, job, "failed", str(error.detail))
        return None
    write_message(c, job, "generating", "正在本机生成…")
    if identity is not None:
        identify(identity, job)
    return job["message_id"], prompt


def checkpoint(message_id, state, text, tokens, *, attempt=None):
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
            write_message(c, job, "failed", "会话范围已变化，生成已停止。")
            return False
        write_message(c, job, state, text, tokens)
        return True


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
    if isinstance(prompt, execution_ledger.ExecutionClaim):
        agent_worker.run(prompt, chat_input, stage=stage_agent_inputs)
        deliver_agent_result(prompt.invocation_id)
        return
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


def recover_execution(identity):
    if not (invocation_id := identity.get("agent_invocation_id")):
        return True
    if not agent_worker.recover(invocation_id):
        return False
    deliver_agent_result(invocation_id)
    return True


def recover_agent_jobs():
    # Include terminal execution with undelivered replies after a commit or a restart.
    with db.transaction() as c:
        jobs = c.execute(
            JOB_SELECT
            + """ JOIN agent_invocations a ON a.id=i.agent_invocation_id
                 WHERE j.status='generating' OR a.status IN ('running','unknown_outcome')
                    OR (j.status='queued' AND a.status IN ('completed','failed','interrupted'))"""
        ).fetchall()
    pending = []
    for job in jobs:
        identity = {"kind": "chat"}
        identify(identity, job)
        if not recover_execution(identity):
            pending.append(identity)
    return pending
