from uuid import uuid4

import pytest

from apps.api import agent_sessions, bot_studio, chat_delivery, db, task_agent, worker
from apps.api.agent_adapter import desktop
from apps.extensions import text_runtime


def test_task_worker_loss_and_no_duplicate_delivery(client, desktop_dsh, monkeypatch):
    def post(path, body):
        return client.post(
            "/api/v1/" + path, json=body, headers={"Idempotency-Key": uuid4().hex}
        )

    bot = next(
        b
        for b in client.get("/api/v1/bots").json()
        if b["slug"] == "personal-assistant"
    )
    for confirmed in (False, True):
        req = post(
            "requests", {"project_id": "dolphin", "title": "核验", "objective": "验证"}
        ).json()
        task = post(
            "tasks",
            {
                "request_id": req["id"],
                "title": "核验",
                "objective": "验证",
                "assignee_bot_id": bot["id"],
                "execution_mode": "dsh_agent",
            },
        ).json()
        assert worker.claim_one()
        _, _, row, item, _ = task_agent.acquire_job()
        with db.transaction() as c:
            agent_sessions.observe(c, item, "dispatching")
            c.execute(
                "UPDATE agent_sessions SET lease_expires_at=now()-interval '1 second' WHERE id=%s",
                (row["id"],),
            )
        monkeypatch.setattr(
            desktop,
            "result",
            lambda *args, confirmed=confirmed: (
                ("已核验的合成回执", 5) if confirmed else None
            ),
        )
        monkeypatch.setattr(
            desktop, "invoke", lambda *args: pytest.fail("不得重新派发")
        )
        assert worker.finish_one()
        assert not worker.finish_one()
        detail = client.get("/api/v1/tasks/" + task["id"]).json()
        assert detail["status"] == ("completed" if confirmed else "unknown_outcome")
        assert len(detail["artifacts"]) == int(confirmed)
        assert post(f"tasks/{task['id']}/retry", {"reason": "重试"}).status_code == 409


def test_chat_worker_loss_and_offline_provision(client, desktop_dsh, monkeypatch):
    bot = next(
        b
        for b in client.get("/api/v1/bots").json()
        if b["slug"] == "personal-assistant"
    )

    def post(path, body=None):
        return client.post(
            "/api/v1/" + path, json=body or {}, headers={"Idempotency-Key": uuid4().hex}
        )

    desktop_dsh["available"] = False
    chat = post(
        "conversations", {"bot_id": bot["id"], "project_id": "dolphin", "title": "恢复"}
    ).json()
    assert chat["agent_state"] == "runtime_unavailable"
    desktop_dsh["available"] = True
    assert post(f"conversations/{chat['id']}/agent-session").json()["status"] == "ready"
    user = post(f"conversations/{chat['id']}/messages", {"text": "合成请求"}).json()
    assert text_runtime.claim(compatible=True)
    with db.transaction() as c:
        item = c.execute(
            "SELECT * FROM agent_invocations WHERE assistant_message_id=%s",
            (user["assistant_message_ids"][0],),
        ).fetchone()
        agent_sessions.observe(c, item, "dispatching")
    monkeypatch.setattr(desktop, "result", lambda *_: None)
    text_runtime.recover_native_jobs()
    text_runtime.recover_native_jobs()
    saved = client.get(f"/api/v1/agent-invocations/{item['id']}").json()
    assert saved["status"] == "unknown_outcome"
    assert (
        post(
            f"conversations/{chat['id']}/invocations/{user['invocation_ids'][0]}/retry"
        ).status_code
        == 409
    )
    assert not text_runtime.claim(compatible=True)


def test_legacy_chat_requires_explicit_reset_and_keeps_demo_message(
    client, desktop_dsh
):
    with db.transaction() as c:
        bot = c.execute("SELECT * FROM bots WHERE slug='personal-assistant'").fetchone()
        chat = c.execute(
            """INSERT INTO conversations(bot_id,owner_id,project_id,title,profile_version_id)
               VALUES(%s,%s,'dolphin','历史对话',%s) RETURNING *""",
            (bot["id"], db.OWNER, bot["current_profile_version_id"]),
        ).fetchone()
        message = chat_delivery.insert_message(
            c, chat, 1, "bot", bot["id"], {"text": "历史演示回执", "source": "demo"}
        )

    url = f"/api/v1/conversations/{chat['id']}"

    def post(suffix, body=None):
        return client.post(
            url + suffix, json=body or {}, headers={"Idempotency-Key": uuid4().hex}
        )

    assert client.get(url + "/agent-session").json() is None
    assert post("/agent-session").status_code == 409
    assert post("/messages", {"text": "讨论一本书"}).is_success
    assert client.get(url + "/agent-session").json() is None
    replies = client.get(url + "/messages").json()
    assert replies[-1]["delivery_status"] == "failed"
    assert "重置" in replies[-1]["content"]["text"]
    assert post("/reset-agent-context").json()["status"] == "ready"
    original = client.get(url + "/messages").json()[0]
    assert original["id"] == str(message["id"])
    assert original["content"] == message["content"]


def test_reporter_migrates_open_native_chat_and_routes_each_message(
    client, desktop_dsh
):
    with db.command() as c:
        bot = c.execute("SELECT * FROM bots WHERE slug='dolphin-reporter'").fetchone()
        old = c.execute(
            "SELECT id FROM bot_profile_versions WHERE bot_id=%s AND version_number=1",
            (bot["id"],),
        ).fetchone()["id"]
        c.execute(
            "UPDATE bots SET current_profile_version_id=%s WHERE id=%s",
            (old, bot["id"]),
        )
        chat = c.execute(
            """INSERT INTO conversations(bot_id,owner_id,title,project_id,profile_version_id,
               dsh_workspace_id,dsh_session_id,dsh_selection) VALUES(%s,%s,'旧报表对话','dolphin',%s,
               'test-workspace',%s,'{}') RETURNING *""",
            (bot["id"], db.OWNER, old, "session-pao-" + str(uuid4())),
        ).fetchone()
        prior = chat_delivery.insert_message(
            c, chat, 1, "bot", bot["id"], {"source": "system", "text": "历史帮助回复"}
        )
        protected = c.execute(
            """INSERT INTO conversations(bot_id,owner_id,title,project_id,profile_version_id)
               VALUES(%s,%s,'早期演示','dolphin',%s) RETURNING id""",
            (bot["id"], db.OWNER, old),
        ).fetchone()["id"]
        bot_studio.upgrade_reporter_chat(c)
        updated = c.execute(
            "SELECT profile_version_id,agent_state,dsh_session_id FROM conversations WHERE id=%s",
            (chat["id"],),
        ).fetchone()
        assert (
            updated["profile_version_id"] != old
            and updated["agent_state"] == "provisioning"
        )
        assert updated["dsh_session_id"] is None
        assert (
            c.execute(
                "SELECT profile_version_id FROM conversations WHERE id=%s", (protected,)
            ).fetchone()["profile_version_id"]
            == old
        )

    reset = client.post(
        f"/api/v1/conversations/{protected}/reset-agent-context",
        headers={"Idempotency-Key": uuid4().hex},
    )
    assert reset.is_success
    with db.transaction() as c:
        pinned = c.execute(
            "SELECT profile_version_id FROM conversations WHERE id=%s", (protected,)
        ).fetchone()
        assert pinned["profile_version_id"] == updated["profile_version_id"]

    url = f"/api/v1/conversations/{chat['id']}/messages"

    def send(text):
        assert client.post(
            url, json={"text": text}, headers={"Idempotency-Key": uuid4().hex}
        ).is_success
        return client.get(url).json()[-1]

    queued = send("你是谁")
    assert (
        queued["delivery_status"] == "queued" and queued["content"]["runtime"] == "dsh"
    )
    reply_id, _ = text_runtime.claim(compatible=True)
    assert text_runtime.checkpoint(reply_id, "completed", "路由测试回执", 3)
    rows = client.get(url).json()
    assert rows[0]["id"] == str(prior["id"]) and rows[0]["content"] == prior["content"]
    assert (
        rows[-1]["delivery_status"] == "completed"
        and rows[-1]["content"]["runtime"] == "dsh"
    )
    desktop_dsh["available"] = False
    report = send("最近报表")
    assert report["content"]["source"] == "pilot_report"
    offline = send("介绍一下你的职责")
    assert (
        offline["delivery_status"] == "failed"
        and "模型连接" in offline["content"]["text"]
    )
    with db.transaction() as c:
        routes = c.execute(
            """SELECT runtime_snapshot->>'runtime_adapter_id' AS adapter, agent_invocation_id IS NOT NULL AS native
               FROM chat_invocations WHERE conversation_id=%s ORDER BY created_at""",
            (chat["id"],),
        ).fetchall()
        assert routes[:2] == [
            {"adapter": "dsh", "native": True},
            {"adapter": "builtin.service", "native": False},
        ]
