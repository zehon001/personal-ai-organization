from pathlib import Path

from apps.api import db, dsh_agent
from apps.api.agent_adapter import desktop
from apps.extensions import text_runtime
from tests.test_bot_profiles import command, make_bot

API = "/api/v1/"


def publish(client, bot, revision=1, key=None):
    return command(
        client,
        f"bots/{bot['id']}/profile/publish",
        {"expected_revision": revision, "change_reason": "BWC-8 验收"},
        key=key,
    )


def test_global_bot_default_and_chat(client, desktop_dsh, monkeypatch):
    response = make_bot(client, "bwc8-organization")
    assert response.status_code == 201, response.text
    bot = response.json()
    assert bot["lifecycle"] == "draft" and bot["default_conversation_id"] is None
    with db.transaction() as conn:
        workspace = conn.execute(
            "SELECT * FROM bot_workspace_bindings WHERE bot_id=%s", (bot["id"],)
        ).fetchone()
        assert (
            workspace["status"] == "ready" and Path(workspace["absolute_path"]).is_dir()
        )
        assert not conn.execute(
            "SELECT 1 FROM agent_sessions WHERE bot_id=%s", (bot["id"],)
        ).fetchone()
    create_session = dsh_agent.ensure_session

    def verify_published_session(*args, **kwargs):
        with db.transaction() as conn:
            saved = conn.execute(
                "SELECT lifecycle,current_profile_version_id FROM bots WHERE id=%s",
                (bot["id"],),
            ).fetchone()
            assert (
                saved["lifecycle"] == "active" and saved["current_profile_version_id"]
            )
        return create_session(*args, **kwargs)

    monkeypatch.setattr(dsh_agent, "ensure_session", verify_published_session)
    first = publish(client, bot, key="bwc8-first-publish")
    assert first.status_code == 200, first.text
    assert publish(client, bot, key="bwc8-first-publish").json() == first.json()
    version = first.json()
    current = client.get(API + f"bots/{bot['id']}").json()
    chat_id = version["default_conversation_id"]
    assert (
        current["lifecycle"] == "active"
        and current["default_conversation_id"] == chat_id
    )
    defaults = [c for c in client.get(API + "conversations").json() if c["is_default"]]
    assert [chat["id"] for chat in defaults] == [chat_id]
    chat = defaults[0]
    assert chat["title"] == "与 验收成员 聊天"
    assert chat["scope"] == "organization" and chat["project_id"] is None
    assert (
        chat["profile_version_id"] == version["id"] and chat["agent_state"] == "ready"
    )
    chat_api = f"conversations/{chat_id}"
    session = client.get(API + chat_api + "/agent-session").json()
    assert (
        session["profile_version_id"] == version["id"] and session["project_id"] is None
    )

    def invoke(config, request_id, prompt, active):
        assert config["project_id"] is None
        assert Path(config["workspace_path"]).is_relative_to(workspace["absolute_path"])
        assert "合成组织会话" in str(prompt)
        assert active()
        return "组织会话测试回执", 2

    monkeypatch.setattr(desktop, "invoke", invoke)
    reply = command(client, chat_api + "/messages", {"text": "合成组织会话"})
    assert reply.status_code == 201, reply.text
    claimed = text_runtime.claim(compatible=True)
    assert claimed
    text_runtime.generate(None, claimed)
    history = client.get(API + chat_api + "/messages").json()
    assert [item["content"]["text"] for item in history] == [
        "合成组织会话",
        "组织会话测试回执",
    ]
    assert client.get(API + "events", params={"conversation_id": chat_id}).json()

    extra = command(
        client, "conversations", {"bot_id": bot["id"], "title": "另一条聊天"}
    )
    assert extra.status_code == 201, extra.text
    assert extra.json()["scope"] == "organization" and not extra.json()["is_default"]
    path = f"bots/{bot['id']}/profile/draft"
    draft = client.get(API + path).json()
    draft["profile"]["role_card"]["identity"]["display_name"] = "验收成员的新版本"
    renamed = command(
        client,
        path,
        {"expected_revision": draft["revision"], "profile": draft["profile"]},
        method="PUT",
    )
    assert renamed.is_success, renamed.text
    second = publish(client, bot, revision=renamed.json()["revision"])
    assert second.is_success, second.text
    assert second.json()["default_conversation_id"] == chat_id
    assert second.json()["id"] != version["id"]
    assert (
        client.get(API + chat_api + "/agent-session").json()["profile_version_id"]
        == version["id"]
    )
    assert command(
        client,
        f"bots/{bot['id']}/lifecycle",
        {"lifecycle": "paused", "reason": "测试暂停"},
    ).is_success
    resumed = command(
        client,
        f"bots/{bot['id']}/lifecycle",
        {"lifecycle": "active", "reason": "测试重新激活"},
    )
    assert resumed.is_success and resumed.json()["default_conversation_id"] == chat_id
    with db.transaction() as conn:
        assert not conn.execute(
            "SELECT 1 FROM bot_memberships WHERE bot_id=%s", (bot["id"],)
        ).fetchone()
        assert (
            conn.execute(
                "SELECT count(*) AS n FROM agent_sessions WHERE conversation_id=%s",
                (chat_id,),
            ).fetchone()["n"]
            == 1
        )


def test_project_authorization_and_organization_data_boundary(client, desktop_dsh):
    reporter = next(
        bot
        for bot in client.get(API + "bots").json()
        if bot["slug"] == "dolphin-reporter"
    )
    body = {"bot_id": reporter["id"], "title": "报表验收"}
    assert (
        command(client, "conversations", {**body, "scope": "project"}).status_code
        == 422
    )
    assert (
        command(
            client,
            "conversations",
            {**body, "scope": "organization", "project_id": "dolphin"},
        ).status_code
        == 422
    )
    assert (
        command(
            client, "conversations", {**body, "project_id": "sdk-sandbox"}
        ).status_code
        == 403
    )
    global_chat = command(
        client, "conversations", {**body, "scope": "organization"}
    ).json()
    project_body = {**body, "project_id": "dolphin"}
    project_chat = command(
        client, "conversations", project_body, key="bwc8-project-receipt"
    ).json()
    assert global_chat["scope"] == "organization" and project_chat["scope"] == "project"
    with db.transaction() as conn:
        conn.execute(
            "UPDATE command_receipts SET response=response-'scope'-'is_default' WHERE key='bwc8-project-receipt'"
        )
    assert (
        command(
            client, "conversations", project_body, key="bwc8-project-receipt"
        ).json()
        == project_chat
    )

    def report(chat, **payload):
        path = f"conversations/{chat['id']}/messages"
        return command(client, path, {"text": "最近报表", **payload})

    assert report(global_chat, project_id="dolphin").status_code == 422
    sent = report(global_chat)
    assert sent.status_code == 201, sent.text
    assert report(project_chat).status_code == 201
    global_messages = client.get(
        API + f"conversations/{global_chat['id']}/messages"
    ).json()
    project_messages = client.get(
        API + f"conversations/{project_chat['id']}/messages"
    ).json()
    assert "请先选择已授权项目" in global_messages[-1]["content"]["text"]
    assert "当前项目" in project_messages[-1]["content"]["text"]
    assert (
        command(client, f"messages/{sent.json()['id']}/create-task", {}).status_code
        == 403
    )
    assert (
        client.get(API + f"conversations/{global_chat['id']}/linked-tasks").json() == []
    )

    qa = next(bot for bot in client.get(API + "bots").json() if bot["slug"] == "sdk-qa")
    qa_chat = command(
        client, "conversations", {"bot_id": qa["id"], "title": "QA 验收"}
    ).json()
    assert report(qa_chat, text="SDK 测试问题").status_code == 201
    qa_messages = client.get(API + f"conversations/{qa_chat['id']}/messages").json()
    assert "请先选择已授权项目" in qa_messages[-1]["content"]["text"]

    with db.transaction() as conn:
        conn.execute(
            "UPDATE owner_projects SET valid_until=now() WHERE owner_id=%s AND project_id='dolphin'",
            (db.OWNER,),
        )
    assert (
        command(client, "conversations", {**body, "project_id": "dolphin"}).status_code
        == 403
    )
    with db.transaction() as conn:
        conn.execute(
            "UPDATE owner_projects SET valid_until=NULL WHERE owner_id=%s AND project_id='dolphin'",
            (db.OWNER,),
        )

    with db.transaction() as conn:
        conn.execute(
            "UPDATE bot_memberships SET valid_until=now() WHERE bot_id=%s AND project_id='dolphin'",
            (reporter["id"],),
        )
    assert (
        client.get(API + f"conversations/{project_chat['id']}/messages").status_code
        == 403
    )
    assert (
        client.get(API + f"conversations/{global_chat['id']}/messages").json()
        == global_messages
    )
    chats = client.get(API + "conversations").json()
    assert global_chat["id"] in {chat["id"] for chat in chats}
    assert project_chat["id"] not in {chat["id"] for chat in chats}
    assert all(
        event["aggregate_id"] != project_chat["id"]
        for event in client.get(API + "events").json()
    )


def test_offline_default_is_created_and_retried(client, desktop_dsh):
    desktop_dsh["available"] = False
    bot = make_bot(client, "bwc8-offline").json()
    published = publish(client, bot)
    assert published.status_code == 200, published.text
    chat_id = published.json()["default_conversation_id"]
    chat = next(
        item
        for item in client.get(API + "conversations").json()
        if item["id"] == chat_id
    )
    assert chat["agent_state"] == "runtime_unavailable"
    assert client.get(API + f"conversations/{chat_id}/agent-session").json() is None
    desktop_dsh["available"] = True
    resumed = command(client, f"conversations/{chat_id}/agent-session", {})
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["status"] == "ready"
    assert resumed.json()["profile_version_id"] == published.json()["id"]
