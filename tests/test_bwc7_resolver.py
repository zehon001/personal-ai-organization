from pathlib import Path
from uuid import uuid4

from apps.api import db
from apps.api import managed_workspaces as work
from apps.api import workspace_domain as domain
from tests.test_bot_profiles import command


def test_authoritative_root_and_epoch_isolation(client):
    bot = client.get("/api/v1/bots").json()[0]["id"]
    view = command(client, f"bots/{bot}/workspace/build", {}).json()
    with db.transaction() as conn:
        row = domain.resolve_binding(conn, bot)
        assert str(row["id"]) == view["binding"]["id"]
        assert (
            row["absolute_path"]
            == view["active_directory"]
            == view["binding"]["absolute_path"]
        )
        chat = uuid4()
        _, a = work.execution_directory(conn, bot, "dolphin", "chat", chat, uuid4())
        _, b = work.execution_directory(conn, bot, "dolphin", "chat", chat, uuid4())
        assert a != b and Path(a).parent == Path(b).parent
        assert (Path(a) / "input").is_dir() and (Path(b) / "output").is_dir()
    command(client, f"bots/{bot}/workspace/reset", {})
    assert (Path(a) / "STATE.md").is_file()


def test_existing_foreign_directory_refuses_even_repair(client):
    bot = client.get("/api/v1/bots").json()[0]["id"]
    with db.transaction() as c:
        row = domain.require_binding(c, bot)
        path = domain.location(row)
        path.mkdir(parents=True, mode=0o700)
        sentinel = path / "user.txt"
        sentinel.write_text("留存")
        sentinel.chmod(0o600)
        assert work.reconcile(c, bot, repair=True)["status"] == "degraded"
        assert [p.name for p in path.iterdir()] == ["user.txt"]
        assert sentinel.read_text() == "留存"


def test_missing_native_directory_requires_explicit_reset(
    client, desktop_dsh, monkeypatch
):
    from apps.api import agent_sessions as ledger
    from apps.api.agent_adapter import desktop
    from apps.extensions import text_runtime

    bot = next(
        b["id"]
        for b in client.get("/api/v1/bots").json()
        if b["slug"] == "personal-assistant"
    )
    chat = command(
        client,
        "conversations",
        {"project_id": "dolphin", "bot_id": bot, "title": "目录归属"},
    ).json()

    def reply(config, key, prompt, active):
        assert active()
        config["observe"]("dispatching")
        return "原会话已登记", 1

    monkeypatch.setattr(desktop, "invoke", reply)
    assert command(
        client, f"conversations/{chat['id']}/messages", {"text": "建立原生会话"}
    ).is_success
    text_runtime.generate(None, text_runtime.claim(compatible=True))
    with db.transaction() as c:
        old = ledger.current(c, chat["id"], bot)
        path = Path(old["working_directory"])
        path.rename(path.parent / "retained")
        work.reconcile(c, bot)
        row = ledger.session(c, old["id"])
        assert row["status"] == "needs_reset" and not path.exists()
        assert (
            row["working_directory"],
            row["native_session_id"],
            row["native_workspace_id"],
        ) == (
            old["working_directory"],
            old["native_session_id"],
            old["native_workspace_id"],
        )
    fresh = command(
        client, f"conversations/{chat['id']}/reset-agent-context", {}
    ).json()
    assert fresh["status"] == "provisioning" and fresh["id"] != str(old["id"])
    assert not path.exists()
