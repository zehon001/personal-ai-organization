"""Process draft trials independently from message and business queues."""

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from apps.api import (
    agent_sessions,
    bot_workspaces,
    chat_images,
    chat_prompt,
    chat_registry,
    db,
    dsh_agent,
    profile_instructions,
)
from apps.api.profile_schema import BotProfile

from .text_runtime import INFERENCE_ERRORS, infer


def claim(*, local=True):
    with db.command() as c:
        c.execute("SELECT pg_advisory_xact_lock(71387)")
        job = c.execute(
            """SELECT t.* FROM profile_sandbox_tests t JOIN bots b ON b.id=t.bot_id
               WHERE t.status='queued' AND (t.runtime_snapshot->>'runtime_adapter_id'='llama.cpp')=%s
                 AND b.lifecycle NOT IN ('paused','retired','archived')
                 AND ((SELECT count(*) FROM agent_sessions s WHERE s.bot_id=t.bot_id AND s.lease_id IS NOT NULL)
                   + (SELECT count(*) FROM profile_sandbox_tests p WHERE p.bot_id=t.bot_id AND p.status='running'))<%s
                 AND ((SELECT count(*) FROM agent_sessions s WHERE s.owner_id=%s AND s.lease_id IS NOT NULL)
                   + (SELECT count(*) FROM profile_sandbox_tests p WHERE p.status='running'))<%s
               ORDER BY t.created_at LIMIT 1 FOR UPDATE OF t SKIP LOCKED""",
            (
                local,
                agent_sessions.MAX_BOT_RUNNING,
                db.OWNER,
                agent_sessions.MAX_OWNER_RUNNING,
            ),
        ).fetchone()
        if job:
            c.execute(
                "UPDATE profile_sandbox_tests SET status='running' WHERE id=%s",
                (job["id"],),
            )
        return job


def run_one(client, *, local=True):
    job = claim(local=local)
    if not job:
        return False
    return run(client, job)


def run(client, job):
    preview = None
    try:
        snapshot = job["runtime_snapshot"]
        config = BotProfile.model_validate(job["profile"])
        with db.transaction() as c:
            if job["project_id"]:
                db.authorize_project(c, job["project_id"], job["bot_id"])
            blocks = [
                {"type": "image", "attachment_id": image}
                for image in job["attachment_ids"]
            ]
            images = chat_images.vision_input(c, blocks)
        native = snapshot["runtime_adapter_id"] == dsh_agent.ADAPTER
        if native:
            snapshot = {
                **snapshot,
                profile_instructions.SNAPSHOT_KEY: profile_instructions.write_file(
                    snapshot["workspace_path"],
                    chat_prompt.agents_markdown(config).encode("utf-8"),
                ),
            }
            messages = chat_prompt.dsh_prompt(
                config,
                job["input_text"],
                project=job["project_id"],
                include_project=True,
            )
        else:
            messages = chat_prompt.prompt(
                config, job["input_text"], project=job["project_id"], images=images
            )
        if config.advanced.debug_context_preview:
            preview = [
                messages[0]["content"],
                job["input_text"],
                f"图片数 {len(images)}",
            ]
        if snapshot["runtime_adapter_id"] == dsh_agent.ADAPTER:
            result = native_trial(job, messages, snapshot)
        else:
            with chat_registry.model_client(client, snapshot) as transport:
                result, _ = infer(transport, messages, snapshot)
        status = "completed"
    except (*INFERENCE_ERRORS, HTTPException):
        status, result = "failed", "沙盒未能完成回复，请检查连接与上下文预算。"
    with db.transaction() as c:
        c.execute(
            """UPDATE profile_sandbox_tests SET status=%s,result=%s,context_preview=%s,completed_at=now()
               WHERE id=%s AND status='running'""",
            (status, result, Jsonb(preview) if preview else None, job["id"]),
        )
    return True


def native_trial(job, messages, snapshot):
    def active():
        with db.transaction() as conn:
            if job["project_id"]:
                db.authorize_project(conn, job["project_id"], job["bot_id"])
            return dsh_agent.enabled(conn)

    config = {
        **snapshot,
        "project_id": job["project_id"] or "_pao-profile-sandbox",
        "workspace_id": None,
        "session_id": f"session-pao-preview-{job['id']}",
        "title": snapshot.get("title", "PAO Bot 草稿测试"),
    }
    try:
        answer = dsh_agent.native_turn(config, f"preview-{job['id']}", messages, active)
    except dsh_agent.DSHErr:
        bot_workspaces.record_run(job["bot_id"], config, "沙盒执行失败")
        raise
    if not answer or not active():
        raise HTTPException(409, "DSH 沙盒已停止")
    bot_workspaces.record_run(job["bot_id"], config, "沙盒执行完成")
    return answer[0]
