"""Focused regressions for evolving workspaces and replayed owner operations."""

from pathlib import Path
from uuid import uuid4

import pytest

from apps.api import db
from apps.api import managed_workspaces as work
from tests.test_bot_profiles import command


def test_migrated_active_tree_can_evolve_but_sealed_source_and_receipts_cannot(client):
    bot = client.get("/api/v1/bots").json()[0]["id"]
    base = f"bots/{bot}/workspace"
    with db.transaction() as conn:
        row = work.reconcile(conn, bot)
        conn.execute(
            "UPDATE bot_workspace_bindings SET schema_version=1,storage_name=%s,migration_state='required' WHERE id=%s",
            (Path(row["absolute_path"]).name, row["id"]),
        )
    source = Path(row["absolute_path"])
    original = source / "shared/inbox/copied.txt"
    original.write_text("original")
    original.chmod(0o600)
    plan = command(client, base + "/migrations/plan", {}).json()
    assert command(client, base + "/migrations/" + plan["id"] + "/apply", {}).is_success
    binding = client.get("/api/v1/" + base).json()["binding"]
    root = Path(binding["absolute_path"])
    scope = {"project_id": "dolphin", "generation": binding["generation"]}
    body = {**scope, "path": "shared/inbox/new.txt", "text": "v1"}
    key = uuid4().hex
    stage = command(client, base + "/files", body, key).json()
    # Both stage and commit responses may be lost. The original identities return one version.
    assert command(client, base + "/files", body, key).json() == stage
    committed = command(
        client, base + "/files/" + stage["id"] + "/commit", scope
    ).json()
    assert (
        command(client, base + "/files/" + stage["id"] + "/commit", scope).json()
        == committed
    )
    with db.transaction() as conn:
        assert (
            conn.execute(
                "SELECT count(*) n FROM workspace_file_stages WHERE state='committed'"
            ).fetchone()["n"]
            == 1
        )
    active = root / "shared/inbox/copied.txt"
    active.write_text("legitimate edit")
    active.rename(root / "shared/reference/moved.txt")
    assert command(client, base + "/verify", {}).is_success
    (root / "shared/reference/moved.txt").unlink()
    assert command(client, base + "/verify", {}).is_success
    receipt = root / ".pao/versions" / stage["id"] / "intent"
    receipt.chmod(0o600)
    receipt.write_text("bad receipt")
    assert command(client, base + "/verify", {}).status_code == 409
    receipt.write_text(committed["sha256"])
    receipt.chmod(0o400)
    original.chmod(0o600)
    original.write_text("tampered sealed source")
    assert command(client, base + "/verify", {}).status_code == 409


def test_thread_reset_is_scoped_idempotent_and_has_durable_boundary(
    client, monkeypatch
):
    from apps.api import agent_sessions, main
    from apps.api import runtime_registry as runtime
    from apps.api.runtime_contract import RuntimeHealth
    from apps.api.turn_based_adapter import turn_based
    from apps.extensions import text_runtime
    from tests.test_a1_runtime_bindings import base, choices, get, payload, save
    from tests.test_bwc8_recovery import post
    from tests.test_phase1_chat import conversation, registry

    monkeypatch.setenv("PAO_ENABLE_TURN_BASED", "1")
    main.initialize()
    bot = registry(client)["personal-assistant"]
    instances = {
        row["agent_type_id"]: row["id"]
        for row in get(client, "agent-runtime/instances")
    }
    native = save(client, base(bot), payload(instances[runtime.DSH_TYPE], "原生"))
    turn = save(client, base(bot), payload(instances[runtime.TURN_TYPE], "逐轮"))
    revision = get(client, base(bot))["preferences"]["revision"]
    assert choices(client, bot, turn["id"], revision=revision).is_success
    chat = conversation(client, bot["id"])
    path = f"conversations/{chat['id']}"
    actual = turn_based.invoke
    calls = []

    def record(invocation, sink, *, active):
        calls.append(invocation)
        return actual(invocation, sink, active=active)

    monkeypatch.setattr(turn_based, "invoke", record)

    def finish():
        job = text_runtime.claim(compatible=True)
        assert job
        text_runtime.generate(None, job)
        assert get(client, path + "/messages")[-1]["delivery_status"] == "completed"

    roots = []
    for name in ("主线 A", "主线 B"):
        root = post(client, path + "/messages", {"text": name})
        finish()
        roots.append(root)
    threads = [post(client, "messages/" + r["id"] + "/threads") for r in roots]
    for topic in threads:
        post(
            client, path + "/messages", {"text": "旧分支书签", "thread_id": topic["id"]}
        )
        finish()

    def session_for(key):
        with db.transaction() as conn:
            return agent_sessions.current(conn, chat["id"], chat["bot_id"], key)

    main = session_for("main")
    before = session_for("thread:" + threads[0]["id"])
    sibling = session_for("thread:" + threads[1]["id"])
    with db.transaction() as conn:
        conn.execute(
            "UPDATE agent_sessions SET status='needs_reset' WHERE id=%s",
            (before["id"],),
        )
    reset_path = "threads/" + threads[0]["id"] + "/reset-agent-context"
    body = {"bot_id": chat["bot_id"], "session_id": str(before["id"])}
    with monkeypatch.context() as patch:
        patch.setattr(
            runtime,
            "refresh_health",
            lambda _: RuntimeHealth(
                enabled=True, status="unavailable", reason="disconnected"
            ),
        )
        assert (
            command(
                client, reset_path, {**body, "binding_id": native["id"]}
            ).status_code
            == 503
        )
    assert session_for("thread:" + threads[0]["id"])["id"] == before["id"]
    key = uuid4().hex
    reset = command(client, reset_path, body, key)
    assert reset.is_success, reset.text
    assert command(client, reset_path, body, key).json() == reset.json()
    assert reset.json()["id"] != str(before["id"])
    assert session_for("main")["id"] == main["id"]
    assert session_for("thread:" + threads[1]["id"])["id"] == sibling["id"]
    boundaries_path = (
        "/api/v1/" + path + "/context-boundaries?thread_id=" + threads[0]["id"]
    )
    boundaries = client.get(boundaries_path).json()
    assert len(boundaries) == 1 and boundaries[0]["profile_version_number"] >= 1
    assert client.get(boundaries_path).json() == boundaries
    post(
        client,
        path + "/messages",
        {"text": "重置后的当前问题", "thread_id": threads[0]["id"]},
    )
    finish()
    assert "旧分支书签" not in str(calls[-1].context)
    assert "主线 B" not in str(calls[-1].context)
    with db.transaction() as conn:
        conn.execute(
            "UPDATE agent_sessions SET status='unknown_outcome' WHERE id=%s",
            (reset.json()["id"],),
        )
    rejected = command(client, reset_path, {**body, "session_id": reset.json()["id"]})
    assert rejected.status_code == 409 and "核验" in rejected.text


@pytest.mark.parametrize("policy", ["finish_running", "owner_can_interrupt"])
def test_paused_native_work_finishes_only_when_pinned_policy_allows(
    client, desktop_dsh, monkeypatch, policy
):
    from apps.api import agent_sessions
    from apps.api.agent_adapter import desktop
    from apps.extensions import text_runtime
    from tests.test_bwc8_recovery import post

    bot = client.get("/api/v1/bots").json()[0]
    base = f"bots/{bot['id']}/profile"
    draft = client.get("/api/v1/" + base + "/draft").json()
    draft["profile"]["behavior"]["interruption_policy"] = policy
    saved = command(
        client,
        base + "/draft",
        {"expected_revision": draft["revision"], "profile": draft["profile"]},
        method="PUT",
    ).json()
    published = command(
        client,
        base + "/publish",
        {"expected_revision": saved["revision"], "change_reason": "暂停策略验收"},
    )
    assert published.is_success, published.text
    # Select this precise Bot so the pinned launch policy is exercised.
    chat = post(
        client,
        "conversations",
        {"bot_id": bot["id"], "project_id": "dolphin", "title": "暂停验证"},
    )
    path = "conversations/" + chat["id"]
    post(client, path + "/messages", {"text": "运行中暂停"})
    job = text_runtime.claim(compatible=True)
    assert job

    def invoke(config, request_id, prompt, active):
        assert active()
        post(
            client,
            f"bots/{bot['id']}/lifecycle",
            {"lifecycle": "paused", "reason": "暂停验证"},
        )
        continues = active()
        assert continues is (policy == "finish_running")
        if continues:
            # Current ACL is still enforced for an already running invocation.
            with db.command() as conn:
                item = conn.execute(
                    "SELECT * FROM agent_invocations WHERE assistant_message_id=%s",
                    (job[0],),
                ).fetchone()
                row = agent_sessions.session(conn, item["agent_session_id"])
                assert agent_sessions.runnable(conn, row, invocation=item)
                with conn.transaction(force_rollback=True):
                    conn.execute(
                        "UPDATE bot_memberships SET valid_until=now() WHERE bot_id=%s AND project_id='dolphin'",
                        (bot["id"],),
                    )
                    from fastapi import HTTPException

                    with pytest.raises(HTTPException) as denied:
                        agent_sessions.runnable(conn, row, invocation=item)
                    assert denied.value.status_code == 403
        return ("完成原轮次", 1) if continues else None

    monkeypatch.setattr(desktop, "invoke", invoke)
    text_runtime.generate(None, job)
    assert (
        command(client, path + "/messages", {"text": "暂停后新工作"}).status_code == 409
    )
    history = client.get("/api/v1/" + path + "/messages").json()
    assert history[-1]["content"]["generation_state"] == (
        "completed" if policy == "finish_running" else "failed"
    )


def test_history_and_workspace_references_are_regranted_and_scope_checked(
    client, desktop_dsh, monkeypatch
):
    from apps.api import agent_sessions, dsh_agent
    from apps.extensions import text_runtime
    from tests.test_bwc8_recovery import post

    monkeypatch.setattr(dsh_agent, "release_attachments", lambda *_: None)
    bot = next(
        b
        for b in client.get("/api/v1/bots").json()
        if b["slug"] == "personal-assistant"
    )
    chat = post(
        client,
        "conversations",
        {"bot_id": bot["id"], "project_id": "dolphin", "title": "附件复用"},
    )
    path = "conversations/" + chat["id"]
    first = post(
        client,
        path + "/messages",
        {
            "text": "核对附件",
            "attachments": [
                {
                    "name": "proof.txt",
                    "mime_type": "text/plain",
                    "content": "合成复用资料",
                }
            ],
            "client_message_id": str(uuid4()),
        },
    )
    original = first["attachments"][0]
    known = client.get(
        "/api/v1/" + path + "/messages",
        params={"client_message_id": first["client_message_id"]},
    ).json()
    assert len(known) == 1 and known[0]["id"] == first["id"]
    job = text_runtime.claim(compatible=True)
    first_files = job[1][-1]["attachment_files"]
    with db.transaction() as conn:
        session = agent_sessions.current(conn, chat["id"], bot["id"])
    assert text_runtime.checkpoint(job[0], "completed", "原轮次已结束", 1)
    assert not (Path(session["working_directory"]) / first_files[0]["path"]).exists()
    ref = {
        "kind": "history",
        "attachment_id": original["id"],
        "checksum": original["checksum"],
    }
    second = post(
        client,
        path + "/messages",
        {
            "text": "继续核对未读部分",
            "attachment_refs": [ref],
            "client_message_id": str(uuid4()),
        },
    )
    assert second["attachments"][0]["id"] != original["id"]
    job = text_runtime.claim(compatible=True)
    files = job[1][-1]["attachment_files"]
    assert (
        files[0]["path"] != first_files[0]["path"]
        and files[0]["sha256"] == original["checksum"]
    )
    assert (
        Path(session["working_directory"]) / files[0]["path"]
    ).read_text() == "合成复用资料"
    assert text_runtime.checkpoint(job[0], "completed", "复用读取完成", 1)
    other = post(
        client,
        "conversations",
        {"bot_id": bot["id"], "project_id": "dolphin", "title": "拒绝跨会话"},
    )
    assert (
        command(
            client,
            f"conversations/{other['id']}/messages",
            {"text": "越界", "attachment_refs": [ref]},
        ).status_code
        == 403
    )
    branch = post(client, "messages/" + first["id"] + "/threads")
    assert (
        command(
            client,
            path + "/messages",
            {"text": "越分支", "attachment_refs": [ref], "thread_id": branch["id"]},
        ).status_code
        == 403
    )
    base = f"bots/{bot['id']}/workspace"
    binding = client.get("/api/v1/" + base).json()["binding"]
    scope = {"project_id": "dolphin", "generation": binding["generation"]}
    stage = post(
        client,
        base + "/files",
        {**scope, "path": "shared/inbox/work.txt", "text": "工作区固定版本"},
    )
    receipt = post(client, base + "/files/" + stage["id"] + "/commit", scope)
    workspace_ref = {
        "kind": "workspace",
        "bot_id": bot["id"],
        **scope,
        "path": receipt["path"],
        "sha256": receipt["sha256"],
    }
    accepted = post(
        client,
        path + "/messages",
        {
            "text": "使用这个版本",
            "attachment_refs": [workspace_ref],
            "client_message_id": str(uuid4()),
        },
    )
    assert accepted["attachments"][0]["checksum"] == receipt["sha256"]
    stage = post(
        client,
        base + "/files",
        {
            **scope,
            "operation": "replace_text",
            "expected_sha256": receipt["sha256"],
            "path": receipt["path"],
            "text": "已经变化的版本",
        },
    )
    post(client, base + "/files/" + stage["id"] + "/commit", scope)
    assert (
        command(
            client,
            path + "/attachment-references/check",
            {"references": [workspace_ref]},
        ).status_code
        == 409
    )
    assert (
        text_runtime.claim(compatible=True) is None
    )  # The queued reference is rechecked before native dispatch.
    failed = client.get(
        f"/api/v1/{path}/messages/{accepted['assistant_message_ids'][0]}"
    ).json()
    assert failed["delivery_status"] == "failed" and "版本" in failed["content"]["text"]
    with db.transaction() as conn:
        assert (
            conn.execute(
                "SELECT count(*) n FROM message_attachments WHERE message_id=%s",
                (first["id"],),
            ).fetchone()["n"]
            == 1
        )


def test_bounded_worker_overlaps_independent_sessions_and_keeps_session_order(
    client, desktop_dsh, monkeypatch
):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from apps.api import dsh_agent
    from apps.api.agent_adapter import desktop
    from apps.extensions import text_runtime
    from scripts.model_service import dispatch, heartbeat
    from tests.test_bwc8_recovery import conversation, post

    _chat_a, path_a = conversation(client)
    _chat_b, path_b = conversation(client)
    post(client, path_a + "/messages", {"text": "A1"})
    post(client, path_a + "/messages", {"text": "A2"})
    post(client, path_b + "/messages", {"text": "B1"})
    entered = threading.Barrier(3)
    release = threading.Event()
    calls = []

    def invoke(config, request_id, prompt, active):
        calls.append((config["session_id"], request_id))
        assert active()
        entered.wait(timeout=10)
        assert release.wait(10)
        return "独立执行完成", 1

    monkeypatch.setattr(desktop, "invoke", invoke)
    monkeypatch.setattr(dsh_agent, "release_attachments", lambda *_: None)
    stopped = threading.Event()
    pulse = threading.Thread(target=heartbeat, args=(stopped,), daemon=True)
    pulse.start()
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            first, prefer_trial = dispatch(pool, False)
            second, _ = dispatch(pool, prefer_trial)
            assert first and second
            entered.wait(timeout=10)
            with db.command() as conn:
                assert (
                    conn.execute(
                        "SELECT count(*) n FROM agent_sessions WHERE lease_id IS NOT NULL"
                    ).fetchone()["n"]
                    == 2
                )
                assert conn.execute(
                    "SELECT last_seen>now()-interval '10 seconds' live FROM worker_liveness WHERE name='chat-worker'"
                ).fetchone()["live"]
            assert text_runtime.claim(compatible=True) is None
            release.set()
            first.result(timeout=10)
            second.result(timeout=10)
    finally:
        release.set()
        stopped.set()
        pulse.join(timeout=2)
    assert len(calls) == 2 and len({session for session, _ in calls}) == 2
    next_job = text_runtime.claim(compatible=True)
    assert next_job and "A2" in str(next_job[1])
    assert text_runtime.checkpoint(next_job[0], "completed", "A2 顺序执行", 1)
    assert text_runtime.claim(compatible=True) is None


def test_recent_activity_and_bidirectional_history_pages(client, desktop_dsh):
    from apps.api import chat_delivery
    from apps.extensions import text_runtime
    from tests.test_bwc8_recovery import conversation, post

    chat_a, path_a = conversation(client)
    chat_b, path_b = conversation(client)
    for path, label in [(path_a, "A1"), (path_b, "B1"), (path_a, "A2")]:
        post(client, path + "/messages", {"text": label})
        job = text_runtime.claim(compatible=True)
        assert text_runtime.checkpoint(job[0], "completed", label + " 最终摘要", 1)
    recent = client.get("/api/v1/conversations").json()
    assert [row["id"] for row in recent[:2]] == [chat_a["id"], chat_b["id"]]
    assert (
        recent[0]["latest_message"] == "A2 最终摘要" and recent[0]["last_activity_at"]
    )
    with db.transaction() as conn:
        for sequence in range(5, 135):
            chat_delivery.insert_message(
                conn, chat_a, sequence, "owner", db.OWNER, {"text": f"历史 {sequence}"}
            )
    page = client.get(
        "/api/v1/" + path_a + "/messages?scope=main&latest=true&limit=50"
    ).json()
    assert [message["sequence"] for message in page] == list(range(85, 135))
    earlier = client.get(
        "/api/v1/" + path_a + "/messages?scope=main&before=85&limit=50"
    ).json()
    assert [message["sequence"] for message in earlier] == list(range(35, 85))
    root = client.get("/api/v1/" + path_a + "/messages?limit=1").json()[0]
    topic = post(client, "messages/" + root["id"] + "/threads")
    detail = client.get(
        "/api/v1/threads/" + topic["id"] + "?latest=true&limit=50"
    ).json()
    assert detail["root"]["id"] == root["id"] and detail["messages"] == []
    assert (
        client.get("/api/v1/" + path_a + "/messages/" + root["id"]).json()["sequence"]
        == 1
    )


def test_sandbox_chat_fairness_and_bot_limits_share_the_existing_budget(
    client, desktop_dsh, monkeypatch
):
    from concurrent.futures import ThreadPoolExecutor

    from apps.api import agent_sessions
    from apps.extensions import sandbox, text_runtime
    from scripts.model_service import dispatch
    from tests.test_bwc8_recovery import post

    bots = client.get("/api/v1/bots").json()
    a = next(b for b in bots if b["slug"] == "personal-assistant")
    b = next(b for b in bots if b["slug"] == "dolphin-investigator")
    chats = [
        post(client, "conversations", {"bot_id": bot["id"], "title": "公平调度"})
        for bot in (a, b)
    ]
    for bot in (a, b):
        draft = client.get(f"/api/v1/bots/{bot['id']}/profile/draft").json()
        post(
            client,
            f"bots/{bot['id']}/profile/test",
            {"expected_revision": draft["revision"], "text": "草稿轮次"},
        )
    for chat in chats:
        post(client, f"conversations/{chat['id']}/messages", {"text": "正式轮次"})
    monkeypatch.setattr(agent_sessions, "MAX_BOT_RUNNING", 1)
    monkeypatch.setattr(agent_sessions, "MAX_OWNER_RUNNING", 2)
    trial = sandbox.claim(local=False)
    assert trial and str(trial["bot_id"]) == a["id"]
    # The older A chat is capped by its running trial; B still gets a slot.
    job = text_runtime.claim(compatible=True)
    assert job
    with db.transaction() as conn:
        selected = conn.execute(
            text_runtime.JOB_SELECT + " WHERE j.message_id=%s", (job[0],)
        ).fetchone()
        assert str(selected["bot_id"]) == b["id"]
    assert sandbox.claim(local=False) is None
    assert text_runtime.claim(compatible=True) is None
    assert text_runtime.checkpoint(job[0], "completed", "已完成 B", 1)
    with db.transaction() as conn:
        conn.execute(
            "UPDATE profile_sandbox_tests SET status='completed' WHERE id=%s",
            (trial["id"],),
        )
    lanes = []
    monkeypatch.setattr(sandbox, "run", lambda _client, _job: lanes.append("trial"))
    with ThreadPoolExecutor(max_workers=1) as pool:
        future, preference = dispatch(pool, True)
        assert future
        future.result(timeout=5)
        assert preference is False and lanes == ["trial"]


def test_uploaded_image_recovery_reuses_id_and_requires_current_conversation(
    client, desktop_dsh
):
    from tests.test_bwc8_recovery import conversation, post
    from tests.test_phase1_chat import image_bytes

    chat, path = conversation(client)
    other, _ = conversation(client)
    content = image_bytes()
    response = client.post(
        "/api/v1/attachments/images",
        data={"conversation_id": chat["id"]},
        files={"file": ("draft.png", content, "image/png")},
        headers={"Idempotency-Key": uuid4().hex},
    )
    assert response.status_code == 201, response.text
    image = response.json()["id"]
    base = f"/api/v1/attachments/images/{image}"
    assert (
        client.get(
            base + "/availability", params={"conversation_id": chat["id"]}
        ).status_code
        == 200
    )
    assert (
        client.get(base, params={"conversation_id": chat["id"]}).headers["content-type"]
        == "image/png"
    )
    assert (
        client.get(
            base + "/availability", params={"conversation_id": other["id"]}
        ).status_code
        == 409
    )
    post(
        client,
        path + "/messages",
        {
            "content_json": [
                {"type": "text", "text": "保存图片"},
                {"type": "image", "attachment_id": image, "alt_text": "草稿图片"},
            ],
            "allow_unread_images": True,
        },
    )
    assert (
        client.get(
            base + "/availability", params={"conversation_id": chat["id"]}
        ).status_code
        == 409
    )
    assert client.get(base).status_code == 200
