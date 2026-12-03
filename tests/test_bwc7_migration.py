from pathlib import Path

import pytest

from apps.api import (
    db,
    workspace_domain,
)
from apps.api import (
    managed_workspaces as work,
)
from apps.api import (
    workspace_migration as mig,
)
from tests.test_bot_profiles import command


def test_copy_conflict_retry_rollback_and_stale_source(client, tmp_path, monkeypatch):
    bot = client.get("/api/v1/bots").json()[0]["id"]
    with db.transaction() as c:
        row = work.reconcile(c, bot)
        c.execute(
            "UPDATE bot_workspace_bindings SET schema_version=1,storage_name=%s,migration_state='required' WHERE id=%s",
            (Path(row["absolute_path"]).name, row["id"]),
        )
    old = Path(row["absolute_path"])
    special = old / "identity" / "PERSON.md"
    special.write_text("组织资料")
    special.chmod(0o600)
    legacy = workspace_domain.LEGACY_STUDIO_ROOT / bot
    legacy.mkdir(parents=True, mode=0o700)
    original = legacy / "PERSON.md"
    original.write_text("旧资料")
    original.chmod(0o600)
    base = f"bots/{bot}/workspace"
    alias = tmp_path / "alias"
    alias.symlink_to(tmp_path.resolve(), target_is_directory=True)
    assert (
        command(
            client, base + "/migrations/plan", {"directory": str(alias)}
        ).status_code
        == 422
    )
    plan = command(client, base + "/migrations/plan", {}).json()
    ref = base + "/migrations/" + plan["id"]
    assert plan["conflicts"] == 1
    saved = mig.fs.rename_new

    def interrupt(a, b, c, d):
        if b.startswith(".pao-stage-"):
            raise OSError("synthetic interruption")
        saved(a, b, c, d)

    with monkeypatch.context() as patch:
        patch.setattr(mig.fs, "rename_new", interrupt)
        with db.transaction() as c, pytest.raises(OSError):
            from uuid import UUID

            mig.apply(c, bot, UUID(plan["id"]))
    assert client.get("/api/v1/" + base).json()["active_directory"] == str(old)
    first = command(client, ref + "/apply", {})
    assert first.status_code == 200, first.text
    target = Path(client.get("/api/v1/" + base).json()["active_directory"])
    assert target != old and (target / "identity/PERSON.md").read_text() == "组织资料"
    assert (
        target / ".pao/migration-conflicts/studio-active/PERSON.md"
    ).read_text() == "旧资料"
    assert (
        not (
            old.stat().st_mode
            | legacy.stat().st_mode
            | original.stat().st_mode
            | special.stat().st_mode
        )
        & 0o222
    )
    assert command(client, ref + "/apply", {}).json() == first.json()
    assert command(client, base + "/verify", {}).json()["status"] == "ready"
    assert command(client, ref + "/rollback", {}).json()["state"] == "rolled_back"
    assert (original.stat().st_mode & 0o777) == 0o600 and (
        legacy.stat().st_mode & 0o777
    ) == 0o700
    assert (
        original.read_text() == "旧资料"
        and special.read_text() == "组织资料"
        and target.exists()
    )
    plan = command(client, base + "/migrations/plan", {}).json()
    original.write_text("已修改")
    assert (
        command(client, base + "/migrations/" + plan["id"] + "/apply", {}).status_code
        == 409
    )


def test_studio_only_installation_keeps_original_and_can_roll_back(client):
    bot = client.get("/api/v1/bots").json()[0]["id"]
    legacy = workspace_domain.LEGACY_STUDIO_ROOT / bot
    legacy.mkdir(parents=True, mode=0o700)
    original = legacy / "PERSON.md"
    original.write_text("已有资料")
    original.chmod(0o600)
    base = f"bots/{bot}/workspace"
    assert (
        command(client, base + "/provision", {}).json()["migration_state"] == "required"
    )
    plan = command(client, base + "/migrations/plan", {}).json()
    ref = base + "/migrations/" + plan["id"]
    assert client.get("/api/v1/" + ref + "/manifest").json()["organization"] is None
    assert command(client, ref + "/apply", {}).is_success
    assert command(client, base + "/verify", {}).json()["status"] == "ready"
    assert original.read_text() == "已有资料" and not original.stat().st_mode & 0o222
    assert command(client, ref + "/rollback", {}).is_success
    assert original.read_text() == "已有资料" and original.stat().st_mode & 0o200
