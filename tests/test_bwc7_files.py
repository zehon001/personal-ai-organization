import hashlib
import os
import socket
import stat
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import HTTPException

from apps.api import db
from apps.api import workspace_files as fs
from apps.api import workspace_gateway as gateway
from tests.test_bot_profiles import command


def ready(client, slug="personal-assistant"):
    bot = next(x["id"] for x in client.get("/api/v1/bots").json() if x["slug"] == slug)
    path = f"bots/{bot}/workspace"
    row = command(client, path + "/provision", {}).json()
    return (
        path,
        {"project_id": "atlas", "generation": row["generation"]},
        Path(row["absolute_path"]),
    )


def test_owner_commit_inspect_replace_trash_restore(client):
    base, scope, root = ready(client)
    name = "shared/inbox/proof.md"
    body = {**scope, "path": name, "text": "第一版"}
    key = uuid4().hex
    assert client.post("/api/v1/" + base + "/files", json=body).status_code == 422
    stage = command(client, base + "/files", body, key).json()
    assert (
        command(client, base + "/files", {**body, "text": "变化"}, key).status_code
        == 409
    )
    assert command(client, base + "/files", body, key).json() == stage
    commit = base + "/files/" + stage["id"] + "/commit"
    assert command(client, commit, {**scope, "generation": 999}).status_code == 409
    assert (
        command(client, commit, {**scope, "project_id": "missing"}).status_code == 403
    )
    assert command(client, commit, scope).json()["version"] == 1
    collision = command(client, base + "/files", {**body, "text": "冲突版本"}).json()
    assert (
        command(
            client, base + "/files/" + collision["id"] + "/commit", scope
        ).status_code
        == 409
    )
    assert not (root / ".pao" / "versions" / collision["id"]).exists()
    read = lambda: client.get(
        "/api/v1/" + base + "/files/content",
        params={"project_id": "atlas", "path": name},
    )
    original = read().json()
    assert (
        original["text"] == "第一版"
        and original["sha256"] == hashlib.sha256("第一版".encode()).hexdigest()
    )
    rep = command(
        client,
        base + "/files",
        {
            **body,
            "text": "第二版",
            "operation": "replace_text",
            "expected_sha256": original["sha256"],
        },
    ).json()
    assert (
        command(client, base + "/files/" + rep["id"] + "/commit", scope).json()[
            "version"
        ]
        == 2
    )
    receipt = command(
        client,
        base + "/trash",
        {**scope, "path": name, "expected_sha256": read().json()["sha256"]},
    ).json()
    assert read().status_code != 200
    assert (
        command(
            client, base + "/trash/" + receipt["id"] + "/restore", scope
        ).status_code
        == 200
    )
    assert read().json()["text"] == "第二版"
    assert (root / ".pao/versions" / rep["id"] / "previous").read_text() == "第一版"
    with db.transaction() as c:
        assert (
            c.execute(
                "SELECT count(*) n FROM workspace_file_operations WHERE policy_decision='deny'"
            ).fetchone()["n"]
            >= 2
        )


def test_path_file_and_lifecycle_policy(client, tmp_path, monkeypatch):
    base, scope, root = ready(client)
    for path in (
        "../one",
        "/one",
        "a\\b",
        "a\0b",
        "shared/inbox/e\u0301.txt",
        "identity/test.md",
        "memory/test.md",
        "knowledge/test.md",
        "skills/test.md",
        "sessions/task/a/output/x.txt",
        "output/x.txt",
    ):
        assert command(
            client, base + "/files", {**scope, "path": path, "text": "资料"}
        ).status_code in (403, 409, 422)
    for text in (
        "token=synthetic-example",
        "本机目录 /Users/example/private",
        "文件 /custom/mount/data.txt",
    ):
        assert (
            command(
                client,
                base + "/files",
                {**scope, "path": "shared/inbox/x.md", "text": text},
            ).status_code
            != 200
        )
    root_fd = os.open(root, fs.DIR)
    try:
        at = root / "shared"
        marker = tmp_path / "outside.txt"
        marker.write_text("protected")
        marker.chmod(0o600)
        for kind in ("symlink", "hardlink", "fifo", "socket", "mode"):
            item = at / "candidate"
            sock = None
            if kind == "symlink":
                item.symlink_to(marker)
            if kind == "hardlink":
                item.hardlink_to(marker)
            if kind == "fifo":
                os.mkfifo(item, 0o600)
            if kind == "socket":
                sock = socket.socket(socket.AF_UNIX)
                with monkeypatch.context() as local:
                    local.chdir(at)
                    sock.bind(item.name)
            if kind == "mode":
                item.write_bytes(b"x")
                item.chmod(0o644)
            with pytest.raises((ValueError, OSError)):
                fs.scan(root_fd, 10**7)
            if sock:
                sock.close()
            item.unlink()
        with pytest.raises(ValueError):
            fs.check(
                os.stat_result(
                    (stat.S_IFCHR | 0o600, 0, 0, 1, os.getuid(), 0, 0, 0, 0, 0)
                ),
                folder=False,
            )
        with pytest.raises(ValueError):
            fs.check(
                os.stat_result(
                    (stat.S_IFREG | 0o600, 0, 0, 1, os.getuid() + 1, 0, 0, 0, 0, 0)
                ),
                folder=False,
            )
        with pytest.raises(ValueError):
            fs.reserve(root_fd, 1, {"shared/large": 2})
        with pytest.raises(ValueError):
            fs.parts("/".join(["x"] * 13))
        with monkeypatch.context() as m:
            m.setattr(fs, "MAX_ENTRIES", 2)
            with pytest.raises(ValueError):
                fs.scan(root_fd, 10**7)
        # Swap the path after opening the parent. The descriptor still names the original directory.
        with fs.directory(root_fd, ("shared",)) as pinned:
            os.rename(at, root / "pinned")
            at.symlink_to(tmp_path, target_is_directory=True)
            fs.publish(pinned, "scoped.txt", b"ok")
            assert (root / "pinned/scoped.txt").read_bytes() == b"ok" and not (
                tmp_path / "scoped.txt"
            ).exists()
            at.unlink()
            os.rename(root / "pinned", at)
        assert marker.read_text() == "protected"
    finally:
        os.close(root_fd)
    with db.transaction() as c:
        c.execute(
            "UPDATE bots SET lifecycle='paused' WHERE id=%s", (base.split("/")[1],)
        )
    assert (
        command(
            client,
            base + "/files",
            {**scope, "path": "shared/inbox/x.md", "text": "资料"},
        ).status_code
        == 403
    )


def claim_chat(client, chat):
    from apps.api import chat_worker, execution_ledger
    from apps.api.agent_execution import execution, saved_request

    message = command(
        client, f"conversations/{chat['id']}/messages", {"text": "合成工作区授权"}
    )
    assert message.is_success, message.text
    job = chat_worker.claim()
    assert str(job[0]) == message.json()["assistant_message_ids"][0]
    claim = job[1]
    with db.transaction() as conn:
        item, session = execution_ledger.load(conn, claim.invocation_id)
        request = saved_request(conn, item, session)
    execution.prepare(claim, request, chat_worker.chat_input)
    return claim.invocation_id


def test_short_lived_server_capability(client, desktop_dsh):
    from apps.api import agent_sessions as ledger

    base, body, _ = ready(client)
    bot = base.split("/")[1]
    first = command(
        client,
        "conversations",
        {"project_id": "atlas", "bot_id": bot, "title": "隔离检查"},
    ).json()
    second = command(
        client,
        "conversations",
        {"project_id": "atlas", "bot_id": bot, "title": "另一会话"},
    ).json()
    invocation = claim_chat(client, first)
    claim_chat(client, second)
    with db.transaction() as c:
        a = ledger.current(c, first["id"], bot)
        b = ledger.current(c, second["id"], bot)
        sa = gateway.authorize(c, bot, "atlas", a["id"], body["generation"])
        sb = gateway.authorize(c, bot, "atlas", b["id"])
        token = gateway.issue_capability(c, sa, invocation)
        assert (
            gateway.capability(c, token, invocation, "read_text", "input/x.txt").sid
            == a["id"]
        )
        with pytest.raises(HTTPException):
            gateway.capability(c, token, uuid4(), "read_text", "input/x.txt")
        operation = gateway.stage(c, sa, "output/test.md", b"synthetic", "create_text")
        with pytest.raises(HTTPException):
            gateway.commit(c, sb, operation["id"])
        other = c.execute(
            "SELECT id FROM bots WHERE slug='document-editor'"
        ).fetchone()["id"]
        with pytest.raises(HTTPException):
            gateway.authorize(c, other, "atlas", a["id"])
        assert gateway.revoke_capability(c, sb, invocation) == 0
        assert gateway.revoke_capability(c, sa, invocation) == 1
        with pytest.raises(HTTPException):
            gateway.capability(c, token, invocation, "list", "output")


def test_binary_quarantine_directory_stat_and_cancel(client):
    base, scope, _ = ready(client)
    url = "/api/v1/" + base
    assert client.get(
        url + "/files/stat",
        params={"project_id": "atlas", "path": "shared/reference"},
    ).json()["directory"]
    payload = b"\xff\x00\x01synthetic"
    receipt = client.post(
        url + "/upload",
        data=scope,
        files={"file": ("fixture.bin", payload, "application/octet-stream")},
        headers={"Idempotency-Key": uuid4().hex},
    ).json()
    assert command(
        client, base + "/files/" + receipt["id"] + "/commit", scope
    ).is_success
    assert (
        client.get(
            url + "/download",
            params={"project_id": "atlas", "path": "quarantine/fixture.bin"},
        ).content
        == payload
    )
    stage = command(
        client,
        base + "/files",
        {**scope, "path": "shared/inbox/cancel.txt", "text": "取消"},
    ).json()["id"]
    assert (
        command(client, base + "/files/" + stage + "/cancel", scope).json()["state"]
        == "cancelled"
    )
    assert (
        command(client, base + "/files/" + stage + "/commit", scope).status_code == 409
    )


def test_chat_thread_bot_and_task_stages_cannot_cross(client, desktop_dsh, monkeypatch):
    from apps.api import agent_sessions as ledger
    from apps.api import chat_worker as text_runtime
    from apps.api import worker
    from apps.api.agent_adapter import desktop
    from tests.test_a1_runtime_bindings import save
    from tests.test_phase1_chat import registry

    base, body, _ = ready(client)
    bot = base.split("/")[1]

    def reply(config, key, prompt, active):
        assert active()
        config["observe"]("dispatching")
        config["observe"]("accepted")
        return "合成工作区隔离证据", 2

    monkeypatch.setattr(desktop, "invoke", reply)

    def create_chat(bot_id):
        return save(
            client,
            "conversations",
            {"project_id": "atlas", "bot_id": bot_id, "title": "会话隔离"},
        )

    def turn(conversation, **payload):
        sent = save(
            client,
            f"conversations/{conversation['id']}/messages",
            {"text": "记录合成目录", **payload},
        )
        job = text_runtime.claim()
        assert job
        text_runtime.generate(job)
        return sent

    chat = create_chat(bot)
    root = turn(chat)
    topic = save(client, f"messages/{root['id']}/threads", {})
    turn(chat, thread_id=topic["id"])
    other_bot = registry(client)["evidence-reviewer"]["id"]
    other_chat = create_chat(other_bot)
    turn(other_chat)
    req = command(
        client,
        "requests",
        {"project_id": "atlas", "title": "任务隔离", "objective": "验证"},
    ).json()
    task = command(
        client,
        "tasks",
        {
            "request_id": req["id"],
            "title": "任务隔离",
            "objective": "验证",
            "assignee_bot_id": bot,
            "execution_mode": "agent_runtime",
        },
    ).json()
    assert worker.claim_one() and worker.finish_one() and worker.finish_one()
    with db.transaction() as c:
        rows = [
            ledger.current(c, chat["id"], bot),
            ledger.current(c, chat["id"], bot, f"thread:{topic['id']}"),
            c.execute(
                "SELECT s.* FROM agent_sessions s JOIN task_runs r ON r.id=s.task_run_id WHERE r.task_id=%s",
                (task["id"],),
            ).fetchone(),
            ledger.current(c, other_chat["id"], other_bot),
        ]
    assert len({row["working_directory"] for row in rows}) == 4
    assert len({row["native_session_id"] for row in rows}) == 4
    chatid, threadid, taskid, foreignid = [str(row["id"]) for row in rows]
    for source, other in [(chatid, threadid), (threadid, taskid), (taskid, chatid)]:
        scope = {**body, "session_id": source}
        stage = command(
            client,
            base + "/files",
            {**scope, "path": "output/isolation.md", "text": source},
        ).json()
        assert (
            command(
                client,
                base + "/files/" + stage["id"] + "/commit",
                {**body, "session_id": foreignid},
            ).status_code
            == 403
        )
        assert (
            command(
                client,
                base + "/files/" + stage["id"] + "/commit",
                {**body, "session_id": other},
            ).status_code
            == 403
        )
        assert command(
            client, base + "/files/" + stage["id"] + "/commit", scope
        ).is_success
        assert (
            command(
                client,
                base + "/artifacts",
                {
                    **body,
                    "session_id": other,
                    "stage_id": stage["id"],
                    "expected_sha256": stage["sha256"],
                },
            ).status_code
            == 403
        )


def test_capability_checks_generation_expiry_and_lifecycle(client, desktop_dsh):
    from apps.api import agent_sessions as ledger

    base, _, _ = ready(client)
    bot = base.split("/")[1]
    chat = command(
        client,
        "conversations",
        {"project_id": "atlas", "bot_id": bot, "title": "授权时效"},
    ).json()
    invocation = claim_chat(client, chat)
    with db.transaction() as c:
        a = ledger.current(c, chat["id"], bot)
        scope = gateway.authorize(c, bot, "atlas", a["id"])
        token = gateway.issue_capability(c, scope, invocation)
        for change in [
            "UPDATE workspace_file_capabilities SET expires_at=now()",
            "UPDATE agent_sessions SET lease_expires_at=now()",
            "UPDATE bot_workspace_bindings SET generation=generation+1",
            "UPDATE bots SET lifecycle='archived'",
            "UPDATE bots SET lifecycle='paused'",
        ]:
            with pytest.raises(HTTPException), c.transaction():
                c.execute(change)
                gateway.capability(c, token, invocation, "list", "output")
        assert gateway.capability(c, token, invocation, "list", "output").sid == a["id"]


def test_recheck_file_descriptor_and_refuse_oversize_or_secret(
    client, tmp_path, monkeypatch
):
    base, scope, root = ready(client)
    source = root / "identity" / "check.txt"
    source.write_bytes(b"public")
    source.chmod(0o600)
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"private")
    outside.chmod(0o600)
    with fs.absolute_directory(source.parent) as fd, monkeypatch.context() as local:
        real_open = os.open

        def swap(file, flags, *args, **kwargs):
            if file == source.name and flags == fs.READ:
                source.rename(source.with_suffix(".kept"))
                source.symlink_to(outside)
            return real_open(file, flags, *args, **kwargs)

        local.setattr(os, "open", swap)
        with pytest.raises(OSError):
            fs.regular(fd, source.name)
    assert outside.read_bytes() == b"private"
    source.unlink()
    source.write_bytes(b"password=synthetic-private")
    source.chmod(0o600)
    params = {"project_id": scope["project_id"], "path": "identity/check.txt"}
    assert (
        client.get("/api/v1/" + base + "/files/content", params=params).status_code
        == 422
    )
    source.write_bytes(b"local /Users/example/home")
    assert client.get("/api/v1/" + base + "/download", params=params).status_code == 409
    with source.open("wb") as f:
        f.truncate(fs.MAX_FILE + 1)
    assert client.get("/api/v1/" + base + "/download", params=params).status_code == 409
    with pytest.raises(ValueError):
        fs.check(os.stat("/dev/null"), folder=False)
