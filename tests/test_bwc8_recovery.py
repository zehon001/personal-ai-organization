import json
from pathlib import Path
from uuid import uuid4

import pytest

from apps.api import agent_sessions, db, dsh_agent, execution_ledger
from apps.api import chat_worker as text_runtime
from apps.api.agent_adapter import desktop
from tests.test_a1_runtime_bindings import get
from tests.test_bwc_recovery import (
    WorkerLost,
    deliver_chat,
    expire,
    lose_after_intent,
    submit,
)


def post(client, path, body=None):
    response = submit(client, path, body or {})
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
        if config["session_id"] == row["native_session_id"]:
            raise dsh_agent.DSHErr("合成 DSH 状态", code=state, status=409)
        return "ready"

    monkeypatch.setattr(desktop, "resume", resume)


@pytest.mark.parametrize("state", ["archived", "missing"])
def test_external_session_replacement_keeps_history(
    client, native_reply, monkeypatch, state
):
    chat, path = conversation(client)
    session_path = path + "/agent-session"
    response, prompts = native_reply
    response["text"] = "旧会话回执"
    first = post(client, path + "/messages", {"text": "旧会话消息"})
    deliver_chat()
    original = get(client, session_path)
    assert original["status"] == "ready" and original["native_session_id"]
    set_native_state(monkeypatch, original, state)
    assert get(client, session_path) == original
    observed = post(client, f"agent-sessions/{original['id']}/resume")
    assert observed["id"] == original["id"] and observed["status"] == "needs_reset"
    reset = post(client, path + "/reset-agent-context", {"session_id": original["id"]})
    assert reset["generation"] == original["generation"] + 1
    assert reset["native_session_id"] is None

    response["text"] = "新会话回执"
    second = post(client, path + "/messages", {"text": "新会话当前消息"})
    deliver_chat()
    replacement = get(client, session_path)
    assert replacement["id"] == reset["id"] and replacement["status"] == "ready"
    assert replacement["native_session_id"] != original["native_session_id"]
    assert replacement["profile_version_id"] == original["profile_version_id"]
    assert replacement["workspace_binding_id"] == original["workspace_binding_id"]
    assert len(prompts) == 2
    assert "新会话当前消息" in str(prompts[1]) and "旧会话消息" not in str(prompts[1])
    history = get(client, path + "/messages")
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
    with db.transaction() as conn:
        before = agent_sessions.session(conn, original["id"])
        after = agent_sessions.current(conn, chat["id"], chat["bot_id"])
        assert (
            before["closed_at"]
            and before["working_directory"] != after["working_directory"]
        )


@pytest.mark.parametrize("claimed_before_archive", [False, True])
def test_external_archive_blocks_queued_invocation_until_explicit_reset(
    client, native_reply, monkeypatch, claimed_before_archive
):
    _, path = conversation(client)
    _, prompts = native_reply
    post(client, path + "/messages", {"text": "建立会话"})
    deliver_chat()
    original = get(client, path + "/agent-session")
    sent = post(client, path + "/messages", {"text": "排队期间归档"})
    claimed = text_runtime.claim() if claimed_before_archive else None
    set_native_state(monkeypatch, original, "archived")
    reset_path = path + "/reset-agent-context"
    assert submit(client, reset_path, {"session_id": original["id"]}).status_code == 409
    if not claimed_before_archive:
        claimed = text_runtime.claim()
    assert claimed
    assert str(claimed[0]) == sent["assistant_message_ids"][0]
    text_runtime.generate(claimed)
    assert get(client, path + "/agent-session")["status"] == "needs_reset"
    with db.transaction() as conn:
        failed = execution_ledger.get(conn, claimed[1].invocation_id)
    assert failed["status"] == "failed" and failed["dispatched_at"] is None
    assert str(failed["agent_session_id"]) == original["id"]
    assert len(prompts) == 1 and text_runtime.claim() is None

    replacement = post(client, reset_path, {"session_id": original["id"]})
    retry_path = path + f"/invocations/{sent['invocation_ids'][0]}/retry"
    assert submit(client, retry_path).status_code == 409
    post(client, path + "/messages", {"text": "重置后发送"})
    deliver_chat()
    history = get(client, path + "/messages")
    assert history[-3]["id"] == sent["assistant_message_ids"][0]
    assert history[-3]["delivery_status"] == "failed"
    assert history[-1]["delivery_status"] == "completed"
    assert get(client, path + "/agent-session")["id"] == replacement["id"]
    assert len(prompts) == 2 and "重置后发送" in str(prompts[-1])
    assert "排队期间归档" not in str(prompts[-1])


@pytest.mark.parametrize("confirmed", [False, True])
def test_running_external_archive_checks_original_request(
    client, desktop_dsh, monkeypatch, confirmed
):
    _, path = conversation(client)
    session_path = path + "/agent-session"
    first = post(client, path + "/messages", {"text": "等待结果核验"})
    claimed = text_runtime.claim()
    monkeypatch.setattr(desktop, "invoke", lose_after_intent)
    with pytest.raises(WorkerLost):
        text_runtime.generate(claimed)
    original = get(client, session_path)
    assert original["status"] == "running" and original["native_session_id"]
    with db.transaction() as conn:
        item = execution_ledger.get(conn, claimed[1].invocation_id)
    expire(item["id"])
    set_native_state(monkeypatch, original, "archived")

    def result(config, key):
        assert (
            config["session_id"] == original["native_session_id"]
            and key == item["idempotency_key"]
        )
        return ("核验所得回复", 2) if confirmed else None

    monkeypatch.setattr(desktop, "result", result)
    monkeypatch.setattr(desktop, "invoke", lambda *_: pytest.fail("不得重放已派发请求"))
    assert get(client, session_path)["status"] == "running"
    assert text_runtime.recover_agent_jobs() == []
    saved = get(client, f"agent-invocations/{item['id']}")
    assert saved["outcome_certainty"] == ("confirmed" if confirmed else "unknown")
    reply = get(client, path + "/messages")[-1]
    assert reply["id"] == first["assistant_message_ids"][0]
    assert reply["delivery_status"] == ("completed" if confirmed else "failed")
    retry_path = f"{path}/invocations/{first['invocation_ids'][0]}/retry"
    assert submit(client, retry_path).status_code == 409
    if confirmed:
        assert reply["content"]["text"] == "核验所得回复"
        observed = post(client, f"agent-sessions/{original['id']}/resume")
        assert observed["status"] == "needs_reset"
    else:
        assert get(client, session_path)["status"] == "unknown_outcome"
        assert submit(client, path + "/reset-agent-context").status_code == 409
    assert text_runtime.claim() is None


def test_desktop_registry_needs_live_projection_to_classify_archive(
    tmp_path, monkeypatch
):
    state = {"offline": False, "present": True}
    bridge = dsh_agent.bridge_connection()
    session_id, workspace_id = bridge.session_prefix + str(uuid4()), str(uuid4())
    path = str(tmp_path)
    registry = Path(bridge.profile_directory) / "storages"
    registry.mkdir(mode=0o700)
    registry_file = registry / "workspace.json"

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
                "agentPreset": bridge.agent_preset,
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
    state["present"] = False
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
    assert desktop.resume(config) == "ready"


def test_worker_recovers_completed_result_before_pao_save(
    client, desktop_dsh, monkeypatch
):
    _, path = conversation(client)
    sent = post(client, path + "/messages", {"text": "完成后进程退出"})
    claimed = text_runtime.claim()
    monkeypatch.setattr(desktop, "invoke", lose_after_intent)
    with pytest.raises(WorkerLost):
        text_runtime.generate(claimed)
    with db.transaction() as conn:
        item, session = execution_ledger.load(conn, claimed[1].invocation_id)
    expire(item["id"])

    reads = []

    def available_result(config, request_id):
        reads.append(request_id)
        assert request_id == item["idempotency_key"]
        assert config["session_id"] == session["native_session_id"]
        return "已根据原生结束事件恢复", 3

    monkeypatch.setattr(desktop, "result", available_result)
    monkeypatch.setattr(desktop, "invoke", lambda *_: pytest.fail("不得重放已派发请求"))
    assert text_runtime.recover_agent_jobs() == []
    assert text_runtime.recover_agent_jobs() == []
    assert reads == [item["idempotency_key"]]
    assert text_runtime.claim() is None
    first, reply = get(client, path + "/messages")
    assert first["id"] == sent["id"]
    assert reply["id"] == sent["assistant_message_ids"][0]
    assert reply["delivery_status"] == "completed"
    assert reply["content"]["text"] == "已根据原生结束事件恢复"
