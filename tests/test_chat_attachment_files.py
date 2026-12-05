"""Native-turn inputs are disposable, private and tied to one message and session."""

import stat
from pathlib import Path

import pytest
from fastapi import HTTPException

from apps.api import agent_sessions, chat_attachments, db, execution_ledger
from apps.api import chat_worker as text_runtime
from apps.api import workspace_files as fs
from apps.api.agent_execution import execution, saved_request
from apps.api.runtime_contract import RuntimeResult
from tests.test_bot_profiles import command
from tests.test_phase1_chat import conversation, registry, send

pytestmark = pytest.mark.usefixtures("desktop_dsh")
TEXT = {"name": "合成资料.txt", "mime_type": "text/plain", "content": "本轮只读资料"}
MARKDOWN = {"name": "第二份.md", "mime_type": "text/markdown", "content": "# 补充资料"}


def queued(client, *, bot=None, chat=None, thread=None):
    bot = bot or registry(client)["personal-assistant"]["id"]
    chat = chat or conversation(client, bot)
    sent = send(
        client,
        chat,
        text="读取本轮文件",
        attachments=[TEXT, MARKDOWN],
        thread_id=thread,
    )
    assert sent.status_code == 201, sent.text
    with db.command() as conn:
        job = conn.execute(
            text_runtime.JOB_SELECT + " WHERE j.message_id=%s",
            (sent.json()["assistant_message_ids"][0],),
        ).fetchone()
    session = acquire(job)
    return chat, sent.json(), job, session


def acquire(job):
    claim = execution.claim(job["agent_invocation_id"], job["attempt"])
    assert claim
    with db.transaction() as conn:
        item, row = execution_ledger.load(conn, claim.invocation_id)
        request = saved_request(conn, item, row)
    adapter, invocation, version, selection = execution.prepare(
        claim, request, text_runtime.chat_input
    )
    mapping = execution.prepare_native(claim, adapter, invocation, version, selection)
    with db.command() as conn:
        item, row = execution_ledger.load(conn, claim.invocation_id)
        execution_ledger.require_fence(item, row, claim)
        return agent_sessions.save_mapping(conn, row, mapping)


def stage(job, session):
    with db.command() as conn:
        return chat_attachments.stage_inputs(conn, job, session)


def finish(job, session, status="completed"):
    with db.command() as conn:
        item, row = execution_ledger.load(conn, job["agent_invocation_id"])
        execution_ledger.dispatch_intent(conn, item)
        result = (
            RuntimeResult(
                invocation_id=item["id"], attempt=item["attempt"], text="测试回执"
            )
            if status == "completed"
            else None
        )
        execution_ledger.finish(conn, item, row, status, result=result)
        chat_attachments.cleanup_inputs(conn, job, session)


def test_staging_is_immutable_idempotent_and_cleanup_preserves_message_files(client):
    _, sent, job, session = queued(client)
    cwd = Path(session["working_directory"])
    refs = stage(job, session)
    assert len(refs) == 2
    paths = [cwd / item["path"] for item in refs]
    assert {path.read_text() for path in paths} == {
        TEXT["content"],
        MARKDOWN["content"],
    }
    assert {item["attachmentId"] for item in refs} == {
        a["id"] for a in sent["attachments"]
    }
    for item, path in zip(refs, paths):
        assert item["path"].startswith(f"input/{sent['id']}/")
        assert path.stat().st_nlink == 1
        assert stat.S_IMODE(path.stat().st_mode) == 0o400
        assert item["sha256"] == chat_attachments.digest(path.read_text())
        assert item["bytes"] == path.stat().st_size
    inodes = [path.stat().st_ino for path in paths]
    assert stage(job, session) == refs
    assert [path.stat().st_ino for path in paths] == inodes
    with db.command() as conn:
        chat_attachments.cleanup_inputs(conn, job, session)
    assert all(path.exists() for path in paths)  # An active turn still needs its files.
    finish(job, session)
    assert not (cwd / "input" / sent["id"]).exists()
    assert (cwd / "AGENTS.md").exists()
    with db.transaction() as conn:
        assert (
            conn.execute("SELECT count(*) n FROM workspace_file_stages").fetchone()["n"]
            == 0
        )
        assert conn.execute("SELECT count(*) n FROM artifacts").fetchone()["n"] == 0
        assert (
            conn.execute("SELECT count(*) n FROM message_attachments").fetchone()["n"]
            == 2
        )
    for item in sent["attachments"]:
        assert client.get("/api/v1/attachments/" + item["id"]).status_code == 200


def test_unknown_turn_keeps_inputs_until_reconciled_and_retry_rehydrates(client):
    chat, sent, job, session = queued(client)
    refs = stage(job, session)
    cwd = Path(session["working_directory"])
    finish(job, session, "unknown_outcome")
    assert all((cwd / item["path"]).exists() for item in refs)
    with db.command() as conn:
        item, row = execution_ledger.load(conn, job["agent_invocation_id"])
        execution_ledger.finish(conn, item, row, "failed")
        chat_attachments.cleanup_inputs(conn, job, session)
        conn.execute(
            "UPDATE chat_invocations SET status='failed' WHERE id=%s",
            (job["invocation_id"],),
        )
    assert not (cwd / "input" / sent["id"]).exists()
    retried = command(
        client,
        f"conversations/{chat['id']}/invocations/{job['invocation_id']}/retry",
        {"reason": "重试原文件"},
    )
    assert retried.status_code == 200, retried.text
    with db.command() as conn:
        new = conn.execute(
            text_runtime.JOB_SELECT + " WHERE j.message_id=%s", (job["message_id"],)
        ).fetchone()
    current = acquire(new)
    assert stage(new, current) == refs


def test_foreign_bot_conversation_thread_and_revoked_acl_cannot_stage(client):
    chat, sent, job, session = queued(client)
    other = conversation(client, registry(client)["dolphin-investigator"]["id"])
    foreign_id = command(
        client, f"conversations/{other['id']}/agent-session", {}
    ).json()["id"]
    with db.transaction() as conn:
        foreign = agent_sessions.session(conn, foreign_id)
    for forged, selected in (
        ({**job, "conversation_id": other["id"]}, session),
        ({**job, "bot_id": other["bot_id"]}, session),
        (job, foreign),
    ):
        with pytest.raises(HTTPException) as rejected:
            stage(forged, selected)
        assert rejected.value.status_code == 403
    topic = command(client, f"messages/{sent['id']}/threads", {}).json()
    _, _, thread_job, branch = queued(client, chat=chat, thread=topic["id"])
    with pytest.raises(HTTPException) as rejected:
        stage(thread_job, session)
    assert rejected.value.status_code == 403
    assert stage(thread_job, branch)
    refs = stage(job, session)
    with db.transaction() as conn:
        conn.execute(
            "UPDATE bot_memberships SET valid_until=now() WHERE bot_id=%s AND project_id=%s",
            (chat["bot_id"], chat["project_id"]),
        )
    with pytest.raises(HTTPException) as rejected:
        stage(job, session)
    assert rejected.value.status_code == 403
    # A trusted terminal cleanup can revoke the old files even after project access was removed.
    with db.command() as conn:
        item, row = execution_ledger.load(conn, job["agent_invocation_id"])
        execution_ledger.finish(conn, item, row, "failed")
        chat_attachments.cleanup_inputs(conn, job, session)
    assert all(
        not (Path(session["working_directory"]) / item["path"]).exists()
        for item in refs
    )


def test_staging_refuses_symlinks_tampering_and_quota_without_overwriting(
    client, tmp_path
):
    _, sent, job, session = queued(client)
    cwd = Path(session["working_directory"])
    outside = tmp_path / "outside"
    outside.mkdir(mode=0o700)
    folder = cwd / "input" / sent["id"]
    folder.symlink_to(outside, target_is_directory=True)
    with pytest.raises(HTTPException, match="路径"):
        stage(job, session)
    assert list(outside.iterdir()) == []
    folder.unlink()
    folder.mkdir(mode=0o700)
    target = outside / "protected.txt"
    target.write_text("外部文件")
    target.chmod(0o400)
    attachment = sent["attachments"][0]
    ext = ".md" if attachment["mime_type"] == "text/markdown" else ".txt"
    unsafe = folder / (attachment["id"] + ext)
    for link in (unsafe.symlink_to, unsafe.hardlink_to):
        link(target)
        with pytest.raises(HTTPException, match="完整性"):
            stage(job, session)
        assert target.read_text() == "外部文件"
        unsafe.unlink()
    folder.rmdir()
    refs = stage(job, session)
    first = cwd / refs[0]["path"]
    first.chmod(0o600)
    first.write_text("变更内容")
    first.chmod(0o400)
    with pytest.raises(HTTPException, match="完整性"):
        stage(job, session)
    assert first.read_text() == "变更内容"
    first.unlink()
    for item in refs[1:]:
        (cwd / item["path"]).unlink()
    folder.rmdir()
    with db.transaction() as conn:
        conn.execute(
            "UPDATE bot_workspace_bindings SET quota_bytes=1 WHERE id=%s",
            (session["workspace_binding_id"],),
        )
    with pytest.raises(HTTPException, match="配额"):
        stage(job, session)
    assert not folder.exists()


def test_partial_publication_removes_created_files_and_refuses_changed_binding(
    client, monkeypatch
):
    _, sent, job, session = queued(client)
    cwd = Path(session["working_directory"])
    original = fs.immutable_file
    calls = 0

    def second_fails(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("合成磁盘写入失败")
        return original(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(fs, "immutable_file", second_fails)
        with pytest.raises(HTTPException, match="完整性"):
            stage(job, session)
    assert not (cwd / "input" / sent["id"]).exists()
    with db.transaction() as conn:
        conn.execute(
            "UPDATE bot_workspace_bindings SET generation=generation+1 WHERE id=%s",
            (session["workspace_binding_id"],),
        )
    with pytest.raises(HTTPException, match="代次"):
        stage(job, session)


def test_staging_refuses_session_cwd_outside_current_binding(client, tmp_path):
    _, sent, job, session = queued(client)
    old = Path(session["working_directory"])
    moved = tmp_path / "moved-binding"
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT * FROM bot_workspace_bindings WHERE id=%s",
            (session["workspace_binding_id"],),
        ).fetchone()
        target = moved / Path(row["absolute_path"]).name
        conn.execute(
            "UPDATE bot_workspace_bindings SET configured_parent=%s,absolute_path=%s WHERE id=%s",
            (str(moved), str(target), row["id"]),
        )
    with pytest.raises(HTTPException, match="历史会话固定在旧目录") as rejected:
        stage(job, session)
    assert rejected.value.status_code == 409
    assert not (old / "input" / sent["id"]).exists()
    assert not moved.exists()
