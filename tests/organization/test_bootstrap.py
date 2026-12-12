"""Blank PostgreSQL bootstrap, scoped organization commands and Demo Pack lifecycle."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from apps.api import db, main, worker
from scripts.retired_dolphin import TABLES
from tests.fixtures.http import call
from tests.fixtures.profiles import draft

PACK = "demo-packs/personal-organization-demo"


@pytest.fixture
def blank(isolated_database, monkeypatch):
    monkeypatch.setenv("PAO_ENABLE_TURN_BASED", "1")
    main.initialize()
    with db.transaction() as conn:
        first = conn.execute("SELECT * FROM pao_migrations").fetchall()
    with TestClient(
        main.app, base_url="http://localhost", client=("127.0.0.1", 9900)
    ) as client:
        with db.transaction() as conn:
            assert conn.execute("SELECT * FROM pao_migrations").fetchall() == first
        yield client


def post(client, path, body, status=201, key=None):
    return call(client, "POST", path, body, status=status, key=key)


def command(client, operation, revision, version=None, *, key=None, status=200):
    data = {"expected_revision": revision, "reason": "隔离验收"}
    if version:
        data["version"] = version
    return post(client, f"{PACK}/{operation}", data, status=status, key=key)


def org_counts(conn):
    return {
        t: conn.execute("SELECT count(*) AS n FROM " + t).fetchone()["n"]
        for t in (
            "owners",
            "projects",
            "bots",
            "bot_profile_versions",
            "conversations",
            "tasks",
            "bot_memberships",
            "bot_workspace_bindings",
            "runtime_instances",
            "capability_bindings",
            "domain_extension_states",
            "domain_extension_schemas",
            "demo_pack_installations",
        )
    }


def test_blank_boot_without_bot_project_runtime_or_extension(blank):
    with db.transaction() as c:
        assert org_counts(c) == dict.fromkeys(org_counts(c), 0) | {"owners": 1}
        tables = c.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname=current_schema()"
        ).fetchall()
        assert TABLES.isdisjoint(row["tablename"] for row in tables)
        assert (
            c.execute(
                "SELECT to_regclass('chat_runtime_profiles') AS table_name"
            ).fetchone()["table_name"]
            is None
        )
        assert not c.execute(
            "SELECT 1 FROM capability_versions WHERE capability_id LIKE 'dolphin.%'"
        ).fetchone()
    assert call(blank, "GET", "agent-runtime/instances") == []
    assert any(
        row["id"] == "pao.turn_based"
        for row in call(blank, "GET", "agent-runtime/types")
    )
    assert call(blank, "GET", "domain-extensions") == []
    call(blank, "GET", "extensions/dolphin-data/reports?project_id=unknown", status=404)


def test_startup_leaves_an_older_database_for_offline_recovery(isolated_database):
    with db.command() as conn:
        conn.execute(
            "CREATE TABLE pao_migrations(version integer PRIMARY KEY); "
            "INSERT INTO pao_migrations VALUES (111)"
        )
    with pytest.raises(RuntimeError, match="离线导入"):
        main.initialize()
    with db.transaction() as conn:
        assert conn.execute("SELECT version FROM pao_migrations").fetchall() == [
            {"version": 111}
        ]
        assert (
            conn.execute("SELECT to_regclass('owners') AS relation").fetchone()[
                "relation"
            ]
            is None
        )


def test_project_acl_intersects_the_published_profile_and_blocks_unconfigured_work(
    blank,
):
    key = str(uuid4())
    project = post(blank, "projects", {"title": "任意领域项目"}, key=key)
    assert project == post(blank, "projects", {"title": "任意领域项目"}, key=key)
    other = post(blank, "projects", {"title": "另一个项目"})
    member = draft(blank, "独立组织成员")
    path = f"bots/{member['id']}/profile"
    original = call(blank, "GET", path + "/draft")
    original["profile"]["organization_permissions"]["project_allowlist"] = [
        project["id"]
    ]
    saved = call(
        blank,
        "PUT",
        path + "/draft",
        {
            "expected_revision": original["revision"],
            "profile": original["profile"],
        },
    )
    post(
        blank,
        path + "/publish",
        {"expected_revision": saved["revision"], "change_reason": "只确认范围上限"},
        status=200,
    )
    member_query = "projects?bot_id=" + member["id"]
    assert call(blank, "GET", member_query) == []
    change = {"enabled": True, "expected_revision": 0, "reason": "独立授予"}
    scope = f"projects/{project['id']}/members/{member['id']}"
    assert call(blank, "PUT", scope, change)["effective"]
    assert not call(
        blank, "PUT", f"projects/{other['id']}/members/{member['id']}", change
    )["effective"]
    assert call(blank, "GET", member_query) == [project]
    call(blank, "PUT", scope, change, status=409)
    chat = post(
        blank,
        "conversations",
        {"bot_id": member["id"], "project_id": project["id"], "title": "设置验收"},
    )
    post(blank, f"conversations/{chat['id']}/messages", {"text": "先保留输入"})
    messages = call(blank, "GET", f"conversations/{chat['id']}/messages")
    assert messages[0]["content"]["text"] == "先保留输入"
    assert (
        "运行绑定" in messages[-1]["content"]["text"]
        and messages[-1]["invocation"]["agent_invocation_id"] is None
    )
    goal = post(
        blank,
        "requests",
        {"project_id": project["id"], "title": "验收", "objective": "先保留任务"},
    )
    job = post(
        blank,
        "tasks",
        {
            "assignee_bot_id": member["id"],
            "request_id": goal["id"],
            "title": "任务",
            "objective": "保留执行意图",
        },
    )
    assert worker.claim_one()
    task = call(blank, "GET", f"tasks/{job['id']}")
    assert task["status"] == "blocked" and task["runs"] == []
    assert "运行绑定" in task["error_message"]
    invalid = {"bot_id": member["id"], "project_id": other["id"], "title": "跨项目隔离"}
    post(blank, "conversations", invalid, status=403)
    call(
        blank,
        "PUT",
        scope,
        {"enabled": False, "expected_revision": 1, "reason": "收回授权"},
    )
    assert call(blank, "GET", member_query) == []
    call(blank, "GET", f"conversations/{chat['id']}/messages", status=403)
    with db.transaction() as conn:
        audit = conn.execute(
            "SELECT granted,revision FROM project_membership_events WHERE project_id=%s ORDER BY revision",
            (project["id"],),
        ).fetchall()
        assert audit == [
            {"granted": True, "revision": 1},
            {"granted": False, "revision": 2},
        ]


def test_runtime_registration_is_explicit_audited_and_constrained(blank):
    key = str(uuid4())
    body = {
        "agent_type_id": "pao.turn_based",
        "instance_key": "a5-local",
        "display_name": "本机受控实例",
    }
    saved = post(blank, "agent-runtime/instances", body, key=key)
    assert post(blank, "agent-runtime/instances", body, key=key) == saved
    post(blank, "agent-runtime/instances", body, status=409)
    post(
        blank,
        "agent-runtime/instances",
        {**body, "agent_type_id": "unknown"},
        status=422,
    )
    state = f"agent-runtime/instances/{saved['id']}/enabled"
    paused = call(
        blank,
        "PUT",
        state,
        {"enabled": False, "expected_revision": 1, "reason": "确认停用"},
    )
    assert not paused["enabled"] and paused["revision"] == 2
    call(
        blank,
        "PUT",
        state,
        {"enabled": True, "expected_revision": 1, "reason": "旧命令"},
        status=409,
    )
    live = call(
        blank,
        "PUT",
        state,
        {"enabled": True, "expected_revision": 2, "reason": "确认恢复"},
    )
    assert live["enabled"] and live["revision"] == 3


def test_pack_replay_upgrade_and_lifecycle_leave_owner_resources_unchanged(blank):
    items = post(blank, PACK + "/preview", {"version": 1}, status=200)["items"]
    assert {i["status"] for i in items} == {"create"}
    assert call(blank, "GET", "projects") == []
    key = str(uuid4())
    installed = command(blank, "install", 0, 1, key=key)
    assert command(blank, "install", 0, 1, key=key) == installed
    assert installed["state"] == "active" and installed["revision"] == 1
    before = call(blank, "GET", PACK + "/items")
    members = call(blank, "GET", "bots")
    assert len(members) == 4
    with db.transaction() as c:
        counts = org_counts(c)
        assert (
            counts["projects"],
            counts["bots"],
            counts["demo_pack_installations"],
        ) == (3, 4, 1)
        assert not any(
            counts[t]
            for t in (
                "runtime_instances",
                "capability_bindings",
                "domain_extension_schemas",
                "bot_memberships",
            )
        )
    member = members[0]
    path = f"bots/{member['id']}/profile"
    profile = call(blank, "GET", path + "/draft")
    profile["profile"]["behavior_norms"]["lead"] = "Owner 保留的修改。"
    saved = call(
        blank,
        "PUT",
        path + "/draft",
        {"profile": profile["profile"], "expected_revision": profile["revision"]},
    )
    edited = post(
        blank,
        path + "/publish",
        {"expected_revision": saved["revision"], "change_reason": "Owner 修改"},
        status=200,
    )
    upgraded = command(blank, "upgrade", 1, 2)
    assert upgraded["version"] == 2
    after = call(blank, "GET", PACK + "/items")
    assert len(after) == len(before) + 1 and all(row in after for row in before)
    assert command(blank, "disable", 2)["state"] == "disabled"
    assert command(blank, "resume", 3)["state"] == "active"
    assert command(blank, "uninstall", 4)["state"] == "uninstalled"
    assert command(blank, "install", 5, 2)["state"] == "active"
    assert call(blank, "GET", PACK + "/items") == after
    assert call(blank, "GET", path)["id"] == edited["id"]
    assert len(call(blank, "GET", "bots")) == 4
    call(
        blank,
        "PUT",
        "domain-extensions/dolphin-data/enabled",
        {"enabled": True, "expected_revision": 0},
        status=404,
    )
    with db.transaction() as conn:
        assert org_counts(conn)["domain_extension_schemas"] == 0
        assert (
            conn.execute("SELECT count(*) AS n FROM demo_pack_events").fetchone()["n"]
            == 6
        )


def test_pack_conflict_rolls_back_all_rows(blank):
    post(
        blank,
        "bots",
        {
            "slug": "demo-sdk-qa",
            "change_reason": "先创建 Owner 成员",
            "profile": {"role_card": {"identity": {"display_name": "独立身份"}}},
        },
    )
    plan = post(blank, PACK + "/preview", {"version": 1}, status=200)
    assert [row["key"] for row in plan["items"] if row["status"] == "conflict"] == [
        "qa"
    ]
    command(blank, "install", 0, 1, status=409)
    assert call(blank, "GET", "projects") == []
    assert call(blank, "GET", PACK + "/items") == []
    assert len(call(blank, "GET", "bots?include_archived=true")) == 1
