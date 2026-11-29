"""Bounded chat/sandbox execution; each job owns its database transactions."""

import logging
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import psycopg

from apps.api import agent_sessions, chat_images, db
from apps.api.main import initialize
from apps.extensions import sandbox
from apps.extensions.text_runtime import claim, generate, recover_native_jobs

LOG = logging.getLogger(__name__)


def heartbeat(stopped):
    while not stopped.is_set():
        try:
            with db.transaction() as conn:
                conn.execute("""INSERT INTO worker_liveness(name,last_seen) VALUES('chat-worker',now())
                             ON CONFLICT(name) DO UPDATE SET last_seen=excluded.last_seen""")
        except psycopg.Error:
            LOG.exception("Chat Worker heartbeat failed")
        stopped.wait(5)


def dispatch(pool, prefer_trial):
    # Alternate the first eligible lane at each vacancy; a backlog cannot monopolize future vacancies.
    for trial in (prefer_trial, not prefer_trial):
        job = sandbox.claim(local=False) if trial else claim(compatible=True)
        if job:
            return pool.submit(sandbox.run if trial else generate, None, job), not trial
    return None, prefer_trial


def main():
    concurrency = int(os.environ.get("PAO_CHAT_CONCURRENCY", "4"))
    if not 1 <= concurrency <= agent_sessions.MAX_OWNER_RUNNING:
        sys.exit(
            f"PAO_CHAT_CONCURRENCY must be between 1 and {agent_sessions.MAX_OWNER_RUNNING}"
        )
    initialize()
    with psycopg.connect(db.dsn(), autocommit=True) as lock:
        if not lock.execute("SELECT pg_try_advisory_lock(71314)").fetchone()[0]:
            sys.exit("DSH 对话 Worker 已在运行")
        recover_native_jobs()
        lock.execute("""UPDATE profile_sandbox_tests SET status='failed',completed_at=now(),result='Worker 已退出，原生结果待核验'
                     WHERE status='running' AND runtime_snapshot->>'runtime_adapter_id'='dsh'""")
        stopped = threading.Event()
        pulse = threading.Thread(target=heartbeat, args=(stopped,), daemon=True)
        pulse.start()
        cleaned, synchronized = 0, 0
        pending = set()
        prefer_trial = False
        print(f"DSH 对话 Worker 已就绪，并发 {concurrency}", flush=True)
        try:
            with ThreadPoolExecutor(
                max_workers=concurrency, thread_name_prefix="pao-chat"
            ) as pool:
                while True:
                    for future in list(pending):
                        if future.done():
                            pending.remove(future)
                            try:
                                future.result()
                            except Exception:
                                # A failed execution keeps its original invocation/lease for reconciliation.
                                LOG.exception(
                                    "Chat execution failed; original request retained"
                                )
                    if time.monotonic() - cleaned > 20:
                        chat_images.cleanup()
                        cleaned = time.monotonic()
                    if time.monotonic() - synchronized > 2:
                        with db.command() as conn:
                            agent_sessions.sync_chat_permission(conn)
                        synchronized = time.monotonic()
                    while len(pending) < concurrency:
                        future, prefer_trial = dispatch(pool, prefer_trial)
                        if not future:
                            break
                        pending.add(future)
                    time.sleep(0.1 if pending else 0.5)
        finally:
            stopped.set()
            pulse.join(timeout=2)


if __name__ == "__main__":
    main()
