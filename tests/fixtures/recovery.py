"""Simulate interrupted dispatch and recover the original chat turn."""

from uuid import uuid4

from apps.api import chat_worker as text_runtime
from apps.api import db


class WorkerLost(BaseException):
    pass


def submit(client, path, body=None):
    return client.post(
        "/api/v1/" + path,
        json=body or {},
        headers={"Idempotency-Key": uuid4().hex},
    )


def expire(invocation_id):
    with db.command() as conn:
        return conn.execute(
            """UPDATE agent_sessions s SET lease_expires_at=now()-interval '1 second'
               FROM agent_invocations i WHERE i.agent_session_id=s.id AND i.id=%s
                 AND i.dispatched_at IS NOT NULL AND i.claim_token=s.lease_id RETURNING s.id""",
            (invocation_id,),
        ).fetchone()["id"]


def lose_after_intent(config, key, prompt, active):
    assert active()
    config["observe"]("dispatching")
    raise WorkerLost


def deliver_chat():
    queued = text_runtime.claim()
    assert queued
    text_runtime.generate(queued)


def post(client, path, body=None):
    response = submit(client, path, body or {})
    assert response.is_success, response.text
    return response.json()


def conversation(client):
    bot = next(
        b
        for b in client.get("/api/v1/bots").json()
        if b["slug"] == "personal-assistant"
    )
    chat = post(client, "conversations", {"bot_id": bot["id"], "title": "会话恢复验证"})
    return chat, f"conversations/{chat['id']}"
