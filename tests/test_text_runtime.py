from uuid import uuid4

from apps.api import chat_worker as runtime
from apps.api import db


def test_chat_worker_scopes_inputs_and_honors_stop(client, native_reply):
    _, calls = native_reply

    def post(path, data, key=None):
        return client.post(
            "/api/v1/" + path,
            json=data,
            headers={"Idempotency-Key": key or uuid4().hex},
        )

    bot = next(
        b
        for b in client.get("/api/v1/bots").json()
        if b["slug"] == "personal-assistant"
    )

    def chat(project):
        return post(
            "conversations",
            {"bot_id": bot["id"], "project_id": project, "title": "范围验证"},
        ).json()["id"]

    private = chat("atlas")
    project = chat("documents")
    post(f"conversations/{private}/messages", {"text": "PRIVATE_ATLAS_ONLY"})
    runtime.generate(runtime.claim())
    path = f"conversations/{project}/messages"
    key = uuid4().hex
    for _ in range(2):
        assert post(path, {"text": "简单解释摘录"}, key).status_code == 201
    messages = client.get("/api/v1/" + path).json()
    assert len(messages) == 2
    job = runtime.claim()
    assert str(job[0]) == messages[-1]["id"]
    runtime.generate(job)
    assert "PRIVATE_ATLAS_ONLY" not in str(calls[-1]) and "简单解释摘录" in str(
        calls[-1]
    )

    assert post(path, {"text": "确认可取消"}).status_code == 201
    job = runtime.claim()
    assert post(f"messages/{job[0]}/stop", {}).json()["status"] == "cancelled"
    runtime.generate(job)
    assert len(calls) == 2
    assert client.get("/api/v1/" + path).json()[-1]["delivery_status"] == "cancelled"
    assert post(path, {"text": "说明读书计划"}).status_code == 201
    job = runtime.claim()
    with db.transaction() as conn:
        conn.execute(
            "DELETE FROM bot_memberships WHERE bot_id=%s AND project_id='documents'",
            (bot["id"],),
        )
    runtime.generate(job)
    assert len(calls) == 2
    with db.transaction() as conn:
        assert (
            conn.execute(
                "SELECT status FROM chat_deliveries WHERE message_id=%s", (job[0],)
            ).fetchone()["status"]
            == "failed"
        )
