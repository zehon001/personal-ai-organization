import hashlib
import json
from pathlib import Path
from uuid import uuid5

import pytest
from jsonschema import Draft202012Validator
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from apps.api import bot_studio, db, dsh_agent
from apps.api.dsh_runtime_adapter import DshConfiguration
from apps.api.profile_schema import BotProfile, Context, profile_for
from scripts.migrations import profile_cards
from scripts.migrations.profile_before_a3 import BotProfile as PreviousProfile
from scripts.migrations.profile_binding_separation import organization_profile

EXAMPLE = (
    Path(__file__).resolve().parents[1]
    / "docs/phase-1-bot-chat/schemas/bot-profile.example.json"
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


def test_seed_profile_projection_preserves_source_and_scope(client):
    with db.transaction() as c:
        ident = uuid5(db.OWNER, "personal-assistant")
        bot = c.execute("SELECT * FROM bots WHERE id=%s", (ident,)).fetchone()
        raw = c.execute(
            """SELECT original FROM configuration_migration_archive WHERE record_type='bot_profile_versions'
               AND (original->>'bot_id')::uuid=%s AND original->>'version_number'='1'""",
            (ident,),
        ).fetchone()
        v1 = raw["original"]
        projected = profile_for(bot_studio.lookup_version(c, bot, v1["id"]))
        assert v1["version_number"] == v1["profile_schema_version"] == 1
        assert v1["profile"]["model_policy"] == {"runtime": "demo-local"}
        quality = next(
            section
            for section in projected.behavior_norms.sections
            if section.id == "quality_standards"
        )
        assert quality.text.splitlines() == [
            "- " + item for item in v1["profile"]["role"]["quality_bar"]
        ]
        assert (
            projected.role_card.expertise_references.model_dump()
            == v1["profile"]["expertise"]
        )
        assert projected.memory_policy.read_scope_refs == ["private_bot"]
        assert projected.organization_permissions.project_allowlist == [
            "documents",
            "atlas",
            "field-notes",
        ]
        assert projected.organization_context.response_mode == "hybrid"
        assert (
            "model" not in projected.model_dump()
            and "runtime" not in projected.model_dump()
        )
        assert not schema_issues(projected.model_dump(mode="json"))
        v1["profile"]["role"]["quality_bar"] = ["补充质量要求"] * 81
        projected = profile_cards.from_v1(bot, v1["profile"])
        quality = next(
            section
            for section in projected.behavior_norms.sections
            if section.id == "quality_standards"
        )
        assert len(quality.text.splitlines()) == 81
        assert not schema_issues(organization_profile(projected))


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


@pytest.mark.parametrize("explicit_sections", [False, True])
def test_legacy_context_sections_are_archived_and_canonical_drafts_replay(
    revision_99_database,
    request,
    explicit_sections,
):
    bot_id = uuid5(db.OWNER, "personal-assistant")
    path = f"bots/{bot_id}/profile/draft"
    selected = ["project_context"] if explicit_sections else ["recent_messages"]
    key = "legacy-context-draft"
    with db.transaction() as conn:
        bot = conn.execute("SELECT * FROM bots WHERE id=%s", (bot_id,)).fetchone()
        base = bot["current_profile_version_id"]
        seed = conn.execute(
            "SELECT profile FROM bot_profile_versions WHERE id=%s", (base,)
        ).fetchone()
        legacy = profile_cards.from_v1(bot, seed["profile"]).model_dump(mode="json")
        legacy["context"]["context_sections"] = [
            "role_card",
            "behavior_norms",
            *selected,
            "current_user_message",
        ]
        legacy_body = {"expected_revision": 3, "profile": legacy}
        receipt = {"profile": legacy, "revision": 4}
        route = f"profile_draft/{bot_id}"
        signature = hashlib.sha256(
            json.dumps(
                [route, legacy_body], ensure_ascii=False, sort_keys=True
            ).encode()
        ).hexdigest()
        conn.execute(
            """INSERT INTO profile_drafts(bot_id,base_published_version_id,profile,revision)
               VALUES(%s,%s,%s,4)""",
            (bot_id, base, Jsonb(legacy)),
        )
        conn.execute(
            "INSERT INTO command_receipts(key,signature,response) VALUES(%s,%s,%s)",
            (key, signature, Jsonb(receipt)),
        )

    client = request.getfixturevalue("client")
    draft = client.get("/api/v1/" + path).json()
    assert draft["revision"] == 4
    assert draft["profile"]["organization_context"]["context_sections"] == selected
    assert command(client, path, legacy_body, key=key, method="PUT").status_code == 422
    with db.transaction() as conn:
        original = conn.execute(
            "SELECT original FROM configuration_migration_archive WHERE record_type='command_receipts' AND source_key=%s",
            (key,),
        ).fetchone()["original"]
        assert original["signature"] == signature and original["response"] == receipt
    body = {"expected_revision": 4, "profile": draft["profile"]}
    current = command(client, path, body, key="a3-current-profile", method="PUT")
    assert current.is_success
    assert (
        command(client, path, body, key="a3-current-profile", method="PUT").json()
        == current.json()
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


def test_old_split_profile_read_save_and_publish_preserves_history(
    revision_99_database, desktop_dsh, request
):
    ident = uuid5(db.OWNER, "knowledge-member")
    path = f"bots/{ident}/profile"
    api = "/api/v1/" + path
    with db.transaction() as c:
        bot = bot_studio.core.row(c, "bots", ident)
        v1 = bot_studio.core.row(
            c, "bot_profile_versions", bot["current_profile_version_id"]
        )
        original = v1["profile"]
        original["expertise"] = {
            "domain_ids": ["sdk-definitions"],
            "project_ids": ["field-notes"],
        }
        split = {
            "schema_version": 2,
            "identity": {
                "slug": bot["slug"],
                "display_name": "旧版验收成员",
                "description": "历史资料",
                "language": "en-US",
                "timezone": "Asia/Shanghai",
                "tags": ["历史类型"],
                "avatar_asset_id": "legacy-avatar",
            },
            "role": {
                "mission": "核对历史资料",
                "responsibilities": ["整理问答"],
                "non_responsibilities": ["修改项目资料"],
                "goals": ["术语一致"],
                "quality_standards": ["提供出处"],
                "escalation_rules": ["出现分歧时升级"],
                "output_preferences": {
                    "format": "report",
                    "report_structure": ["摘要", "出处"],
                },
            },
            "persona": {
                "summary": "审慎回答",
                "traits": ["专业"],
                "tone": "平实",
                "communication_rules": ["先说结论"],
                "response_structure": "结论 / 依据",
                "good_examples": ["依据本地手册"],
                "bad_examples": ["凭空猜测"],
                "forbidden_behaviors": ["添加未经核实的内容"],
                "greeting_style": "问好后直接回答",
                "emoji_policy": "off",
            },
        }
        source = profile_cards.from_v1(bot, original).model_dump(mode="json")
        split.update(
            {
                name: source[name]
                for name in ("model", "runtime", "permissions", "behavior")
            }
        )
        old_id = c.execute(
            """INSERT INTO bot_profile_versions
                 (bot_id,version_number,profile_schema_version,profile,legacy_profile,change_reason,created_by)
               VALUES (%s,2,2,%s,%s,'旧版格式',%s) RETURNING id""",
            (ident, Jsonb(split), Jsonb(original), db.OWNER),
        ).fetchone()["id"]
        c.execute(
            "UPDATE bots SET current_profile_version_id=%s WHERE id=%s",
            (old_id, ident),
        )
        c.execute(
            """INSERT INTO profile_drafts
                 (bot_id,base_published_version_id,profile,revision,dirty)
               VALUES (%s,%s,%s,5,true)""",
            (ident, old_id, Jsonb(split)),
        )
        jobs = c.execute(
            """INSERT INTO profile_sandbox_tests
                 (bot_id,draft_revision,runtime_profile_id,profile,runtime_snapshot,input_text,status)
               SELECT %s,5,%s,%s,'{}','合成历史沙盒',s
               FROM unnest(ARRAY['queued','running','completed','failed']) s
               RETURNING id,to_jsonb(profile_sandbox_tests) AS original""",
            (ident, source["runtime"]["runtime_profile_id"], Jsonb(split)),
        ).fetchall()

        profile_cards.migrate(c)
        profile_cards.migrate(c)
        for job in jobs:
            saved = c.execute(
                """SELECT to_jsonb(t) AS row, a.original FROM profile_sandbox_tests t
                   LEFT JOIN profile_migration_originals a ON a.source='sandbox' AND a.id=t.id
                   WHERE t.id=%s""",
                (job["id"],),
            ).fetchone()
            if job["original"]["status"] in ("queued", "running"):
                assert saved["original"] == job["original"]
                assert {**saved["row"], "profile": split} == job["original"]
                migrated = PreviousProfile.model_validate(saved["row"]["profile"])
                assert (
                    migrated.role_card.active_card.lead
                    == split["identity"]["description"]
                )
            else:
                assert saved == {"row": job["original"], "original": None}
        archived = c.execute(
            "SELECT original FROM profile_migration_originals WHERE id=%s AND source='draft'",
            (ident,),
        ).fetchone()
        assert archived["original"]["profile"] == split
        assert archived["original"]["dirty"] and archived["original"]["revision"] == 5

    client = request.getfixturevalue("client")
    draft = client.get(api + "/draft").json()
    from copy import deepcopy

    doc = deepcopy(draft["profile"])
    assert draft["revision"] == 5
    assert doc == client.get(api).json()["profile"]
    assert not {"identity", "role", "persona"} & doc.keys()
    assert doc["role_card"]["identity"] == {
        key: value
        for key, value in split["identity"].items()
        if key not in {"slug", "language", "timezone"}
    }
    assert doc["organization_context"]["language"] == split["identity"]["language"]
    assert doc["organization_context"]["timezone"] == split["identity"]["timezone"]
    role = doc["role_card"]
    card = role["cards"][0]
    norms = doc["behavior_norms"]
    assert card["id"] == role["active_card_id"] == "default"
    assert card["lead"] == "历史资料"
    assert card["tags"] == ["历史类型"]
    role_text = "\n".join(section["text"] for section in card["sections"])
    norms_text = "\n".join(section["text"] for section in norms["sections"])
    for text in (
        "核对历史资料",
        "整理问答",
        "修改项目资料",
        "术语一致",
        "report",
        "审慎回答",
        "专业",
        "平实",
        "结论 / 依据",
        "依据本地手册",
        "凭空猜测",
        "问好后直接回答",
        "off",
    ):
        assert text in role_text
    for text in ("先说结论", "提供出处", "出现分歧时升级", "添加未经核实的内容"):
        assert text in norms_text
    assert role["expertise_references"] == original["expertise"]
    assert doc["organization_permissions"] == {**split["permissions"], "tools": []}

    card["lead"] = "维护组织术语表"
    card["sections"].insert(
        0, {"id": "custom", "title": "术语目录", "text": "任意正文与自定义标题"}
    )
    expression = next(item for item in card["sections"] if item["id"] == "expression")
    expression["title"] = "我自定义的表达标题"
    expression["text"] += "\n\n### 后续记录\n保留我自己加的内容"
    card["sections"] = [
        item for item in card["sections"] if item["id"] != "personality"
    ]
    role["cards"].append(
        {
            "id": "alternate",
            "name": "另一张卡",
            "tags": ["并行草案"],
            "lead": "留作切换实验",
            "sections": [
                {"id": "custom", "title": "同 ID 相互独立", "text": "另一张卡的内容"}
            ],
        }
    )
    norms["lead"] = "补充规范适用范围"
    norms["sections"].insert(
        0, {"id": "custom-norm", "title": "自定义约定", "text": "先核对已发布术语"}
    )
    norms["sections"].reverse()
    response = command(
        client, path + "/draft", {"expected_revision": 5, "profile": doc}, method="PUT"
    )
    assert response.status_code == 200, response.text
    role["identity"]["description"] = card["lead"]
    assert response.json()["profile"] == doc
    assert client.get(api + "/draft").json()["profile"] == doc

    # Retired input cannot overwrite the new draft or resurrect a deleted section.
    rejected = command(
        client,
        path + "/draft",
        {"expected_revision": 6, "profile": split},
        method="PUT",
    )
    assert rejected.status_code == 422
    assert client.get(api + "/draft").json()["profile"] == doc
    expression["text"] = expression["text"].replace(
        "### 沟通风格\n平实", "### 沟通风格\n直接"
    )
    body = {"expected_revision": 6, "profile": doc}
    response = command(
        client, path + "/draft", body, key="card-profile-receipt", method="PUT"
    )
    assert response.status_code == 200, response.text
    assert response.json()["profile"] == doc
    assert (
        command(
            client, path + "/draft", body, key="card-profile-receipt", method="PUT"
        ).json()
        == response.json()
    )
    publish = command(
        client,
        path + "/publish",
        {"expected_revision": 7, "change_reason": "发布角色卡与行为规范"},
    )
    assert publish.status_code == 200, publish.text
    assert publish.json()["profile"] == doc
    assert publish.json()["version_number"] == 3
    assert client.get(api).json() == publish.json()
    assert len(client.get(api + "/versions").json()) == 3
    with db.transaction() as c:
        old = c.execute(
            "SELECT original FROM configuration_migration_archive WHERE record_type='bot_profile_versions' AND source_key=%s",
            (str(old_id),),
        ).fetchone()["original"]
        assert old["profile"] == split and old["legacy_profile"] == original
        stored = bot_studio.current(c, bot_studio.core.row(c, "bots", ident))
        assert stored["profile"] == doc

    assert client.get(api + "-versions").status_code == 404
    assert command(client, path, {"profile": split}, method="PATCH").status_code == 405
    assert client.get(api).json()["profile"] == doc
    restored = command(
        client,
        path + "/rollback/" + str(old_id),
        {"expected_revision": 8, "change_reason": "恢复历史角色卡"},
    )
    assert restored.is_success, restored.text
    assert restored.json()["profile"] == draft["profile"]
    assert restored.json()["restored_from_id"] == str(old_id)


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
        "confirm_project_grants": True,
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
    assert [p["id"] for p in client.get("/api/v1/agent-runtime/providers").json()] == [
        "dsh"
    ]
    with db.transaction() as c:
        assert c.execute("SELECT 1 FROM provider_secrets").fetchone() is None
        assert (
            c.execute(
                "SELECT enabled FROM model_profiles WHERE id='local-qwen'"
            ).fetchone()["enabled"]
            is False
        )


def test_dsh_cutover_rebases_current_config_and_keeps_chat_history(
    revision_99_database,
):
    migration = EXAMPLE.parents[3] / "apps/api/084_unify_dsh_default.sql"
    with db.transaction() as c:
        bot_id = uuid5(db.OWNER, "personal-assistant")
        bot = c.execute("SELECT * FROM bots WHERE id=%s", (bot_id,)).fetchone()
        initial = bot_studio.current(c, bot)
        old = profile_cards.from_v1(bot, initial["profile"])
        old.model.provider_connection_id = "local-llama"
        old.model.model_profile_id = "local-qwen"
        old.runtime.runtime_adapter_id = "llama.cpp"
        old.runtime.runtime_profile_id = "local-text-v1"
        version = c.execute(
            """INSERT INTO bot_profile_versions(bot_id,version_number,profile_schema_version,profile,change_reason,created_by)
               VALUES(%s,2,2,%s,'旧版模型',%s) RETURNING *""",
            (bot_id, Jsonb(old.model_dump(mode="json")), db.OWNER),
        ).fetchone()
        c.execute(
            "UPDATE bots SET current_profile_version_id=%s WHERE id=%s",
            (version["id"], bot_id),
        )
        old.role_card.active_card.lead = "保留尚未发布的草稿"
        bot_studio.put_draft(c, bot_id, version["id"], 3, old)
        chat = c.execute(
            """INSERT INTO conversations(bot_id,owner_id,project_id,title,profile_version_id)
               VALUES (%s,%s,'atlas','旧会话',%s) RETURNING id""",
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
        assert saved["profile"]["role_card"]["cards"][0]["lead"] == "保留尚未发布的草稿"
        assert c.execute(
            "SELECT status,profile_version_id FROM conversations WHERE id=%s",
            (chat["id"],),
        ).fetchone() == {"status": "archived", "profile_version_id": version["id"]}
        assert c.execute(
            "SELECT content FROM messages WHERE conversation_id=%s", (chat["id"],)
        ).fetchone()["content"] == {"text": "保留消息"}


def test_preview_of_service_member_leaves_no_business_records(monkeypatch, request):
    from apps.extensions import sandbox
    from tests.test_a3_configuration import create_binding

    monkeypatch.setenv("PAO_ENABLE_TURN_BASED", "1")
    client = request.getfixturevalue("client")
    ident = str(uuid5(db.OWNER, "knowledge-member"))
    instance = next(
        item
        for item in client.get("/api/v1/agent-runtime/instances").json()
        if item["adapter_id"] == "turn-based"
    )
    binding = create_binding(client, {"id": ident}, instance, projects=["atlas"])
    response = command(
        client,
        f"bots/{ident}/profile/test",
        {
            "expected_revision": 0,
            "text": "隔离沙盒的合成 SDK 问题",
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
        assert c.execute("SELECT count(*) AS n FROM pilot_gaps").fetchone()["n"] == 0
        assert c.execute("SELECT count(*) AS n FROM messages").fetchone()["n"] == 0
