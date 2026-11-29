"""Grant revocation survives restart, lost authorization and transient release failure."""

from pathlib import Path

import pytest

from apps.api import agent_sessions, db, dsh_agent
from apps.extensions import text_runtime
from tests.test_phase1_chat import conversation, registry, send

pytestmark = pytest.mark.usefixtures("desktop_dsh")
ATTACHMENT = {
    "name": "恢复资料.txt",
    "mime_type": "text/plain",
    "content": "只属于当前消息的合成资料",
}


def accepted(client, chat):
    sent = send(client, chat, text="读取附件", attachments=[ATTACHMENT])
    assert sent.status_code == 201, sent.text
    claimed = text_runtime.claim(compatible=True)
    assert claimed is not None
    with db.transaction() as conn:
        job = conn.execute(
            text_runtime.JOB_SELECT + " WHERE j.message_id=%s", (claimed[0],)
        ).fetchone()
        item = agent_sessions.invocation(conn, job["agent_invocation_id"])
        session = agent_sessions.session(conn, item["agent_session_id"])
    return sent.json(), claimed, job, session


@pytest.mark.parametrize("entrypoint", ["restart", "reconcile"])
def test_lost_authorization_revokes_grant_but_preserves_unknown_inputs(
    client, monkeypatch, entrypoint
):
    bot = registry(client)["personal-assistant"]
    chat = conversation(client, bot["id"])
    sent, claimed, job, session = accepted(client, chat)
    inputs = [
        Path(session["working_directory"]) / item["path"]
        for item in claimed[1][-1]["attachment_files"]
    ]
    released = []
    monkeypatch.setattr(
        dsh_agent,
        "release_attachments",
        lambda config, request: released.append((config["session_id"], request)),
    )

    def unexpected_recovery(*_):
        raise AssertionError("Revoked input must not reach native recovery")

    monkeypatch.setattr(agent_sessions, "recover", unexpected_recovery)
    with db.command() as conn:
        conn.execute(
            "UPDATE agent_invocations SET dispatched_at=now() WHERE id=%s",
            (job["agent_invocation_id"],),
        )
        if entrypoint == "reconcile":
            item = conn.execute(
                "SELECT * FROM agent_invocations WHERE id=%s",
                (job["agent_invocation_id"],),
            ).fetchone()
            assert agent_sessions.finish(conn, item, "unknown_outcome")
        conn.execute(
            "UPDATE bot_memberships SET valid_until=now() WHERE bot_id=%s AND project_id=%s",
            (chat["bot_id"], chat["project_id"]),
        )
    if entrypoint == "restart":
        text_runtime.recover_native_jobs()
    else:
        with db.command() as conn:
            row = conn.execute(
                "SELECT * FROM agent_sessions WHERE id=%s", (session["id"],)
            ).fetchone()
            assert (
                text_runtime.reconcile_session_turn(conn, row)["status"]
                == "unknown_outcome"
            )
    assert released == [
        (session["runtime_session_ref"], f"{job['invocation_id']}:{job['attempt']}")
    ]
    assert all(path.read_text() == ATTACHMENT["content"] for path in inputs)
    with db.transaction() as conn:
        item = conn.execute(
            "SELECT * FROM agent_invocations WHERE id=%s", (job["agent_invocation_id"],)
        ).fetchone()
        assert item["status"] == "unknown_outcome"
        assert item["outcome_certainty"] == "unknown"
        assert (
            conn.execute(
                "SELECT count(*) n FROM message_attachments WHERE message_id=%s",
                (sent["id"],),
            ).fetchone()["n"]
            == 1
        )


def test_next_message_retries_prior_confirmed_grant_release_before_native_prepare(
    client, monkeypatch
):
    bot = registry(client)["personal-assistant"]
    chat = conversation(client, bot["id"])
    _, first_claimed, first, session = accepted(client, chat)
    prior_request = f"{first['invocation_id']}:{first['attempt']}"
    grants = {session["runtime_session_ref"]: prior_request}
    events = []
    failed_once = False

    def release(config, request):
        nonlocal failed_once
        events.append(("release", request))
        if request == prior_request and not failed_once:
            failed_once = True
            raise dsh_agent.DSHErr("合成的临时撤销失败")
        if grants.get(config["session_id"]) == request:
            del grants[config["session_id"]]
        return {"released": True}

    monkeypatch.setattr(dsh_agent, "release_attachments", release)
    assert text_runtime.checkpoint(
        first["message_id"], "completed", "第一轮完成", 1, attempt=first["attempt"]
    )
    assert grants[session["runtime_session_ref"]] == prior_request
    assert all(
        not (Path(session["working_directory"]) / item["path"]).exists()
        for item in first_claimed[1][-1]["attachment_files"]
    )
    second_sent, second_claimed, second, selected = accepted(client, chat)
    assert selected["id"] == session["id"]
    assert session["runtime_session_ref"] not in grants
    assert events == [("release", prior_request), ("release", prior_request)]

    def call(method, payload):
        if method == "session/prepareAttachments":
            assert payload["sessionId"] not in grants
            events.append(("prepare", payload["requestId"]))
            grants[payload["sessionId"]] = payload["requestId"]
            return {
                "version": 1,
                "files": [
                    {
                        "attachmentId": item["attachmentId"],
                        "bytes": item["bytes"],
                        "sha256": item["sha256"],
                        "receiptId": "checked-" + item["attachmentId"],
                    }
                    for item in payload["files"]
                ],
            }
        if method == "session/prompt":
            events.append(("prompt", payload["requestId"]))
            assert [item["type"] for item in payload["content"]] == ["text", "file"]
            return {"accepted": True}
        assert method == "session/events"
        return {"records": []}

    monkeypatch.setattr(dsh_agent, "call", call)
    monkeypatch.setattr(
        dsh_agent, "verify_scope", lambda *_, **__: dsh_agent.PERMISSION
    )
    monkeypatch.setattr(dsh_agent, "turn_result", lambda *_: ("第二轮完成", 1))
    text_runtime.generate(None, second_claimed)
    request = f"{second['invocation_id']}:{second['attempt']}"
    assert events == [
        ("release", prior_request),
        ("release", prior_request),
        ("prepare", request),
        ("prompt", request),
        ("release", request),
    ]
    assert grants == {}
    with db.transaction() as conn:
        final = conn.execute(
            "SELECT * FROM chat_invocations WHERE id=%s", (second["invocation_id"],)
        ).fetchone()
        assert final["status"] == "completed"
        assert (
            conn.execute(
                "SELECT count(*) n FROM message_attachments WHERE message_id=%s",
                (second_sent["id"],),
            ).fetchone()["n"]
            == 1
        )
