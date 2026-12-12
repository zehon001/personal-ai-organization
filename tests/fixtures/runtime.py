"""Runtime registration, binding, lease and ledger helpers."""

from psycopg import sql

from apps.api import db
from apps.api import runtime_registry as registry
from tests.fixtures.http import command, save


def base(bot):
    return f"bots/{bot['id']}/agent-runtime-bindings"


def payload(instance, name, **settings):
    values = {
        "display_name": name,
        "purposes": ["chat", "task"],
        "allow_organization": True,
        "project_ids": ["atlas"],
        "change_reason": "A1.2 定向验收",
        "native_configuration": {"adapter_config_version": 1},
    }
    if instance is not None:
        values["runtime_instance_id"] = instance
    return {**values, **settings}


def choices(client, bot, primary, backup=None, revision=0, *, key=None, purpose="task"):
    return command(
        client,
        f"bots/{bot['id']}/agent-runtime-preferences",
        {
            "purpose": purpose,
            "default_binding_id": primary,
            "backup_binding_id": backup,
            "expected_revision": revision,
        },
        key=key,
        method="PUT",
    )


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


def controlled_instance(client, key=None):
    return save(
        client,
        "agent-runtime/instances",
        {
            "agent_type_id": registry.TURN_TYPE,
            "instance_key": registry.TURN_INSTANCE_KEY,
            "display_name": "受控逐轮验收实例",
        },
        key=key,
    )


def invocation_row(invocation_id):
    with db.transaction() as conn:
        return conn.execute(
            "SELECT * FROM agent_invocations WHERE id=%s", (invocation_id,)
        ).fetchone()


def expire_claim(session_id):
    with db.command() as conn:
        conn.execute(
            "UPDATE agent_sessions SET lease_expires_at=now()-interval '1 second' WHERE id=%s",
            (session_id,),
        )
