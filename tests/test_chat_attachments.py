"""Atomic message-bound attachment intake, replay, historical reads and scopes."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi import HTTPException

from apps.api import bot_studio, chat_delivery, chat_prompt, db
from apps.api.profile_schema import profile_for
from apps.api.runtime import digest
from tests.test_bot_profiles import command
from tests.test_phase1_chat import conversation, messages, registry, send

pytestmark = pytest.mark.usefixtures("desktop_dsh")
TEXT = {"name": "输入.txt", "mime_type": "text/plain", "content": "附件中的合成资料"}
MARKDOWN = {"name": "补充.md", "mime_type": "text/markdown", "content": "# 验收资料"}


def counts(chat_id):
    with db.transaction() as conn:
        return conn.execute(
            """SELECT (SELECT count(*) FROM messages WHERE conversation_id=%s) AS messages,
               (SELECT count(*) FROM message_attachments a JOIN messages m ON m.id=a.message_id
                WHERE m.conversation_id=%s) AS attachments""",
            (chat_id, chat_id),
        ).fetchone()


def test_multiple_attachments_atomic_send_and_concurrent_replay(client):
    chat = conversation(client, registry(client)["personal-assistant"]["id"])
    body = {
        "text": "读取两份资料",
        "attachments": [TEXT, MARKDOWN],
        "client_message_id": str(uuid4()),
    }
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: send(client, chat, **body), range(2)))
    assert all(r.status_code == 201 for r in results), [r.text for r in results]
    first = results[0].json()
    assert results[1].json() == first
    assert counts(chat["id"]) == {"messages": 2, "attachments": 2}
    assert {a["message_id"] for a in first["attachments"]} == {first["id"]}
    assert {a["name"] for a in first["attachments"]} == {TEXT["name"], MARKDOWN["name"]}
    assert all("content" not in a for a in first["attachments"])
    persisted = messages(client, chat)[0]
    assert {a["id"] for a in persisted["attachments"]} == {
        a["id"] for a in first["attachments"]
    }
    for attachment in persisted["attachments"]:
        view = client.get("/api/v1/attachments/" + attachment["id"])
        assert view.status_code == 200
        expected = TEXT if attachment["name"] == TEXT["name"] else MARKDOWN
        assert view.json()["content"] == expected["content"]
    assert send(client, chat, **{**body, "attachments": [TEXT]}).status_code == 409
    assert counts(chat["id"])["attachments"] == 2


def test_attachment_only_message_and_readonly_historical_attachment(client):
    chat = conversation(client, registry(client)["personal-assistant"]["id"])
    response = send(client, chat, attachments=[TEXT])
    assert response.status_code == 201, response.text
    assert response.json()["content"]["text"] == ""
    reply = messages(client, chat)[-1]
    assert reply["delivery_status"] == "queued"
    attachment_id = response.json()["attachments"][0]["id"]
    assert (
        client.post(
            f"/api/v1/messages/{response.json()['id']}/attachments", json=MARKDOWN
        ).status_code
        == 405
    )
    # Rows written by the former historical-message API keep their ID and association.
    with db.transaction() as conn:
        legacy = conn.execute(
            """INSERT INTO message_attachments(message_id,name,mime_type,content,byte_size,checksum)
               VALUES(%s,%s,%s,%s,%s,%s) RETURNING id""",
            (
                response.json()["id"],
                MARKDOWN["name"],
                MARKDOWN["mime_type"],
                MARKDOWN["content"],
                len(MARKDOWN["content"].encode()),
                digest(MARKDOWN["content"]),
            ),
        ).fetchone()
    historic = client.get(
        f"/api/v1/messages/{response.json()['id']}/attachments"
    ).json()
    assert {a["id"] for a in historic} == {attachment_id, str(legacy["id"])}
    assert (
        client.get("/api/v1/attachments/" + str(legacy["id"])).json()["content"]
        == MARKDOWN["content"]
    )
    assert len(messages(client, chat)[0]["attachments"]) == 2


def test_large_file_is_accepted_without_charging_its_contents_to_prompt_budget(client):
    chat = conversation(client, registry(client)["personal-assistant"]["id"])
    content = "合成资料" * 5000
    assert len(content.encode()) == 60000
    result = send(
        client, chat, text="按需读取文件", attachments=[{**TEXT, "content": content}]
    )
    assert result.status_code == 201, result.text
    assert result.json()["attachments"][0]["byte_size"] == 60000
    assert counts(chat["id"]) == {"messages": 2, "attachments": 1}


def test_invalid_files_and_limits_create_no_message_or_attachment(client):
    chat = conversation(client, registry(client)["personal-assistant"]["id"])
    invalid = [
        [{**TEXT, "name": "输入.pdf"}],
        [{**TEXT, "name": "../输入.txt"}],
        [{**TEXT, "name": "输入\x7f.txt"}],
        [{**TEXT, "name": "token=synthetic-secret.txt"}],
        [{**TEXT, "mime_type": "application/pdf"}],
        [{**TEXT, "mime_type": "text/markdown"}],
        [{**TEXT, "content": ""}],
        [{**TEXT, "content": "中" * 21846}],
        [{**TEXT, "content": "\x00"}],
        [{**TEXT, "content": "<SCRIPT>bad</SCRIPT>"}],
        [{**TEXT, "content": "EICAR-STANDARD-ANTIVIRUS-TEST-FILE"}],
        [{**TEXT, "content": "password=synthetic-secret"}],
        [{**TEXT, "content": "a" * 60000}] * 5,
        [TEXT] * 11,
    ]
    for attachments in invalid:
        result = send(client, chat, text="无效资料", attachments=attachments)
        assert result.status_code == 422, result.text
        assert counts(chat["id"]) == {"messages": 0, "attachments": 0}
    missing_key = client.post(
        f"/api/v1/conversations/{chat['id']}/messages", json={"attachments": [TEXT]}
    )
    assert missing_key.status_code == 422


def test_message_failure_rolls_back_attachments_and_same_draft_can_retry(
    client, monkeypatch
):
    chat = conversation(client, registry(client)["personal-assistant"]["id"])
    body = {
        "text": "保留草稿",
        "attachments": [TEXT, MARKDOWN],
        "client_message_id": str(uuid4()),
    }

    def fail(*_, **__):
        raise HTTPException(503, "模拟消息创建失败")

    with monkeypatch.context() as patch:
        patch.setattr(chat_delivery, "invoke", fail)
        result = send(client, chat, **body)
        assert result.status_code == 503
        assert counts(chat["id"]) == {"messages": 0, "attachments": 0}
    retried = send(client, chat, **body)
    assert retried.status_code == 201, retried.text
    assert counts(chat["id"]) == {"messages": 2, "attachments": 2}


def test_pinned_reference_budget_checked_before_runtime_dispatch(client, native_reply):
    from apps.api import chat_worker

    _, calls = native_reply
    bot = registry(client)["personal-assistant"]
    memory = command(
        client,
        "memory/candidates",
        {
            "bot_id": bot["id"],
            "project_id": "atlas",
            "statement": "用于附件预算验证的固定记忆",
            "source_ref": "owner:attachment-budget-check",
        },
    )
    assert memory.status_code == 201, memory.text
    promoted = command(
        client, f"memories/{memory.json()['id']}/promote", {"reason": "核对来源"}
    )
    assert promoted.status_code == 200, promoted.text
    base = f"bots/{bot['id']}/profile"
    draft = client.get("/api/v1/" + base + "/draft").json()
    draft["profile"]["memory_policy"].update(
        {"enabled": True, "read_scope_refs": ["private_bot"]}
    )
    draft["profile"]["organization_context"]["context_sections"].append("memory")
    saved = command(
        client,
        base + "/draft",
        {"expected_revision": draft["revision"], "profile": draft["profile"]},
        method="PUT",
    )
    assert saved.status_code == 200, saved.text
    published = command(
        client,
        base + "/publish",
        {
            "expected_revision": saved.json()["revision"],
            "change_reason": "固定记忆预算验收",
        },
    )
    assert published.status_code == 200, published.text
    chat = conversation(client, bot["id"])
    refs = {"memory_refs": [memory.json()["id"]]}
    with db.transaction() as conn:
        stored = conn.execute("SELECT * FROM bots WHERE id=%s", (bot["id"],)).fetchone()
        version = bot_studio.lookup_version(conn, stored, chat["profile_version_id"])
        profile = profile_for(version)
    # Only the user text and short file manifest count towards the PAO prompt budget.
    candidate = None
    for length in range(profile.organization_context.context_token_budget):
        text = "中" * (length + 1)
        try:
            chat_prompt.native_session_prompt(
                profile,
                text,
                project="atlas",
                include_project=True,
                attachments=[TEXT],
            )
        except HTTPException:
            break
        candidate = text
    assert candidate is not None
    with pytest.raises(HTTPException, match="超出预算"):
        chat_prompt.native_session_prompt(
            profile,
            candidate,
            project="atlas",
            include_project=True,
            attachments=[TEXT],
            authorized_refs=refs,
        )
    result = send(client, chat, text=candidate, attachments=[TEXT])
    assert result.is_success, result.status_code
    with db.transaction() as conn:
        pinned = conn.execute(
            "SELECT context_snapshot FROM agent_sessions WHERE conversation_id=%s",
            (chat["id"],),
        ).fetchone()["context_snapshot"]
        assert pinned["memory_refs"] == refs["memory_refs"]
    chat_worker.generate(chat_worker.claim())
    reply = messages(client, chat)[-1]
    assert reply["delivery_status"] == "failed"
    assert "超出预算" in reply["content"]["text"]
    assert calls == []
    assert counts(chat["id"]) == {"messages": 2, "attachments": 1}


def test_attachment_conversation_bot_and_project_isolation(client):
    bots = registry(client)
    chat = conversation(client, bots["personal-assistant"]["id"])
    other = conversation(client, bots["evidence-reviewer"]["id"])
    result = send(client, chat, text="私有资料", attachments=[TEXT])
    assert result.status_code == 201, result.text
    message_id = result.json()["id"]
    attachment_id = result.json()["attachments"][0]["id"]
    assert (
        client.get(
            f"/api/v1/conversations/{other['id']}/messages/{message_id}"
        ).status_code
        == 404
    )
    own = send(client, other, text="另一位 Bot 的消息")
    assert own.status_code == 201
    assert all(not message["attachments"] for message in messages(client, other))
    assert (
        send(
            client,
            other,
            text="不能引用别的附件 ID",
            attachments=[{"attachment_id": attachment_id}],
        ).status_code
        == 422
    )
    fixed = conversation(client, bots["knowledge-member"]["id"])
    assert send(client, fixed, text="读取资料", attachments=[TEXT]).status_code == 422
    assert counts(fixed["id"]) == {"messages": 0, "attachments": 0}
    with db.transaction() as conn:
        conn.execute(
            "UPDATE bot_memberships SET valid_until=now() WHERE bot_id=%s AND project_id=%s",
            (chat["bot_id"], chat["project_id"]),
        )
    assert client.get("/api/v1/attachments/" + attachment_id).status_code == 403
    assert client.get(f"/api/v1/messages/{message_id}/attachments").status_code == 403
