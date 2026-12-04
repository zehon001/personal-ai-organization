"""Process draft trials independently from message and business queues."""

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from apps.api import (
    bot_workspaces,
    chat_images,
    chat_prompt,
    chat_registry,
    db,
    dsh_agent,
    execution_ledger,
    profile_instructions,
)
from apps.api.agent_adapter import desktop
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
                execution_ledger.MAX_BOT_RUNNING,
                db.OWNER,
                execution_ledger.MAX_OWNER_RUNNING,
            ),
        ).fetchone()
        if job:
            if not local:
                job["runtime_snapshot"] = {
                    **job["runtime_snapshot"],
                    "session_id": f"session-pao-preview-{job['id']}",
                    "request_id": f"preview-{job['id']}",
                    "native_dispatched": False,
                }
            c.execute(
                "UPDATE profile_sandbox_tests SET status='running',runtime_snapshot=%s WHERE id=%s",
                (Jsonb(job["runtime_snapshot"]), job["id"]),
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
            messages = chat_prompt.native_session_prompt(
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
        if job["runtime_snapshot"].get("runtime_adapter_id") == dsh_agent.ADAPTER:
            raise  # The Worker reconciles this trial's dispatch marker and original request.
        status, result = "failed", "沙盒未能完成回复，请检查连接与上下文预算。"
    with db.transaction() as c:
        c.execute(
            """UPDATE profile_sandbox_tests SET status=%s,result=%s,context_preview=%s,completed_at=now()
               WHERE id=%s AND status='running'""",
            (status, result, Jsonb(preview) if preview else None, job["id"]),
        )
    return True


def native_trial(job, messages, snapshot):
    def observe(kind):
        if kind == "dispatching":
            with db.command() as conn:
                if not conn.execute(
                    """UPDATE profile_sandbox_tests SET runtime_snapshot=runtime_snapshot ||
                         '{"native_dispatched":true}'::jsonb WHERE id=%s AND status='running' RETURNING id""",
                    (job["id"],),
                ).fetchone():
                    raise HTTPException(409, "原草稿测试已停止，不再派发")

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
        answer = dsh_agent.native_turn(
            {**config, "observe": observe}, f"preview-{job['id']}", messages, active
        )
    except dsh_agent.DSHErr:
        bot_workspaces.record_run(
            job["bot_id"], config.get("workspace_path"), "沙盒执行失败"
        )
        raise
    if not answer or not active():
        raise HTTPException(409, "DSH 沙盒已停止")
    bot_workspaces.record_run(
        job["bot_id"], config.get("workspace_path"), "沙盒执行完成"
    )
    return answer[0]


def recover_execution(identity):
    """Retain uncertain trial identity while releasing its abandoned running quota."""
    with db.command() as conn:
        job = conn.execute(
            "SELECT * FROM profile_sandbox_tests WHERE id=%s FOR UPDATE",
            (identity["id"],),
        ).fetchone()
        if not job or (
            job["status"] != "running"
            and not job["runtime_snapshot"].get("outcome_uncertain")
        ):
            return True
        config = job["runtime_snapshot"]
        uncertain = False
        status, text = "failed", "执行在派发前退出，可以重新测试。"
        if config.get("native_dispatched", config.get("runtime_adapter_id") == "dsh"):
            try:
                if job["project_id"]:
                    db.authorize_project(conn, job["project_id"], job["bot_id"])
                final = desktop.result(
                    {**config, "session_id": f"session-pao-preview-{job['id']}"},
                    f"preview-{job['id']}",
                )
                if final:
                    status, text = "completed", final[0]
                else:
                    uncertain = True
            except dsh_agent.DSHErr as error:
                if error.code in ("turn-failed", "turn-interrupted"):
                    text = error.detail
                else:
                    uncertain = True
            except INFERENCE_ERRORS:
                uncertain = True
            except HTTPException:
                uncertain = True
        if uncertain:
            text = "原草稿测试结果待核验，原请求已保留，禁止自动重发。"
        conn.execute(
            """UPDATE profile_sandbox_tests SET status=%s,result=%s,completed_at=now(),
                 runtime_snapshot=runtime_snapshot || %s WHERE id=%s""",
            (status, text, Jsonb({"outcome_uncertain": uncertain}), job["id"]),
        )
        return not uncertain


def recover_native_jobs():
    with db.transaction() as conn:
        jobs = conn.execute(
            """SELECT id FROM profile_sandbox_tests
               WHERE runtime_snapshot->>'runtime_adapter_id'='dsh'
               AND (status='running' OR runtime_snapshot @> '{"outcome_uncertain":true}')"""
        ).fetchall()
    pending = []
    for job in jobs:
        identity = {"kind": "sandbox", "id": job["id"]}
        if not recover_execution(identity):
            pending.append(identity)
    return pending
