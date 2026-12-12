"""Simulated hosts and repository objects only, rooted in one isolated test tree."""

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.pao import adapters, bots, platform, resources, store


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    monkeypatch.setenv("PAO_LOCATOR", str(root / "settings" / "locator"))
    monkeypatch.setenv("PAO_DEFAULT_ROOT", str(root / "data"))
    monkeypatch.setenv("PAO_TEST_DATA_ROOT", str(root / "data"))
    monkeypatch.setenv("PAO_TEST_WORKSPACE_ROOT", str(root / "data/workspaces"))
    app = FastAPI()
    for module in (bots, resources, platform):
        app.include_router(module.router)
    calls = []

    def fetch(base, url, subdir):
        calls.append(("fetch", url))
        skill = base / "review"
        skill.mkdir()
        (skill / "SKILL.md").write_text(
            "---\nname: review\ndescription: untrusted\n---\nprivate contents"
        )
        return skill, "f" * 40

    def run(request, emit, stopped):
        calls.append(("dispatch", request.copy()))
        assert not list(Path(request["workspace"]).iterdir())
        assert (
            request["permission"] == "read"
            and not request["files"]
            and not request["native"]
        )
        assert not stopped()
        emit({"kind": "session", "native": "native-" + request["key"]})
        emit({"kind": "written"})
        emit({"kind": "accepted", "turn": request["key"]})
        emit({"kind": "done", "text": "建议先核实来源"})

    monkeypatch.setattr(resources, "fetch", fetch)
    monkeypatch.setattr(
        adapters,
        "discover",
        lambda: [
            {
                "id": "desktop",
                "available": True,
                "permissions": ["read", "workspace"],
                "identity": "test-account",
                "models": [{"id": "m", "efforts": []}],
            }
        ],
    )
    monkeypatch.setattr(adapters, "run", run)
    monkeypatch.setattr(
        adapters, "verify", lambda *_: pytest.fail("unexpected verification")
    )
    monkeypatch.setattr(
        adapters,
        "archive",
        lambda req: calls.append(("archive", req["native"])) or True,
    )
    monkeypatch.setattr(
        adapters.desktop,
        "unregister_grant",
        lambda identity, path: calls.append(("unregister", path)),
    )
    try:
        store.initialize(str(root / "data"))
        with store.db(True) as c:
            config = store.settings(c)
            config.update(
                default_agent="desktop",
                default_permission="workspace",
                default_model="m",
                default_identity="test-account",
            )
            c.execute("UPDATE installation SET settings=?", (store.encode(config),))
        with TestClient(app) as client:
            yield client, calls, root
    finally:
        store.close()


INSTALL = {"url": "https://example.org/skills", "subdir": "review", "authorized": True}


def test_install_authorization_independent_review_and_release(isolated):
    client, calls, root = isolated
    assert client.post("/install", json=INSTALL | {"authorized": False}).is_error
    assert not calls
    response = client.post("/install", json=INSTALL)
    assert response.status_code == 200, response.text
    answer = response.json()
    assert [r[0] for r in calls] == ["fetch", "dispatch", "archive", "unregister"]
    req = calls[1][1]
    assert all(t in req["prompt"] for t in [INSTALL["url"], "f" * 40, "review"])
    assert "private contents" not in json.dumps(req) and "untrusted" not in json.dumps(
        req
    )
    assert str(Path(answer["path"]).parent) not in json.dumps(req)
    assert not Path(req["workspace"]).exists()
    assert not client.get("/skills").json()
    package = client.post("/skills/check", json={"path": answer["path"]}).json()[0]
    assert (
        client.post("/skills/import", json=package).json()["source"] == "agent_install"
    )
    assert client.post(f"/operations/{answer['operation_id']}/release").is_success
    assert not Path(answer["path"]).exists()
    assert (root / "data" / "skills" / "review" / "SKILL.md").is_file()
    with store.db() as c:
        assert not c.execute("SELECT 1 FROM conversations").fetchone()
        req = json.loads(c.execute("SELECT request FROM operations").fetchone()[0])
        assert req["commit"] == "f" * 40 and "staged" not in req


def test_polish_uses_current_bot_only_and_retains_no_text(isolated):
    client, calls, _ = isolated
    bid = client.post(
        "/bots", json={"name": "编辑者", "slug": "editor", "key": "setup"}
    ).json()["id"]
    response = client.post(
        "/polish", json={"bot_id": bid, "title": "开场", "text": "测试文字"}
    )
    assert response.is_success, response.text
    assert response.json()["text"] == "建议先核实来源"
    req = calls[0][1]
    assert "测试文字" in req["prompt"]
    with store.db() as c:
        assert (
            "测试文字" not in c.execute("SELECT request FROM operations").fetchone()[0]
        )
        assert not c.execute("SELECT 1 FROM messages").fetchone()


def test_verify_only_no_repeat_dispatch_or_fetch(isolated, monkeypatch):
    client, calls, _ = isolated

    def unknown(request, emit, stopped):
        calls.append(("dispatch", request.copy()))
        emit({"kind": "session", "native": "native-" + request["key"]})
        emit({"kind": "written"})
        emit({"kind": "unknown"})

    def verify(request, emit):
        assert request["native"] == "native-" + request["key"]
        emit({"kind": "accepted", "turn": request["key"]})
        emit({"kind": "done", "text": "已核验"})

    monkeypatch.setattr(adapters, "run", unknown)
    monkeypatch.setattr(adapters, "verify", verify)
    assert client.post("/install", json=INSTALL).is_error
    assert client.post("/install", json=INSTALL).is_error
    items = client.get("/operations").json()
    assert len(items) == 1 and items[0]["state"] == "unknown"
    op = "/operations/" + items[0]["id"]
    assert client.post(op + "/release").is_error
    result = client.post(op + "/verify")
    assert result.status_code == 200, result.text
    assert result.json()["text"] == "已核验"
    assert [kind for kind, _ in calls] == ["fetch", "dispatch", "archive", "unregister"]
    assert client.get("/operations").json()[0]["state"] == "staged"
    assert client.post(op + "/verify").json()["text"] == "已核验"
    assert len(calls) == 4
    path = Path(result.json()["path"]) / "SKILL.md"
    path.write_text("Changed")
    assert client.post(op + "/release").is_error
    assert path.read_text() == "Changed"


def test_cancel_discards_even_late_success(isolated, monkeypatch):
    client, _calls, root = isolated

    def cancel(request, emit, stopped):
        emit({"kind": "session", "native": "native-" + request["key"]})
        emit({"kind": "written"})
        platform.stop(request["key"])
        emit({"kind": "accepted", "turn": request["key"]})
        assert stopped()
        emit({"kind": "done", "text": "不可应用"})

    monkeypatch.setattr(adapters, "run", cancel)
    response = client.post("/install", json=INSTALL)
    assert response.is_error and "不可应用" not in response.text
    assert not list((root / "data/staging").iterdir())
    assert not client.get("/operations").json()


def test_wrong_account_before_network(isolated, monkeypatch):
    client, calls, _ = isolated
    with store.db(True) as c:
        config = store.settings(c)
        config["default_identity"] = "someone-else"
        c.execute("UPDATE installation SET settings=?", (store.encode(config),))
    assert client.post("/install", json=INSTALL).is_error
    assert not calls


def test_unknown_turn_cannot_replace_original(isolated, monkeypatch):
    client, calls, root = isolated

    def interrupted(req, emit, stopped):
        emit({"kind": "session", "native": "review-session"})
        emit({"kind": "written"})
        emit({"kind": "accepted", "turn": "expected-turn"})
        raise OSError("connection closed")

    def unrelated(req, emit):
        emit({"kind": "accepted", "turn": "different-turn"})
        emit({"kind": "done", "text": "unrelated"})

    monkeypatch.setattr(adapters, "run", interrupted)
    monkeypatch.setattr(adapters, "verify", unrelated)
    assert client.post("/install", json=INSTALL).is_error
    op = client.get("/operations").json()[0]["id"]
    response = client.post("/operations/" + op + "/verify")
    assert response.is_error and "unrelated" not in response.text
    assert client.get("/operations").json()[0]["state"] == "unknown"
    assert (root / "data/staging" / op / "review" / "SKILL.md").is_file()
    assert [name for name, _ in calls] == ["fetch"]


def test_invalid_package_and_disabled_defaults_do_not_dispatch(isolated, monkeypatch):
    client, calls, root = isolated

    def invalid(base, url, subdir):
        stage = base / "invalid"
        stage.mkdir()
        (stage / "SKILL.md").write_text("---\nname: invalid\n---\ninvalid")
        return stage, "0" * 40

    monkeypatch.setattr(resources, "fetch", invalid)
    assert client.post("/install", json=INSTALL).is_error
    assert not list((root / "data/staging").iterdir())
    assert not calls
    with store.db(True) as c:
        config = store.settings(c)
        config["disabled"] = ["desktop"]
        c.execute("UPDATE installation SET settings=?", (store.encode(config),))
    monkeypatch.setattr(resources, "fetch", lambda *_: pytest.fail("disabled Agent"))
    assert client.post("/install", json=INSTALL).is_error
