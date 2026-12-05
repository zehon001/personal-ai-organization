import json
from pathlib import Path
from uuid import uuid5

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from apps.api import bot_studio, db, dsh_agent
from apps.api.dsh_runtime_adapter import DshConfiguration
from apps.api.profile_schema import BotProfile, Context

EXAMPLE = (
    Path(__file__).resolve().parents[1]
    / "docs/contracts/schemas/bot-profile.example.json"
)


def schema_issues(profile):
    return list(
        Draft202012Validator(BotProfile.model_json_schema()).iter_errors(profile)
    )


def test_profile_example_and_strict_sections():
    sample = json.loads(EXAMPLE.read_text())
    assert not schema_issues(sample)
    model = BotProfile.model_validate(sample)
    assert model.organization_context.include_images is False
    assert model.role_card.active_card.id == "default"
    assert model.role_card.active_card.sections[0].title == "背景"
    assert model.behavior_norms.sections[0].text == "- 先核对数据来源与可见范围"
    for value in (
        {**sample, "role": {"mission": "冲突入口"}},
        {**sample, "role_card": {**sample["role_card"], "model": {}}},
        {**sample, "behavior_norms": {**sample["behavior_norms"], "sections": "文本"}},
        {
            **sample,
            "behavior_norms": {
                "sections": [{"id": "custom", "title": "换\n行", "text": "两行标题"}],
            },
        },
    ):
        assert schema_issues(value)
        with pytest.raises(ValidationError):
            BotProfile.model_validate(value)
    with pytest.raises(ValidationError):
        BotProfile.model_validate({**sample, "model": {"api_key": "untrusted"}})
    with pytest.raises(ValidationError):
        BotProfile.model_validate(
            {**sample, "organization_context": {"context_sections": ["arbitrary"]}}
        )
    with pytest.raises(ValidationError, match="当前角色卡必须指向已有角色卡"):
        BotProfile.model_validate(
            {
                **sample,
                "role_card": {**sample["role_card"], "active_card_id": "missing"},
            }
        )
    with pytest.raises(ValidationError, match="角色卡标识不能重复"):
        BotProfile.model_validate(
            {
                **sample,
                "role_card": {
                    **sample["role_card"],
                    "cards": sample["role_card"]["cards"] * 2,
                },
            }
        )
    with pytest.raises(ValidationError, match="分节标识不能重复"):
        BotProfile.model_validate(
            {
                **sample,
                "behavior_norms": {
                    "sections": [sample["behavior_norms"]["sections"][0]] * 2
                },
            }
        )
    empty = BotProfile.model_validate(
        {
            **sample,
            "role_card": {"identity": sample["role_card"]["identity"]},
            "behavior_norms": {},
        }
    )
    assert empty.role_card.active_card is None and empty.behavior_norms.sections == []


def test_profile_schema_exposes_only_optional_context_sections():
    sample = json.loads(EXAMPLE.read_text())
    assert Context().context_sections == ["recent_messages"]
    sample["organization_context"]["context_sections"] = []
    assert not schema_issues(sample)
    sample["organization_context"]["context_sections"] = [
        "role_card",
        "skills",
        "behavior_norms",
        "recent_messages",
        "current_user_message",
    ]
    assert schema_issues(sample)
    with pytest.raises(ValidationError):
        BotProfile.model_validate(sample)
    sample["organization_context"]["context_sections"] = ["skills", "recent_messages"]
    canonical = BotProfile.model_validate(sample).model_dump(mode="json")
    assert canonical["organization_context"]["context_sections"] == [
        "skills",
        "recent_messages",
    ]
    assert not schema_issues(canonical)


@pytest.mark.parametrize(
    "permission", [None, "read-only", "workspace-write", "danger-full-access"]
)
def test_profile_native_permission_schema(permission):
    sample = json.loads(EXAMPLE.read_text())
    historical = {**sample, "model": {"dsh_permission": permission}}
    assert schema_issues(historical)
    with pytest.raises(ValidationError, match="model"):
        BotProfile.model_validate(historical)
    config = DshConfiguration.model_validate(
        {} if permission is None else {"native_permission": permission}
    )
    assert config.native_permission == (permission or dsh_agent.PERMISSION)
    with pytest.raises(ValidationError, match="native_permission"):
        DshConfiguration.model_validate({"native_permission": "full-access"})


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
                "role_card": {
                    "identity": {"display_name": "验收成员"},
                    "active_card_id": "default",
                    "cards": [
                        {"id": "default", "name": "验收角色卡", "lead": "验证草稿"}
                    ],
                },
            },
        },
    )


def test_profile_active_card_metadata_and_stable_slug(client, desktop_dsh):
    created = make_bot(client)
    assert created.status_code == 201, created.text
    bot = created.json()
    path = f"bots/{bot['id']}"
    api = "/api/v1/" + path
    role_doc = client.get(api + "/profile/draft").json()["profile"]
    role = role_doc["role_card"]
    lead = "完整开场。\n" + "具体工作说明。" * 1800
    role["cards"].append(
        {
            "id": "chosen",
            "name": "新角色卡",
            "tags": ["新标签", "发布标签"],
            "lead": lead,
        }
    )
    role["active_card_id"] = "chosen"
    role["identity"].update(
        slug="unpublished-slug-edit",
        display_name="换名后的成员",
        description="旧简介",
        tags=["旧标签"],
    )

    def save(revision):
        return command(
            client,
            path + "/profile/draft",
            {"expected_revision": revision, "profile": role_doc},
            method="PUT",
        )

    def publish(revision):
        return command(
            client,
            path + "/profile/publish",
            {"expected_revision": revision, "change_reason": "验收当前卡片元数据"},
        )

    rejected = save(1)
    assert rejected.status_code == 422
    assert rejected.json()["detail"][0]["loc"][-1] == "slug"
    assert client.get(api).json()["slug"] == bot["slug"]
    assert client.get(api + "/profile/draft").json()["revision"] == 1
    role["identity"].pop("slug")
    saved = save(1)
    assert saved.status_code == 200, saved.text
    identity = saved.json()["profile"]["role_card"]["identity"]
    assert identity["description"] == lead and identity["tags"] == [
        "新标签",
        "发布标签",
    ]
    registry = client.get(api).json()
    assert registry["slug"] == bot["slug"]
    assert registry["display_name"] == "换名后的成员"
    assert registry["description"] == lead and registry["tags"] == identity["tags"]
    assert registry in client.get("/api/v1/bots").json()
    published = publish(2)
    assert published.status_code == 200, published.text
    assert published.json()["profile"]["role_card"]["identity"] == identity
    with db.transaction() as conn:
        assert bot_studio.core.row(conn, "bots", bot["id"])["description"] == lead
    history = client.get(api + "/profile/versions")
    assert history.status_code == 200, history.text
    assert history.json()[0]["profile"]["role_card"]["identity"]["description"] == lead

    role["identity"]["slug"] = "second-rename"
    assert save(3).status_code == 422
    role["identity"].pop("slug")
    role["active_card_id"] = "default"
    switched = save(3)
    assert switched.status_code == 200, switched.text
    assert (
        switched.json()["profile"]["role_card"]["identity"]["description"] == "验证草稿"
    )
    assert client.get(api).json()["description"] == lead
    assert publish(4).status_code == 200
    assert client.get(api).json()["description"] == "验证草稿"
    assert client.get(api).json()["tags"] == []


def test_create_bot_with_project_only_prepares_draft_scope(client):
    body = {
        "slug": "ux2-project-draft",
        "change_reason": "从指定项目创建",
        "initial_project_id": "atlas",
        "profile": {
            "role_card": {"identity": {"display_name": "项目草稿成员"}},
            "organization_permissions": {"project_allowlist": ["documents"]},
        },
    }
    invalid = command(client, "bots", {**body, "initial_project_id": "unavailable-ux2"})
    assert invalid.status_code == 403
    first = command(client, "bots", body, key="project-draft-ux2")
    assert first.status_code == 201, first.text
    assert command(client, "bots", body, key="project-draft-ux2").json() == first.json()
    bot = first.json()
    assert bot["current_profile_version_id"] is None
    draft = client.get(f"/api/v1/bots/{bot['id']}/profile/draft").json()
    assert draft["profile"]["organization_permissions"]["project_allowlist"] == [
        "atlas"
    ]
    assert client.get("/api/v1/projects", params={"bot_id": bot["id"]}).json() == []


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
            draft["organization_permissions"]["project_allowlist"]
            == draft["organization_permissions"]["tool_grants"]
            == []
        )
        assert "model" not in draft and "runtime" not in draft
        assert draft["organization_context"]["response_mode"] == "model_runtime"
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
    assert bot["id"] not in {item["id"] for item in client.get(api + "bots").json()}
    assert bot["id"] in {
        item["id"] for item in client.get(api + "bots?include_archived=true").json()
    }


def test_binding_permission_owner_confirmation_is_independent_of_profile(client):
    bot = make_bot(client).json()
    profile_path = f"bots/{bot['id']}/profile"
    binding_path = f"bots/{bot['id']}/agent-runtime-bindings"
    instance = client.get("/api/v1/agent-runtime/instances").json()[0]
    settings = {
        "display_name": "独立权限",
        "runtime_instance_id": instance["id"],
        "purposes": ["chat"],
        "project_ids": [],
        "allow_organization": True,
        "native_configuration": {"native_permission": "danger-full-access"},
        "change_reason": "原生权限确认",
    }
    assert (
        command(
            client, binding_path, {**settings, "confirm_high_permission": True}
        ).status_code
        == 403
    )
    draft = client.get("/api/v1/" + profile_path + "/draft").json()
    draft["profile"]["organization_permissions"]["file_access_policy"] = "unrestricted"
    saved = command(
        client,
        profile_path + "/draft",
        {
            "expected_revision": draft["revision"],
            "profile": draft["profile"],
        },
        method="PUT",
    )
    assert saved.status_code == 200, saved.text
    published = command(
        client,
        profile_path + "/publish",
        {
            "expected_revision": saved.json()["revision"],
            "change_reason": "独立发布组织上限",
        },
    )
    assert published.is_success, published.text
    assert command(client, binding_path, settings).status_code == 409
    created = command(
        client, binding_path, {**settings, "confirm_high_permission": True}
    )
    assert created.status_code == 201, created.text
    binding = created.json()
    assert binding["version"]["confirmed_high_permission"] is True
    path = binding_path + "/" + binding["id"] + "/versions"
    settings.pop("runtime_instance_id")
    closed = command(
        client,
        path,
        {
            **settings,
            "expected_revision": 1,
            "native_configuration": {"native_permission": "read-only"},
        },
    )
    assert closed.status_code == 201, closed.text
    rollback = path + "/" + binding["version"]["id"] + "/rollback"
    body = {"expected_revision": 2, "change_reason": "重新审核历史权限"}
    assert command(client, rollback, body).status_code == 409
    restored = command(client, rollback, {**body, "confirm_high_permission": True})
    assert restored.status_code == 201
    assert restored.json()["version"]["restored_from_id"] == binding["version"]["id"]
    assert client.get("/api/v1/" + profile_path).json() == published.json()


def test_draft_publish_rollback_and_diff(client):
    api = "/api/v1/"
    bot = make_bot(client).json()
    base = f"bots/{bot['id']}/profile"
    old = client.get(api + base + "/draft").json()
    doc = old["profile"]
    rejected = command(
        client,
        base + "/draft",
        {
            "expected_revision": 1,
            "profile": {**doc, "model": {"model_profile_id": "local-qwen"}},
        },
        method="PUT",
    )
    assert rejected.status_code == 422
    doc["organization_permissions"]["project_allowlist"] = ["atlas"]
    doc["organization_context"]["include_images"] = True
    saved = command(
        client, base + "/draft", {"expected_revision": 1, "profile": doc}, method="PUT"
    ).json()
    assert saved["revision"] == 2
    assert saved["profile"]["organization_context"]["include_images"] is True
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
    assert issues["errors"] == []
    doc["organization_context"]["include_images"] = False
    doc["organization_permissions"]["tools"] = [
        {"tool_id": "project.context", "enabled": True}
    ]
    r = command(
        client, base + "/draft", {"expected_revision": 2, "profile": doc}, method="PUT"
    ).json()
    issues = command(
        client, base + "/validate", {"expected_revision": r["revision"]}
    ).json()
    assert "organization_permissions.tools.0.enabled" in {
        item["path"] for item in issues["errors"]
    }
    doc["organization_permissions"]["tools"] = []
    r = command(
        client, base + "/draft", {"expected_revision": 3, "profile": doc}, method="PUT"
    ).json()
    publish = {
        "expected_revision": r["revision"],
        "change_reason": "首发",
    }
    from tests.test_a3_configuration import create_binding

    instance = client.get(api + "agent-runtime/instances").json()[0]
    binding = create_binding(client, bot, instance)
    test = command(
        client,
        base + "/test",
        {
            "expected_revision": r["revision"],
            "text": "回答两个字",
            "binding_id": binding["id"],
            "binding_version_id": binding["version"]["id"],
        },
    ).json()
    assert test["draft_revision"] == r["revision"] and test["status"] == "queued"
    key = "phase1-replay-publish"
    v1 = command(client, base + "/publish", publish, key).json()
    assert (
        v1["version_number"] == 1
        and v1 == command(client, base + "/publish", publish, key).json()
    )
    assert client.get(api + "bots/" + bot["id"]).json()["lifecycle"] == "active"
    assert client.get(api + "projects", params={"bot_id": bot["id"]}).json() == []
    assert command(
        client,
        f"projects/atlas/members/{bot['id']}",
        {"enabled": True, "expected_revision": 0, "reason": "授予验收访问"},
        method="PUT",
    ).is_success
    assert client.get(api + "projects", params={"bot_id": bot["id"]}).json() == [
        {"id": "atlas", "title": "北岸手册"}
    ]
    r = client.get(api + base + "/draft").json()
    doc["role_card"]["cards"][0]["lead"] = "清晰表达"
    r = command(
        client,
        base + "/draft",
        {"expected_revision": r["revision"], "profile": doc},
        method="PUT",
    ).json()
    assert (
        client.get(api + base).json()["profile"]["role_card"]["cards"][0]["lead"]
        == "验证草稿"
    )
    v2 = command(
        client,
        base + "/publish",
        {"expected_revision": r["revision"], "change_reason": "第二版"},
    ).json()
    assert v2["version_number"] == 2
    changes = client.get(
        api + base + "/diff", params={"from": v1["id"], "to": v2["id"]}
    ).json()
    assert changes == [
        {"path": "role_card.cards.0.lead", "before": "验证草稿", "after": "清晰表达"}
    ]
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
    assert response.status_code == 404 and secret not in response.text
    assert {
        row["id"] for row in client.get("/api/v1/agent-runtime/providers").json()
    } == {"dsh", "codex"}
    with db.transaction() as conn:
        assert (
            conn.execute(
                "SELECT to_regclass('provider_secrets') AS relation"
            ).fetchone()["relation"]
            is None
        )


def test_preview_of_service_member_leaves_no_business_records(monkeypatch, request):
    from apps.extensions import sandbox
    from tests.test_a2_agent_execution import controlled_instance
    from tests.test_a3_configuration import create_binding

    monkeypatch.setenv("PAO_ENABLE_TURN_BASED", "1")
    client = request.getfixturevalue("client")
    ident = str(uuid5(db.OWNER, "knowledge-member"))
    instance = controlled_instance(client)
    binding = create_binding(client, {"id": ident}, instance, projects=["atlas"])
    response = command(
        client,
        f"bots/{ident}/profile/test",
        {
            "expected_revision": 0,
            "text": "隔离沙盒的合成项目问题",
            "project_id": "atlas",
            "binding_id": binding["id"],
            "binding_version_id": binding["version"]["id"],
        },
    )
    assert response.status_code == 202, response.text
    sandbox.run(sandbox.claim())
    result = client.get(
        f"/api/v1/bots/{ident}/profile/tests/{response.json()['id']}"
    ).json()
    assert result["status"] == "completed"
    assert "受控逐轮回执" in result["result"]
    with db.transaction() as c:
        assert (
            c.execute("SELECT count(*) AS n FROM project_questions_gaps").fetchone()[
                "n"
            ]
            == 0
        )
        assert c.execute("SELECT count(*) AS n FROM messages").fetchone()["n"] == 0
