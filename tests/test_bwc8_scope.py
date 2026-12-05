from pathlib import Path

from apps.api import chat_worker as text_runtime
from apps.api import db, dsh_agent
from apps.api.agent_adapter import desktop
from tests.test_bot_profiles import command, make_bot

API = "/api/v1/"


def publish(client, bot, revision=1, key=None):
    return command(
        client,
        f"bots/{bot['id']}/profile/publish",
        {"expected_revision": revision, "change_reason": "BWC-8 验收"},
        key=key,
    )


def set_organization_binding(client, bot):
    from tests.test_a1_runtime_bindings import choices
    from tests.test_a3_configuration import create_binding

    instance = client.get(API + "agent-runtime/instances").json()[0]
    binding = create_binding(client, bot, instance)
    assert choices(client, bot, binding["id"], purpose="chat").is_success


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
    assert chat["profile_version_id"] == version["id"]
    chat_api = f"conversations/{chat_id}"
    assert client.get(API + chat_api + "/agent-session").json() is None
    set_organization_binding(client, bot)

    def invoke(config, request_id, prompt, active):
        assert config["project_id"] is None
        assert Path(config["workspace_path"]).is_relative_to(workspace["absolute_path"])
        assert "合成组织会话" in str(prompt)
        assert active()
        config["observe"]("dispatching")
        config["observe"]("accepted")
        return "组织会话测试回执", 2

    monkeypatch.setattr(desktop, "invoke", invoke)
    reply = command(client, chat_api + "/messages", {"text": "合成组织会话"})
    assert reply.status_code == 201, reply.text
    claimed = text_runtime.claim()
    assert claimed
    text_runtime.generate(claimed)
    session = client.get(API + chat_api + "/agent-session").json()
    assert (
        session["profile_version_id"] == version["id"] and session["project_id"] is None
    )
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


def test_project_authorization_and_organization_data_boundary(client, native_reply):
    from tests.test_a4_capabilities import grant

    reporter = next(
        bot
        for bot in client.get(API + "bots").json()
        if bot["slug"] == "document-editor"
    )
    body = {"bot_id": reporter["id"], "title": "范围验收"}
    assert (
        command(client, "conversations", {**body, "scope": "project"}).status_code
        == 422
    )
    assert (
        command(
            client,
            "conversations",
            {**body, "scope": "organization", "project_id": "atlas"},
        ).status_code
        == 422
    )
    assert (
        command(
            client, "conversations", {**body, "project_id": "field-notes"}
        ).status_code
        == 403
    )
    global_chat = command(
        client, "conversations", {**body, "scope": "organization"}
    ).json()
    project_body = {**body, "project_id": "atlas"}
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

    binding = grant(client, reporter["id"], "atlas", "project.progress")

    def post(chat, **payload):
        path = f"conversations/{chat['id']}/messages"
        return command(client, path, {"text": "查看项目进度", **payload})

    assert post(global_chat, project_id="atlas").status_code == 422
    explicit = {"capability": {"binding_id": binding["id"], "input": {}}}
    sent = post(global_chat, **explicit)
    assert sent.status_code == 201, sent.text
    assert post(project_chat, **explicit).status_code == 201
    global_messages = client.get(
        API + f"conversations/{global_chat['id']}/messages"
    ).json()
    project_messages = client.get(
        API + f"conversations/{project_chat['id']}/messages"
    ).json()
    assert global_messages[-1]["content"]["capability_status"] == "blocked"
    assert project_messages[-1]["content"]["capability_status"] == "handled"
    assert (
        command(client, f"messages/{sent.json()['id']}/create-task", {}).status_code
        == 403
    )
    assert (
        client.get(API + f"conversations/{global_chat['id']}/linked-tasks").json() == []
    )

    with db.transaction() as conn:
        conn.execute(
            "UPDATE owner_projects SET valid_until=now() WHERE owner_id=%s AND project_id='atlas'",
            (db.OWNER,),
        )
    assert (
        command(client, "conversations", {**body, "project_id": "atlas"}).status_code
        == 403
    )
    with db.transaction() as conn:
        conn.execute(
            "UPDATE owner_projects SET valid_until=NULL WHERE owner_id=%s AND project_id='atlas'",
            (db.OWNER,),
        )

    with db.transaction() as conn:
        conn.execute(
            "UPDATE bot_memberships SET valid_until=now() WHERE bot_id=%s AND project_id='atlas'",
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


def test_offline_default_is_created_and_retried(client, desktop_dsh, native_reply):
    desktop_dsh["available"] = False
    bot = make_bot(client, "bwc8-offline").json()
    published = publish(client, bot)
    assert published.status_code == 200, published.text
    chat_id = published.json()["default_conversation_id"]
    path = f"conversations/{chat_id}"
    assert client.get(API + path + "/agent-session").json() is None
    set_organization_binding(client, bot)
    sent = command(client, path + "/messages", {"text": "运行实例暂时不可用"})
    assert sent.is_success, sent.text
    text_runtime.generate(text_runtime.claim())
    failed = client.get(API + path + "/messages").json()[-1]
    assert failed["delivery_status"] == "failed"

    desktop_dsh["available"] = True
    retry = command(
        client, path + f"/invocations/{failed['invocation']['id']}/retry", {}
    )
    assert retry.is_success, retry.text
    text_runtime.generate(text_runtime.claim())
    session = client.get(API + path + "/agent-session").json()
    assert session["profile_version_id"] == published.json()["id"]
    delivered = client.get(API + path + "/messages").json()[-1]
    assert (
        delivered["id"] == failed["id"] and delivered["delivery_status"] == "completed"
    )
