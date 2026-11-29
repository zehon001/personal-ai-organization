import json
from uuid import uuid4

import pytest

from apps.api import agent_sessions, db, dsh_agent
from apps.api.agent_adapter import desktop
from apps.extensions import text_runtime


def post(client, path, body=None):
    response = client.post(
        "/api/v1/" + path, json=body or {}, headers={"Idempotency-Key": uuid4().hex}
    )
    assert response.is_success, response.text
    return response.json()


def conversation(client):
    bot = next(
        b
        for b in client.get("/api/v1/bots").json()
        if b["slug"] == "personal-assistant"
    )
    chat = post(client, "conversations", {"bot_id": bot["id"], "title": "会话恢复验证"})
    return chat, f"conversations/{chat['id']}"


def set_native_state(monkeypatch, row, state):
    def resume(config):
        if config["session_id"] == row["runtime_session_ref"]:
            raise dsh_agent.DSHErr("合成 DSH 状态", code=state, status=409)
        return "ready"

    monkeypatch.setattr(desktop, "resume", resume)


@pytest.mark.parametrize("state", ["archived", "missing"])
def test_external_session_replacement_keeps_history(
    client, desktop_dsh, monkeypatch, state
):
    chat, path = conversation(client)
    session_path = f"/api/v1/{path}/agent-session"
    original = client.get(session_path).json()
    first = post(client, path + "/messages", {"text": "旧会话消息"})
    claimed = text_runtime.claim(compatible=True)
    assert text_runtime.checkpoint(claimed[0], "completed", "旧会话回执", 1)
    set_native_state(monkeypatch, original, state)
    observed = client.get(session_path).json()
    assert observed["id"] == original["id"] and observed["status"] == state

    second = post(client, path + "/messages", {"text": "新会话当前消息"})
    replacement = client.get(session_path).json()
    assert replacement["id"] != original["id"] and replacement["status"] == "ready"
    assert replacement["profile_version_id"] == original["profile_version_id"]
    assert replacement["workspace_binding_id"] == original["workspace_binding_id"]
    claimed = text_runtime.claim(compatible=True)
    assert "新会话当前消息" in str(claimed[1]) and "旧会话消息" not in str(claimed[1])
    assert text_runtime.checkpoint(claimed[0], "completed", "新会话回执", 1)
    history = client.get(f"/api/v1/{path}/messages").json()
    assert [m["id"] for m in history] == [
        first["id"],
        first["assistant_message_ids"][0],
        second["id"],
        second["assistant_message_ids"][0],
    ]
    assert [m["content"]["text"] for m in history] == [
        "旧会话消息",
        "旧会话回执",
        "新会话当前消息",
        "新会话回执",
    ]
    with db.command() as conn:
        before = agent_sessions.session(conn, original["id"])
        after = agent_sessions.current(conn, chat["id"], chat["bot_id"])
        assert (
            before["closed_at"]
            and before["working_directory"] != after["working_directory"]
        )


@pytest.mark.parametrize("claimed_before_archive", [False, True])
def test_queued_invocation_moves_only_before_dispatch(
    client, desktop_dsh, monkeypatch, claimed_before_archive
):
    _, path = conversation(client)
    original = client.get(f"/api/v1/{path}/agent-session").json()
    sent = post(client, path + "/messages", {"text": "排队期间归档"})
    if claimed_before_archive:
        first_claim = text_runtime.claim(compatible=True)
        assert first_claim and str(first_claim[0]) == sent["assistant_message_ids"][0]
    set_native_state(monkeypatch, original, "archived")
    assert client.get(f"/api/v1/{path}/agent-session").json()["status"] == "archived"
    claimed = text_runtime.claim(compatible=True)
    assert str(claimed[0]) == sent["assistant_message_ids"][0]
    assert text_runtime.checkpoint(claimed[0], "completed", "排队消息仅完成一次", 1)
    assert text_runtime.claim(compatible=True) is None
    with db.command() as conn:
        turns = conn.execute(
            "SELECT * FROM agent_invocations WHERE chat_invocation_id=%s ORDER BY attempt",
            (sent["invocation_ids"][0],),
        ).fetchall()
        assert [item["status"] for item in turns] == ["failed", "completed"]
        assert (
            turns[0]["dispatched_at"] is None
            and str(turns[0]["agent_session_id"]) == original["id"]
        )
        assert turns[0]["agent_session_id"] != turns[1]["agent_session_id"]


@pytest.mark.parametrize("confirmed", [False, True])
def test_running_external_archive_checks_original_request(
    client, desktop_dsh, monkeypatch, confirmed
):
    _, path = conversation(client)
    session_path = f"/api/v1/{path}/agent-session"
    original = client.get(session_path).json()
    first = post(client, path + "/messages", {"text": "等待结果核验"})
    claimed = text_runtime.claim(compatible=True)
    assert client.get(session_path).json()["status"] == "running"
    with db.command() as conn:
        item = conn.execute(
            "SELECT * FROM agent_invocations WHERE assistant_message_id=%s",
            (claimed[0],),
        ).fetchone()
        agent_sessions.observe(conn, item, "dispatching")
    set_native_state(monkeypatch, original, "archived")

    def result(config, key):
        assert (
            config["session_id"] == original["runtime_session_ref"]
            and key == item["idempotency_key"]
        )
        return ("核验所得回复", 2) if confirmed else None

    monkeypatch.setattr(desktop, "result", result)
    monkeypatch.setattr(desktop, "invoke", lambda *_: pytest.fail("不得重放已派发请求"))
    observed = client.get(session_path).json()
    assert observed["status"] == ("archived" if confirmed else "unknown_outcome")
    saved = client.get(f"/api/v1/agent-invocations/{item['id']}").json()
    assert saved["outcome_certainty"] == ("confirmed" if confirmed else "unknown")
    reply = client.get(f"/api/v1/{path}/messages").json()[-1]
    assert reply["delivery_status"] == ("completed" if confirmed else "failed")
    retry_url = f"/api/v1/{path}/invocations/{first['invocation_ids'][0]}/retry"
    assert (
        client.post(retry_url, headers={"Idempotency-Key": uuid4().hex}).status_code
        == 409
    )
    assert text_runtime.claim(compatible=True) is None


def test_desktop_registry_needs_live_projection_to_classify_archive(
    tmp_path, monkeypatch
):
    state = {"offline": False, "present": True}
    session_id, workspace_id = str(uuid4()), str(uuid4())
    path = str(tmp_path)
    registry = tmp_path / "storages"
    registry.mkdir(mode=0o700)
    registry_file = registry / "workspace.json"
    monkeypatch.setenv("DSH_HOME", str(tmp_path))

    def save_registry(archived, ids):
        registry_file.write_text(
            json.dumps(
                {
                    "unit": {"name": "workspace", "version": 2},
                    "global": {"archivedSessionIds": archived},
                    "tables": {
                        "workspaces": {workspace_id: {"path": path, "sessionIds": ids}}
                    },
                }
            )
        )
        registry_file.chmod(0o600)

    def projection(*_):
        if state["offline"]:
            raise dsh_agent.DSHErr("离线")
        if not state["present"]:
            raise dsh_agent.DSHErr("无法投影", code="bridge/session-scope", status=403)
        return {
            "kind": "sequenced",
            "values": {
                "workingDirectory": path,
                "agentPreset": dsh_agent.PRESET,
                "permissions": {"currentValue": dsh_agent.PERMISSION},
            },
        }

    monkeypatch.setattr(dsh_agent, "call", projection)
    config = {
        "session_id": session_id,
        "workspace_id": workspace_id,
        "workspace_path": path,
        "permission": dsh_agent.PERMISSION,
    }
    save_registry([], [session_id])
    assert desktop.resume(config) == "ready"
    save_registry([session_id], [session_id])
    with pytest.raises(dsh_agent.DSHErr) as archived:
        desktop.resume(config)
    assert archived.value.code == "archived"
    state["offline"] = True
    with pytest.raises(dsh_agent.DSHErr) as offline:
        desktop.resume(config)
    assert offline.value.status_code == 503 and offline.value.code == ""
    state.update(offline=False, present=False)
    save_registry([], [])
    with pytest.raises(dsh_agent.DSHErr) as missing:
        desktop.resume(config)
    assert missing.value.code == "missing"

    state["present"] = True
    registry_file.unlink()
    with pytest.raises(dsh_agent.DSHErr) as unreadable:
        desktop.resume(config)
    assert unreadable.value.status_code == 503


def test_worker_recovers_completed_result_before_pao_save(
    client, desktop_dsh, monkeypatch
):
    _, path = conversation(client)
    sent = post(client, path + "/messages", {"text": "完成后进程退出"})
    claimed = text_runtime.claim(compatible=True)
    with db.command() as conn:
        item = conn.execute(
            "SELECT * FROM agent_invocations WHERE assistant_message_id=%s",
            (claimed[0],),
        ).fetchone()
        agent_sessions.observe(conn, item, "dispatching")

    reads = []

    def available_result(config, request_id):
        reads.append(request_id)
        assert request_id == f"{sent['invocation_ids'][0]}:1"
        return "已根据原生结束事件恢复", 3

    monkeypatch.setattr(desktop, "result", available_result)
    monkeypatch.setattr(desktop, "invoke", lambda *_: pytest.fail("不得重放已派发请求"))
    text_runtime.recover_native_jobs()
    text_runtime.recover_native_jobs()
    assert reads == [item["idempotency_key"]]
    assert text_runtime.claim(compatible=True) is None
    messages = client.get(f"/api/v1/{path}/messages").json()
    assert (
        len(messages) == 2
        and messages[-1]["content"]["text"] == "已根据原生结束事件恢复"
    )
