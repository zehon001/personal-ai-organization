"""Opt-in real desktop inference against synthetic inputs and an isolated organization schema."""

import os
from uuid import uuid4

import pytest

from apps.api import agent_sessions as ledger
from apps.api import bot_studio, db, dsh_agent
from apps.api.agent_adapter import desktop

pytestmark = pytest.mark.skipif(
    os.environ.get("PAO_BWC_LIVE") != "1", reason="requires real desktop DSH"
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
