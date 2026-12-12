import os
from contextlib import nullcontext
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql

from apps.api import db, dsh_bridge, main, workspace_domain
from tests.fixtures.desktop_dsh import fixture_bridge, stub_desktop_dsh
from tests.fixtures.desktop_workspaces import temporary_registrations
from tests.fixtures.organization import seed_organization
from tests.fixtures.task_api import api

__all__ = ["api"]


@pytest.fixture(autouse=True)
def desktop_connection(monkeypatch, tmp_path, request):
    live_flags = {
        "test_native_sessions_live": "PAO_BWC_LIVE",
        "test_studio_browser": "PAO_STUDIO_LIVE_DSH",
        "test_dsh_live": "PAO_A2_DESKTOP_LIVE",
        "test_file_provider_live": "PAO_BWC7_LIVE",
        "test_live_desktop_reads_current_attachment": "PAO_ATTACHMENTS_LIVE",
    }
    flag = live_flags.get(getattr(request.node, "originalname", "")) or live_flags.get(
        request.module.__name__.split(".")[-1], ""
    )
    if os.environ.get(flag) == "1":
        return dsh_bridge.require()
    bridge = fixture_bridge(tmp_path)
    require = dsh_bridge.require
    monkeypatch.setattr(dsh_bridge, "discovery_root", lambda: tmp_path / "discovery")
    monkeypatch.setattr(
        dsh_bridge,
        "require",
        lambda profile_id=None: (
            bridge if profile_id in (None, bridge.instance_id) else require(profile_id)
        ),
    )
    return bridge


@pytest.fixture
def desktop_dsh(monkeypatch):
    return stub_desktop_dsh(monkeypatch)


@pytest.fixture
def native_reply(monkeypatch, desktop_dsh):
    from apps.api.agent_adapter import desktop

    calls = []
    response = {"text": "合成 Agent 回复"}

    def invoke(config, _key, prompt, active):
        assert active()
        config["observe"]("dispatching")
        config["observe"]("accepted")
        calls.append(prompt)
        return response["text"], 3

    monkeypatch.setattr(desktop, "invoke", invoke)
    return response, calls


@pytest.fixture
def isolated_database(monkeypatch, tmp_path):
    monkeypatch.setattr(
        workspace_domain, "LEGACY_STUDIO_ROOT", (tmp_path / "workspaces").resolve()
    )
    schema = "pao_test_" + uuid4().hex
    with psycopg.connect(db.dsn(), autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    monkeypatch.setenv("PAO_WORKSPACE_ROOT", str((tmp_path / "managed").resolve()))
    monkeypatch.setenv("PAO_AVATAR_ROOT", str(tmp_path / "avatars"))
    monkeypatch.setenv("PGOPTIONS", "-c search_path=" + schema)
    try:
        yield
    finally:
        with psycopg.connect(db.dsn(), autocommit=True) as admin:
            admin.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema))
            )


@pytest.fixture
def client(isolated_database, tmp_path, request, desktop_connection):
    live = (
        request.module.__name__.endswith("test_native_sessions_live")
        and os.environ.get("PAO_BWC_LIVE") == "1"
    ) or (
        request.module.__name__.endswith("test_studio_browser")
        and os.environ.get("PAO_STUDIO_LIVE_DSH") == "1"
    )
    with (
        temporary_registrations(tmp_path) if live else nullcontext(),
    ):
        seed_organization(dsh_profile_id=desktop_connection.instance_id)
        with TestClient(
            main.app, base_url="http://localhost", client=("127.0.0.1", 9100)
        ) as test_client:
            yield test_client
