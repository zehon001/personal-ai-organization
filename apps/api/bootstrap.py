"""Initialize the single development schema and empty Owner organization."""

from pathlib import Path

from . import capabilities, db, runtime_registry

BASELINE = 114
SCHEMA = Path(__file__).with_name("schema") / "001_baseline.sql"


def install_schema(conn):
    conn.execute("SET LOCAL check_function_bodies = false")
    conn.execute(SCHEMA.read_text())
    conn.execute("SET LOCAL check_function_bodies = true")
    conn.execute("INSERT INTO pao_migrations(version) VALUES(%s)", (BASELINE,))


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
            if revision != BASELINE:
                raise RuntimeError("数据库结构版本不匹配，请使用当前基线的空开发库")
        foundation(conn)
