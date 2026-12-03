import os
from contextlib import nullcontext
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql

from apps.api import db, profile_instructions, workspace_domain
from apps.api.main import app
from tests.fixtures.desktop_dsh import stub_desktop_dsh
from tests.fixtures.desktop_workspaces import temporary_registrations


@pytest.fixture
def desktop_dsh(monkeypatch):
    return stub_desktop_dsh(monkeypatch)


@pytest.fixture
def client(monkeypatch, tmp_path, request):
    monkeypatch.setattr(
        workspace_domain, "LEGACY_STUDIO_ROOT", (tmp_path / "workspaces").resolve()
    )
    monkeypatch.setattr(profile_instructions, "ROOT", tmp_path.resolve())
    schema = "pao_pilot_" + uuid4().hex
    with psycopg.connect(db.dsn(), autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    monkeypatch.setenv("PAO_WORKSPACE_ROOT", str((tmp_path / "managed").resolve()))
    monkeypatch.setenv("PGOPTIONS", "-c search_path=" + schema)
    live = (
        request.module.__name__.endswith("test_bwc_live")
        and os.environ.get("PAO_BWC_LIVE") == "1"
    ) or (
        request.module.__name__.endswith("test_studio_browser")
        and os.environ.get("PAO_STUDIO_LIVE_DSH") == "1"
    )
    try:
        with (
            temporary_registrations(tmp_path) if live else nullcontext(),
            TestClient(
                app, base_url="http://localhost", client=("127.0.0.1", 9100)
            ) as client,
        ):
            yield client
    finally:
        with psycopg.connect(db.dsn(), autocommit=True) as admin:
            admin.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema))
            )


@pytest.fixture
def pre_cards_client(monkeypatch, request):
    """Open an isolated revision-99 database so historical rows precede migration 100."""
    from scripts.migrations import (
        profile_cards,
    )
    from scripts.migrations import (
        profile_instructions as instruction_migration,
    )

    with monkeypatch.context() as patch:
        patch.setattr(profile_cards, "migrate", lambda conn: None)
        patch.setattr(instruction_migration, "migrate", lambda conn: None)
        return request.getfixturevalue("client")
