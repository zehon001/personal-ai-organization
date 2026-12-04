from uuid import uuid4

import pytest

from apps.api import agent_sessions, chat_delivery, db, dsh_agent, worker
from apps.api.agent_adapter import desktop
from apps.extensions import text_runtime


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
    queued = text_runtime.claim(compatible=True)
    assert queued
    text_runtime.generate(None, queued)


def personal_assistant(client):
    return next(
        b
        for b in client.get("/api/v1/bots").json()
        if b["slug"] == "personal-assistant"
    )


def test_task_worker_loss_and_no_duplicate_delivery(client, desktop_dsh, monkeypatch):
    bot = personal_assistant(client)
    for confirmed in (False, True):
        req = submit(
            client,
            "requests",
            {"project_id": "dolphin", "title": "核验", "objective": "验证"},
        ).json()
        task = submit(
            client,
            "tasks",
            {
                "request_id": req["id"],
                "title": "核验",
                "objective": "验证",
                "assignee_bot_id": bot["id"],
                "execution_mode": "agent_runtime",
            },
        ).json()
        assert worker.claim_one()
        assert worker.finish_one()
        monkeypatch.setattr(desktop, "invoke", lose_after_intent)
        with pytest.raises(WorkerLost):
            worker.finish_one()
        with db.transaction() as conn:
            item = conn.execute(
                """SELECT i.id,i.idempotency_key,s.native_session_id FROM agent_invocations i
                   JOIN agent_sessions s ON s.id=i.agent_session_id JOIN task_runs r ON r.id=s.task_run_id
                   WHERE r.task_id=%s""",
                (task["id"],),
            ).fetchone()
        expire(item["id"])

        def receipt(config, key, item=item, confirmed=confirmed):
            assert (
                config["session_id"] == item["native_session_id"]
                and key == item["idempotency_key"]
            )
            return ("已核验的合成回执", 5) if confirmed else None

        monkeypatch.setattr(desktop, "result", receipt)
        monkeypatch.setattr(desktop, "invoke", lambda *_: pytest.fail("不得重新派发"))
        assert worker.finish_one()
        assert not worker.finish_one()
        detail = client.get("/api/v1/tasks/" + task["id"]).json()
        assert detail["status"] == ("completed" if confirmed else "unknown_outcome")
        assert len(detail["artifacts"]) == int(confirmed)
        assert (
            submit(client, f"tasks/{task['id']}/retry", {"reason": "重试"}).status_code
            == 409
        )
        if not confirmed:
            from apps.api.runtime import digest

            monkeypatch.setattr(
                desktop,
                "result",
                lambda config, key: receipt(config, key, confirmed=True),
            )
            endpoint = f"tasks/{task['id']}/reconcile"
            body = {"outcome": "verified_receipt", "reason": "核对原回执"}
            assert (
                submit(
                    client, endpoint, {**body, "receipt_checksum": "0" * 64}
                ).status_code
                == 409
            )
            matched = submit(
                client,
                endpoint,
                {
                    **body,
                    "receipt_checksum": digest("已核验的合成回执"),
                },
            )
            assert matched.is_success and matched.json()["status"] == "completed"
            final = client.get("/api/v1/tasks/" + task["id"]).json()
            assert len(final["runs"]) == len(final["artifacts"]) == 1
            assert final["runs"][0]["agent_invocation_id"] == str(item["id"])


def test_chat_worker_loss_and_offline_provision(client, desktop_dsh, monkeypatch):
    bot = personal_assistant(client)
    desktop_dsh["available"] = False
    chat = submit(
        client,
        "conversations",
        {"bot_id": bot["id"], "project_id": "dolphin", "title": "恢复"},
    ).json()
    path = f"conversations/{chat['id']}"
    assert chat["agent_state"] is None
    assert client.get(f"/api/v1/{path}/agent-session").json() is None
    user = submit(client, path + "/messages", {"text": "合成请求"}).json()
    deliver_chat()
    assert (
        client.get(f"/api/v1/{path}/messages").json()[-1]["delivery_status"] == "failed"
    )
    retry = path + f"/invocations/{user['invocation_ids'][0]}/retry"
    desktop_dsh["available"] = True
    assert submit(client, retry).is_success
    monkeypatch.setattr(desktop, "invoke", lose_after_intent)
    with pytest.raises(WorkerLost):
        deliver_chat()
    item_id = client.get(f"/api/v1/{path}/messages").json()[-1]["invocation"][
        "agent_invocation_id"
    ]
    expire(item_id)
    monkeypatch.setattr(desktop, "result", lambda *_: None)
    text_runtime.recover_agent_jobs()
    text_runtime.recover_agent_jobs()
    saved = client.get(f"/api/v1/agent-invocations/{item_id}").json()
    assert saved["status"] == "unknown_outcome"
    assert submit(client, retry).status_code == 409
    assert not text_runtime.claim(compatible=True)


def test_thread_runtime_unavailable_and_unknown_preserve_branch(
    client, desktop_dsh, monkeypatch
):
    bot = personal_assistant(client)
    chat = submit(
        client,
        "conversations",
        {"bot_id": bot["id"], "project_id": "dolphin", "title": "运行恢复"},
    ).json()
    main_path = f"conversations/{chat['id']}"
    with db.command() as conn:
        root = chat_delivery.insert_message(
            conn, chat, 1, "owner", db.OWNER, {"text": "合成根消息"}
        )
    topic = submit(client, f"messages/{root['id']}/threads").json()
    topic_path = f"/api/v1/threads/{topic['id']}"

    def send(text):
        result = submit(
            client, main_path + "/messages", {"text": text, "thread_id": topic["id"]}
        )
        assert result.status_code == 201, result.text
        return result.json()

    desktop_dsh["available"] = False
    offline = send("暂时离线")
    deliver_chat()
    detail = client.get(topic_path).json()
    assert detail["root"]["id"] == str(root["id"])
    assert detail["runtime_state"] == "runtime_unavailable"
    assert [m["delivery_status"] for m in detail["messages"]] == ["sent", "failed"]
    assert "无法连接桌面 DSH" in detail["messages"][-1]["content"]["text"]

    def ready_reply(config, key, prompt, active):
        assert active() and "合成根消息" in str(prompt)
        config["observe"]("dispatching")
        return "恢复完成", 1

    desktop_dsh["available"] = True
    retry_path = main_path + f"/invocations/{offline['invocation_ids'][0]}/retry"
    retry = submit(client, retry_path).json()
    assert retry["id"] == offline["assistant_message_ids"][0]
    monkeypatch.setattr(desktop, "invoke", ready_reply)
    deliver_chat()
    ready = client.get(topic_path).json()
    assert ready["runtime_state"] == "available"

    def disconnected(*_):
        raise dsh_agent.DSHErr("无法连接桌面 DSH", code="bridge/unavailable")

    offline_queued = send("领取后连接中断")
    monkeypatch.setattr(desktop, "invoke", disconnected)
    deliver_chat()
    unavailable = client.get(topic_path).json()
    assert unavailable["runtime_state"] == "runtime_unavailable"
    assert unavailable["agent_session"]["id"] == ready["agent_session"]["id"]
    assert (
        unavailable["messages"][-1]["id"] == offline_queued["assistant_message_ids"][0]
    )

    user = send("核验原请求")
    later = send("排队中的下一轮")
    monkeypatch.setattr(desktop, "invoke", lose_after_intent)
    with pytest.raises(WorkerLost):
        deliver_chat()
    detail = client.get(topic_path).json()
    item_id = next(
        m for m in detail["messages"] if m["id"] == user["assistant_message_ids"][0]
    )["invocation"]["agent_invocation_id"]
    expire(item_id)
    monkeypatch.setattr(desktop, "result", lambda *_: None)
    text_runtime.recover_agent_jobs()
    assert text_runtime.claim(compatible=True) is None
    assert (
        submit(
            client, main_path + f"/invocations/{user['invocation_ids'][0]}/retry"
        ).status_code
        == 409
    )
    with db.transaction() as conn:
        assert agent_sessions.current(conn, chat["id"], bot["id"]) is None
    detail = client.get(topic_path).json()
    assert detail["runtime_state"] == "unknown_outcome"
    assert detail["agent_session"]["id"] == ready["agent_session"]["id"]
    assert len(detail["messages"]) == 8
    assert detail["messages"][-1]["id"] == later["assistant_message_ids"][0]
    assert detail["messages"][-1]["delivery_status"] == "queued"


def test_legacy_chat_requires_explicit_reset_and_keeps_demo_message(
    revision_99_database, request
):
    with db.command() as conn:
        bot = conn.execute(
            "SELECT * FROM bots WHERE slug='personal-assistant'"
        ).fetchone()
        chat = conn.execute(
            """INSERT INTO conversations(bot_id,owner_id,project_id,title,profile_version_id,
                 dsh_session_id,dsh_workspace_id,dsh_selection)
               VALUES (%s,%s,'dolphin','历史对话',%s,'legacy-native','legacy-workspace','{}') RETURNING *""",
            (bot["id"], db.OWNER, bot["current_profile_version_id"]),
        ).fetchone()
        message = chat_delivery.insert_message(
            conn,
            chat,
            1,
            "bot",
            bot["id"],
            {"text": "历史演示回执", "source": "demo"},
        )
    client = request.getfixturevalue("client")
    path = f"conversations/{chat['id']}"
    state = client.get(f"/api/v1/{path}/agent-session").json()
    assert (
        state["status"] == "needs_reset"
        and state["native_session_id"] == "legacy-native"
    )
    assert submit(client, path + "/messages", {"text": "讨论一本书"}).is_success
    replies = client.get(f"/api/v1/{path}/messages").json()
    assert (
        replies[-1]["delivery_status"] == "failed"
        and "重置" in replies[-1]["content"]["text"]
    )
    reset = submit(client, path + "/reset-agent-context").json()
    assert reset["status"] == "provisioning" and reset["generation"] == 2
    assert reset["native_session_id"] is None
    original = client.get(f"/api/v1/{path}/messages").json()[0]
    assert (
        original["id"] == str(message["id"])
        and original["content"] == message["content"]
    )


def test_startup_upgrades_revision_99_and_repeats(revision_99_database, request):
    from apps.api.main import initialize

    def ledger():
        with db.transaction() as conn:
            return conn.execute(
                "SELECT * FROM pao_migrations ORDER BY version"
            ).fetchall()

    with db.transaction() as conn:
        original = conn.execute(
            "SELECT * FROM bot_profile_versions ORDER BY id"
        ).fetchall()
        assert (
            conn.execute(
                "SELECT to_regclass('effective_profile_versions') name"
            ).fetchone()["name"]
            is None
        )
    before = ledger()
    assert before[-1]["version"] == 99
    initialize()
    after = ledger()
    assert after[: len(before)] == before
    assert [row["version"] for row in after[len(before) :]] == list(range(100, 107))
    client = request.getfixturevalue("client")
    directory = client.get("/api/v1/agent-runtime/instances")
    assert directory.status_code == 200
    assert [row["agent_type_id"] for row in directory.json()] == ["dsh.desktop"]
    initialize()
    assert ledger() == after
    with db.transaction() as conn:
        assert (
            conn.execute("SELECT * FROM bot_profile_versions ORDER BY id").fetchall()
            == original
        )


def test_reporter_migrates_open_native_chat_and_routes_each_message(
    revision_99_database, desktop_dsh, request, monkeypatch
):
    from apps.api.main import initialize
    from scripts.migrations import profile_cards, profile_instructions

    with db.command() as c:
        versions = c.execute(
            "SELECT version FROM pao_migrations WHERE version>=99 ORDER BY version"
        ).fetchall()
        assert [row["version"] for row in versions] == [99]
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
        from scripts.migrations.service_chat import upgrade_reporter_chat

        upgrade_reporter_chat(c)
        raw = c.execute(
            "SELECT profile FROM bot_profile_versions WHERE bot_id=%s ORDER BY version_number DESC LIMIT 1",
            (bot["id"],),
        ).fetchone()["profile"]
        assert raw["context"]["context_sections"][:2] == ["role", "persona"]
        profile_cards.migrate(c)
        profile_instructions.migrate(c)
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

    initialize()
    with db.transaction() as c:
        versions = c.execute(
            "SELECT version FROM pao_migrations WHERE version>=99 ORDER BY version"
        ).fetchall()
        assert [row["version"] for row in versions] == list(range(99, 107))

    client = request.getfixturevalue("client")

    def reply(config, key, prompt, active):
        assert active()
        for event in ("dispatching", "accepted", "turn.started"):
            config["observe"](event)
        return "路由测试回执", 3

    monkeypatch.setattr(desktop, "invoke", reply)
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
        queued["delivery_status"] == "queued"
        and queued["content"]["runtime"] == "agent"
    )
    claimed = text_runtime.claim(compatible=True)
    assert claimed is not None
    text_runtime.generate(None, claimed)
    rows = client.get(url).json()
    assert rows[0]["id"] == str(prior["id"]) and rows[0]["content"] == prior["content"]
    assert (
        rows[-1]["delivery_status"] == "completed"
        and rows[-1]["content"]["runtime"] == "agent"
    )
    desktop_dsh["available"] = False
    report = send("最近报表")
    assert report["content"]["source"] == "pilot_report"
    queued = send("介绍一下你的职责")
    assert queued["delivery_status"] == "queued"

    def disconnected(config):
        raise dsh_agent.DSHErr("桌面 DSH 已断开", code="bridge/unavailable")

    monkeypatch.setattr(desktop, "resume", disconnected)
    claimed = text_runtime.claim(compatible=True)
    assert claimed is not None
    text_runtime.generate(None, claimed)
    offline = client.get(url).json()[-1]
    assert (
        offline["delivery_status"] == "failed"
        and "不可用" in offline["content"]["text"]
    )

    with db.transaction() as c:
        routes = c.execute(
            """SELECT runtime_snapshot->>'runtime_adapter_id' AS adapter, agent_invocation_id IS NOT NULL AS native
               FROM chat_invocations WHERE conversation_id=%s ORDER BY created_at""",
            (chat["id"],),
        ).fetchall()
        assert routes[:2] == [
            {"adapter": "pao-agent", "native": True},
            {"adapter": "builtin.service", "native": False},
        ]
