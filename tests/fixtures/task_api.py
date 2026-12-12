"""Isolated task API client and synthetic conversation-to-task setup."""

from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql

from apps.api import db, workspace_domain
from apps.api.main import app
from tests.fixtures.desktop_dsh import stub_desktop_dsh
from tests.fixtures.organization import seed_organization


@pytest.fixture
def api(monkeypatch, tmp_path):
    monkeypatch.setattr(
        workspace_domain, "LEGACY_STUDIO_ROOT", (tmp_path / "workspaces").resolve()
    )
    stub_desktop_dsh(monkeypatch)
    schema = "pao_test_" + uuid4().hex
    dsn = db.dsn()
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    monkeypatch.setenv("PAO_WORKSPACE_ROOT", str((tmp_path / "managed").resolve()))
    monkeypatch.setenv("PGOPTIONS", "-c search_path=" + schema)
    try:
        seed_organization()
        with TestClient(
            app, base_url="http://localhost", client=("127.0.0.1", 4000)
        ) as client:
            yield client
    finally:
        with psycopg.connect(dsn, autocommit=True) as admin:
            admin.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema))
            )


def seeded_chat(api, slug="knowledge-member", project_id="atlas"):
    bots = api.get("/api/v1/bots").json()
    bot = next(b for b in bots if b["slug"] == slug)
    res = post(
        api,
        "/conversations",
        {"bot_id": bot["id"], "project_id": project_id, "title": "验收"},
    )
    assert res.status_code == 201, res.text
    return res.json()


def post(api, path, body, key=None):
    return api.post(
        "/api/v1" + path, json=body, headers={"Idempotency-Key": key or uuid4().hex}
    )


def create_task(api, conversation):
    msg = post(
        api,
        "/conversations/" + conversation["id"] + "/messages",
        {"text": "查看授权范围内的资料"},
    )
    assert msg.status_code == 201, msg.text
    data = {"objective": "整理消息"}
    key = uuid4().hex
    path = "/messages/" + msg.json()["id"] + "/create-task"
    task = post(api, path, data, key)
    replay = post(api, path, data, key)
    assert task.status_code == 201 and replay.json() == task.json(), task.text
    assert post(api, path, {"objective": "不同"}, key).status_code == 409
    return task.json()
