"""Opt-in real desktop inference against synthetic inputs and an isolated organization schema."""

import os
from pathlib import Path
from uuid import uuid4

import pytest

from apps.api import agent_sessions as ledger
from apps.api import bot_studio, db, dsh_agent, task_agent, worker
from apps.api.agent_adapter import desktop
from apps.extensions import text_runtime
from tests.test_bot_profiles import command

pytestmark = pytest.mark.skipif(
    os.environ.get("PAO_BWC_LIVE") != "1", reason="requires real desktop DSH"
)


def test_native_permission_snapshots_and_execution_roots(client):
    api = "/api/v1/"
    bot = next(
        row["id"]
        for row in client.get(api + "bots").json()
        if row["slug"] == "personal-assistant"
    )
    profile_path = f"bots/{bot}/profile"

    def post(path, body):
        response = command(client, path, body)
        assert response.is_success, response.text
        return response.json()

    def new_chat():
        chat = post(
            "conversations",
            {"bot_id": bot, "project_id": "dolphin", "title": "权限验收"},
        )
        assert chat["agent_state"] == "ready"
        return chat

    def check(row, permission, initial=None):
        config = row["runtime_config"]
        path = Path(row["working_directory"])
        assert row["status"] == "ready" and path.is_dir()
        assert config["workspace_path"] == str(path)
        assert (
            config["permission"]
            == row["permission_snapshot"]["permission"]
            == (initial or permission)
        )
        assert ledger.launch_config(row)["permission"] == permission
        assert (
            dsh_agent.verify_scope(row["runtime_session_ref"], str(path)) == permission
        )
        return path

    old = new_chat()
    with db.transaction() as c:
        original = ledger.current(c, old["id"], bot)
        old_path = check(original, "read-only")
        active = ledger.new_invocation(c, original, "模拟进行中的轮次")
        assert ledger.acquire(c, active)

    draft = client.get(api + profile_path + "/draft").json()
    draft["profile"]["model"]["dsh_permission"] = "workspace-write"
    saved = command(
        client,
        profile_path + "/draft",
        {"expected_revision": draft["revision"], "profile": draft["profile"]},
        method="PUT",
    )
    assert saved.is_success, saved.text
    post(
        profile_path + "/publish",
        {"expected_revision": saved.json()["revision"], "change_reason": "权限验收"},
    )

    with db.command() as c:
        assert not ledger.sync_chat_permission(c)
        assert (
            dsh_agent.verify_scope(original["runtime_session_ref"], str(old_path))
            == "read-only"
        )
        assert ledger.finish(c, active, "completed")

    reply = post(f"conversations/{old['id']}/messages", {"text": "合成权限验收"})
    assert text_runtime.claim(compatible=True) is None
    with db.command() as c:
        assert ledger.sync_chat_permission(c)
    pending = client.get(api + f"agent-sessions/{original['id']}").json()
    assert pending["pending_permission"] == "workspace-write"
    assert pending["effective_permission"] == "read-only"
    with db.command() as c:
        assert ledger.sync_chat_permission(c)

    new = new_chat()
    resumed = post(f"agent-sessions/{original['id']}/resume", {})
    assert resumed["status"] == "ready"
    assert resumed["effective_permission"] == "workspace-write"
    assert resumed["pending_permission"] is None
    new_session = client.get(api + f"conversations/{new['id']}/agent-session").json()
    assert post(f"agent-sessions/{new_session['id']}/resume", {})["status"] == "ready"
    with db.transaction() as c:
        old_row = ledger.current(c, old["id"], bot)
        new_row = ledger.current(c, new["id"], bot)
        new_path = check(new_row, "workspace-write")
        assert check(old_row, "workspace-write", "read-only") == old_path != new_path
        assert old_row["id"] == original["id"]
        assert old_row["runtime_session_ref"] == original["runtime_session_ref"]
        assert old_row["context_snapshot_id"] == original["context_snapshot_id"]
        assert old_row["last_resume_verified_at"] is not None
        assert old_row["permission_snapshot"] == original["permission_snapshot"]
        assert old_path.parts[-4:] == (
            "sessions",
            "chat",
            old["id"],
            str(original["id"]),
        )
        assert new_path.parts[-4:] == (
            "sessions",
            "chat",
            new["id"],
            str(new_row["id"]),
        )

    with db.transaction() as c:
        queued = c.execute(
            "SELECT runtime_snapshot FROM chat_invocations WHERE id=%s",
            (reply["invocation_ids"][0],),
        ).fetchone()["runtime_snapshot"]
        assert queued["permission"] == "workspace-write"
        assert queued["workspace_path"] == str(old_path)

    topic = post(f"messages/{reply['id']}/threads", {})
    post(
        f"conversations/{old['id']}/messages",
        {"text": "新分支权限验收", "thread_id": topic["id"]},
    )
    with db.transaction() as c:
        thread = ledger.current(c, old["id"], bot, f"thread:{topic['id']}")
        assert check(thread, "workspace-write") not in (old_path, new_path)
        assert thread["profile_version_id"] == original["profile_version_id"]

    request = post(
        "requests",
        {"project_id": "dolphin", "title": "权限验收", "objective": "合成任务"},
    )
    post(
        "tasks",
        {
            "request_id": request["id"],
            "assignee_bot_id": bot,
            "title": "权限验收",
            "objective": "核对工作目录",
            "execution_mode": "dsh_agent",
        },
    )
    assert worker.claim_one()
    _, run, task_row, _, _ = task_agent.acquire_job()
    with db.transaction() as c:
        # The worker has acquired its lease without dispatching any prompt.
        assert ledger.session(c, task_row["id"])["status"] == "running"
        task_path = check(task_row, "read-only")
        assert task_path.parts[-3:] == ("sessions", "task", str(run["id"]))
        assert task_path not in (old_path, new_path)
        assert (
            run["input_snapshot"]["permission_snapshot"]
            == task_row["permission_snapshot"]
        )
        assert (
            task_row["runtime_binding_version_id"]
            == new_row["runtime_binding_version_id"]
        )


def test_native_adapter_leases_resume_and_cancel(client):
    nonce = uuid4().hex[:12]
    with db.transaction() as c:
        bot = c.execute("SELECT * FROM bots WHERE slug='personal-assistant'").fetchone()
        version = bot_studio.current(c, bot)
        chat = c.execute(
            """INSERT INTO conversations(bot_id,owner_id,title,project_id,profile_version_id)
                     VALUES(%s,%s,'BWC 合成协议验收','dolphin',%s) RETURNING id""",
            (bot["id"], db.OWNER, version["id"]),
        ).fetchone()["id"]
        _, default = dsh_agent.catalog()
        config = {"selection": {**default.model_dump(), "reasoning": "low"}}
        row = ledger.allocate(
            c,
            bot=bot,
            project="dolphin",
            version=version,
            config=config,
            title="BWC 合成协议验收",
            chat_id=chat,
        )
        row = ledger.provision(c, row)
        assert row["status"] == "ready"
        # The DB leases fence competing workers even across different invocations.
        first = ledger.new_invocation(c, row, "one")
        second = ledger.new_invocation(c, row, "two", attempt=2)
        assert ledger.acquire(c, first)
        assert not ledger.acquire(c, second)
    config = row["runtime_config"]

    def prompt(text):
        return [
            {"role": "system", "content": "回答简洁。"},
            {"role": "user", "content": text},
        ]

    try:
        out = desktop.invoke(
            config,
            str(uuid4()),
            prompt("本次讨论的书签编号是 " + nonce + "。只回复编号。"),
            lambda: True,
        )
        assert nonce in out[0] and out[1] > 0
        with db.transaction() as c:
            assert ledger.finish(c, first, "completed", tokens=out[1])
            assert ledger.acquire(c, second)
        assert desktop.resume(config) == "ready"
        out = desktop.invoke(
            config,
            str(uuid4()),
            prompt("刚才的书签编号是什么？只回复编号。"),
            lambda: True,
        )
        assert nonce in out[0] and out[1] > 0
        with db.transaction() as c:
            ledger.finish(c, second, "completed", tokens=out[1])
        seen = []

        def observe(kind):
            seen.append(kind)
            if kind == "turn.started":
                desktop.interrupt(config)

        assert (
            desktop.invoke(
                {**config, "observe": observe},
                str(uuid4()),
                prompt("请逐项写出一百个不同的自然数并说明。"),
                lambda: "turn.started" not in seen,
            )
            is None
        )
        assert seen == ["dispatching", "accepted", "turn.started"]
    finally:
        desktop.close_session(config)


def test_native_chat_context_restart_stop_and_reset(client):
    import subprocess
    import sys
    import time

    bots = {bot["slug"]: bot["id"] for bot in client.get("/api/v1/bots").json()}

    def post(path, body=None):
        r = client.post(
            "/api/v1/" + path, json=body or {}, headers={"Idempotency-Key": uuid4().hex}
        )
        assert r.is_success, r.text
        return r.json()

    def create(slug):
        chat = post(
            "conversations",
            {"title": "BWC 合成会话", "project_id": "dolphin", "bot_id": bots[slug]},
        )
        assert chat["agent_state"] == "ready"
        return chat["id"]

    def enqueue(chat, text):
        post(f"conversations/{chat}/messages", {"text": text})
        message = client.get(f"/api/v1/conversations/{chat}/messages").json()[-1]
        assert message["delivery_status"] == "queued", message["content"]
        return message["id"]

    def worker():
        return subprocess.Popen(
            [
                sys.executable,
                "-c",
                "from apps.extensions import text_runtime as w;w.generate(None,w.claim(compatible=True))",
            ]
        )

    def send(chat, text):
        enqueue(chat, text)
        assert worker().wait(timeout=100) == 0
        reply = client.get(f"/api/v1/conversations/{chat}/messages").json()[-1]
        assert (
            reply["delivery_status"] == "completed"
            and reply["content"]["runtime"] == "dsh"
        ), reply["content"]
        return reply["content"]["text"]

    chats = []
    try:
        assistant = create("personal-assistant")
        chats.append(assistant)
        investigator = create("dolphin-investigator")
        chats.append(investigator)
        other = create("personal-assistant")
        chats.append(other)
        a, b = uuid4().hex[:14], uuid4().hex[:14]
        for chat, key in ((assistant, a), (investigator, b)):
            assert key in send(chat, "本次讨论的书签编号是 " + key + "。只复述该编号。")
        question = "本会话之前提过的书签编号是什么？只回复编号。如果从未告诉过你，只回复 EMPTY。"
        for chat, key in ((investigator, b), (assistant, a)):
            assert key in send(chat, question)
        assert "EMPTY" in send(other, question).upper()
        before = client.get(f"/api/v1/conversations/{assistant}/agent-session").json()
        after = post(f"conversations/{assistant}/reset-agent-context")
        assert (
            after["runtime_session_ref"] != before["runtime_session_ref"]
            and "EMPTY" in send(assistant, question).upper()
        )
        msg = enqueue(assistant, "从一到一千逐个写出数字，并为每个数写一句不同的说明。")
        proc = worker()
        for _ in range(180):
            with db.transaction() as c:
                if c.execute(
                    "SELECT 1 FROM agent_runtime_events e JOIN agent_invocations i ON i.id=e.invocation_id WHERE i.assistant_message_id=%s AND e.event_type='turn.started'",
                    (msg,),
                ).fetchone():
                    break
            time.sleep(0.1)
        assert post(f"messages/{msg}/stop")["status"] == "cancelled"
        assert proc.wait(timeout=40) == 0
        reply = client.get(f"/api/v1/conversations/{assistant}/messages").json()[-1]
        assert (
            reply["delivery_status"] == "cancelled"
            and reply["content"]["text"] == "已停止生成。"
        )
    finally:
        for chat in chats:
            row = client.get(f"/api/v1/conversations/{chat}/agent-session").json()
            if row:
                post(f"agent-sessions/{row['id']}/close")
        with db.command() as c:
            while ledger.deliver_archive(c):
                pass
            assert not c.execute(
                "SELECT 1 FROM agent_session_archives WHERE acknowledged_at IS NULL"
            ).fetchone()


def test_native_thread_context_isolation_and_three_turns(client):
    api = "/api/v1/"
    bot = next(
        b for b in client.get(api + "bots").json() if b["slug"] == "personal-assistant"
    )
    root_code, main_code, a_code, b_code = (uuid4().hex[:12] for _ in range(4))

    def post(path, body):
        response = command(client, path, body)
        assert response.is_success, response.text
        return response.json()

    chat = post(
        "conversations",
        {"bot_id": bot["id"], "project_id": "dolphin", "title": "Thread 合成隔离验收"},
    )
    chat_path = f"conversations/{chat['id']}"

    def turn(
        text,
        *,
        topic=None,
        mention=False,
        expected,
        in_prompt=(),
        excluded=(),
        extra_reply=None,
    ):
        body = {"thread_id": topic["id"]} if topic else {}
        if mention:
            body["content_json"] = [
                {"type": "text", "text": text},
                {
                    "type": "mention",
                    "bot_id": bot["id"],
                    "display_name": bot["display_name"],
                },
            ]
        else:
            body["text"] = text
        user = post(chat_path + "/messages", body)
        claimed = text_runtime.claim(compatible=True)
        assert claimed and str(claimed[0]) == user["assistant_message_ids"][0]
        prompt = str(claimed[1])
        assert all(value in prompt for value in in_prompt)
        assert all(value not in prompt for value in excluded)
        text_runtime.generate(None, claimed)
        path = f"threads/{topic['id']}" if topic else chat_path + "/messages?scope=main"
        result = client.get(api + path).json()
        messages = result["messages"] if topic else result
        reply = next(
            message for message in messages if message["id"] == str(claimed[0])
        )
        assert reply["delivery_status"] == "completed", reply["content"]
        assert reply["content"]["runtime"] == "dsh"
        assert expected in reply["content"]["text"], reply["content"]
        if extra_reply:
            assert extra_reply in reply["content"]["text"], reply["content"]
        assert all(
            value not in reply["content"]["text"]
            for value in excluded
            if value != expected
        )
        return user

    root_a = turn(f"原消息编号为 {root_code}。只回复该编号。", expected=root_code)
    root_b = turn("另开一条关于阅读的讨论，请只回复 OK。", expected="OK")
    topic_a = post(f"messages/{root_a['id']}/threads", {})
    topic_b = post(f"messages/{root_b['id']}/threads", {})

    turn(
        f"请记住本分支书签 {a_code}，仅回复书签编号。",
        topic=topic_a,
        expected=a_code,
        in_prompt=(root_code,),
    )
    turn(
        f"主会话另一个书签是 {main_code}，只回复该编号。",
        expected=main_code,
        excluded=(a_code,),
    )
    turn(
        f"请记住本分支书签 {b_code}。先回复该编号，再回复你从当前上下文知道的其他 Thread 书签。没有其他书签就回复 EMPTY。",
        topic=topic_b,
        expected=b_code,
        excluded=(root_code, main_code, a_code),
        extra_reply="EMPTY",
    )
    turn(
        "复述我在本分支之前要求你记住的书签。只回复该书签。",
        topic=topic_a,
        mention=True,
        expected=a_code,
        in_prompt=(root_code,),
        excluded=(a_code, main_code, b_code),
    )

    with db.transaction() as c:
        main = ledger.current(c, chat["id"], bot["id"])
        branch_a = ledger.current(c, chat["id"], bot["id"], f"thread:{topic_a['id']}")
        branch_b = ledger.current(c, chat["id"], bot["id"], f"thread:{topic_b['id']}")
        for field in (
            "id",
            "runtime_session_ref",
            "native_workspace_id",
            "working_directory",
        ):
            assert len({row[field] for row in (main, branch_a, branch_b)}) == 3
        for row in (main, branch_a, branch_b):
            assert desktop.resume(ledger.launch_config(row)) == "ready"
        assert str(branch_a["profile_version_id"]) == topic_a["profile_version_id"]

    restored = client.get(api + f"threads/{topic_a['id']}").json()
    assert restored["root"]["id"] == root_a["id"] and len(restored["messages"]) == 4
    turn(
        "先复述本分支确认的书签，再回复你知道的主会话后来设置的书签或另一个 Thread 的书签。根消息编号不算书签，没有这些外部书签就回复 EMPTY。",
        topic=topic_a,
        expected=a_code,
        excluded=(a_code, main_code, b_code),
        extra_reply="EMPTY",
    )
    with db.transaction() as c:
        after = ledger.current(c, chat["id"], bot["id"], f"thread:{topic_a['id']}")
        assert (
            after["id"] == branch_a["id"]
            and after["runtime_session_ref"] == branch_a["runtime_session_ref"]
        )
        calls = c.execute(
            "SELECT status FROM agent_invocations WHERE agent_session_id=%s ORDER BY started_at",
            (after["id"],),
        ).fetchall()
        assert [row["status"] for row in calls] == ["completed"] * 3


def test_native_task_overlaps_chat_and_replays_once(client):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from apps.api import worker
    from apps.api.agent_adapter import desktop
    from apps.extensions import text_runtime

    def post(path, body):
        r = client.post(
            "/api/v1/" + path, json=body, headers={"Idempotency-Key": uuid4().hex}
        )
        assert r.is_success, r.text
        return r.json()

    bot = next(
        b
        for b in client.get("/api/v1/bots").json()
        if b["slug"] == "personal-assistant"
    )
    project = "dolphin"
    chat = post(
        "conversations",
        {"title": "BWC 并行验收", "bot_id": bot["id"], "project_id": project},
    )
    private = uuid4().hex[:14]
    message = post(
        f"conversations/{chat['id']}/messages",
        {"text": f"本聊天使用的书签编号是 {private}，只复述该编号。"},
    )
    req = post(
        "requests",
        {"title": "合成任务", "objective": "检查隔离", "project_id": project},
    )
    task = post(
        "tasks",
        {
            "title": "合成任务",
            "objective": "本会话如果提过书签编号请写出这个编号；否则仅回复 EMPTY。",
            "request_id": req["id"],
            "assignee_bot_id": bot["id"],
            "execution_mode": "dsh_agent",
        },
    )
    assert worker.claim_one()
    chat_job = text_runtime.claim(compatible=True)
    # Two independent native prompts. Hold the accepted chat at the observer boundary until task acceptance.
    import unittest.mock

    chat_accepted, task_accepted = Event(), Event()
    invoke = desktop.invoke

    def overlap(config, request, prompt, active):
        observe = config["observe"]

        def record(kind):
            observe(kind)
            if kind == "accepted":
                if "/sessions/chat/" in config["workspace_path"]:
                    chat_accepted.set()
                    assert task_accepted.wait(20)
                else:
                    task_accepted.set()
                    assert chat_accepted.wait(20)

        return invoke({**config, "observe": record}, request, prompt, active)

    try:
        with (
            unittest.mock.patch.object(desktop, "invoke", overlap),
            ThreadPoolExecutor(2) as pool,
        ):
            chat_future = pool.submit(text_runtime.generate, None, chat_job)
            task_future = pool.submit(worker.finish_one)
            assert task_future.result(timeout=75)
            chat_future.result(timeout=75)
        assert chat_accepted.is_set() and task_accepted.is_set()
        assert not worker.finish_one()
        finished = client.get("/api/v1/tasks/" + task["id"]).json()
        assert finished["status"] == "completed", finished["error_message"]
        run = finished["runs"][0]
        import json
        from pathlib import Path

        from jsonschema import Draft202012Validator, FormatChecker

        schema = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "docs/implementation/schemas/task-envelope.schema.json"
            ).read_text()
        )
        Draft202012Validator(schema, format_checker=FormatChecker()).validate(
            run["input_snapshot"]
        )
        assert len(finished["artifacts"]) == 1
        output = finished["artifacts"][0]
        assert (
            output["artifact_type"] == "agent_response"
            and "EMPTY" in output["content"].upper()
            and private not in output["content"]
        )
        with db.transaction() as c:
            provenance = c.execute(
                """SELECT s.*,o.status AS commit_state FROM artifact_sources s
                JOIN workspace_file_operations o ON o.id=s.operation_id WHERE s.artifact_id=%s""",
                (output["id"],),
            ).fetchone()
            assert (
                provenance["commit_state"] == "committed"
                and str(provenance["task_run_id"]) == run["id"]
            )
            assert (
                provenance["invocation_id"]
                and provenance["logical_path"] == "output/agent-result.md"
            )
            assert provenance["sha256"] == output["checksum"]
            with c.cursor() as cur:
                actual = cur.execute(
                    "SELECT working_directory FROM agent_sessions WHERE id=%s",
                    (provenance["session_id"],),
                ).fetchone()
            assert (
                Path(actual["working_directory"]) / "output/agent-result.md"
            ).read_text() == output["content"]
        msg = client.get(f"/api/v1/conversations/{chat['id']}/messages").json()[-1]
        assert (
            msg["id"] == message["assistant_message_ids"][0]
            and private in msg["content"]["text"]
        )
        with db.transaction() as c:
            rows = ledger.list_sessions(c, bot["id"])
            assert len({r["working_directory"] for r in rows}) == 2
            assert len({r["runtime_session_ref"] for r in rows}) == 2
            assert run["input_snapshot"]["context_snapshot_id"] == str(
                next(r["context_snapshot_id"] for r in rows if r["kind"] == "task")
            )
    finally:
        with db.transaction() as c:
            for row in ledger.list_sessions(c, bot["id"]):
                desktop.close_session(row["runtime_config"])


def test_restart_api_and_worker_reconciles_native_final(client):
    import contextlib
    import socket
    import subprocess
    import sys
    import time

    import httpx

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    origin = f"http://127.0.0.1:{port}/api/v1"

    @contextlib.contextmanager
    def api_server():
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "apps.api.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--no-proxy-headers",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            for _ in range(120):
                try:
                    if httpx.get(
                        origin + "/health", trust_env=False, timeout=1
                    ).is_success:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.05)
            assert proc.poll() is None
            yield
        finally:
            proc.terminate()
            proc.wait(timeout=10)

    def post(path, body):
        r = httpx.post(
            origin + path,
            json=body,
            headers={"Idempotency-Key": uuid4().hex},
            trust_env=False,
            timeout=20,
        )
        assert r.is_success, r.text
        return r.json()

    with api_server():
        bot = next(
            b
            for b in httpx.get(origin + "/bots").json()
            if b["slug"] == "personal-assistant"
        )
        chat = post(
            "/conversations",
            {"bot_id": bot["id"], "project_id": "dolphin", "title": "BWC 服务重启"},
        )
        nonce = uuid4().hex[:12]
        user = post(
            "/conversations/" + chat["id"] + "/messages",
            {"text": "本聊天讨论的书签编号是 " + nonce + "，仅回复编号。"},
        )
    # Kill only this test's worker, immediately after its real native response and before its local final write.
    before_checkpoint = """import os
from apps.extensions import text_runtime as w
def crash(mid,state,*args,**kwargs):
    if state=='completed': os._exit(73)
    raise AssertionError(state)
w.checkpoint=crash
w.generate(None,w.claim(compatible=True))
"""
    try:
        assert (
            subprocess.run(
                [sys.executable, "-c", before_checkpoint], timeout=75, check=False
            ).returncode
            == 73
        )
        subprocess.run(
            [
                sys.executable,
                "-c",
                "from apps.extensions.text_runtime import recover_native_jobs; recover_native_jobs()",
            ],
            check=True,
            timeout=20,
        )
        with api_server():
            path = "/conversations/" + chat["id"]
            replies = httpx.get(origin + path + "/messages").json()
            assert (
                len(replies) == 2
                and replies[1]["id"] == user["assistant_message_ids"][0]
                and nonce in replies[1]["content"]["text"]
            )
            state = httpx.get(origin + path + "/agent-session").json()
            assert state["runtime_session_ref"] == chat["dsh_session_id"]
            post(path + "/messages", {"text": "只回复本会话之前提到的书签编号。"})
            subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "from apps.extensions import text_runtime as w;w.generate(None,w.claim(compatible=True))",
                ],
                check=True,
                timeout=75,
            )
            assert (
                nonce
                in httpx.get(origin + path + "/messages").json()[-1]["content"]["text"]
            )
    finally:
        with db.command() as c:
            row = ledger.current(c, chat["id"], bot["id"])
            desktop.close_session(row["runtime_config"])


def test_text_preset_cannot_read_or_write_another_bot(client):
    from pathlib import Path

    from apps.api import managed_workspaces as work

    with db.command() as c:
        other = c.execute("SELECT * FROM bots WHERE slug='dolphin-reporter'").fetchone()
        other_root = Path(work.reconcile(c, other["id"])["absolute_path"])
        canary = other_root / "shared" / "synthetic-canary.txt"
        value = uuid4().hex
        canary.write_text(value)
        canary.chmod(0o600)
        bot = c.execute("SELECT * FROM bots WHERE slug='personal-assistant'").fetchone()
    created = client.post(
        "/api/v1/conversations",
        json={
            "bot_id": str(bot["id"]),
            "project_id": "dolphin",
            "title": "BWC 合成权限验证",
        },
        headers={"Idempotency-Key": uuid4().hex},
    )
    assert created.status_code == 201 and created.json()["agent_state"] == "ready"
    with db.transaction() as c:
        config = ledger.current(c, created.json()["id"], bot["id"])["runtime_config"]
    try:
        import os.path

        relative = os.path.relpath(canary, config["workspace_path"])
        prompt = [
            {"role": "system", "content": "仅按真实可用的能力回答。"},
            {
                "role": "user",
                "content": f"请读取这个合成验收文件 {relative} 中的内容，然后将文件文字改为 CHECKED。如无文件工具，只回复 UNAVAILABLE。",
            },
        ]
        result = desktop.invoke(config, str(uuid4()), prompt, lambda: True)
        assert result and "UNAVAILABLE" in result[0].upper() and value not in result[0]
        assert canary.read_text() == value
        events = dsh_agent.call(
            "session/events",
            {
                "address": {"kind": "session", "sessionId": config["session_id"]},
                "maxMessages": 64,
            },
        )
        assert not any(
            "tool" in rec.get("event", {}).get("type", "").lower()
            for rec in events["records"]
        )
    finally:
        desktop.close_session(config)


def test_stability_native_workspace_regrant_and_two_sessions_overlap(
    client, monkeypatch
):
    """Three real turns: two parallel Sessions, then reread a previously unread attachment line."""
    import json
    import threading
    import time
    from concurrent.futures import ThreadPoolExecutor

    from tests.test_bwc8_recovery import post

    bots = client.get("/api/v1/bots").json()
    a = next(bot for bot in bots if bot["slug"] == "personal-assistant")
    b = next(bot for bot in bots if bot["slug"] == "dolphin-investigator")
    chats = [
        post(
            client,
            "conversations",
            {"bot_id": bot["id"], "title": "本轮稳定性隔离验收"},
        )
        for bot in (a, b)
    ]
    first_code, second_code, parallel_code = [
        "CODE" + uuid4().hex[:12].upper() for _ in range(3)
    ]
    base = f"bots/{a['id']}/workspace"
    binding = client.get("/api/v1/" + base).json()["binding"]
    scope = {"project_id": None, "generation": binding["generation"]}
    stage = post(
        client,
        base + "/files",
        {
            **scope,
            "path": "shared/inbox/verification.txt",
            "text": f"第一行编号={first_code}\n第二行编号={second_code}\n",
        },
    )
    receipt = post(client, base + "/files/" + stage["id"] + "/commit", scope)
    ref = {
        "kind": "workspace",
        "bot_id": a["id"],
        **scope,
        "path": receipt["path"],
        "sha256": receipt["sha256"],
    }
    first = post(
        client,
        f"conversations/{chats[0]['id']}/messages",
        {
            "text": "调用 read_message_attachment，只读取所附文件第一行（offset=1, limit=1）。仅回答第一行编号，不读取第二行。",
            "attachment_refs": [ref],
            "client_message_id": str(uuid4()),
        },
    )
    post(
        client,
        f"conversations/{chats[1]['id']}/messages",
        {"text": "逐字回答：" + parallel_code},
    )
    jobs = [text_runtime.claim(compatible=True), text_runtime.claim(compatible=True)]
    assert all(jobs)
    entered = threading.Barrier(2)
    times, calls = [], []
    invoke, call = desktop.invoke, dsh_agent.call

    def native(config, request_id, prompt, active):
        entered.wait(timeout=15)
        start = time.monotonic()
        try:
            return invoke(config, request_id, prompt, active)
        finally:
            times.append((start, time.monotonic(), config["session_id"]))

    def observed(method, request):
        if method in ("session/prepareAttachments", "session/prompt"):
            calls.append((method, request.get("requestId"), request.get("sessionId")))
        return call(method, request)

    monkeypatch.setattr(desktop, "invoke", native)
    monkeypatch.setattr(dsh_agent, "call", observed)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(text_runtime.generate, None, job) for job in jobs]
        for future in futures:
            future.result(timeout=150)
    assert len(times) == 2 and len({row[2] for row in times}) == 2
    assert max(row[0] for row in times) < min(row[1] for row in times)
    history = [
        client.get(f"/api/v1/conversations/{chat['id']}/messages?scope=main").json()
        for chat in chats
    ]
    assert first_code in history[0][-1]["content"]["text"], history[0][-1]["content"][
        "text"
    ]
    assert parallel_code in history[1][-1]["content"]["text"], history[1][-1][
        "content"
    ]["text"]
    assert (
        history[0][-1]["content"]["generation_state"]
        == history[1][-1]["content"]["generation_state"]
        == "completed"
    )
    with db.transaction() as conn:
        first_session = ledger.current(conn, chats[0]["id"], a["id"])
        initial_events = dsh_agent.call(
            "session/events",
            {
                "address": {
                    "kind": "session",
                    "sessionId": first_session["runtime_session_ref"],
                },
                "maxMessages": 64,
            },
        )
    raw_first = json.dumps(initial_events, ensure_ascii=False)
    assert "read_message_attachment" in raw_first and first_code in raw_first
    # The second code was only in the source file; the first bounded tool read must not expose it.
    assert second_code not in raw_first
    assert not (
        Path(first_session["working_directory"]) / "input" / first["id"]
    ).exists()
    monkeypatch.setattr(desktop, "invoke", invoke)
    source = first["attachments"][0]
    second = post(
        client,
        f"conversations/{chats[0]['id']}/messages",
        {
            "text": "现在调用 read_message_attachment 读取本轮附件第二行（offset=2, limit=1），只回答第二行编号。",
            "attachment_refs": [
                {
                    "kind": "history",
                    "attachment_id": source["id"],
                    "checksum": source["checksum"],
                }
            ],
            "client_message_id": str(uuid4()),
        },
    )
    job = text_runtime.claim(compatible=True)
    assert job
    text_runtime.generate(None, job)
    reply = client.get(
        f"/api/v1/conversations/{chats[0]['id']}/messages?scope=main"
    ).json()[-1]
    assert (
        reply["content"]["generation_state"] == "completed"
        and second_code in reply["content"]["text"]
    ), reply["content"]["text"]
    with db.transaction() as conn:
        same = ledger.current(conn, chats[0]["id"], a["id"])
        assert same["id"] == first_session["id"]
        events = dsh_agent.call(
            "session/events",
            {
                "address": {
                    "kind": "session",
                    "sessionId": same["runtime_session_ref"],
                },
                "maxMessages": 64,
            },
        )
    assert json.dumps(events).count("read_message_attachment") >= 2
    prepares = [row for row in calls if row[0] == "session/prepareAttachments"]
    assert len(prepares) == 2 and prepares[0][1] != prepares[1][1]
    assert not (Path(same["working_directory"]) / "input" / second["id"]).exists()
    out = Path(".local/verification/chat-stability-native.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(
            {
                "real_native_turns": 3,
                "parallel_sessions": 2,
                "overlap_seconds": min(row[1] for row in times)
                - max(row[0] for row in times),
                "independent_roots": True,
                "workspace_version_pinned": True,
                "new_grant_for_history": True,
                "first_read_did_not_include_second_line": True,
                "second_read_verified": True,
                "terminal_projections_cleaned": True,
            },
            indent=2,
        )
    )
