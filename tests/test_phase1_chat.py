import io
from uuid import uuid4

import pytest
from PIL import Image, PngImagePlugin

from apps.api import db
from apps.extensions import text_runtime
from tests.test_bot_profiles import command

pytestmark = pytest.mark.usefixtures("desktop_dsh")


def registry(client):
    return {b["slug"]: b for b in client.get("/api/v1/bots").json()}


def conversation(client, bot_id, project="dolphin"):
    r = command(
        client,
        "conversations",
        {"bot_id": bot_id, "project_id": project, "title": "Phase 1 测试"},
    )
    assert r.status_code == 201, r.text
    return r.json()


def image_bytes(with_metadata=False):
    out = io.BytesIO()
    info = PngImagePlugin.PngInfo()
    if with_metadata:
        info.add_text("Comment", "metadata-must-be-removed")
    Image.new("RGB", (24, 18), "#236444").save(out, format="PNG", pnginfo=info)
    return out.getvalue()


def send(client, chat, **values):
    return command(client, "conversations/" + chat["id"] + "/messages", values)


def messages(client, chat):
    return client.get(f"/api/v1/conversations/{chat['id']}/messages").json()


def test_conversation_keeps_version_and_message_contract(client):
    bots = registry(client)
    bot = bots["personal-assistant"]
    chat = conversation(client, bot["id"])
    assert chat["profile_version_id"] == bot["current_profile_version_id"]
    path = f"bots/{bot['id']}/profile"
    draft = client.get("/api/v1/" + path + "/draft").json()
    draft["profile"]["persona"]["tone"] = "NEW_PROFILE_V2"
    response = command(
        client,
        path + "/draft",
        {
            "expected_revision": draft["revision"],
            "profile": draft["profile"],
        },
        method="PUT",
    )
    assert response.status_code == 200, response.text
    current = command(
        client,
        path + "/publish",
        {
            "expected_revision": response.json()["revision"],
            "change_reason": "测试钉住会话",
        },
    ).json()
    assert conversation(client, bot["id"])["profile_version_id"] == current["id"]
    body = {
        "client_message_id": str(uuid4()),
        "content_json": [{"type": "text", "text": "讲一个简短的比喻"}],
    }
    a = send(client, chat, **body)
    assert a.status_code == 201, a.text
    assert a.json() == send(client, chat, **body).json()
    assert len(messages(client, chat)) == 2
    msg, prompt = text_runtime.claim(compatible=True)
    assert "NEW_PROFILE_V2" not in str(prompt)
    assert (
        messages(client, chat)[1]["invocation"]["profile_version_id"]
        == chat["profile_version_id"]
    )
    assert text_runtime.checkpoint(msg, "completed", "验证通过", 2)
    assert messages(client, chat)[1]["delivery_status"] == "completed"


def upload(client, chat, raw=None, mime="image/png"):
    return client.post(
        "/api/v1/attachments/images",
        data={"conversation_id": chat["id"]},
        files={"file": ("phase1.png", image_bytes() if raw is None else raw, mime)},
    )


def test_image_real_bytes_scope_normalization_and_limit(client, monkeypatch):
    bot = registry(client)["dolphin-reporter"]
    chat, other = (conversation(client, bot["id"]) for _ in range(2))
    assert upload(client, chat, b"not an image").status_code == 422
    assert upload(client, chat, image_bytes(), "image/jpeg").status_code == 422
    upload_response = upload(client, chat, image_bytes(True))
    assert upload_response.status_code == 201, upload_response.text
    att = upload_response.json()
    assert att["width"] == 24 and att["height"] == 18
    path = "/api/v1/attachments/images/" + att["id"]
    assert client.get(path).status_code == 404
    blocks = [{"type": "image", "attachment_id": att["id"]}]
    assert send(client, chat, content_json=blocks).status_code == 422
    assert (
        send(client, other, content_json=blocks, allow_unread_images=True).status_code
        == 403
    )
    r = send(client, chat, content_json=blocks, allow_unread_images=True)
    assert r.status_code == 201, r.text
    stored = client.get(path)
    assert stored.status_code == 200 and stored.headers["content-type"] == "image/png"
    assert (
        b"metadata-must-be-removed" not in stored.content
        and "private" in stored.headers["cache-control"]
    )
    assert messages(client, chat)[0]["content_json"][0]["attachment_id"] == att["id"]
    monkeypatch.setenv("PAO_MAX_IMAGE_BYTES", "16")
    assert upload(client, other).status_code == 422
    with db.transaction() as c:
        c.execute(
            "UPDATE owner_projects SET valid_until=now() WHERE project_id='dolphin'"
        )
    assert client.get(path).status_code == 403


def test_mentions_are_directed_and_acl_audited(client):
    bots = registry(client)
    primary, target, second = (
        bots[k] for k in ("personal-assistant", "dolphin-reporter", "sdk-qa")
    )
    chat = conversation(client, primary["id"])
    pick = "/api/v1/bots/mention-picker"
    assert target["id"] in {
        b["id"] for b in client.get(pick, params={"conversation_id": chat["id"]}).json()
    }
    text = [
        {"type": "text", "text": "仅用于多接收者验收"},
        {"type": "mention", "bot_id": target["id"], "display_name": "伪造名称"},
        {"type": "mention", "bot_id": second["id"]},
    ]
    r = send(client, chat, content_json=text)
    assert r.status_code == 201, r.text
    assert r.json()["content_json"][1]["display_name"] == target["display_name"]
    rows = messages(client, chat)
    assert {m["sender_id"] for m in rows if m["sender_type"] == "bot"} == {
        target["id"],
        second["id"],
    }
    assert {m["sender_id"]: m["invocation"]["status"] for m in rows[1:]} == {
        target["id"]: "queued",
        second["id"]: "completed",
    }
    reply_id, _ = text_runtime.claim(compatible=True)
    assert text_runtime.checkpoint(reply_id, "completed", "多接收者单元测试回执", 2)
    assert all(
        m["invocation"]["status"] == "completed" for m in messages(client, chat)[1:]
    )
    command(
        client,
        f"bots/{target['id']}/lifecycle",
        {"lifecycle": "paused", "reason": "验证暂停"},
    )
    assert target["id"] not in {
        b["id"] for b in client.get(pick, params={"conversation_id": chat["id"]}).json()
    }
    assert send(client, chat, content_json=text).status_code == 403
    with db.transaction() as c:
        c.execute(
            "UPDATE bot_memberships SET valid_until=now() WHERE bot_id=%s AND project_id='dolphin'",
            (second["id"],),
        )
    assert send(client, chat, content_json=[text[0], text[2]]).status_code == 403
    with db.transaction() as c:
        assert (
            c.execute(
                "SELECT count(*) AS n FROM core_access_audit WHERE method='POST'"
            ).fetchone()["n"]
            == 2
        )
        assert c.execute("SELECT count(*) AS n FROM tasks").fetchone()["n"] == 0


def test_thread_context_response_and_image(client):
    def drain_reply():
        message_id, _ = text_runtime.claim(compatible=True)
        assert text_runtime.checkpoint(message_id, "completed", "已收到", 1)

    bot = registry(client)["personal-assistant"]
    chat, other = (conversation(client, bot["id"]) for _ in range(2))
    root = send(client, chat, text="ROOT_CONTEXT").json()
    drain_reply()
    separate = send(client, other, text="OTHER_CONVERSATION").json()
    drain_reply()
    assert (
        send(client, chat, text="拒绝", reply_to_message_id=separate["id"]).status_code
        == 404
    )
    path = f"messages/{root['id']}/threads"
    topic = command(client, path, {}).json()
    assert command(client, path, {}).json()["id"] == topic["id"]
    send(client, chat, text="EXCLUDE_LATER_MAIN")
    drain_reply()
    att = upload(client, chat).json()
    r = send(
        client,
        chat,
        thread_id=topic["id"],
        allow_unread_images=True,
        content_json=[
            {"type": "text", "text": "THREAD_INPUT"},
            {"type": "image", "attachment_id": att["id"]},
        ],
    )
    assert r.status_code == 201, r.text
    assert r.json()["reply_to_message_id"] == root["id"]
    msg, prompt = text_runtime.claim(compatible=True)
    assert "ROOT_CONTEXT" in str(prompt) and "THREAD_INPUT" in str(prompt)
    assert "EXCLUDE_LATER_MAIN" not in str(prompt) and "OTHER_CONVERSATION" not in str(
        prompt
    )
    assert text_runtime.checkpoint(msg, "completed", "Thread 已回答", 3)
    result = client.get("/api/v1/threads/" + topic["id"]).json()
    assert result["root"]["id"] == root["id"] and len(result["messages"]) == 2
    assert result["messages"][0]["content_json"][-1]["attachment_id"] == att["id"]
    assert result["messages"][1]["content"]["text"] == "Thread 已回答"


def test_independent_partial_failure_and_same_message_retry(client, desktop_dsh):
    from tests.test_bot_profiles import make_bot

    helper = make_bot(client, "partial-model").json()
    profile_path = f"bots/{helper['id']}/profile"
    draft = client.get("/api/v1/" + profile_path + "/draft").json()
    document = draft["profile"]
    document["permissions"]["project_allowlist"] = ["dolphin"]
    r = command(
        client,
        profile_path + "/draft",
        {"expected_revision": draft["revision"], "profile": document},
        method="PUT",
    )
    assert r.status_code == 200, r.text
    published = command(
        client,
        profile_path + "/publish",
        {
            "expected_revision": r.json()["revision"],
            "change_reason": "测试",
            "confirm_project_grants": True,
        },
    )
    assert published.status_code == 200, published.text
    bots = registry(client)
    reporter = bots["dolphin-reporter"]
    chat = conversation(client, reporter["id"])
    desktop_dsh["available"] = False
    r = send(
        client,
        chat,
        content_json=[
            {"type": "text", "text": "最近报表"},
            {"type": "mention", "bot_id": helper["id"]},
            {"type": "mention", "bot_id": reporter["id"]},
        ],
    )
    assert r.status_code == 201, r.text
    rows = messages(client, chat)
    assert [row["delivery_status"] for row in rows] == ["sent", "failed", "completed"]
    desktop_dsh["available"] = True
    prior = rows[1]
    retry_path = (
        f"conversations/{chat['id']}/invocations/{prior['invocation']['id']}/retry"
    )
    retried = command(client, retry_path, {}, "retry-key")
    assert retried.status_code == 200, retried.text
    assert command(client, retry_path, {}, "retry-key").json() == retried.json()
    assert (
        retried.json()["id"] == prior["id"]
        and retried.json()["invocation"]["attempt"] == 2
    )
    msg, prompt = text_runtime.claim(compatible=True)
    assert "最近报表" in str(prompt)
    assert text_runtime.checkpoint(msg, "completed", "已恢复", 2)
    assert [row["delivery_status"] for row in messages(client, chat)] == [
        "sent",
        "completed",
        "completed",
    ]


def test_only_dsh_chats_are_created_and_archived_history_is_readable(client):
    bot = registry(client)["dolphin-reporter"]
    body = {"bot_id": bot["id"], "project_id": "dolphin", "title": "DSH 历史"}
    assert (
        command(client, "conversations", {**body, "runtime": "local"}).status_code
        == 422
    )
    assert client.post("/api/v1/conversations", json=body).status_code == 422
    chat = conversation(client, bot["id"])
    assert chat["dsh_workspace_id"] == "dsh-dolphin"
    assert chat["dsh_model_id"] == "default-fixture"
    root = send(client, chat, text="归档前的消息")
    assert root.status_code == 201, root.text
    before = messages(client, chat)
    with db.transaction() as conn:
        conn.execute(
            "UPDATE conversations SET status='archived' WHERE id=%s", (chat["id"],)
        )
    assert send(client, chat, text="归档后的消息").status_code == 409
    assert (
        command(client, f"messages/{root.json()['id']}/threads", {}).status_code == 409
    )
    assert messages(client, chat) == before
