"""Consume PAO chat and sandbox jobs using the desktop DSH default."""

import sys
import time

import psycopg

from apps.api import agent_sessions, chat_images, db
from apps.api.main import initialize
from apps.extensions import sandbox
from apps.extensions.text_runtime import claim, generate, recover_native_jobs


def main():
    initialize()
    with psycopg.connect(db.dsn(), autocommit=True) as lock:
        if not lock.execute("SELECT pg_try_advisory_lock(71314)").fetchone()[0]:
            sys.exit("DSH 对话 Worker 已在运行")
        recover_native_jobs()
        lock.execute("""UPDATE profile_sandbox_tests SET status='failed',completed_at=now(),result='Worker 已退出，原生结果待核验'
                     WHERE status='running' AND runtime_snapshot->>'runtime_adapter_id'='dsh'""")
        cleaned = 0
        print("DSH 对话 Worker 已就绪", flush=True)
        while True:
            if time.monotonic() - cleaned > 20:
                lock.execute("""INSERT INTO worker_liveness(name,last_seen) VALUES('chat-worker',now())
                             ON CONFLICT(name) DO UPDATE SET last_seen=excluded.last_seen""")
                chat_images.cleanup()
                cleaned = time.monotonic()
            with db.command() as conn:
                synchronized = agent_sessions.sync_chat_permission(conn)
            trial = sandbox.run_one(None, local=False)
            job = claim(compatible=True)
            if job:
                generate(None, job)
            elif not (trial or synchronized):
                time.sleep(1)


if __name__ == "__main__":
    main()
