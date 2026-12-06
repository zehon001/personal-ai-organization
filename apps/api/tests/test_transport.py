"""TCP SSE reconnect and separate worker process recovery against the isolated test schema."""

import json
import socket
import subprocess
import sys
import time
from contextlib import contextmanager

import httpx

from apps.api import db, worker
from apps.api.tests.test_core import create_task, seeded_chat
from tests.test_a1_runtime_bindings import base, choices, get, payload, save
from tests.test_a2_agent_execution import controlled_instance

pytest_plugins = ["apps.api.tests.test_core"]


@contextmanager
def process(args, **options):
    proc = subprocess.Popen(
        [sys.executable, "-m", *args],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        **options,
    )
    try:
        yield proc
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3)


def next_event(client, path, last=None):
    with client.stream(
        "GET", path, headers={"Last-Event-ID": str(last)} if last is not None else {}
    ) as stream:
        assert stream.status_code == 200
        event = {}
        for line in stream.iter_lines():
            if line.startswith("id: "):
                event["cursor"] = int(line[4:])
            elif line.startswith("data: "):
                event["data"] = json.loads(line[6:])
            elif not line and event:
                return event
    raise AssertionError("未收到 SSE 事件")


def test_tcp_sse_resume_and_worker_process_restart(api, monkeypatch):
    monkeypatch.setenv("PAO_ENABLE_TURN_BASED", "1")
    chat = seeded_chat(api, slug="personal-assistant")
    bot = {"id": chat["bot_id"]}
    instance = controlled_instance(api)
    binding = save(api, base(bot), payload(instance["id"], "进程重启验收"))
    preferences = get(api, base(bot))["preferences"]
    for purpose in ("chat", "task"):
        updated = choices(
            api,
            bot,
            binding["id"],
            revision=preferences[purpose]["revision"],
            purpose=purpose,
        )
        assert updated.is_success, updated.text
    task = create_task(api, chat)
    # First worker exits after committing a session, before dispatch/output persistence.
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from apps.api.worker import claim_one; assert claim_one()",
        ],
        check=False,
        timeout=8,
    )
    assert result.returncode == 0
    running = get(api, "tasks/" + task["id"])
    assert running["status"] == "running" and not running["artifacts"]
    (initial_run,) = running["runs"]
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        address = "http://127.0.0.1:" + str(listener.getsockname()[1]) + "/api/v1/"
        listener.listen()
        with (
            process(
                [
                    "uvicorn",
                    "apps.api.main:app",
                    "--fd",
                    str(listener.fileno()),
                    "--no-proxy-headers",
                ],
                pass_fds=(listener.fileno(),),
            ),
            httpx.Client(base_url=address, timeout=3, trust_env=False) as client,
        ):
            limit = time.monotonic() + 8
            while True:
                try:
                    if client.get("health").status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                assert time.monotonic() < limit
                time.sleep(0.05)
            path = "conversations/" + chat["id"] + "/stream"
            first = next_event(client, path)
            second = next_event(client, path, first["cursor"])
            assert (
                second["cursor"] > first["cursor"]
                and second["data"]["event_id"] != first["data"]["event_id"]
            )
            with process(["apps.api.worker"]):
                limit = time.monotonic() + 8
                while True:
                    detail = client.get("tasks/" + task["id"]).json()
                    if detail["status"] == "completed":
                        break
                    assert detail["status"] == "running", detail
                    assert time.monotonic() < limit, detail
                    time.sleep(0.05)
                assert len(detail["artifacts"]) == 1 and len(detail["runs"]) == 1
                assert detail["runs"][0]["id"] == initial_run["id"]
                assert detail["runs"][0]["runtime_source"] == "turn-based"


def test_outbox_retry_dead_letter_and_replay(api):
    seeded_chat(api)
    with db.transaction() as c:
        pending = c.execute("SELECT count(*) AS n FROM event_outbox").fetchone()["n"]
        assert pending > 0
        c.execute("""CREATE FUNCTION fail_consumer() RETURNS trigger LANGUAGE plpgsql AS $$
                     BEGIN RAISE EXCEPTION 'test consumer failure'; END; $$""")
        c.execute(
            "CREATE TRIGGER test_consumer_failure BEFORE INSERT ON activities FOR EACH ROW EXECUTE FUNCTION fail_consumer()"
        )
    for _ in range(5):
        assert worker.deliver_events() == pending
        with db.transaction() as c:
            c.execute("UPDATE event_outbox SET available_at=now()")
    assert worker.deliver_events() == 0
    assert api.get("/api/v1/health").json()["dead_letters"] == pending
    with db.transaction() as c:
        c.execute("DROP TRIGGER test_consumer_failure ON activities")
        c.execute("UPDATE event_outbox SET dead_letter=false,available_at=now()")
    assert worker.deliver_events() == pending
    with db.transaction() as c:
        c.execute("UPDATE event_outbox SET delivered_at=NULL,available_at=now()")
    assert worker.deliver_events() == pending
    with db.transaction() as c:
        assert (
            c.execute("SELECT count(*) AS n FROM activities").fetchone()["n"] == pending
        )
