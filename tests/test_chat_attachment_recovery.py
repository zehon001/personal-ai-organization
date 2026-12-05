"""Attachment grants and staged files follow the original execution receipt."""

from pathlib import Path

import pytest

from apps.api import chat_worker, db, dsh_agent, execution_ledger
from apps.api.agent_adapter import desktop
from tests.test_bwc_recovery import WorkerLost, expire, lose_after_intent
from tests.test_phase1_chat import conversation, registry, send

ATTACHMENT = {
    "name": "恢复资料.txt",
    "mime_type": "text/plain",
    "content": "本轮合成资料",
}


def stage_message(client):
    chat = conversation(client, registry(client)["personal-assistant"]["id"])
    sent = send(client, chat, text="读取附件", attachments=[ATTACHMENT])
    assert sent.status_code == 201, sent.text
    claim = chat_worker.claim()
    assert claim
    return chat, sent.json(), claim


@pytest.mark.parametrize("entrypoint", ["restart", "reconcile"])
def test_revocation_releases_grant_and_preserves_unknown_inputs(
    client, native_reply, monkeypatch, entrypoint
):
    chat, sent, claim = stage_message(client)
    invocation_id = claim[1].invocation_id
    released = []
    monkeypatch.setattr(
        dsh_agent,
        "release_attachments",
        lambda config, key: released.append((config["session_id"], key)),
    )
    monkeypatch.setattr(desktop, "invoke", lose_after_intent)
    with pytest.raises(WorkerLost):
        chat_worker.generate(claim)
    expire(invocation_id)
    if entrypoint == "reconcile":
        monkeypatch.setattr(desktop, "result", lambda *_: None)
        chat_worker.recover_agent_jobs()
        assert released == []
    with db.command() as conn:
        conn.execute(
            "UPDATE bot_memberships SET valid_until=now() WHERE bot_id=%s AND project_id=%s",
            (chat["bot_id"], chat["project_id"]),
        )
    monkeypatch.setattr(
        desktop, "result", lambda *_: pytest.fail("撤权后仍调用原生回执查询")
    )
    for _ in range(2):
        if entrypoint == "restart":
            chat_worker.recover_agent_jobs()
        else:
            assert (
                client.post(
                    f"/api/v1/agent-invocations/{invocation_id}/reconcile"
                ).status_code
                == 403
            )
    with db.transaction() as conn:
        item, session = execution_ledger.load(conn, invocation_id)
        assert item["status"] == "unknown_outcome"
        assert item["inputs_released_at"] and item["inputs_cleaned_at"] is None
        assert released == [(session["native_session_id"], item["idempotency_key"])]
        files = list(
            (Path(session["working_directory"]) / "input" / sent["id"]).iterdir()
        )
        assert [file.read_text() for file in files] == [ATTACHMENT["content"]]
        assert (
            conn.execute(
                "SELECT count(*) n FROM message_attachments WHERE message_id=%s",
                (sent["id"],),
            ).fetchone()["n"]
            == 1
        )


def test_release_retry_removes_terminal_files_and_precedes_next_dispatch(
    client, native_reply, monkeypatch
):
    chat, sent, first = stage_message(client)
    events = []

    def release(config, key):
        events.append(("release", key))
        if len(events) == 1:
            raise dsh_agent.DSHErr("临时撤销失败")

    monkeypatch.setattr(dsh_agent, "release_attachments", release)
    chat_worker.generate(first)
    with db.transaction() as conn:
        item, session = execution_ledger.load(conn, first[1].invocation_id)
        assert item["status"] == "completed"
        assert item["inputs_released_at"] is None and item["inputs_cleaned_at"]
        assert not (Path(session["working_directory"]) / "input" / sent["id"]).exists()
        first_key = item["idempotency_key"]
    invoke = desktop.invoke

    def next_turn(config, key, prompt, active):
        events.append(("invoke", key))
        return invoke(config, key, prompt, active)

    monkeypatch.setattr(desktop, "invoke", next_turn)
    following = send(client, chat, text="下一轮", attachments=[ATTACHMENT])
    assert following.status_code == 201
    second = chat_worker.claim()
    assert second
    chat_worker.generate(second)
    with db.transaction() as conn:
        previous, _ = execution_ledger.load(conn, first[1].invocation_id)
        item, session = execution_ledger.load(conn, second[1].invocation_id)
        assert previous["inputs_released_at"] and item["inputs_released_at"]
        assert item["status"] == "completed" and item["inputs_cleaned_at"]
        assert events == [
            ("release", first_key),
            ("release", first_key),
            ("invoke", item["idempotency_key"]),
            ("release", item["idempotency_key"]),
        ]
        assert not (
            Path(session["working_directory"]) / "input" / following.json()["id"]
        ).exists()
        assert (
            conn.execute(
                "SELECT count(*) n FROM message_attachments WHERE message_id IN (%s,%s)",
                (sent["id"], following.json()["id"]),
            ).fetchone()["n"]
            == 2
        )
