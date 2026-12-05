"""A3 version ownership, authorization, preview and command identity."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation
from pydantic import ValidationError

from apps.api import db
from apps.api.runtime_contract import AdapterError, RuntimeEvent
from apps.api.turn_based_adapter import turn_based
from apps.extensions import sandbox
from scripts.migrations.initialize_before_empty import migrate as migrate_database


def call(client, method, path, body=None, *, key=None, status=200):
    response = client.request(
        method,
        "/api/v1/" + path,
        json=body,
        headers={"Idempotency-Key": key or str(uuid4())},
    )
    assert response.status_code == status, response.text
    return response.json()


@pytest.fixture
def controlled(monkeypatch, request):
    monkeypatch.setenv("PAO_ENABLE_TURN_BASED", "1")
    client = request.getfixturevalue("client")
    instances = call(client, "GET", "agent-runtime/instances")
    instance = next(item for item in instances if item["adapter_id"] == "turn-based")
    return client, instance


def draft(client, name="A3 合成成员"):
    return call(
        client,
        "POST",
        "bots",
        {
            "slug": "a3-" + uuid4().hex,
            "change_reason": "版本验收",
            "profile": {"role_card": {"identity": {"display_name": name}}},
        },
        status=201,
    )


def create_binding(client, bot, instance, *, permissions=None, projects=()):
    return call(
        client,
        "POST",
        f"bots/{bot['id']}/agent-runtime-bindings",
        {
            "display_name": "预览运行器",
            "runtime_instance_id": instance["id"],
            "purposes": ["chat"],
            "allow_organization": True,
            "project_ids": list(projects),
            "change_reason": "版本验收",
            "native_configuration": permissions or {"adapter_config_version": 1},
        },
        status=201,
    )


def publish_profile(client, path, notes, *, projects=None, response_mode=None):
    initial = call(client, "GET", path + "/draft")
    initial["profile"]["behavior_norms"]["lead"] = notes
    if response_mode is not None:
        initial["profile"]["organization_context"]["response_mode"] = response_mode
    if projects is not None:
        initial["profile"]["organization_permissions"]["project_allowlist"] = projects
        bot_id = path.split("/")[1]
        for project in projects:
            memberships = call(client, "GET", f"projects/{project}/members")
            current = next(
                (row for row in memberships if row["bot_id"] == bot_id), None
            )
            if not current or not current["enabled"]:
                call(
                    client,
                    "PUT",
                    f"projects/{project}/members/{bot_id}",
                    {
                        "enabled": True,
                        "expected_revision": current["revision"] if current else 0,
                        "reason": "隔离验收授权",
                    },
                )
    saved = call(
        client,
        "PUT",
        path + "/draft",
        {
            "expected_revision": initial["revision"],
            "profile": initial["profile"],
        },
    )
    return call(
        client,
        "POST",
        path + "/publish",
        {
            "expected_revision": saved["revision"],
            "change_reason": "合成验收",
        },
    )


def test_profile_publication_and_binding_revision_are_independent(controlled):
    client, instance = controlled
    bot = draft(client)
    profile_path = f"bots/{bot['id']}/profile"
    binding_path = f"bots/{bot['id']}/agent-runtime-bindings"
    published = publish_profile(client, profile_path, "角色和规范先于运行配置")
    assert set(published["profile"]) == {
        "role_card",
        "behavior_norms",
        "organization_context",
        "memory_policy",
        "organization_permissions",
    }
    assert not call(client, "GET", binding_path)["bindings"]
    assert published["default_conversation_id"]
    current = call(client, "GET", profile_path + "/draft")
    for key in ("model", "runtime", "tools", "dsh"):
        call(
            client,
            "PUT",
            profile_path + "/draft",
            {
                "profile": {**current["profile"], key: {}},
                "expected_revision": current["revision"],
            },
            status=422,
        )
    binding = create_binding(client, bot, instance)
    versions = f"{binding_path}/{binding['id']}/versions"
    body = {
        "display_name": "独立修改",
        "expected_revision": 1,
        "purposes": ["chat"],
        "allow_organization": True,
        "project_ids": [],
        "change_reason": "只改运行版本",
        "native_configuration": {"adapter_config_version": 1},
    }
    call(
        client,
        "POST",
        versions,
        {
            **body,
            "native_configuration": {
                "adapter_config_version": 1,
                "adapter_configuration": {"secret": "dummy"},
            },
        },
        status=422,
    )
    amended = call(client, "POST", versions, body, key="a3-publish", status=201)
    assert call(client, "POST", versions, body, key="a3-publish", status=201) == amended
    call(client, "POST", versions, body, status=409)
    restored = call(
        client,
        "POST",
        f"{versions}/{binding['version']['id']}/rollback",
        {
            "expected_revision": amended["version"]["version_number"],
            "change_reason": "恢复第一版",
        },
        status=201,
    )
    assert restored["version"]["restored_from_id"] == binding["version"]["id"]
    assert (
        restored["version"]["native_configuration"]
        == binding["version"]["native_configuration"]
    )
    assert call(client, "GET", profile_path)["id"] == published["id"]
    with pytest.raises(CheckViolation), db.transaction() as conn:
        conn.execute(
            "UPDATE profile_drafts SET profile=profile||'{\"runtime\":{}}'::jsonb WHERE bot_id=%s",
            (bot["id"],),
        )


def test_preview_freezes_two_versions_and_preserves_formal_history(controlled):
    client, instance = controlled
    bot = draft(client)
    profile_path = f"bots/{bot['id']}/profile"
    binding = create_binding(client, bot, instance)
    body = {
        "expected_revision": 1,
        "binding_id": binding["id"],
        "binding_version_id": binding["version"]["id"],
        "text": "预览校验",
    }
    call(
        client,
        "POST",
        profile_path + "/test",
        {**body, "project_id": "dolphin"},
        status=403,
    )
    queued = call(
        client, "POST", profile_path + "/test", body, key="a3-test", status=202
    )
    assert (
        call(client, "POST", profile_path + "/test", body, key="a3-test", status=202)
        == queued
    )
    published = publish_profile(client, profile_path, "正式版本在预览排队后生效")
    assert published["version_number"] == 1
    assert [item["id"] for item in call(client, "GET", profile_path + "/versions")] == [
        published["id"]
    ]
    claim = sandbox.claim()
    assert str(claim.invocation_id) == queued["invocation_id"]
    assert sandbox.run(claim)
    trial = call(client, "GET", f"{profile_path}/tests/{queued['id']}")
    assert trial["status"] == "completed"
    assert trial["profile_version_id"] != published["id"]
    assert trial["binding_version_id"] == binding["version"]["id"]
    assert "受控逐轮回执" in trial["result"]
    assert "正式版本在预览排队后生效" not in str(trial["context_preview"])
    with db.transaction() as conn:
        row = conn.execute(
            """SELECT s.kind,s.closed_at,s.native_session_id,s.profile_version_id
               FROM agent_sessions s JOIN agent_invocations i ON i.agent_session_id=s.id WHERE i.id=%s""",
            (trial["invocation_id"],),
        ).fetchone()
        assert (
            row["kind"] == "preview"
            and row["closed_at"]
            and not row["native_session_id"]
        )
        assert str(row["profile_version_id"]) == trial["profile_version_id"]


def test_rebinding_preserves_profile_and_reset_adopts_latest(controlled):
    client, instance = controlled
    bot = draft(client)
    profile_path = f"bots/{bot['id']}/profile"
    first = publish_profile(client, profile_path, "固定第一版")
    chat = f"conversations/{first['default_conversation_id']}"
    primary = create_binding(client, bot, instance)
    alternate = create_binding(client, bot, instance)
    original = call(
        client, "POST", chat + "/reset-agent-context", {"binding_id": primary["id"]}
    )
    latest = publish_profile(client, profile_path, "已有新发布版本")
    switched = call(
        client,
        "POST",
        chat + "/reset-agent-context",
        {
            "session_id": original["id"],
            "binding_id": alternate["id"],
        },
    )
    assert (
        switched["profile_version_id"] == original["profile_version_id"] == first["id"]
    )
    assert switched["runtime_binding_version_id"] == alternate["version"]["id"]
    assert switched["generation"] == original["generation"] + 1
    changed = call(
        client, "POST", chat + "/reset-agent-context", {"session_id": switched["id"]}
    )
    assert changed["profile_version_id"] == latest["id"]


def test_preview_checks_revocation_before_adapter_probe(controlled, monkeypatch):
    client, instance = controlled
    bot = draft(client)
    profile_path = f"bots/{bot['id']}/profile"
    publish_profile(client, profile_path, "隔离", projects=["dolphin"])
    binding = create_binding(client, bot, instance, projects=["dolphin"])
    current = call(client, "GET", profile_path + "/draft")
    body = {
        "expected_revision": current["revision"],
        "binding_id": binding["id"],
        "binding_version_id": binding["version"]["id"],
        "text": "受限测试",
    }
    call(
        client,
        "POST",
        profile_path + "/test",
        {**body, "project_id": "sdk-sandbox"},
        status=403,
    )
    trial = call(
        client,
        "POST",
        profile_path + "/test",
        {**body, "project_id": "dolphin"},
        status=202,
    )
    with db.command() as conn:
        conn.execute(
            """UPDATE bot_memberships SET valid_until=greatest(now(),valid_from+interval '1 microsecond')
               WHERE bot_id=%s AND project_id='dolphin'""",
            (bot["id"],),
        )

    def forbidden(*args):
        pytest.fail("撤权后调用了运行实例")

    monkeypatch.setattr("apps.api.runtime_registry.refresh_health", forbidden)
    assert sandbox.claim() is None
    call(client, "GET", f"{profile_path}/tests/{trial['id']}", status=403)
    with db.transaction() as conn:
        item = conn.execute(
            "SELECT status,dispatched_at FROM agent_invocations WHERE id=%s",
            (trial["invocation_id"],),
        ).fetchone()
        assert item == {"status": "failed", "dispatched_at": None}


def test_concurrent_draft_revision_rejects_the_second_writer(controlled):
    client, _ = controlled
    bot = draft(client)
    path = f"/api/v1/bots/{bot['id']}/profile/draft"
    initial = client.get(path).json()

    def save(lead):
        value = {**initial["profile"], "behavior_norms": {"lead": lead, "sections": []}}
        return client.put(
            path, json={"profile": value, "expected_revision": initial["revision"]}
        )

    with ThreadPoolExecutor(max_workers=2) as threads:
        results = list(threads.map(save, ("并发第一份", "并发第二份")))
    assert sorted(result.status_code for result in results) == [200, 409]
    winner = next(result.json() for result in results if result.is_success)
    assert client.get(path).json() == winner


def test_preview_unknown_keeps_the_original_invocation(controlled, monkeypatch):
    client, instance = controlled
    bot = draft(client)
    path = f"bots/{bot['id']}/profile"
    binding = create_binding(client, bot, instance)
    body = {
        "expected_revision": 1,
        "binding_id": binding["id"],
        "binding_version_id": binding["version"]["id"],
        "text": "原调用测试",
    }
    queued = call(
        client, "POST", path + "/test", body, key="original-preview", status=202
    )
    invoked = []

    def lose_receipt(invocation, sink, *, active):
        invoked.append(invocation.idempotency_key)
        sink(RuntimeEvent(invocation_id=invocation.id, attempt=1, kind="dispatching"))
        raise AdapterError("unknown_outcome", "原结果需要核验", dispatch="accepted")

    monkeypatch.setattr(turn_based, "invoke", lose_receipt)
    sandbox.run(sandbox.claim())
    sandbox.recover_jobs()
    assert (
        call(client, "POST", path + "/test", body, key="original-preview", status=202)
        == queued
    )
    assert (
        call(client, "GET", path + "/tests/" + queued["id"])["status"]
        == "unknown_outcome"
    )
    assert sandbox.claim() is None and len(invoked) == 1


def test_invalid_historical_draft_rolls_back_the_whole_migration(isolated_database):
    migrate_database(target_version=107)
    with db.command() as conn:
        conn.execute(
            """INSERT INTO profile_drafts(bot_id,base_published_version_id,profile)
               SELECT id,current_profile_version_id,
                  '{"schema_version":2,"role_card":[],"behavior_norms":{}}'::jsonb
               FROM bots WHERE slug='personal-assistant'"""
        )
    with pytest.raises(ValidationError):
        migrate_database()
    with db.transaction() as conn:
        row = conn.execute(
            """SELECT (SELECT max(version) FROM pao_migrations) AS version,
               to_regclass('effective_profile_versions') IS NOT NULL AS old_model,
               to_regclass('configuration_migration_archive') IS NULL AS rolled_back"""
        ).fetchone()
        assert row == {"version": 107, "old_model": True, "rolled_back": True}
