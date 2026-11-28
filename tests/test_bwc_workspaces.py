from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import HTTPException

from apps.api import db
from apps.api import managed_workspaces as work


def test_private_bindings_repair_and_boundaries(client):
    def post(url):
        return client.post(url, headers={"Idempotency-Key": uuid4().hex})

    bots = client.get("/api/v1/bots").json()
    roots = []
    with db.transaction() as c:
        for bot in bots:
            original = work.reconcile(c, bot["id"])
            assert original["status"] == "ready"
            roots.append(Path(original["absolute_path"]))
            assert work.reconcile(c, bot["id"])["id"] == original["id"]
        assert len(set(roots)) == 4
        bot = bots[0]["id"]
        private = roots[1] / "shared" / "private.txt"
        private.write_text("synthetic")
        private.chmod(0o600)
        for kind in ("chat", "task", "task"):
            _, path = work.execution_directory(c, bot, "dolphin", kind, uuid4())
            roots.append(Path(path))
        assert len(set(roots)) == 7
        with pytest.raises(HTTPException):
            work.execution_directory(c, bot, "unassigned-project", "chat", uuid4())
    url = f"/api/v1/bots/{bot}/workspace"
    for path in ("../", str(roots[1]), "shared/../sessions", "sessions/task"):
        assert client.get(url + "/files", params={"path": path}).status_code == 403
    link = roots[0] / "identity" / "escape"
    link.symlink_to(roots[1])
    assert (
        client.get(url + "/files", params={"path": "identity/escape"}).status_code
        == 409
    )
    assert post(url + "/provision").json()["status"] == "degraded"
    link.unlink()
    link.hardlink_to(private)
    assert post(url + "/repair").json()["status"] == "degraded"
    link.unlink()
    (roots[0] / "tmp").rmdir()
    assert post(url + "/provision").json()["status"] == "degraded"
    assert post(url + "/repair").json()["status"] == "ready"
    with db.transaction() as c:
        c.execute(
            "UPDATE bot_workspace_bindings SET quota_bytes=1 WHERE bot_id=%s", (bot,)
        )
    assert post(url + "/provision").json()["status"] == "degraded"
    assert post(url + "/archive").json()["status"] == "archived"
    assert post(url + "/repair").json()["status"] == "archived"
    assert private.read_text() == "synthetic"

    # Only this synthetic, archived workspace is aged for retention acceptance.
    assert post(url + "/cleanup?apply=true").status_code == 409
    with db.transaction() as c:
        c.execute(
            "UPDATE bot_workspace_bindings SET quota_bytes=67108864,archived_at=now()-interval '31 days' WHERE bot_id=%s",
            (bot,),
        )
    scrap = roots[0] / "tmp" / "synthetic.txt"
    scrap.write_text("synthetic")
    scrap.chmod(0o600)
    assert post(url + "/cleanup").json() == {
        "eligible_files": 1,
        "deleted_files": 0,
    }
    assert scrap.exists()
    assert post(url + "/cleanup?apply=true").json()["deleted_files"] == 1
    assert not scrap.exists() and private.exists()
