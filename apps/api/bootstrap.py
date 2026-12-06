"""Initialize the single development schema and empty Owner organization."""

import logging
from pathlib import Path

from . import capabilities, db, runtime_registry

BASELINE = 115
RUNTIME_BASELINE = 114
DSH_BASELINE = 113
PREVIOUS_BASELINE = 112
SCHEMA = Path(__file__).with_name("schema") / "001_baseline.sql"
DSH_CONNECTIONS = SCHEMA.with_name("002_dsh_connections.sql")
RUNTIME_PURPOSES = SCHEMA.with_name("003_runtime_purposes.sql")
SKILL_RECEIPTS = SCHEMA.with_name("004_skill_receipts.sql")
LOG = logging.getLogger(__name__)


def install_dsh_connections(conn):
    conn.execute(DSH_CONNECTIONS.read_text())
    conn.execute("INSERT INTO pao_migrations(version) VALUES(%s)", (DSH_BASELINE,))


def migrate_runtime_purposes(conn):
    conn.execute(RUNTIME_PURPOSES.read_text())
    pending = conn.execute(
        """SELECT count(*) AS total FROM configuration_migration_archive
           WHERE record_type='runtime_preferences_review'"""
    ).fetchone()["total"]
    if pending:
        LOG.warning(
            "运行选择迁移有 %d 条用途待确认。原选择与原因已保存至 configuration_migration_archive。",
            pending,
        )


def install_runtime_purposes(conn):
    migrate_runtime_purposes(conn)
    conn.execute("INSERT INTO pao_migrations(version) VALUES(%s)", (RUNTIME_BASELINE,))


def install_skill_receipts(conn):
    conn.execute(SKILL_RECEIPTS.read_text())
    conn.execute("INSERT INTO pao_migrations(version) VALUES(%s)", (BASELINE,))


def install_schema(conn):
    conn.execute("SET LOCAL check_function_bodies = false")
    conn.execute(SCHEMA.read_text())
    conn.execute("SET LOCAL check_function_bodies = true")
    install_dsh_connections(conn)
    install_runtime_purposes(conn)
    install_skill_receipts(conn)


def foundation(conn):
    conn.execute(
        "INSERT INTO owners(id,display_name) VALUES(%s,'本机所有者') ON CONFLICT DO NOTHING",
        (db.OWNER,),
    )
    conn.execute(
        "INSERT INTO automation_settings(owner_id) VALUES(%s) ON CONFLICT DO NOTHING",
        (db.OWNER,),
    )
    conn.execute(
        "INSERT INTO reflection_schedule(id) VALUES(true) ON CONFLICT DO NOTHING"
    )
    runtime_registry.register_adapters(conn)
    capabilities.seed_versions(conn)


def initialize():
    with db.command() as conn:
        marker = conn.execute(
            "SELECT to_regclass('pao_migrations') IS NOT NULL AS exists"
        ).fetchone()
        if not marker["exists"]:
            if conn.execute(
                "SELECT 1 FROM pg_tables WHERE schemaname=current_schema() LIMIT 1"
            ).fetchone():
                raise RuntimeError("空白安装需要尚无数据表的数据库")
            install_schema(conn)
        else:
            revision = conn.execute(
                "SELECT max(version) AS version FROM pao_migrations"
            ).fetchone()["version"]
            if revision == PREVIOUS_BASELINE:
                install_dsh_connections(conn)
                revision = DSH_BASELINE
            if revision == DSH_BASELINE:
                install_runtime_purposes(conn)
                revision = RUNTIME_BASELINE
            if revision == RUNTIME_BASELINE:
                install_skill_receipts(conn)
            elif revision != BASELINE:
                raise RuntimeError("已有数据库须通过离线导入迁移至当前空白基线")
        foundation(conn)
