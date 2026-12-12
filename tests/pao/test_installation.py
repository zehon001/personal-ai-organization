"""Installation boundaries, local HTTP access and same-format recovery."""

import os
import sqlite3
from pathlib import Path

import pytest
import yaml
from fastapi import HTTPException
from fastapi.testclient import TestClient

from apps.pao import adapters, bots, chat, main, store
from apps.pao.resources import snapshot


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    parent = tmp_path.resolve()
    monkeypatch.delenv("PAO_RESTORED_ROOT", raising=False)
    monkeypatch.setenv("PAO_LOCATOR", str(parent / "position"))
    monkeypatch.setenv("PAO_DEFAULT_ROOT", str(parent / "blank"))
    monkeypatch.setattr(adapters, "discover", list)
    assert not store.initialized()
    try:
        yield parent
    finally:
        store.close()


def test_read_only_browse_and_origin(sandbox):
    client = TestClient(main.app, base_url="http://127.0.0.1:8876")
    assert client.get("/api/state").json()["initialized"] is False
    assert (
        client.get("/api/state", headers={"Host": "example.invalid"}).status_code == 403
    )
    body = {"data_root": str(store.default_root())}
    assert client.post("/api/init", json=body).status_code == 403
    assert (
        client.post(
            "/api/init",
            json=body,
            headers={"Origin": "http://localhost:1234", "X-PAO": "2"},
        ).status_code
        == 403
    )
    assert not list(sandbox.iterdir())
    assert client.post("/api/init", json=body, headers={"X-PAO": "2"}).is_success
    assert client.get("/api/state").json()["bots"] == []
    assert client.get("/api/state").headers["cache-control"] == "no-store"
    client.close()


def test_no_switch_overwrite_or_conversion(sandbox):
    base = store.default_root()
    base.mkdir(mode=0o700)
    contents = base / "user.txt"
    contents.write_text("private")
    with pytest.raises(HTTPException):
        store.initialize(str(base))
    assert list(base.iterdir()) == [contents] and contents.read_text() == "private"
    assert not store.locator().exists()
    store.initialize(str(sandbox / "other"))
    with pytest.raises(HTTPException):
        store.initialize(str(base))
    root = store.root()
    store.close()
    root.rename(sandbox / "unavailable")
    with pytest.raises(HTTPException):
        store.open_existing()
    assert not root.exists() and not store.initialized()


def test_refuse_wrong_schema_even_with_same_number(sandbox):
    store.initialize(str(store.default_root()))
    file = store.root() / "pao.sqlite"
    store.close()
    with sqlite3.connect(file) as c:
        c.execute("CREATE TABLE unexpected(untrusted TEXT)")
    c.close()
    with pytest.raises(HTTPException):
        store.open_existing()
    assert not store.initialized()


def test_restore_does_not_repoint_original(sandbox, monkeypatch):
    store.initialize(str(store.default_root()))
    item = bots.create(bots.Creation(name="甲", slug="a", key="k"))
    dest = snapshot.restore(str(snapshot.backup()), str(sandbox / "restored"))
    pointer = store.locator().read_bytes()
    store.close()
    monkeypatch.setenv("PAO_RESTORED_ROOT", str(dest))
    store.open_existing()
    assert store.root() == dest
    with store.db() as c:
        assert bots.row_bot(c, item["id"])["name"] == "甲"
        assert c.execute("PRAGMA synchronous").fetchone()[0] == 2
        assert c.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert store.locator().read_bytes() == pointer
    assert not os.stat(dest).st_mode & 0o077


def test_section_revision_conflict_and_changed_deletion_manifest(sandbox):
    store.initialize(str(store.default_root()))
    b = bots.create(bots.Creation(name="甲", slug="bot", key="create"))
    bid = b["id"]
    p = bots.Profile(**b["draft"])
    p.cards[0].lead = "开场"
    p.norms.lead = "未保存"
    p.name = "未保存身份"
    data = bots.Change(section="cards", revision=1, profile=p)
    saved = bots.save(bid, data)
    assert saved["revision"] == 2 and saved["draft"]["name"] == "甲"
    assert (
        saved["draft"]["cards"][0]["lead"] == "开场"
        and saved["draft"]["norms"]["lead"] == ""
    )
    with pytest.raises(HTTPException):
        bots.save(bid, data)
    with pytest.raises(HTTPException):
        bots.validate(bid, bots.Revision(revision=2))
    removal = chat.removal({"bot_id": bid})
    chat.write_draft(chat.Input(bot_id=bid, revision=0, text="等待确认"))
    with pytest.raises(HTTPException):
        chat.removal({"bot_id": bid, "confirm": removal["digest"]})
    assert chat.timeline(bid)["draft"]["text"] == "等待确认"


def test_current_api_contract():
    path = Path(__file__).resolve().parents[2] / "docs/pao-2.0/openapi.yaml"
    assert yaml.safe_load(path.read_text()) == main.app.openapi()
