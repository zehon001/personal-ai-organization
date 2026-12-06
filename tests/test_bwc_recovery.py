from uuid import uuid4

import pytest

from apps.api import agent_sessions, chat_delivery, db, dsh_agent, worker
from apps.api import chat_worker as text_runtime
from apps.api.agent_adapter import desktop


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
            {"project_id": "atlas", "title": "核验", "objective": "验证"},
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
        {"bot_id": bot["id"], "project_id": "atlas", "title": "恢复"},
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
    assert not text_runtime.claim()


def test_thread_runtime_unavailable_and_unknown_preserve_branch(
    client, desktop_dsh, monkeypatch
):
    bot = personal_assistant(client)
    chat = submit(
        client,
        "conversations",
        {"bot_id": bot["id"], "project_id": "atlas", "title": "运行恢复"},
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
    assert (
        "无法读取 DSH Desktop 的模型或权限目录"
        in detail["messages"][-1]["content"]["text"]
    )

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
    assert text_runtime.claim() is None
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
