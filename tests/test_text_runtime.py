from uuid import uuid4

from apps.api import db
from apps.extensions import text_runtime as runtime


def test_model_jobs_access_and_replay(client, desktop_dsh):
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

    private = chat("dolphin")
    project = chat("documents")
    post(f"conversations/{private}/messages", {"text": "PRIVATE_DOLPHIN_ONLY"})
    private_result, _ = runtime.claim(compatible=True)
    assert runtime.checkpoint(private_result, "completed", "私有项目结果", 2)
    path = f"conversations/{project}/messages"
    key = uuid4().hex
    for _ in range(2):
        assert post(path, {"text": "简单解释摘录"}, key).status_code == 201
    messages = client.get("/api/v1/" + path).json()
    assert len(messages) == 2
    msg, prompt = runtime.claim(compatible=True)
    assert runtime.claim(compatible=True) is None and str(msg) == messages[-1]["id"]
    assert "PRIVATE_DOLPHIN_ONLY" not in str(prompt) and "简单解释摘录" in str(prompt)
    assert runtime.checkpoint(msg, "generating", "示例", 1)
    assert post(f"messages/{msg}/stop", {}).json()["status"] == "cancelled"
    assert not runtime.checkpoint(msg, "completed", "不会覆盖", 4)
    assert (
        client.get("/api/v1/" + path).json()[-1]["content"]["generation_state"]
        == "cancelled"
    )
    assert post(path, {"text": "说明读书计划"}).status_code == 201
    other, _ = runtime.claim(compatible=True)
    with db.transaction() as c:
        c.execute(
            "DELETE FROM bot_memberships WHERE bot_id=%s AND project_id='documents'",
            (bot["id"],),
        )
    assert not runtime.checkpoint(other, "completed", "被撤权", 2)
    with db.transaction() as c:
        assert (
            c.execute(
                "SELECT status FROM text_jobs WHERE message_id=%s", (other,)
            ).fetchone()["status"]
            == "failed"
        )
