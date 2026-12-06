"""Native file grant revocation survives restarts and transient release errors."""

from pathlib import Path
from unittest.mock import Mock

import pytest

from apps.api import chat_worker as text_runtime
from apps.api import db, dsh_agent, execution_ledger
from apps.api.dsh_runtime_adapter import DshRuntimeAdapter
from tests.test_phase1_chat import conversation, messages, registry, send

pytestmark = pytest.mark.usefixtures("desktop_dsh")
ATTACHMENT = {
    "name": "恢复资料.txt",
    "mime_type": "text/plain",
    "content": "只属于当前消息的合成资料",
}


class WorkerExit(BaseException):
    pass


@pytest.fixture
def native_transport(monkeypatch):
    events = []
    staged = []
    grants = {}
    failure = {"release": False, "exit": False}

    def call(method, payload):
        if method == "session/events":
            return {"records": []}
        session = payload["sessionId"]
        request = payload["requestId"]
        events.append((method, request))
        if method == "session/prepareAttachments":
            assert session not in grants
            grants[session] = request
            with db.transaction() as conn:
                cwd = conn.execute(
                    "SELECT working_directory FROM agent_sessions WHERE native_session_id=%s",
                    (session,),
                ).fetchone()["working_directory"]
            staged.extend(Path(cwd) / entry["path"] for entry in payload["files"])
            assert staged[-1].read_text() == ATTACHMENT["content"]
            return {
                "version": 1,
                "files": [
                    {
                        **{
                            key: item[key]
                            for key in ("attachmentId", "bytes", "sha256")
                        },
                        "receiptId": "checked-" + item["attachmentId"],
                    }
                    for item in payload["files"]
                ],
            }
        if method == "session/prompt":
            assert grants[session] == request
            assert [item["type"] for item in payload["content"]] == ["text", "file"]
            if failure["exit"]:
                raise WorkerExit()
            return {"accepted": True}
        assert method == "session/releaseAttachments"
        if failure["release"]:
            failure["release"] = False
            raise dsh_agent.DSHErr("合成原生释放暂不可用", code="timeout")
        if grants.get(session) == request:
            del grants[session]
        return {"released": True}

    monkeypatch.setattr(dsh_agent, "call", call)
    monkeypatch.setattr(
        dsh_agent, "verify_scope", lambda *_, **__: dsh_agent.PERMISSION
    )
    return events, staged, grants, failure


def submit(client, chat):
    result = send(client, chat, text="读取附件", attachments=[ATTACHMENT])
    assert result.status_code == 201, result.text
    claimed = text_runtime.claim()
    assert claimed is not None
    return result.json(), claimed


@pytest.mark.parametrize("entrypoint", ["restart", "pending"])
def test_lost_authorization_revokes_grant_but_preserves_unknown_inputs(
    client, monkeypatch, native_transport, entrypoint
):
    events, staged, grants, failure = native_transport
    bot = registry(client)["personal-assistant"]
    chat = conversation(client, bot["id"])
    source, claimed = submit(client, chat)
    ident = claimed[1].invocation_id
    failure["exit"] = entrypoint == "restart"
    monkeypatch.setattr(
        dsh_agent,
        "turn_result",
        Mock(side_effect=dsh_agent.DSHErr("lost", code="timeout")),
    )
    if entrypoint == "restart":
        with pytest.raises(WorkerExit):
            text_runtime.generate(claimed)
    else:
        text_runtime.generate(claimed)
    expected = next(iter(grants.values()))
    assert [kind for kind, _ in events] == [
        "session/prepareAttachments",
        "session/prompt",
    ]
    reconcile = Mock(side_effect=AssertionError("已撤权的调用不能读取原生结果"))
    monkeypatch.setattr(DshRuntimeAdapter, "reconcile", reconcile)

    with db.command() as conn:
        item, row = execution_ledger.load(conn, ident)
        assert item["dispatched_at"]
        conn.execute(
            "UPDATE agent_sessions SET lease_expires_at=now() WHERE id=%s AND lease_id IS NOT NULL",
            (row["id"],),
        )
        conn.execute(
            "UPDATE bot_memberships SET valid_until=now() WHERE bot_id=%s AND project_id=%s",
            (chat["bot_id"], chat["project_id"]),
        )
    assert text_runtime.recover_agent_jobs() == []
    denied = client.post(f"/api/v1/agent-invocations/{ident}/reconcile")
    assert denied.status_code == 403
    reconcile.assert_not_called()
    assert events[-1] == ("session/releaseAttachments", expected)
    assert not grants
    assert all(path.read_text() == ATTACHMENT["content"] for path in staged)
    with db.transaction() as conn:
        item, _ = execution_ledger.load(conn, ident)
        assert item["status"] == "unknown_outcome"
        assert item["outcome_certainty"] == "unknown"
        assert item["inputs_released_at"]
        assert (
            conn.execute(
                "SELECT count(*) AS n FROM message_attachments WHERE message_id=%s",
                (source["id"],),
            ).fetchone()["n"]
            == 1
        )


def test_next_message_retries_prior_confirmed_grant_release_before_native_prepare(
    client, monkeypatch, native_transport
):
    events, staged, grants, failure = native_transport
    failure["release"] = True
    monkeypatch.setattr(dsh_agent, "turn_result", lambda *_: ("附件已读", 1))
    bot = registry(client)["personal-assistant"]
    chat = conversation(client, bot["id"])
    _, first = submit(client, chat)
    text_runtime.generate(first)
    prior = next(iter(grants.values()))
    assert events == [
        ("session/prepareAttachments", prior),
        ("session/prompt", prior),
        ("session/releaseAttachments", prior),
    ]
    assert all(not path.exists() for path in staged)
    assert messages(client, chat)[-1]["delivery_status"] == "completed"

    second_source, second = submit(client, chat)
    text_runtime.generate(second)
    current = events[-1][1]
    assert prior != current
    assert events[3:] == [
        ("session/releaseAttachments", prior),
        ("session/prepareAttachments", current),
        ("session/prompt", current),
        ("session/releaseAttachments", current),
    ]
    assert not grants
    assert messages(client, chat)[-1]["delivery_status"] == "completed"
    with db.transaction() as conn:
        assert (
            conn.execute(
                "SELECT count(*) AS n FROM message_attachments WHERE message_id=%s",
                (second_source["id"],),
            ).fetchone()["n"]
            == 1
        )
