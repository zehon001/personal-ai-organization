from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import Mock

from apps.api import bot_workspaces, dsh_agent
from apps.extensions import text_runtime
from tests.test_bot_profiles import command
from tests.test_phase1_chat import registry, send


def test_workspace_build_moves_progress_and_reset_respects_the_selected_folder(
    client, desktop_dsh, tmp_path, monkeypatch
):
    bot = registry(client)["personal-assistant"]
    endpoint = f"/api/v1/bots/{bot['id']}/workspace"
    initial = client.get(endpoint).json()
    default = Path(initial["default_directory"])
    chosen = tmp_path / "selected"
    chosen.mkdir()
    (chosen / "other.txt").write_text("保留", encoding="utf-8")
    picker = Mock(return_value=CompletedProcess([], 0, str(chosen) + "/\n", ""))
    monkeypatch.setattr(bot_workspaces.subprocess, "run", picker)
    assert client.post(endpoint + "/directory").json() == {"directory": str(chosen)}
    assert not default.exists()

    built = client.post(endpoint + "/build")
    assert built.status_code == 200, built.text
    assert built.json()["built_at"]
    (default / "STATE.md").write_text("做到一半", encoding="utf-8")
    (default / "memory" / "notes.md").write_text("保留记忆", encoding="utf-8")
    (default / "other.md").write_text("保留本地文件", encoding="utf-8")

    saved = client.patch(
        endpoint, json={"directory": str(chosen), "session_title": "工作区标题"}
    )
    assert saved.status_code == 200, saved.text
    active = Path(saved.json()["active_directory"])
    assert active.parent == chosen
    assert client.post(endpoint + "/build").status_code == 200
    assert (active / "STATE.md").read_text(encoding="utf-8") == "做到一半"
    assert (active / "memory" / "notes.md").read_text(encoding="utf-8") == "保留记忆"
    assert (default / "other.md").exists()
    assert not (default / "STATE.md").exists()

    reset = client.post(endpoint + "/reset")
    assert reset.status_code == 200, reset.text
    assert reset.json()["built_at"] is None
    assert reset.json()["session_title"] == "工作区标题"
    assert "暂无记录" in (active / "STATE.md").read_text(encoding="utf-8")
    assert not (active / "memory" / "notes.md").exists()
    assert (chosen / "other.txt").exists() and (default / "other.md").exists()
    assert client.patch(endpoint, json={"directory": None}).json()[
        "active_directory"
    ] == str(default)


def test_workspace_policy_redirects_runs_and_prevents_changes_while_queued(
    client, desktop_dsh, monkeypatch
):
    bot = registry(client)["personal-assistant"]
    endpoint = f"/api/v1/bots/{bot['id']}/workspace"
    assert (
        client.patch(
            endpoint,
            json={
                "session_title": "原生标题",
                "reuse_session": False,
                "archive_after_run": True,
            },
        ).status_code
        == 200
    )
    native = Mock(return_value=("模拟 DSH 回复", 1))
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
        assert client.post(endpoint + "/reset").status_code == 409
        job = text_runtime.claim(compatible=True)
        assert job is not None
        text_runtime.generate(None, job)
    first, second = [call.args[0] for call in native.call_args_list]
    assert first["session_id"] == chat["dsh_session_id"]
    assert second["session_id"] != first["session_id"]
    assert first["workspace_path"] == second["workspace_path"]
    assert first["archive_after_run"] and second["archive_after_run"]
    assert second["title"] == "原生标题"
    assert not client.get(endpoint).json()["busy"]
    assert (Path(second["workspace_path"]) / "STATE.md").read_text(
        encoding="utf-8"
    ).count("对话执行完成") == 2
