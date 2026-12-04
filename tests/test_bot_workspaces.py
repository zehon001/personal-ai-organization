from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import Mock

from apps.api import bot_workspaces, dsh_agent
from apps.extensions import text_runtime
from tests.test_bot_profiles import command
from tests.test_phase1_chat import registry, send


def test_workspace_build_and_reset_preserve_sources_and_selected_parent(
    client, desktop_dsh, tmp_path, monkeypatch
):
    bot = registry(client)["personal-assistant"]
    path = f"bots/{bot['id']}/workspace"
    old = Path(command(client, path + "/build", {}).json()["active_directory"])
    state = old / "STATE.md"
    state.write_text("做到一半")
    state.chmod(0o600)
    notes = old / "memory/notes.md"
    notes.write_text("保留记忆")
    notes.chmod(0o600)
    chosen = tmp_path / "selected"
    chosen.mkdir()
    (chosen / "other.txt").write_text("保留")
    picker = Mock(return_value=CompletedProcess([], 0, str(chosen) + "/\n", ""))
    monkeypatch.setattr(bot_workspaces.subprocess, "run", picker)
    assert command(client, path + "/directory", {}).json() == {"directory": str(chosen)}
    settings = command(
        client,
        path,
        {"directory": str(chosen), "session_title": "工作区标题"},
        method="PATCH",
    ).json()
    assert settings["active_directory"] == str(old) and settings["pending_migration_id"]
    ref = path + "/migrations/" + settings["pending_migration_id"]
    assert command(client, ref + "/apply", {}).is_success
    active = Path(client.get("/api/v1/" + path).json()["active_directory"])
    assert active.parent == chosen and (active / "STATE.md").read_text() == "做到一半"
    assert (active / "memory/notes.md").read_text() == "保留记忆"
    assert command(client, path + "/reset", {}).json()["built_at"] is None
    assert state.read_text() == "做到一半" and notes.read_text() == "保留记忆"
    assert (chosen / "other.txt").read_text() == "保留"
    assert command(client, ref + "/rollback", {}).is_success
    assert client.get("/api/v1/" + path).json()["active_directory"] == str(old)


def test_queued_turn_protects_workspace_and_sandbox_policy_does_not_rotate_chat(
    client, desktop_dsh, monkeypatch
):
    bot = registry(client)["personal-assistant"]
    endpoint = f"/api/v1/bots/{bot['id']}/workspace"
    assert (
        command(
            client,
            endpoint.removeprefix("/api/v1/"),
            method="PATCH",
            data={
                "session_title": "原生标题",
                "archive_after_run": True,
            },
        ).status_code
        == 200
    )

    def invoke(config, key, prompt, active):
        assert active()
        config["observe"]("dispatching")
        return "模拟 DSH 回复", 1

    native = Mock(side_effect=invoke)
    monkeypatch.setattr(dsh_agent, "native_turn", native)
    chat = command(
        client,
        "conversations",
        {"bot_id": bot["id"], "project_id": "dolphin", "title": "PAO 标题"},
    ).json()
    assert chat["title"] == "PAO 标题"
    for word in ("彩虹", "海浪"):
        assert send(client, chat, text=f"解释一下{word}").status_code == 201
        assert client.get(endpoint).json()["busy"]
        assert (
            command(
                client, endpoint.removeprefix("/api/v1/") + "/reset", {}
            ).status_code
            == 409
        )
        job = text_runtime.claim(compatible=True)
        assert job is not None
        text_runtime.generate(None, job)
    first, second = [call.args[0] for call in native.call_args_list]
    session = client.get(f"/api/v1/conversations/{chat['id']}/agent-session").json()
    assert first["session_id"] == second["session_id"] == session["native_session_id"]
    assert first["workspace_path"] == second["workspace_path"]
    assert second["title"] == "PAO 标题"
    assert not client.get(endpoint).json()["busy"]
    assert (Path(second["workspace_path"]) / "STATE.md").read_text(
        encoding="utf-8"
    ).count("对话执行完成") == 2
