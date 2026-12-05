from pathlib import Path

from fastapi import APIRouter

from . import (
    assets,
    automation,
    capability_catalog,
    documents,
    governance,
    growth,
    logs,
    pilot,
    release,
    sharing,
)

capability_catalog.assemble()
router = APIRouter()
router.include_router(pilot.router)
router.include_router(logs.router)
router.include_router(release.router)
router.include_router(governance.router)
router.include_router(assets.router)
router.include_router(sharing.router)
router.include_router(growth.router)
router.include_router(automation.router)
router.include_router(documents.router)


def migrate(conn):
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
            conn.execute(Path(__file__).with_name(name + ".sql").read_text())
            conn.execute("INSERT INTO extension_migrations(name) VALUES(%s)", (name,))
    assets.migrate(conn)
    sharing.migrate(conn)
    automation.migrate(conn)
    growth.migrate(conn)
