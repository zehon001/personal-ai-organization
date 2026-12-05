from dataclasses import replace
from datetime import datetime
from threading import Event
from time import monotonic
from unittest.mock import Mock
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql

from apps.api import bootstrap, db, dsh_agent
from apps.api import runtime_registry as registry
from scripts.migrations.initialize_before_empty import migrate as migrate_database
from scripts.migrations.initialize_before_empty import register_legacy

API = "/api/v1/agent-runtime"


def read(client, path):
    response = client.get(API + path)
    assert response.is_success, response.text
    return response.json()


def instance_path(client):
    (item,) = read(client, "/instances")
    return f"/instances/{item['id']}"


def test_registry_resolves_static_provider_type_and_instance_without_probing(
    client, monkeypatch
):
    probe = Mock(side_effect=AssertionError("directory reads must not probe DSH"))
    monkeypatch.setattr(dsh_agent, "rpc", probe)

    providers = {row["id"]: row for row in read(client, "/providers")}
    types = {row["id"]: row for row in read(client, "/types")}
    assert set(providers) == {"dsh", "codex"}
    assert set(types) == {"dsh.desktop", "codex.app_server"}
    assert types["codex.app_server"]["provider_id"] == "codex"
    provider = providers["dsh"]
    kind = types["dsh.desktop"]
    (item,) = read(client, "/instances")
    assert provider["id"] == kind["provider_id"] == "dsh"
    assert kind["id"] == item["agent_type_id"] == "dsh.desktop"
    assert kind["adapter_id"] == item["adapter_id"] == "dsh-desktop"
    assert kind["contract_version"] == 1
    assert kind["declared_capabilities"] == item["declared_capabilities"]
    assert item["declared_capabilities"]["resume"] is True
    assert item["effective_capabilities"]["resume"] is None
    assert item["health"] == {
        "enabled": True,
        "status": "unknown",
        "reason": "not_checked",
        "observed_at": None,
        "expires_at": None,
        "observed_capabilities": {},
        "observed_permission_modes": None,
        "error": None,
    }
    assert read(client, f"/instances/{item['id']}") == item
    assert {"owner_id", "connection_ref"}.isdisjoint(item)
    assert (
        client.post(
            API + "/instances",
            headers={"Idempotency-Key": "a6-arbitrary-endpoint"},
            json={
                "agent_type_id": "codex.app_server",
                "instance_key": "bad-endpoint",
                "display_name": "任意端点",
                "connection_ref": "external",
            },
        ).status_code
        == 422
    )
    probe.assert_not_called()


def test_migration_and_legacy_registration_are_idempotent(
    isolated_database, monkeypatch
):
    probe = Mock(side_effect=AssertionError("migration must not probe DSH"))
    monkeypatch.setattr(dsh_agent, "rpc", probe)

    migrate_database(target_version=102)
    with db.transaction() as conn:
        before = fingerprints(conn, "dsh_agent_settings")
        original = registry.get_instance(
            conn, conn.execute("SELECT id FROM runtime_instances").fetchone()["id"]
        )

    migrate_database(target_version=104)
    migrate_database(target_version=104)
    with db.transaction() as conn:
        register_legacy(conn)
        versions = conn.execute(
            "SELECT version FROM pao_migrations WHERE version >= 102 ORDER BY version"
        ).fetchall()
        assert versions == [{"version": 102}, {"version": 103}, {"version": 104}]
        assert (
            conn.execute(
                "SELECT count(*) AS count FROM runtime_adapter_registrations"
            ).fetchone()["count"]
            == 1
        )
        assert fingerprints(conn, "dsh_agent_settings") == before
        assert registry.get_instance(conn, original["id"]) == original
    probe.assert_not_called()


def test_instance_is_unique_per_owner_and_foreign_ids_are_hidden(client, monkeypatch):
    owner = uuid4()
    probe = Mock(side_effect=AssertionError("a foreign instance cannot be probed"))
    monkeypatch.setattr(dsh_agent, "rpc", probe)
    add_instance = """INSERT INTO runtime_instances(owner_id,agent_type_id,adapter_id,
                         instance_key,display_name,connection_ref)
                      VALUES(%s,'dsh.desktop','dsh-desktop','dsh-desktop','其他记录','dsh.desktop.local')
                      RETURNING id"""
    with db.transaction() as conn:
        conn.execute("INSERT INTO owners VALUES(%s,'验收身份')", (owner,))
        foreign = conn.execute(add_instance, (owner,)).fetchone()["id"]
    with pytest.raises(psycopg.errors.UniqueViolation), db.transaction() as conn:
        conn.execute(add_instance, (db.OWNER,))

    assert f"/instances/{foreign}" != instance_path(client)
    for identity in (foreign, uuid4()):
        for suffix in ("", "/health"):
            result = client.get(f"{API}/instances/{identity}{suffix}")
            assert result.status_code == 404
            assert result.json() == {"detail": "未找到运行实例"}
    probe.assert_not_called()


@pytest.mark.parametrize("column", ["agent_type_id", "adapter_id", "connection_ref"])
def test_storage_rejects_unregistered_implementation_or_connection(client, column):
    with (
        pytest.raises(psycopg.errors.RaiseException, match="immutable history"),
        db.transaction() as conn,
    ):
        conn.execute(
            sql.SQL("UPDATE runtime_instances SET {}=%s").format(
                sql.Identifier(column)
            ),
            ("not.registered",),
        )
    values = {
        "owner_id": db.OWNER,
        "agent_type_id": "dsh.desktop",
        "adapter_id": "dsh-desktop",
        "connection_ref": "dsh.desktop.local",
        column: "not.registered",
    }
    with pytest.raises(psycopg.errors.ForeignKeyViolation), db.transaction() as conn:
        conn.execute(
            """INSERT INTO runtime_instances(owner_id, agent_type_id, adapter_id,
                                            connection_ref, instance_key, display_name)
               VALUES (%(owner_id)s,%(agent_type_id)s,%(adapter_id)s,%(connection_ref)s,
                       'invalid-registration','无效身份')""",
            values,
        )


def test_new_static_registration_works_without_a_schema_change(client, monkeypatch):
    with db.transaction() as conn:
        previous = conn.execute(
            "SELECT max(version) AS version FROM pao_migrations"
        ).fetchone()["version"]
    existing = instance_path(client)
    provider = registry.AgentProvider(id="fixture", display_name="Fixture")
    kind = registry.AgentType(
        id="fixture.local",
        provider_id=provider.id,
        display_name="Fixture local",
        adapter_id="fixture-adapter",
        contract_version=1,
        declared_capabilities={},
    )
    probe = Mock(return_value=registry.RuntimeHealth(enabled=True, status="ready"))
    implementation = registry.RegistryAdapter("fixture.local.connection", dict, probe)
    monkeypatch.setitem(registry.PROVIDERS, provider.id, provider)
    monkeypatch.setitem(registry.TYPES, kind.id, kind)
    monkeypatch.setitem(registry.ADAPTERS, kind.adapter_id, implementation)
    bootstrap.initialize()

    with db.transaction() as conn:
        row = conn.execute(
            """INSERT INTO runtime_instances(owner_id, agent_type_id, adapter_id,
                                             connection_ref, instance_key, display_name)
               VALUES(%s, %s, %s, %s, 'fixture', 'Fixture') RETURNING id""",
            (db.OWNER, kind.id, kind.adapter_id, implementation.connection_ref),
        ).fetchone()
        assert (
            conn.execute(
                "SELECT max(version) AS version FROM pao_migrations"
            ).fetchone()["version"]
            == previous
        )

    path = f"/instances/{row['id']}"
    assert provider.model_dump() in read(client, "/providers")
    assert kind.model_dump() in read(client, "/types")
    assert read(client, existing)["agent_type_id"] == registry.DSH_TYPE
    assert read(client, path)["agent_type_id"] == kind.id
    assert read(client, path + "/health")["status"] == "ready"

    monkeypatch.delitem(registry.ADAPTERS, kind.adapter_id)
    for suffix in ("", "/health"):
        response = client.get(f"{API}{path}{suffix}")
        assert response.status_code == 409
    probe.assert_called_once_with()


def fingerprints(conn, *historical_tables):
    result = {}
    for table in (
        "runtime_instances",
        "agent_sessions",
        "agent_invocations",
        "conversations",
        "messages",
        "task_runs",
        "artifacts",
        "bot_workspaces",
        "bot_workspace_bindings",
        *historical_tables,
    ):
        result[table] = conn.execute(
            sql.SQL(
                "SELECT count(*) AS n,md5(string_agg(x.row_text,'' ORDER BY x.row_text)) AS digest "
                "FROM (SELECT to_jsonb(t)::text AS row_text FROM {} t) x"
            ).format(sql.Identifier(table))
        ).fetchone()
    return result


@pytest.mark.parametrize(
    "modes", [["read-only"], ["read-only", "workspace-write", "danger-full-access"]]
)
def test_probe_reports_permission_configuration_and_options_without_side_effects(
    client, monkeypatch, tmp_path, modes
):
    model_catalog = {
        "routableProviders": ["unit"],
        "groups": [{"id": "unit", "models": [{"id": "text"}]}],
        "default": {"provider": "unit", "model": "text"},
    }
    permission_catalog = {"options": [{"value": mode} for mode in modes]}
    replies = {
        "session/modelCatalog": model_catalog,
        "permissionPresets/catalog": permission_catalog,
    }
    rpc = Mock(side_effect=replies.__getitem__)
    monkeypatch.setattr(dsh_agent, "rpc", rpc)
    forbidden = Mock(
        side_effect=AssertionError("registry cannot allocate native resources")
    )
    monkeypatch.setattr(dsh_agent, "ensure_session", forbidden)
    monkeypatch.setattr(dsh_agent, "workspace", forbidden)
    path = instance_path(client)
    with db.transaction() as conn:
        before = fingerprints(conn)
    files = sorted(tmp_path.rglob("*"))

    response = client.get(
        f"{API}{path}/health", params={"url": "ignored", "path": "ignored"}
    )
    assert response.is_success and response.headers["cache-control"] == "no-store"
    health = response.json()
    assert health["status"] == "ready"
    assert datetime.fromisoformat(health["observed_at"]).tzinfo is not None
    assert datetime.fromisoformat(health["expires_at"]) > datetime.fromisoformat(
        health["observed_at"]
    )
    assert health["observed_capabilities"] == {
        "model_override": True,
        "permission_mode": True,
        "read_only": True,
    }
    assert health["observed_permission_modes"] == modes
    item = read(client, path)
    assert item["health"] == health
    assert item["declared_capabilities"]["permission_mode"] is True
    assert item["effective_capabilities"]["permission_mode"] is True
    assert item["effective_capabilities"]["model_override"] is True
    assert item["effective_capabilities"]["interrupt"] is None
    assert [call.args[0] for call in rpc.call_args_list] == list(replies)
    forbidden.assert_not_called()
    with db.transaction() as conn:
        assert fingerprints(conn) == before
    assert sorted(tmp_path.rglob("*")) == files


def test_undeclared_capability_cannot_be_enabled_by_observation(client, monkeypatch):
    observation = registry.RuntimeHealth(
        enabled=True, status="ready", observed_capabilities={"file_tools": True}
    )
    adapter = registry.ADAPTERS[registry.DSH_ADAPTER]
    monkeypatch.setitem(
        registry.ADAPTERS,
        registry.DSH_ADAPTER,
        replace(adapter, health=lambda: observation),
    )
    path = instance_path(client)

    assert read(client, path + "/health")["observed_capabilities"]["file_tools"] is True
    item = read(client, path)
    assert item["declared_capabilities"]["file_tools"] is False
    assert item["effective_capabilities"]["file_tools"] is False


def test_disconnection_is_redacted_and_does_not_remove_the_instance(
    client, monkeypatch
):
    monkeypatch.setattr(
        dsh_agent,
        "rpc",
        Mock(side_effect=dsh_agent.DSHErr("sensitive transport detail")),
    )
    path = instance_path(client)

    health = read(client, path + "/health")
    assert health["status"] == "unavailable" and health["reason"] == "disconnected"
    assert health["observed_at"] is not None and health["observed_capabilities"] == {}
    assert health["observed_permission_modes"] is None
    assert "sensitive" not in str(health)
    assert read(client, path)["enabled"] is True


def test_disabled_instance_is_registered_without_spawning_a_probe(client, monkeypatch):
    probe = Mock(side_effect=AssertionError("disabled instance cannot be probed"))
    monkeypatch.setattr(dsh_agent, "rpc", probe)
    path = instance_path(client)
    with db.transaction() as conn:
        conn.execute("UPDATE runtime_instances SET enabled=false")
    health = read(client, path + "/health")
    assert not health["enabled"] and health["reason"] == "disabled"
    assert health["status"] == "unknown" and health["observed_at"] is None
    assert health["observed_permission_modes"] is None
    assert read(client, path)["health"] == health
    probe.assert_not_called()


def test_ready_observation_expires_in_list_and_detail(client, desktop_dsh, monkeypatch):
    now = [100.0]
    monkeypatch.setattr(registry, "monotonic", lambda: now[0])
    path = instance_path(client)
    health = read(client, path + "/health")
    assert health["status"] == "ready"
    assert health["observed_permission_modes"] == ["read-only"]

    now[0] += registry.OBSERVATION_SECONDS
    item = read(client, path)
    assert item["health"]["status"] == "unknown"
    assert item["health"]["reason"] == "expired"
    assert item["health"]["observed_at"] == health["observed_at"]
    assert item["health"]["observed_capabilities"] == {}
    assert item["health"]["observed_permission_modes"] is None
    assert item["effective_capabilities"]["model_override"] is None
    assert item["effective_capabilities"]["permission_mode"] is None
    assert read(client, "/instances") == [item]


def test_probe_timeout_drops_late_result_and_does_not_queue_more_native_reads(
    client, monkeypatch
):
    unblock = Event()
    probe_started = Event()

    def stalled_status(_conn):
        probe_started.set()
        assert unblock.wait(3)
        return dsh_agent.Status(
            enabled=True,
            connected=True,
            models=[
                dsh_agent.ModelOption(
                    provider="unit", model="text", label="Text", efforts=[]
                )
            ],
        )

    probe = Mock(side_effect=stalled_status)
    monkeypatch.setattr(dsh_agent, "status", probe)
    monkeypatch.setattr(registry, "PROBE_TIMEOUT_SECONDS", 0.04)
    path = instance_path(client)
    try:
        started = monotonic()
        health = read(client, path + "/health")
        assert monotonic() - started < 1.5
        assert probe_started.is_set()
        assert health["status"] == "unavailable" and health["reason"] == "timeout"
        assert health["observed_at"] is not None
        assert health["observed_permission_modes"] is None
        assert read(client, path + "/health") == health
        probe.assert_called_once()
    finally:
        unblock.set()
        slot = registry.ADAPTERS[registry.DSH_ADAPTER].probe_slot
        assert slot.acquire(timeout=2)
        slot.release()
    assert read(client, path)["health"] == health


def test_native_catalog_is_served_by_the_registered_instance(client, desktop_dsh):
    path = instance_path(client)
    instance = read(client, path)
    health = read(client, path + "/health")
    contract = read(client, path + "/configuration")
    assert instance["adapter_id"] == "dsh-desktop"
    assert instance["declared_capabilities"]["resume"] is True
    assert (
        health["status"] == "ready"
        and "read-only" in health["observed_permission_modes"]
    )
    assert "read-only" in contract["choices"]["native_permission"]
    assert contract["high_permission_modes"] == ["danger-full-access"]
    assert (
        contract["configuration_schema"]["properties"]["model"]["default"]
        == "dsh-default"
    )
    for path in ("runtime/dsh/capabilities", "runtime/dsh/health", "plugins/dsh-agent"):
        assert client.get("/api/v1/" + path).status_code == 404
