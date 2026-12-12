"""All material is synthesized inside the current pytest fixture's temporary tree."""

import os
from pathlib import Path

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from apps.pao import bots, chat, resources, store


@pytest.fixture
def setup(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    monkeypatch.setenv("PAO_LOCATOR", str(root / "state" / "position"))
    monkeypatch.setenv("PAO_TEST_DATA_ROOT", str(root / "pao"))
    monkeypatch.setenv("PAO_TEST_WORKSPACE_ROOT", str(root / "pao" / "workspaces"))
    monkeypatch.setenv("PAO_DEFAULT_ROOT", str(root / "pao"))
    app = FastAPI()
    app.include_router(resources.router)
    app.include_router(bots.router)
    app.include_router(chat.router)
    with TestClient(app) as client:
        try:
            yield client, root
        finally:
            store.close()


def create(client, slug="reviewer"):
    if not store.initialized():
        store.initialize(str(store.default_root()))
    response = client.post("/bots", json={"slug": slug, "name": "审校", "key": slug})
    assert response.status_code == 200, response.text
    return response.json()["id"]


def skill(root, name="review"):
    source = root / name
    source.mkdir()
    (source / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: 审校\n---\n请仔细审阅。"
    )
    (source / "scripts").mkdir()
    (source / "scripts" / "example.sh").write_text("exit 1")
    (source / "scripts" / "example.sh").chmod(0o700)
    return source


def test_workspace_boundaries(setup):
    client, root = setup
    bid = create(client)
    workspace = root / "pao/workspaces/reviewer"
    assert workspace.stat().st_mode & 0o777 == 0o700
    assert (root / "pao/bots/reviewer").stat().st_mode & 0o777 == 0o700
    (workspace / "子目录").mkdir()
    (workspace / "子目录" / "示例.md").write_text("你好")
    (workspace / "外链").symlink_to(root)
    (workspace / "private").symlink_to(root / "pao" / "pao.sqlite")
    endpoint = "/bots/" + bid
    response = client.get(endpoint + "/workspace")
    assert response.status_code == 200, response.text
    assert [entry["path"] for entry in response.json()["files"]] == ["子目录"]
    for path in ("../pao.sqlite", "外链/pao/pao.sqlite", "private", "/etc/passwd"):
        assert client.get(endpoint + "/file", params={"path": path}).is_error
    response = client.get(endpoint + "/file", params={"path": "子目录/示例.md"})
    assert (
        response.text == "你好"
        and response.headers["x-content-type-options"] == "nosniff"
    )
    workspace.rename(workspace.with_name("moved"))
    workspace.mkdir()
    assert client.get(endpoint + "/workspace").is_error
    assert client.post(
        endpoint + "/workspace/check", json={"workspace": str(root / "pao" / "bots")}
    ).is_error


def test_check_import_bind_update(setup):
    client, root = setup
    source = skill(root)
    response = client.post("/skills/check", json={"path": str(source)})
    assert response.status_code == 200, response.text
    package = response.json()[0]
    assert package["sha256"] and not store.initialized()
    bid = create(client)
    response = client.post("/skills/import", json=package)
    assert response.status_code == 200, response.text
    target = root / "pao/workspaces/reviewer/.agents/skills/review"
    response = client.post(f"/bots/{bid}/skills", json={"names": ["review"]})
    assert response.status_code == 200, response.text
    assert os.access(target / "scripts" / "example.sh", os.X_OK)
    original = (target / "SKILL.md").read_bytes()
    (source / "SKILL.md").write_bytes(original + b"\nchange")
    assert client.post("/skills/import", json=package).is_error
    package = client.post("/skills/check", json={"path": str(source)}).json()[0]
    assert package["conflict"]
    assert client.post("/skills/import", json=package).is_error
    assert client.post("/skills/import", json=package | {"replace": True}).is_success
    assert (target / "SKILL.md").read_bytes() == original
    assert client.post("/skills/review/delete", json=package).is_error
    assert client.post(
        f"/bots/{bid}/skills", json={"names": ["review"], "refresh": ["review"]}
    ).is_success
    assert (target / "SKILL.md").read_bytes() == original + b"\nchange"
    assert client.post(f"/bots/{bid}/skills", json={"names": []}).is_success
    assert not target.exists()
    assert client.post("/skills/review/delete", json=package).is_success
    assert source.is_dir() and not (root / "pao/skills/review").exists()


def test_invalid_skill_skips_symlinks_and_conflicts(setup):
    client, root = setup
    base = root / "batch"
    base.mkdir()
    good = skill(base)
    bad = skill(base, "bad")
    (bad / "link").symlink_to(good / "SKILL.md")
    secret = skill(base, "leak")
    (secret / ".env").write_text("test")
    items = client.post("/skills/check", json={"path": str(base)}).json()
    assert [(r["name"], bool(r["error"])) for r in items] == [
        ("bad", True),
        ("leak", True),
        ("review", False),
    ]


def test_attachments_and_removal(setup):
    client, root = setup
    bid = create(client)
    other = create(client, "other")
    prefix = f"/bots/{bid}/attachments"
    upload = client.post(prefix, files={"file": ("说明.md", b"hello", "text/plain")})
    assert upload.status_code == 200, upload.text
    meta = upload.json()
    assert meta["mime"] == "text/markdown"
    url = prefix + "/" + meta["id"]
    assert client.get(url).text == "hello"
    assert client.get(f"/bots/{other}/attachments/" + meta["id"]).status_code == 404
    assert client.post(
        prefix, files={"file": ("bad.png", b"bad", "image/png")}
    ).is_error
    with store.db() as c:
        path = Path(resources.files(c, bid, [meta["id"]])[0]["path"])
        with pytest.raises(HTTPException):
            resources.files(c, other, [meta["id"]])
    user_file = root / "pao/workspaces/reviewer/test.txt"
    user_file.write_text("manual")
    plan = client.post("/removal", json={"bot_id": bid}).json()
    assert plan["files"]["exclusive"] == 1 and plan["files"]["retained"]
    response = client.post("/removal", json={"bot_id": bid, "confirm": plan["digest"]})
    assert response.status_code == 200, response.text
    assert not path.exists() and user_file.read_text() == "manual"
    assert not (root / "pao/bots/reviewer").exists()


def test_snapshot_empty_restore_and_tamper(setup):
    client, root = setup
    bid = create(client)
    workspace = root / "pao/workspaces/reviewer"
    (workspace / "work.txt").write_text("work")
    (workspace / ".env").write_text("excluded")
    source = skill(root)
    package = client.post("/skills/check", json={"path": str(source)}).json()[0]
    assert client.post("/skills/import", json=package).is_success
    assert client.post(f"/bots/{bid}/skills", json={"names": ["review"]}).is_success
    attach = client.post(
        f"/bots/{bid}/attachments", files={"file": ("note.txt", b"example")}
    ).json()
    response = client.post("/backup", json={})
    assert response.status_code == 200, response.text
    snapshot = Path(response.json()["path"])
    assert not (snapshot / "workspaces/reviewer/.env").exists()
    target = root / "restored"
    target.mkdir()
    data = {"path": str(snapshot), "target": str(target)}
    response = client.post("/restore", json=data)
    assert response.status_code == 200, response.text
    assert client.post("/restore", json=data).is_error
    (snapshot / "workspaces/reviewer/work.txt").write_text("tampered")
    assert client.post("/restore", json=data | {"target": str(root / "new")}).is_error
    assert not (root / "new").exists()
    store.close()
    store.locator().write_text(str(target))
    store.open_existing()
    with store.db() as c:
        path = resources.workspace(c, bid)
        assert Path(path) == target / "workspaces/reviewer"
        assert resources.prepare(c, bid, path)[0]["status"] == "已就位"
        assert (
            Path(resources.files(c, bid, [attach["id"]])[0]["path"]).read_bytes()
            == b"example"
        )


def test_git_objects_without_network(setup, monkeypatch):
    import shutil

    from apps.pao.resources import repository

    client, _root = setup
    create(client)
    base = store.root() / "staging" / "install"
    base.mkdir(mode=0o700, parents=True)
    for url in (
        "http://example.org/test",
        "https://u:p@example.org/test",
        "https://127.0.0.1/repo",
        "https://host.example/repo?key=x",
        "file:///repo",
    ):
        with pytest.raises(HTTPException):
            resources.fetch(base, url, "")
    if not shutil.which("git", path="/usr/bin"):
        pytest.skip("Git is not installed")

    def transfer(cwd, deadline, url, host):
        assert host == "example.org"

        def git(*args, data=b""):
            return repository._git(cwd, deadline, *args, data=data).strip()

        git("init", "--bare", "--template=", ".")
        blob = git(
            "hash-object",
            "-w",
            "--stdin",
            data=b"---\nname: review\ndescription: Example\n---\nBody",
        )
        tree = git("mktree", data=b"100644 blob " + blob + b"\tSKILL.md\n")
        root = git("mktree", data=b"040000 tree " + tree + b"\treview\n")
        return git(
            "-c",
            "user.name=fixture",
            "-c",
            "user.email=test@example.org",
            "commit-tree",
            root.decode(),
            "-m",
            "synthetic",
        ).decode()

    monkeypatch.setattr(repository, "_transfer", transfer)
    path, commit = resources.fetch(base, "https://example.org/a/repo.git", "review")
    assert path == base / "repo/review" and len(commit) == 40
    assert [s.name for s in base.iterdir()] == ["repo"]
    candidate = client.post("/skills/check", json={"path": str(path)}).json()[0]
    assert (
        client.post("/skills/import", json=candidate).json()["source"]
        == "agent_install"
    )
