"""Playwright's real DSH stack, with an isolated database and disposable workspaces."""

import os
import signal
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from apps.api import db, dsh_agent, workspace_domain
from tests.fixtures.desktop_workspaces import temporary_registrations


def serve(role, root, port):
    workspace_domain.LEGACY_STUDIO_ROOT = root / "studio"
    mode = os.environ.get("PAO_E2E_A2_MODE")
    if mode == "turn" or role == "offline":
        dsh_agent.SOCKET = root / "unavailable.sock"
    if role == "task":
        from apps.api.worker import main

        return main()
    if role == "chat":
        from scripts.model_service import main

        return main()
    import uvicorn
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    from apps.api.main import app

    dist = Path("apps/web/dist").resolve(strict=True)

    if mode and role == "api":

        @app.post("/_test/restart-chat-worker", include_in_schema=False)
        def restart_chat_worker():
            from fastapi import HTTPException

            pid_file = root / "chat-worker.pid"
            before = pid_file.read_text()
            (root / "restart-chat-worker").touch()
            for _ in range(120):
                if pid_file.read_text() != before:
                    return {"restarted": True}
                Event().wait(0.1)
            raise HTTPException(504, "Chat Worker 未重启")

    @app.get("/bots/{bot_id}/studio", include_in_schema=False)
    def studio(bot_id: str):
        return FileResponse(dist / "index.html")

    app.mount("/", StaticFiles(directory=dist, html=True), name="console")
    uvicorn.run(app, host="127.0.0.1", port=port, proxy_headers=False, access_log=False)


def run(port):
    stopped = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stopped.set())
    params = conninfo_to_dict(db.dsn())
    host = params.get("host", "")
    if host not in ("", "localhost", "127.0.0.1", "::1") and not host.startswith("/"):
        raise ValueError("真实浏览器测试只使用本机开发数据库")
    name = "pao_bwc_browser_" + uuid4().hex
    with TemporaryDirectory(prefix="pao-bwc-browser-") as tmp:
        root = Path(tmp).resolve()
        mode = os.environ.get("PAO_E2E_A2_MODE")
        with (
            nullcontext() if mode == "turn" else temporary_registrations(root),
            psycopg.connect(
                **{**params, "dbname": "postgres"}, autocommit=True
            ) as admin,
        ):
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
            children = {}
            try:
                env = {
                    **os.environ,
                    "PAO_DATABASE_URL": make_conninfo(**{**params, "dbname": name}),
                    "PAO_WORKSPACE_ROOT": str(root / "managed"),
                }
                env.pop("PAO_TEST_DSH_TOKEN", None)
                if mode:
                    env["PAO_ENABLE_TURN_BASED"] = "1"

                subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "scripts.migrations.initialize_before_empty",
                    ],
                    env=env,
                    check=True,
                )

                if os.environ.get("PAO_E2E_A4") == "1":
                    subprocess.run(
                        [
                            sys.executable,
                            "-m",
                            "tests.fixtures.a4_console_data",
                            str(root),
                        ],
                        env=env,
                        check=True,
                    )

                def start(role):
                    children[role] = subprocess.Popen(
                        [
                            sys.executable,
                            "-m",
                            "tests.fixtures.live_console",
                            role,
                            str(root),
                            str(port + (role == "offline")),
                        ],
                        env=env,
                    )
                    if mode and role == "chat":
                        (root / "chat-worker.pid").write_text(str(children[role].pid))

                for role in ("task", "chat", "offline", "api"):
                    start(role)
                while not stopped.wait(0.25):
                    restart = root / "restart-chat-worker"
                    if mode and restart.exists():
                        restart.unlink()
                        children["chat"].terminate()
                        children["chat"].wait(timeout=8)
                        start("chat")
                    if any(proc.poll() is not None for proc in children.values()):
                        raise RuntimeError("隔离测试服务提前退出")
            finally:
                for proc in children.values():
                    if proc.poll() is None:
                        proc.terminate()
                for proc in children.values():
                    try:
                        proc.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


if __name__ == "__main__":
    if len(sys.argv) == 2:
        run(int(sys.argv[1]))
    else:
        serve(sys.argv[1], Path(sys.argv[2]), int(sys.argv[3]))
