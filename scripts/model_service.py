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
from apps.extensions import sandbox, text_runtime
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


def dispatch(pool, prefer_trial, pending=None):
    # Alternate the first eligible lane at each vacancy; a backlog cannot monopolize future vacancies.
    for trial in (prefer_trial, not prefer_trial):
        identity = {"kind": "sandbox" if trial else "chat"}
        job = (
            sandbox.claim(local=False)
            if trial
            else claim(compatible=True, identity=identity)
        )
        if job:
            if trial:
                identity["id"] = job["id"]
            future = (
                pool.submit(sandbox.run, None, job)
                if trial
                else pool.submit(generate, None, job, identity=identity)
            )
            if pending is not None:
                pending[future] = identity
            return future, not trial
    return None, prefer_trial


def collect_finished(pending, recovering):
    for future, identity in list(pending.items()):
        if future.done():
            try:
                future.result()
            except Exception:
                recovering.append(identity)
                LOG.exception(
                    "Execution failed; reconciling original request | identity=%s",
                    identity,
                )
            del pending[future]


def recover_failed(recovering):
    for identity in list(recovering):
        try:
            recover = (
                sandbox.recover_execution
                if identity["kind"] == "sandbox"
                else text_runtime.recover_execution
            )
            if recover(identity):
                recovering.remove(identity)
        except Exception:
            # Keep responsibility across database outages; other futures continue independently.
            LOG.exception("Original request recovery deferred | identity=%s", identity)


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
        recovering = recover_native_jobs() + sandbox.recover_native_jobs()
        stopped = threading.Event()
        pulse = threading.Thread(target=heartbeat, args=(stopped,), daemon=True)
        pulse.start()
        cleaned, synchronized, recovered = 0, 0, 0
        pending = {}
        prefer_trial = False
        print(f"DSH 对话 Worker 已就绪，并发 {concurrency}", flush=True)
        try:
            with ThreadPoolExecutor(
                max_workers=concurrency, thread_name_prefix="pao-chat"
            ) as pool:
                while True:
                    collect_finished(pending, recovering)
                    if time.monotonic() - recovered > 2:
                        recover_failed(recovering)
                        recovered = time.monotonic()
                    try:
                        if time.monotonic() - cleaned > 20:
                            chat_images.cleanup()
                            cleaned = time.monotonic()
                        while len(pending) < concurrency:
                            future, prefer_trial = dispatch(pool, prefer_trial, pending)
                            if not future:
                                break
                        if time.monotonic() - synchronized > 2:
                            with db.command() as conn:
                                agent_sessions.sync_chat_permission(conn)
                            synchronized = time.monotonic()
                    except psycopg.Error:
                        LOG.exception("Worker database access deferred")
                    time.sleep(0.1 if pending else 0.5)
        finally:
            stopped.set()
            pulse.join(timeout=2)


if __name__ == "__main__":
    main()
