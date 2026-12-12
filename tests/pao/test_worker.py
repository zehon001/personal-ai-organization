"""Exercise worker ownership and recovery without any connection to a real host."""

import asyncio
import os
import select
import subprocess
import sys
import time
from contextlib import contextmanager

import pytest
from fastapi import HTTPException

from apps.pao import adapters, chat, dispatch, main, store, worker

from .test_dispatch import Controlled, connections, mainline, send


@pytest.fixture
def fake(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    monkeypatch.setenv("PAO_LOCATOR", str(root / "locator"))
    monkeypatch.setenv("PAO_DEFAULT_ROOT", str(root / "data"))
    monkeypatch.setenv("PAO_TEST_DATA_ROOT", str(root / "data"))
    monkeypatch.setenv("PAO_TEST_WORKSPACE_ROOT", str(root / "data" / "workspaces"))
    host = Controlled()
    monkeypatch.setattr(adapters, "discover", connections)
    monkeypatch.setattr(adapters, "run", host.run)
    monkeypatch.setattr(adapters, "verify", host.verify)
    previous = main.app.state.worker_issue
    main.app.state.worker_issue = ""
    try:
        store.initialize(str(store.default_root()))
        yield host
    finally:
        main.app.state.worker_issue = previous
        store.close()


def test_isolated_worker_keeps_sqlite_available_and_excludes_duplicate(fake, tmp_path):
    # Only a pre-cancelled job exists. The child's HOME has no host configuration.
    scope = mainline()
    job = send(scope, "取消")["id"]
    dispatch.control(job, "stop")
    env = {
        "HOME": str(tmp_path.resolve()),
        "PATH": "/usr/bin:/bin",
        "PAO_LOCATOR": str(store.locator()),
        "PAO_DEFAULT_ROOT": str(store.root()),
    }
    cmd = [
        sys.executable,
        "-m",
        "apps.pao.worker",
        "--supervised",
        str(os.getpid()),
        str(store.root()),
    ]
    with subprocess.Popen(
        cmd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as proc:
        try:
            assert select.select([proc.stdout], [], [], 8)[0]
            assert proc.stdout.readline() == b"ready\n"
            duplicate = subprocess.run(
                cmd, check=False, env=env, capture_output=True, timeout=6
            )
            assert duplicate.returncode != 0
            assert "已有执行进程" in duplicate.stderr.decode()
            with store.db(True) as conn:
                assert conn.execute("PRAGMA quick_check").fetchone()[0] == "ok"
            deadline = time.monotonic() + 3
            while (
                chat.detail(job)["state"] != "stopped" and time.monotonic() < deadline
            ):
                time.sleep(0.02)
            assert chat.detail(job)["state"] == "stopped"
            assert proc.poll() is None
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
    assert proc.returncode == 0
    with worker.exclusive():
        assert (store.root() / ".worker.lock").is_file()


def test_idle_claim_never_takes_writer_lock(fake, monkeypatch):
    requested = []

    @contextmanager
    def checked_db(write=False):
        requested.append(write)
        with store.db(write) as conn:
            yield conn

    monkeypatch.setattr(worker, "db", checked_db)
    assert worker.claim() is None
    assert requested == [False]


def test_inactive_worker_releases_unclaimed_and_does_not_drop_claims(fake):
    scope = mainline()
    job = send(scope, "未发送")["id"]
    worker.unavailable()
    assert chat.detail(job)["state"] == "undelivered"
    cancelled = send(scope, "等候时取消")["id"]
    dispatch.control(cancelled, "stop")
    worker.unavailable()
    assert chat.detail(cancelled)["state"] == "stopped"
    active = send(scope, "有独占锁")["id"]
    with worker.exclusive():
        row = worker.claim()
        worker.unavailable()
        assert chat.detail(active)["state"] == "running"
        worker.execute(row)
    assert chat.detail(active)["state"] == "done"
    assert len(fake.sent) == 1


def test_restarts_do_not_disclose_launch_errors_or_stop_at_four(fake, monkeypatch):
    job = send(mainline(), "启动异常")["id"]
    original_sleep = asyncio.sleep
    attempts = []

    async def run():
        async def launch(*args, **kwargs):
            attempts.append(args)
            if len(attempts) == 5:
                raise asyncio.CancelledError
            raise OSError("private details")

        async def no_delay(_delay):
            await original_sleep(0)

        monkeypatch.setattr(main.asyncio, "create_subprocess_exec", launch)
        monkeypatch.setattr(main.asyncio, "sleep", no_delay)
        with pytest.raises(asyncio.CancelledError):
            await main.supervise()

    asyncio.run(run())
    assert len(attempts) == 5
    assert not any(a["available"] for a in main.discover())
    result = chat.detail(job)
    assert result["state"] == "undelivered" and not result["written"]
    assert "private details" not in str(result)
    assert not fake.sent


def test_restart_fences_old_receipts_and_resumes_only_verification(fake, monkeypatch):
    scope = mainline()
    job = send(scope, "查证")["id"]
    fake.execute("unknown")
    dispatch.control(job, "verify")
    old = worker.claim()
    assert old["state"] == "verifying"
    worker.reclaim()
    assert chat.detail(job)["state"] == "verifying"
    current = worker.claim(sending=False)
    assert current["epoch"] > old["epoch"]
    with pytest.raises(HTTPException):
        worker.record(job, old["epoch"], {"kind": "accepted", "turn": "late"})
    monkeypatch.setattr(
        adapters,
        "discover",
        lambda: pytest.fail("verification must use the original receipt"),
    )
    worker.execute(current)
    assert chat.detail(job)["state"] == "done"
    assert len(fake.sent) == len(fake.checked) == 1
    with pytest.raises(HTTPException):
        worker.record(job, current["epoch"], {"kind": "unknown", "text": "late"})
    assert chat.detail(job)["state"] == "done"


@pytest.mark.parametrize("attachment", [False, True])
def test_crash_before_prompt_protects_disclosed_attachments(fake, attachment):
    job = send(mainline(), "进程中断")["id"]
    row = worker.claim()
    if attachment:
        worker.record(
            job, row["epoch"], {"kind": "attachment", "text": "已开始提交附件"}
        )
    worker.reclaim()
    assert chat.detail(job)["state"] == ("unknown" if attachment else "undelivered")
    assert worker.claim() is None and not fake.sent


def test_failure_during_preflight_is_bounded_and_next_job_can_run(fake, monkeypatch):
    scope = mainline()
    first = send(scope, "失败")["id"]
    with monkeypatch.context() as patch:

        def fail():
            raise RuntimeError("private details")

        patch.setattr(adapters, "discover", fail)
        failed = fake.execute()
    assert failed["state"] == "undelivered" and "private details" not in str(
        chat.detail(first)
    )
    assert "能力" in failed["activity"] and not fake.sent
    send(scope, "正常")
    assert fake.execute()["state"] == "done" and len(fake.sent) == 1


def test_no_lease_to_dispatch_after_stop(fake):
    job = send(mainline(), "撤销")["id"]
    row = worker.claim()
    dispatch.control(job, "stop")
    with pytest.raises(HTTPException):
        worker.record(job, row["epoch"], {"kind": "written"})
    worker.execute(row)
    assert chat.detail(job)["state"] == "stopped" and not fake.sent


def test_worker_lock_rejects_symlink(fake, tmp_path):
    target = tmp_path / "foreign"
    target.write_bytes(b"unchanged")
    (store.root() / ".worker.lock").symlink_to(target)
    with pytest.raises(OSError), worker.exclusive():
        pytest.fail("foreign lock was followed")
    assert target.read_bytes() == b"unchanged"


def test_real_supervisor_stays_ready_replaces_dead_worker_and_reaps_it(
    fake, tmp_path, monkeypatch
):
    spawn = asyncio.create_subprocess_exec
    children = []

    async def launch(*args, **kwargs):
        child = await spawn(
            *args,
            env={
                "HOME": str(tmp_path.resolve()),
                "PATH": "/usr/bin:/bin",
                "PAO_LOCATOR": str(store.locator()),
                "PAO_DEFAULT_ROOT": str(store.root()),
            },
            **kwargs,
        )
        children.append(child)
        return child

    async def wait_ready(task, count):
        async with asyncio.timeout(8):
            while main.app.state.worker_issue or len(children) < count:
                if task.done():
                    await task
                    pytest.fail("supervisor exited")
                await asyncio.sleep(0.02)

    async def run():
        main.app.state.worker_issue = "starting"
        task = asyncio.create_task(main.supervise())
        try:
            await wait_ready(task, 1)
            await asyncio.sleep(5.2)
            assert (
                not task.done()
                and len(children) == 1
                and children[0].returncode is None
            )
            assert not main.app.state.worker_issue
            main.app.state.worker_issue = "replacing"
            children[0].kill()
            await wait_ready(task, 2)
            assert children[0].returncode is not None and children[1].returncode is None
            assert not main.app.state.worker_issue
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        assert all(p.returncode is not None for p in children)
        with worker.exclusive():
            pass

    monkeypatch.setattr(main.asyncio, "create_subprocess_exec", launch)
    asyncio.run(run())
