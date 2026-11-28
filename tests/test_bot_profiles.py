import json
from pathlib import Path
from uuid import uuid5

import pytest
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from apps.api import bot_studio, db, dsh_agent
from apps.api.profile_schema import BotProfile, profile_for, schema_issues

EXAMPLE = (
    Path(__file__).resolve().parents[1]
    / "docs/phase-1-bot-chat/schemas/bot-profile.example.json"
)


def test_profile_example_and_strict_sections():
    sample = json.loads(EXAMPLE.read_text())
    assert not schema_issues(sample)
    model = BotProfile.model_validate(sample)
    assert model.context.include_images is False
    with pytest.raises(ValidationError):
        BotProfile.model_validate({**sample, "model": {"api_key": "untrusted"}})
    with pytest.raises(ValidationError):
        BotProfile.model_validate(
            {**sample, "context": {"context_sections": ["arbitrary"]}}
        )


@pytest.mark.parametrize(
    "permission", [None, "read-only", "workspace-write", "danger-full-access"]
)
def test_profile_native_permission_schema(permission):
    sample = json.loads(EXAMPLE.read_text())
    sample["model"]["dsh_permission"] = permission
    assert not schema_issues(sample)
    assert BotProfile.model_validate(sample).model.dsh_permission == permission
    sample["model"]["dsh_permission"] = "full-access"
    assert {x["path"] for x in schema_issues(sample)} == {"model.dsh_permission"}
    with pytest.raises(ValidationError, match="dsh_permission"):
        BotProfile.model_validate(sample)


def test_seed_profile_projection_preserves_source_and_scope(client):
    with db.transaction() as c:
        ident = uuid5(db.OWNER, "personal-assistant")
        bot = c.execute("SELECT * FROM bots WHERE id=%s", (ident,)).fetchone()
        v1 = c.execute(
            "SELECT * FROM bot_profile_versions WHERE bot_id=%s", (ident,)
        ).fetchone()
        projected = profile_for(bot, v1)
        assert v1["version_number"] == v1["profile_schema_version"] == 1
        assert v1["profile"]["model_policy"] == {"runtime": "demo-local"}
        assert projected.role.quality_standards == v1["profile"]["role"]["quality_bar"]
        assert projected.memory_policy.read_scope_refs == ["private_bot"]
        assert projected.permissions.project_allowlist == [
            "documents",
            "dolphin",
            "sdk-sandbox",
        ]
        assert projected.runtime.response_mode == "hybrid"
        assert projected.runtime.runtime_profile_id == dsh_agent.RUNTIME
        assert projected.model.model_profile_id == dsh_agent.DEFAULT_MODEL
        assert not schema_issues(projected.model_dump(mode="json"))


def command(client, path, data, key=None, method="POST"):
    from uuid import uuid4

    return client.request(
        method,
        "/api/v1/" + path,
        json=data,
        headers={"Idempotency-Key": key or str(uuid4())},
    )


def make_bot(client, slug="acceptance-bot"):
    return command(
        client,
        "bots",
        {
            "slug": slug,
            "change_reason": "创建验收成员",
            "profile": {
                "identity": {"slug": slug, "display_name": "验收成员"},
                "role": {"mission": "验证草稿", "responsibilities": ["回答验收问题"]},
            },
        },
    )


def test_registry_create_duplicate_and_archive(client):
    missing = command(client, "bots", {"slug": "missing", "change_reason": "测试"})
    assert missing.status_code == 422
    created = make_bot(client)
    assert created.status_code == 201, created.text
    bot = created.json()
    assert bot["current_profile_version_id"] is None and bot["lifecycle"] == "draft"
    assert make_bot(client).status_code == 409
    api = "/api/v1/"
    assert client.get(api + "projects", params={"bot_id": bot["id"]}).json() == []
    seed = str(uuid5(db.OWNER, "personal-assistant"))
    duplicate = command(
        client,
        f"bots/{seed}/duplicate",
        {
            "slug": "copy-bot",
            "display_name": "复制验收",
            "change_reason": "核对权限",
        },
    )
    assert duplicate.status_code == 201, duplicate.text
    draft_id = duplicate.json()["id"]
    with db.transaction() as c:
        draft = c.execute(
            "SELECT profile FROM profile_drafts WHERE bot_id=%s", (draft_id,)
        ).fetchone()["profile"]
        assert (
            draft["permissions"]["project_allowlist"]
            == draft["permissions"]["tool_grants"]
            == []
        )
        assert draft["model"]["provider_connection_id"] == dsh_agent.PROVIDER
        assert draft["model"]["model_profile_id"] == dsh_agent.DEFAULT_MODEL
        assert draft["memory_policy"]["read_scope_refs"] == []
    path = f"bots/{bot['id']}/lifecycle"
    assert (
        command(client, path, {"lifecycle": "active", "reason": "未发布"}).status_code
        == 409
    )
    assert (
        command(client, path, {"lifecycle": "archived", "reason": "验收归档"}).json()[
            "lifecycle"
        ]
        == "archived"
    )
    assert client.get(api + "bots/" + bot["id"]).json()["slug"] == "acceptance-bot"


def test_profile_permission_owner_confirmation(client, monkeypatch):
    monkeypatch.setattr(
        dsh_agent,
        "status",
        lambda _: dsh_agent.Status(
            enabled=True,
            connected=True,
            models=[],
            effective_selection=dsh_agent.Selection(provider="native", model="default"),
            permissions=list(dsh_agent.PERMISSION_MODES),
        ),
    )
    readonly, writable, danger = "read-only", "workspace-write", "danger-full-access"
    create = {
        "slug": "explicit-permission-bot",
        "change_reason": "验收新建权限",
        "profile": {
            "identity": {"slug": "explicit-permission-bot", "display_name": "验收成员"},
            "role": {"mission": "验证权限", "responsibilities": ["回答验收问题"]},
            "model": {"dsh_permission": danger},
        },
    }
    assert command(client, "bots", create).status_code == 409
    assert (
        command(
            client, "bots", {**create, "confirm_danger_full_access": True}
        ).status_code
        == 201
    )
    ident = make_bot(client).json()["id"]
    other = make_bot(client, "other-permission-bot").json()["id"]
    base = f"bots/{ident}/profile"
    draft = client.get(f"/api/v1/{base}/draft").json()
    assert draft["profile"]["model"]["dsh_permission"] == readonly
    doc = draft["profile"]

    def save(revision, **extra):
        return command(
            client,
            f"{base}/draft",
            {"expected_revision": revision, "profile": doc, **extra},
            method="PUT",
        )

    def publish(revision, **extra):
        return command(
            client,
            f"{base}/publish",
            {"expected_revision": revision, "change_reason": "权限验收", **extra},
        )

    doc["model"]["dsh_permission"] = writable
    saved = save(1)
    assert saved.status_code == 200, saved.text
    assert saved.json()["profile"]["model"]["dsh_permission"] == writable
    published = publish(2)
    assert published.status_code == 200, published.text
    assert published.json()["profile"]["model"]["dsh_permission"] == writable
    assert (
        client.get(f"/api/v1/bots/{other}/profile/draft").json()["profile"]["model"][
            "dsh_permission"
        ]
        == readonly
    )

    doc["model"]["dsh_permission"] = danger
    rejected = save(3)
    assert rejected.status_code == 409
    assert "工作区外" in rejected.json()["detail"]
    assert save(3, confirm_danger_full_access="true").status_code == 422
    assert (
        client.put(
            f"/api/v1/{base}/draft",
            json={
                "expected_revision": 3,
                "profile": doc,
                "confirm_danger_full_access": True,
            },
            headers={"Origin": "https://example.com"},
        ).status_code
        == 403
    )
    saved = save(3, confirm_danger_full_access=True)
    assert saved.status_code == 200, saved.text
    assert saved.json()["profile"]["model"]["dsh_permission"] == danger
    assert (
        client.get(f"/api/v1/{base}").json()["profile"]["model"]["dsh_permission"]
        == writable
    )
    trial = {"expected_revision": 4, "text": "验证权限快照"}
    assert command(client, f"{base}/test", trial).status_code == 409
    assert (
        command(
            client, f"{base}/test", {**trial, "confirm_danger_full_access": True}
        ).status_code
        == 202
    )
    assert (
        client.get(f"/api/v1/{base}").json()["profile"]["model"]["dsh_permission"]
        == writable
    )
    assert publish(4).status_code == 409
    high = publish(4, confirm_danger_full_access=True)
    assert high.status_code == 200, high.text
    with db.transaction() as conn:
        stored = conn.execute(
            "SELECT runtime_snapshot FROM profile_sandbox_tests WHERE bot_id=%s",
            (ident,),
        ).fetchone()
    assert stored["runtime_snapshot"]["permission"] == danger

    duplicated = command(
        client,
        f"bots/{ident}/duplicate",
        {
            "slug": "copy-permission-bot",
            "display_name": "复制权限验收",
            "change_reason": "确认默认权限",
        },
    )
    assert duplicated.status_code == 201, duplicated.text
    duplicate_id = duplicated.json()["id"]
    assert (
        client.get(f"/api/v1/bots/{duplicate_id}/profile/draft").json()["profile"][
            "model"
        ]["dsh_permission"]
        == readonly
    )

    doc["model"]["dsh_permission"] = readonly
    assert save(5).status_code == 200
    assert publish(6).status_code == 200
    version = high.json()["id"]
    rollback = {"expected_revision": 7, "change_reason": "恢复指定权限"}
    assert command(client, f"{base}/rollback/{version}", rollback).status_code == 409
    assert (
        command(
            client,
            f"bots/{ident}/profile-rollback",
            {
                "expected_version": 3,
                "version_id": version,
                "reason": "兼容接口验收",
            },
        ).status_code
        == 409
    )
    restored = command(
        client,
        f"{base}/rollback/{version}",
        {**rollback, "confirm_danger_full_access": True},
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["profile"]["model"]["dsh_permission"] == danger


def test_draft_publish_rollback_and_diff(client, monkeypatch):
    selection = dsh_agent.Selection(provider="native", model="default-model")
    monkeypatch.setattr(
        dsh_agent,
        "status",
        lambda _: dsh_agent.Status(
            enabled=True, connected=True, models=[], effective_selection=selection
        ),
    )
    api = "/api/v1/"
    bot = make_bot(client).json()
    base = f"bots/{bot['id']}/profile"
    old = client.get(api + base + "/draft").json()
    doc = old["profile"]
    doc["model"].update(
        provider_connection_id="local-llama", model_profile_id="local-qwen"
    )
    doc["runtime"].update(
        runtime_adapter_id="llama.cpp", runtime_profile_id="local-text-v1"
    )
    doc["permissions"]["project_allowlist"] = ["dolphin"]
    doc["model"]["vision_enabled"] = True
    saved = command(
        client, base + "/draft", {"expected_revision": 1, "profile": doc}, method="PUT"
    ).json()
    assert saved["revision"] == 2
    assert saved["profile"]["model"]["model_profile_id"] == dsh_agent.DEFAULT_MODEL
    assert saved["profile"]["runtime"]["runtime_profile_id"] == dsh_agent.RUNTIME
    assert (
        command(
            client,
            base + "/draft",
            {"expected_revision": 1, "profile": doc},
            method="PUT",
        ).status_code
        == 409
    )
    issues = command(client, base + "/validate", {"expected_revision": 2}).json()
    assert "model.vision_enabled" in {item["path"] for item in issues["errors"]}
    doc["model"]["vision_enabled"] = False
    doc["tools"] = [{"tool_id": "project.context", "enabled": True}]
    r = command(
        client, base + "/draft", {"expected_revision": 2, "profile": doc}, method="PUT"
    ).json()
    issues = command(
        client, base + "/validate", {"expected_revision": r["revision"]}
    ).json()
    assert "tools.0.enabled" in {item["path"] for item in issues["errors"]}
    doc["tools"] = []
    r = command(
        client, base + "/draft", {"expected_revision": 3, "profile": doc}, method="PUT"
    ).json()
    publish = {
        "expected_revision": r["revision"],
        "change_reason": "首发",
        "confirm_project_grants": True,
    }
    test = command(
        client,
        base + "/test",
        {"expected_revision": r["revision"], "text": "回答两个字"},
    ).json()
    assert test["draft_revision"] == r["revision"] and test["status"] == "queued"
    key = "phase1-replay-publish"
    v1 = command(client, base + "/publish", publish, key).json()
    assert (
        v1["version_number"] == 1
        and v1 == command(client, base + "/publish", publish, key).json()
    )
    assert client.get(api + "bots/" + bot["id"]).json()["lifecycle"] == "active"
    assert client.get(api + "projects", params={"bot_id": bot["id"]}).json() == [
        {"id": "dolphin", "title": "Dolphin"}
    ]
    r = client.get(api + base + "/draft").json()
    doc["persona"]["tone"] = "清晰表达"
    r = command(
        client,
        base + "/draft",
        {"expected_revision": r["revision"], "profile": doc},
        method="PUT",
    ).json()
    assert client.get(api + base).json()["profile"]["persona"]["tone"] == ""
    v2 = command(
        client,
        base + "/publish",
        {"expected_revision": r["revision"], "change_reason": "第二版"},
    ).json()
    assert v2["version_number"] == 2
    changes = client.get(
        api + base + "/diff", params={"from": v1["id"], "to": v2["id"]}
    ).json()
    assert changes == [{"path": "persona.tone", "before": "", "after": "清晰表达"}]
    r = client.get(api + base + "/draft").json()
    v3 = command(
        client,
        base + "/rollback/" + v1["id"],
        {
            "expected_revision": r["revision"],
            "change_reason": "恢复第一版",
        },
    ).json()
    assert v3["version_number"] == 3 and v3["profile"] == v1["profile"]
    versions = client.get(api + base + "/versions").json()
    assert [x["status"] for x in versions] == ["published", "superseded", "superseded"]
    assert (
        client.get(api + base + "/tests").json()[0]["draft_revision"]
        == test["draft_revision"]
    )


def test_local_provider_creation_is_retired(client):
    secret = "synthetic-token-for-phase-one"
    payload = {
        "display_name": "本机验收连接",
        "base_url": "http://127.0.0.1:1/v1",
        "api_key": secret,
        "model_id": "test-local",
        "model_display_name": "验收模型",
    }
    response = command(client, "providers", payload)
    assert response.status_code == 410 and secret not in response.text
    assert [p["id"] for p in client.get("/api/v1/providers").json()] == [
        dsh_agent.PROVIDER
    ]
    with db.transaction() as c:
        assert c.execute("SELECT 1 FROM provider_secrets").fetchone() is None
        assert (
            c.execute(
                "SELECT enabled FROM model_profiles WHERE id='local-qwen'"
            ).fetchone()["enabled"]
            is False
        )


def test_dsh_cutover_rebases_current_config_and_keeps_chat_history(client):
    migration = EXAMPLE.parents[3] / "apps/api/084_unify_dsh_default.sql"
    with db.transaction() as c:
        bot_id = uuid5(db.OWNER, "personal-assistant")
        bot = c.execute("SELECT * FROM bots WHERE id=%s", (bot_id,)).fetchone()
        initial = bot_studio.current(c, bot)
        old = profile_for(bot, initial)
        old.model.provider_connection_id = "local-llama"
        old.model.model_profile_id = "local-qwen"
        old.runtime.runtime_adapter_id = "llama.cpp"
        old.runtime.runtime_profile_id = "local-text-v1"
        version = bot_studio.append_version(c, bot, old, "旧版模型")
        old.persona.summary = "保留尚未发布的草稿"
        bot_studio.put_draft(c, bot_id, version["id"], 3, old)
        chat = c.execute(
            """INSERT INTO conversations(bot_id,owner_id,project_id,title,profile_version_id)
               VALUES (%s,%s,'dolphin','旧会话',%s) RETURNING id""",
            (bot_id, db.OWNER, version["id"]),
        ).fetchone()
        c.execute(
            """INSERT INTO messages(conversation_id,sequence,sender_type,sender_id,message_type,content)
               VALUES (%s,1,'owner',%s,'text',%s)""",
            (chat["id"], db.OWNER, Jsonb({"text": "保留消息"})),
        )
        c.execute(migration.read_text())
        current = c.execute(
            """SELECT v.* FROM bot_profile_versions v JOIN bots b ON b.current_profile_version_id=v.id
               WHERE b.id=%s""",
            (bot_id,),
        ).fetchone()
        assert current["version_number"] == version["version_number"] + 1
        assert (
            current["profile"]["model"]["model_profile_id"] == dsh_agent.DEFAULT_MODEL
        )
        assert (
            c.execute(
                "SELECT profile FROM bot_profile_versions WHERE id=%s", (version["id"],)
            ).fetchone()["profile"]
            == version["profile"]
        )
        saved = c.execute(
            "SELECT * FROM profile_drafts WHERE bot_id=%s", (bot_id,)
        ).fetchone()
        assert (
            saved["base_published_version_id"] == current["id"]
            and saved["revision"] == 4
        )
        assert saved["profile"]["persona"]["summary"] == "保留尚未发布的草稿"
        assert c.execute(
            "SELECT status,profile_version_id FROM conversations WHERE id=%s",
            (chat["id"],),
        ).fetchone() == {"status": "archived", "profile_version_id": version["id"]}
        assert c.execute(
            "SELECT content FROM messages WHERE conversation_id=%s", (chat["id"],)
        ).fetchone()["content"] == {"text": "保留消息"}


def test_fixed_service_sandbox_leaves_no_business_records(client):
    ident = uuid5(db.OWNER, "sdk-qa")
    response = command(
        client,
        f"bots/{ident}/profile/test",
        {
            "expected_revision": 0,
            "text": "隔离沙盒的合成 SDK 问题",
            "project_id": "dolphin",
        },
    )
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "completed"
    assert "暂无已确认记录" in response.json()["result"]
    with db.transaction() as c:
        assert c.execute("SELECT count(*) AS n FROM pilot_gaps").fetchone()["n"] == 0
        assert c.execute("SELECT count(*) AS n FROM messages").fetchone()["n"] == 0
