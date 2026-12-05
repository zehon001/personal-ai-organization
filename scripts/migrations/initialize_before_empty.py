"""One-time preparation of historical development databases through A4."""

from contextlib import nullcontext
from pathlib import Path
from typing import Literal
from uuid import uuid5

from psycopg.types.json import Jsonb

from apps.api import capabilities, db, dsh_agent, runtime_registry
from apps.extensions import router as _assembly  # noqa: F401 - historical capability manifests

OWNER = db.OWNER
SCHEMA = Path(__file__).with_name("a4_sql") / "api"
EXTENSION_SCHEMA = Path(__file__).with_name("a4_sql") / "extensions"


SEED = [
    (
        "personal-assistant",
        "Personal Assistant",
        "梳理目标，协调工作与交付",
        ["dolphin", "sdk-sandbox"],
    ),
    (
        "dolphin-investigator",
        "Dolphin 问题排查 Bot",
        "按证据排查 Dolphin 问题",
        ["dolphin"],
    ),
    (
        "dolphin-reporter",
        "Dolphin 错误报表 Bot",
        "汇总 Dolphin 错误统计，标注数据窗口",
        ["dolphin"],
    ),
    (
        "sdk-qa",
        "SDK 客服 QA Bot",
        "检索授权项目的记录，指出证据和知识缺口",
        ["dolphin", "sdk-sandbox"],
    ),
]


def migrate_core(conn):
    conn.execute("SELECT pg_advisory_xact_lock(71303)")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS pao_migrations(version integer PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
    )
    if not conn.execute("SELECT 1 FROM pao_migrations WHERE version=1").fetchone():
        seed_core(conn)
    if not conn.execute("SELECT 1 FROM pao_migrations WHERE version=2").fetchone():
        conn.execute(SCHEMA.joinpath("002_access.sql").read_text())
        conn.execute("INSERT INTO pao_migrations(version) VALUES(2)")

    conn.execute("""CREATE TABLE IF NOT EXISTS worker_liveness(
                 name text PRIMARY KEY,last_seen timestamptz NOT NULL)""")


def seed_core(conn):
    conn.execute(SCHEMA.joinpath("001_core.sql").read_text())
    conn.execute("INSERT INTO owners VALUES(%s,'本机所有者')", (OWNER,))
    for project, title in (("dolphin", "Dolphin"), ("sdk-sandbox", "SDK 沙盒")):
        conn.execute("INSERT INTO projects VALUES(%s,%s)", (project, title))
        conn.execute("INSERT INTO owner_projects VALUES(%s,%s)", (OWNER, project))
    for slug, name, description, projects in SEED:
        bot_id = uuid5(OWNER, slug)
        conn.execute(
            "INSERT INTO bots(id,slug,display_name,description,lifecycle) VALUES(%s,%s,%s,%s,'active')",
            (bot_id, slug, name, description),
        )
        profile = {
            "identity": {"display_name": name, "description": description},
            "persona": {"tone": "准确、简洁", "style_rules": ["标记不确定的判断"]},
            "role": {
                "responsibilities": [description],
                "non_responsibilities": ["代表所有者决定修复或发布"],
                "quality_bar": ["引用授权证据"],
                "escalation_rules": ["证据不足时说明未知"],
            },
            "expertise": {"domain_ids": ["engineering"], "project_ids": projects},
            "behavior": {"proactivity": "on_request", "clarify_when_ambiguous": True},
            "memory_policy": {"read": ["private_bot"], "write": ["private_bot"]},
            "capability_refs": [],
            "model_policy": {"runtime": "demo-local"},
            "reporting": {"language": "zh-CN"},
        }
        version = conn.execute(
            """INSERT INTO bot_profile_versions(bot_id,version_number,profile,change_reason,created_by)
                                  VALUES(%s,1,%s,'初始配置',%s) RETURNING id""",
            (bot_id, Jsonb(profile), OWNER),
        ).fetchone()
        conn.execute(
            "UPDATE bots SET current_profile_version_id=%s WHERE id=%s",
            (version["id"], bot_id),
        )
        for project in projects:
            conn.execute("INSERT INTO bot_memberships VALUES(%s,%s)", (bot_id, project))
    conn.execute("INSERT INTO pao_migrations(version) VALUES(1)")


def register_legacy(conn):
    conn.execute(
        """INSERT INTO runtime_instances(owner_id, agent_type_id, adapter_id, instance_key,
                                        display_name, enabled, connection_ref)
           SELECT %s, %s, %s, 'dsh-desktop', '本机 DSH Desktop', enabled, %s
           FROM chat_runtime_profiles WHERE id=%s AND adapter_id=%s
           ON CONFLICT (owner_id, instance_key) DO NOTHING""",
        (
            db.OWNER,
            runtime_registry.DSH_TYPE,
            runtime_registry.DSH_ADAPTER,
            runtime_registry.ADAPTERS[runtime_registry.DSH_ADAPTER].connection_ref,
            dsh_agent.RUNTIME,
            dsh_agent.ADAPTER,
        ),
    )


def register_controlled_fixture(conn):
    if runtime_registry.turn_based_enabled():
        conn.execute(
            """INSERT INTO runtime_adapter_registrations(agent_type_id,adapter_id,connection_ref)
               VALUES ('pao.turn_based','turn-based','pao.turn_based.local') ON CONFLICT DO NOTHING"""
        )
        conn.execute(
            """INSERT INTO runtime_instances(owner_id, agent_type_id, adapter_id, instance_key,
                                             display_name, enabled, connection_ref)
               VALUES (%s, %s, %s, %s, %s, true, %s)
               ON CONFLICT (owner_id, instance_key) DO NOTHING""",
            (
                db.OWNER,
                runtime_registry.TURN_TYPE,
                runtime_registry.turn_based.adapter_id,
                runtime_registry.TURN_INSTANCE_KEY,
                runtime_registry.TYPES[runtime_registry.TURN_TYPE].display_name,
                runtime_registry.ADAPTERS[
                    runtime_registry.turn_based.adapter_id
                ].connection_ref,
            ),
        )


def migrate_assets(conn):
    conn.execute("SELECT pg_advisory_xact_lock(71303)")
    if not conn.execute("SELECT 1 FROM pao_migrations WHERE version=4").fetchone():
        conn.execute(EXTENSION_SCHEMA.joinpath("assets.sql").read_text())
        conn.execute("INSERT INTO pao_migrations(version) VALUES(4)")
    if not conn.execute("SELECT 1 FROM pao_migrations WHERE version=41").fetchone():
        conn.execute("ALTER TABLE org_assets DROP CONSTRAINT org_assets_kind_check")
        conn.execute(
            "ALTER TABLE org_assets ADD CHECK(kind IN ('experience','knowledge','skill'))"
        )
        conn.execute("INSERT INTO pao_migrations(version) VALUES(41)")


def migrate_sharing(c):
    if not c.execute("SELECT 1 FROM pao_migrations WHERE version=42").fetchone():
        c.execute(EXTENSION_SCHEMA.joinpath("sharing.sql").read_text())
        c.execute("INSERT INTO pao_migrations(version) VALUES(42)")
    if not c.execute("SELECT 1 FROM pao_migrations WHERE version=43").fetchone():
        c.execute(
            "ALTER TABLE asset_share_requests ADD COLUMN source_excerpt text NOT NULL DEFAULT '', ADD COLUMN target_excerpt text NOT NULL DEFAULT ''"
        )
        c.execute("INSERT INTO pao_migrations(version) VALUES(43)")
    if not c.execute("SELECT 1 FROM pao_migrations WHERE version=44").fetchone():
        c.execute(EXTENSION_SCHEMA.joinpath("asset_scope.sql").read_text())
        c.execute("INSERT INTO pao_migrations(version) VALUES(44)")


def migrate_automation(conn):
    if not conn.execute("SELECT 1 FROM pao_migrations WHERE version=7").fetchone():
        conn.execute(EXTENSION_SCHEMA.joinpath("automation.sql").read_text())
        conn.execute("INSERT INTO pao_migrations(version) VALUES(7)")
    if not conn.execute("SELECT 1 FROM pao_migrations WHERE version=71").fetchone():
        conn.execute(EXTENSION_SCHEMA.joinpath("automation_limits.sql").read_text())
        conn.execute("INSERT INTO pao_migrations(version) VALUES(71)")


def migrate_growth(c):
    if not c.execute("SELECT 1 FROM pao_migrations WHERE version=6").fetchone():
        c.execute(EXTENSION_SCHEMA.joinpath("growth.sql").read_text())
        c.execute("INSERT INTO pao_migrations(version) VALUES(6)")
    if not c.execute("SELECT 1 FROM pao_migrations WHERE version=61").fetchone():
        c.execute(EXTENSION_SCHEMA.joinpath("growth_followup.sql").read_text())
        c.execute("INSERT INTO pao_migrations(version) VALUES(61)")


def migrate_router(conn):
    conn.execute(
        "CREATE TABLE IF NOT EXISTS extension_migrations (name text PRIMARY KEY, applied_at timestamptz DEFAULT now())"
    )
    for name in (
        "pilot",
        "governance",
        "logs",
        "qa_revisions",
        "text_runtime",
        "finding_decisions",
        "release",
    ):
        if not conn.execute(
            "SELECT 1 FROM extension_migrations WHERE name=%s", (name,)
        ).fetchone():
            conn.execute(EXTENSION_SCHEMA.joinpath(name + ".sql").read_text())
            conn.execute("INSERT INTO extension_migrations(name) VALUES(%s)", (name,))
    migrate_assets(conn)
    migrate_sharing(conn)
    migrate_automation(conn)
    migrate_growth(conn)


def migrate_gates(c):
    if not c.execute("SELECT 1 FROM pao_migrations WHERE version=3").fetchone():
        c.execute(SCHEMA.joinpath("003_task_constraints.sql").read_text())
        c.execute("INSERT INTO pao_migrations(version) VALUES(3)")
    if not c.execute("SELECT 1 FROM pao_migrations WHERE version=31").fetchone():
        c.execute("""ALTER TABLE tasks ADD COLUMN execution_mode text NOT NULL DEFAULT 'demo_receipt'
                     CHECK(execution_mode IN ('demo_receipt','local_readonly'))""")
        c.execute(
            """UPDATE tasks SET execution_mode='local_readonly' WHERE id IN (SELECT task_id FROM automation_runs)"""
        )
        c.execute("INSERT INTO pao_migrations(version) VALUES(31)")
    if not c.execute("SELECT 1 FROM pao_migrations WHERE version=32").fetchone():
        c.execute(SCHEMA.joinpath("032_execution_evidence.sql").read_text())
        c.execute("INSERT INTO pao_migrations(version) VALUES(32)")


def migrate(
    *,
    connection=None,
    target_version: Literal[99, 102, 103, 104, 105, 106, 107, 108] | None = None,
):
    """Apply startup migrations, with checkpoints for isolated migration tests."""
    # Migrations may emit events before later revisions also acquire the command lock.
    with nullcontext(connection) if connection is not None else db.command() as conn:
        if (
            conn.execute(
                "SELECT to_regclass('pao_migrations') IS NOT NULL AS exists"
            ).fetchone()["exists"]
            and conn.execute(
                "SELECT 1 FROM pao_migrations WHERE version=111"
            ).fetchone()
        ):
            raise RuntimeError("当前基线已准备，无需历史迁移")
        migrate_core(conn)
        migrate_router(conn)
        migrate_gates(conn)
        for version, name in (
            (73, "bot_profile"),
            (74, "bot_drafts"),
            (75, "bot_publication"),
            (76, "provider_secrets"),
            (77, "chat_sessions"),
            (78, "chat_images"),
            (79, "chat_invocations"),
            (80, "chat_threads"),
            (81, "sandbox_context"),
            (82, "dsh_agent"),
            (83, "dsh_runtime"),
            (84, "unify_dsh_default"),
            (85, "bot_workspaces"),
            (86, "workspace_bindings"),
            (87, "agent_sessions"),
            (88, "task_agent"),
            (89, "session_history"),
        ):
            if not conn.execute(
                "SELECT 1 FROM pao_migrations WHERE version=%s", (version,)
            ).fetchone():
                conn.execute(SCHEMA.joinpath(f"{version:03d}_{name}.sql").read_text())
                conn.execute(
                    "INSERT INTO pao_migrations(version) VALUES(%s)", (version,)
                )

        if not conn.execute("SELECT 1 FROM pao_migrations WHERE version=90").fetchone():
            from scripts.migrations.service_chat import upgrade_service_seed

            upgrade_service_seed(
                conn,
                "dolphin-investigator",
                "BWC：自由对话使用 DSH，报表调查沿用取证服务",
            )
            conn.execute("INSERT INTO pao_migrations(version) VALUES(90)")
        if not conn.execute("SELECT 1 FROM pao_migrations WHERE version=91").fetchone():
            conn.execute(SCHEMA.joinpath("091_workspace_retention.sql").read_text())
            conn.execute("INSERT INTO pao_migrations(version) VALUES(91)")
        if not conn.execute("SELECT 1 FROM pao_migrations WHERE version=92").fetchone():
            from scripts.migrations.service_chat import upgrade_reporter_chat

            upgrade_reporter_chat(conn)
            conn.execute("INSERT INTO pao_migrations(version) VALUES(92)")
        for version, name in (
            (93, "canonical_workspace"),
            (94, "workspace_migrations"),
            (95, "workspace_gateway"),
            (96, "workspace_artifacts"),
            (97, "workspace_source_modes"),
            (98, "conversation_scope"),
            (99, "workspace_organization"),
        ):
            if not conn.execute(
                "SELECT 1 FROM pao_migrations WHERE version=%s", (version,)
            ).fetchone():
                conn.execute(SCHEMA.joinpath(f"{version:03d}_{name}.sql").read_text())
                conn.execute(
                    "INSERT INTO pao_migrations(version) VALUES(%s)", (version,)
                )

        if target_version == 99:
            return

        if not conn.execute(
            "SELECT 1 FROM pao_migrations WHERE version=100"
        ).fetchone():
            from scripts.migrations.profile_cards import migrate

            migrate(conn)
        if not conn.execute(
            "SELECT 1 FROM pao_migrations WHERE version=101"
        ).fetchone():
            from scripts.migrations.profile_instructions import (
                migrate as freeze_instructions,
            )

            freeze_instructions(conn)

        if not conn.execute(
            "SELECT 1 FROM pao_migrations WHERE version=102"
        ).fetchone():
            conn.execute(SCHEMA.joinpath("102_runtime_registry.sql").read_text())
            register_legacy(conn)
            conn.execute("INSERT INTO pao_migrations(version) VALUES(102)")
        if target_version == 102:
            return
        if not conn.execute(
            "SELECT 1 FROM pao_migrations WHERE version=103"
        ).fetchone():
            conn.execute(
                SCHEMA.joinpath("103_runtime_adapter_registrations.sql").read_text()
            )
            conn.execute("INSERT INTO pao_migrations(version) VALUES(103)")
        register_controlled_fixture(conn)
        if target_version == 103:
            return
        if not conn.execute(
            "SELECT 1 FROM pao_migrations WHERE version=104"
        ).fetchone():
            conn.execute(SCHEMA.joinpath("104_agent_runtime_bindings.sql").read_text())
            from scripts.migrations.runtime_bindings import migrate as register_bindings

            register_bindings(conn)
            conn.execute("INSERT INTO pao_migrations(version) VALUES(104)")
        if target_version == 104:
            return
        if not conn.execute(
            "SELECT 1 FROM pao_migrations WHERE version=105"
        ).fetchone():
            from scripts.migrations.pao_execution import migrate as migrate_execution

            migrate_execution(conn)
        if target_version == 105:
            return
        for version, name in (
            (106, "task_runtime_binding"),
            (107, "runtime_event_identity"),
        ):
            if not conn.execute(
                "SELECT 1 FROM pao_migrations WHERE version=%s",
                (version,),
            ).fetchone():
                conn.execute(SCHEMA.joinpath(f"{version}_{name}.sql").read_text())
                conn.execute(
                    "INSERT INTO pao_migrations(version) VALUES(%s)", (version,)
                )
            if target_version == version:
                return
        if not conn.execute(
            "SELECT 1 FROM pao_migrations WHERE version=108"
        ).fetchone():
            from scripts.migrations.profile_binding_separation import migrate

            migrate(conn)

        if target_version == 108:
            return
        if not conn.execute(
            "SELECT 1 FROM pao_migrations WHERE version=109"
        ).fetchone():
            from scripts.migrations.capabilities import migrate

            migrate(conn)
        capabilities.seed_versions(conn)
        if not conn.execute(
            "SELECT 1 FROM pao_migrations WHERE version=110"
        ).fetchone():
            from scripts.migrations.capabilities import migrate_tasks

            migrate_tasks(conn)


if __name__ == "__main__":
    migrate()
