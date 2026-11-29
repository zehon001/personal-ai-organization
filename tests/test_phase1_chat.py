import io
import json
from uuid import uuid4

import pytest
from PIL import Image, PngImagePlugin

from apps.api import chat_prompt, db, dsh_agent, profile_polish
from apps.api.profile_schema import profile_for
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


def test_conversation_keeps_version_and_message_contract(client, monkeypatch):
    native_inputs = {}

    def call(method, payload):
        if method == "session/prompt":
            native_inputs[payload["sessionId"]] = payload["content"][0]["text"]
            return {"accepted": True}
        assert method == "session/events"
        return {"records": []}

    monkeypatch.setattr(dsh_agent, "call", call)
    monkeypatch.setattr(dsh_agent, "verify_scope", lambda *_: dsh_agent.PERMISSION)
    monkeypatch.setattr(dsh_agent, "turn_result", lambda *_: ("验证通过", 2))

    def run_chat(chat):
        body = {
            "client_message_id": str(uuid4()),
            "content_json": [{"type": "text", "text": "讲一个简短的比喻"}],
        }
        sent = send(client, chat, **body)
        assert sent.status_code == 201, sent.text
        assert sent.json() == send(client, chat, **body).json()
        claimed = text_runtime.claim(compatible=True)
        assert claimed is not None
        text_runtime.generate(None, claimed)
        assert messages(client, chat)[-1]["delivery_status"] == "completed"
        return claimed[1][0]["content"]

    bots = registry(client)
    bot = bots["personal-assistant"]
    chat = conversation(client, bot["id"])
    assert chat["profile_version_id"] == bot["current_profile_version_id"]
    session_path = f"/api/v1/conversations/{chat['id']}/agent-session"
    pinned = client.get(session_path).json()
    original_prompt = run_chat(chat)

    path = f"bots/{bot['id']}/profile"

    def save_profile(draft):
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
        return response.json()["revision"]

    def publish_profile(revision):
        publish = command(
            client,
            path + "/publish",
            {
                "expected_revision": revision,
                "change_reason": "测试钉住会话",
            },
        )
        assert publish.status_code == 200, publish.text
        return publish.json()

    draft = client.get("/api/v1/" + path + "/draft").json()
    profile = draft["profile"]
    profile["role_card"].update(
        active_card_id="reviewer",
        cards=[
            {
                "id": "indexer",
                "name": "索引整理员",
                "tags": ["归档"],
                "lead": "你负责整理验收索引。",
                "sections": [
                    {"id": "index", "title": "索引格式", "text": "先写索引条目。"}
                ],
            },
            {
                "id": "reviewer",
                "name": "版本复核员",
                "tags": ["验收"],
                "lead": "你负责版本验收。",
                "sections": [
                    {
                        "id": "evidence",
                        "title": "怎样说明依据",
                        "text": "清晰描述版本核验依据",
                    },
                    {"id": "note", "title": "", "text": "演练期间记录时间窗。"},
                    {
                        "id": "background",
                        "title": "演练经历",
                        "text": "参与本地验收演练",
                    },
                ],
            },
        ],
    )
    profile["behavior_norms"].update(
        lead="以证据完整度决定下一步。",
        sections=[
            {
                "id": "review-trigger",
                "title": "复核条件",
                "text": "证据矛盾时请所有者复核",
            },
            {"id": "receipt", "title": "回执写法", "text": "先核验，再下结论"},
        ],
    )
    profile["context"]["context_sections"] = ["recent_messages", "current_user_message"]
    current = publish_profile(save_profile(draft))

    assert run_chat(chat) == original_prompt
    resumed = client.get(session_path).json()
    for field in (
        "id",
        "runtime_session_ref",
        "profile_version_id",
        "context_snapshot_id",
        "context_snapshot",
    ):
        assert resumed[field] == pinned[field]
    assert len(messages(client, chat)) == 4
    assert (
        messages(client, chat)[-1]["invocation"]["profile_version_id"]
        == pinned["profile_version_id"]
    )

    fresh_chat = conversation(client, bot["id"])
    assert fresh_chat["profile_version_id"] == current["id"]
    profile_in_prompt = run_chat(fresh_chat)
    fresh = client.get(f"/api/v1/conversations/{fresh_chat['id']}/agent-session").json()
    assert fresh["profile_version_id"] == current["id"]
    assert fresh["id"] != pinned["id"]
    assert profile_in_prompt in native_inputs[fresh["runtime_session_ref"]]
    assert original_prompt in native_inputs[pinned["runtime_session_ref"]]
    sent = native_inputs[fresh["runtime_session_ref"]]
    expected_sections = (
        "## 角色卡\n### 版本复核员\n标签：验收\n你负责版本验收。\n"
        "【怎样说明依据】\n清晰描述版本核验依据\n"
        "演练期间记录时间窗。\n"
        "【演练经历】\n参与本地验收演练\n"
        "## 行为规范\n以证据完整度决定下一步。\n"
        "【复核条件】\n证据矛盾时请所有者复核\n"
        "【回执写法】\n先核验，再下结论"
    )
    assert expected_sections in sent
    assert "索引整理员" not in sent
    assert "先写索引条目。" not in sent
    assert "怎样说明依据" not in native_inputs[pinned["runtime_session_ref"]]
    assert "复核条件" not in native_inputs[pinned["runtime_session_ref"]]
    assert "engineering" not in sent

    history = messages(client, chat)
    reset = command(client, f"conversations/{chat['id']}/reset-agent-context", {})
    assert reset.is_success, reset.text
    assert reset.json()["profile_version_id"] == current["id"]
    assert reset.json()["id"] != pinned["id"]
    assert messages(client, chat) == history
    assert run_chat(chat) == profile_in_prompt

    switched_draft = client.get("/api/v1/" + path + "/draft").json()
    switched_draft["profile"]["role_card"]["active_card_id"] = "indexer"
    pending_revision = save_profile(switched_draft)
    before_switch = conversation(client, bot["id"])
    assert before_switch["profile_version_id"] == current["id"]
    switched = publish_profile(pending_revision)
    assert switched["id"] != current["id"]
    assert run_chat(before_switch) == profile_in_prompt
    assert run_chat(fresh_chat) == profile_in_prompt
    after_switch = conversation(client, bot["id"])
    assert after_switch["profile_version_id"] == switched["id"]
    switched_prompt = run_chat(after_switch)
    assert "### 索引整理员\n标签：归档\n你负责整理验收索引。" in switched_prompt
    assert "先写索引条目。" in switched_prompt
    assert "版本复核员" not in switched_prompt
    assert "证据矛盾时请所有者复核" in switched_prompt


def test_old_v2_context_keeps_selected_sections_in_order():
    profile = profile_for(
        {"slug": "context-fixture"},
        {
            "profile_schema_version": 2,
            "legacy_profile": None,
            "profile": {
                "identity": {"display_name": "测试成员", "slug": "context-fixture"},
                "role": {"mission": "旧职责内容", "responsibilities": ["回答"]},
                "persona": {"tone": "旧表达风格"},
                "context": {
                    "context_sections": [
                        "project_context",
                        "persona",
                        "current_user_message",
                    ],
                },
            },
        },
    )
    text = chat_prompt.system_message(profile, "dolphin")["content"]
    assert "旧职责内容" not in text
    assert "## 角色卡" not in text
    assert "## 行为规范" not in text
    assert text.splitlines()[-2:] == [
        '{"id": "dolphin"}',
        json.dumps(
            {
                "summary": "",
                "traits": [],
                "tone": "旧表达风格",
                "communication_rules": [],
                "response_structure": "",
                "good_examples": [],
                "bad_examples": [],
                "forbidden_behaviors": [],
                "greeting_style": "",
                "emoji_policy": "minimal",
            },
            ensure_ascii=False,
        ),
    ]


@pytest.mark.parametrize("answer", ["  先检查证据，再给出结论。  ", ""])
def test_profile_polish_is_a_read_only_suggestion(
    client, monkeypatch, tmp_path, answer
):
    bot = registry(client)["personal-assistant"]
    path = f"bots/{bot['id']}/profile"
    draft_url = f"/api/v1/{path}/draft"
    version_url = f"/api/v1/{path}/versions"
    draft = client.get(draft_url).json()
    versions = client.get(version_url).json()
    opened = []
    archived = []
    monkeypatch.setattr(
        dsh_agent,
        "workspace",
        lambda _: {"workspaceId": "profile-polish", "path": str(tmp_path)},
    )
    monkeypatch.setattr(
        dsh_agent,
        "ensure_session",
        lambda project, session_id, *_args, **_kwargs: opened.append(
            (project, session_id)
        ),
    )
    monkeypatch.setattr(
        profile_polish.desktop, "close_session", lambda config: archived.append(config)
    )

    def invoke(config, _, prompt, active):
        assert active()
        assert config["managed"] and config["permission"] == "read-only"
        assert config["selection"]["model"] == "default-fixture"
        assert config["workspace_path"] == str(tmp_path)
        source = prompt[1]["content"]
        for text in ("行为规范", "证据取舍", "交付节奏", "核验后回答"):
            assert text in source
        assert "梳理目标，协调工作与交付" not in source
        return answer, 3

    monkeypatch.setattr(profile_polish.desktop, "invoke", invoke)
    body = {
        "kind": "norms",
        "title": "证据取舍",
        "text": "核验后回答",
        "others": ["交付节奏"],
    }
    stale = command(
        client, path + "/polish", {**body, "expected_revision": draft["revision"] + 1}
    )
    assert stale.status_code == 409
    assert not opened
    result = command(
        client, path + "/polish", {**body, "expected_revision": draft["revision"]}
    )
    assert result.status_code == (200 if answer else 502), result.text
    if answer:
        assert result.json() == {"text": answer.strip()}
    assert opened == [(profile_polish.PROJECT, archived[0]["session_id"])]
    assert client.get(draft_url).json() == draft
    assert client.get(version_url).json() == versions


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
