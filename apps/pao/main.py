"""Local-only PAO service. The UI and API share an origin in production."""

import asyncio
import os
import sqlite3
import sys
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import adapters, bots, chat, dispatch, platform, resources, store, worker


async def _shutdown(child):
    if child.returncode is None:
        with suppress(ProcessLookupError):
            child.terminate()
    try:
        await asyncio.wait_for(child.wait(), timeout=5)
    except TimeoutError:
        with suppress(ProcessLookupError):
            child.kill()
        await child.wait()


async def supervise():
    """Retry worker startup without abandoning accepted commands or replaying prompts."""
    failures = 0
    while True:
        if not store.initialized():
            await asyncio.sleep(0.25)
            continue
        child = None
        started = asyncio.get_running_loop().time()
        try:
            child = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "apps.pao.worker",
                "--supervised",
                str(os.getpid()),
                str(store.root()),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            while (
                await asyncio.wait_for(child.stdout.readline(), timeout=15)
                == b"ready\n"
            ):
                if asyncio.get_running_loop().time() - started >= 5:
                    failures = 0
                app.state.worker_issue = ""
        except (OSError, TimeoutError, ValueError):
            # Do not expose child output, local paths or native requests in logs.
            pass
        finally:
            if child is not None:
                await _shutdown(child)
        failures = min(failures + 1, 5)
        if failures >= 2:
            app.state.worker_issue = "执行进程暂不可用，正在重启。恢复后请手动发送"
            with suppress(OSError, sqlite3.Error, HTTPException):
                await asyncio.to_thread(worker.unavailable)
        await asyncio.sleep(0.25 * 2 ** (failures - 1))


@asynccontextmanager
async def lifespan(app):
    app.state.worker_issue = ""
    store.open_existing()
    if store.initialized():
        with store.db(True) as c:
            c.execute("UPDATE operations SET state='unknown' WHERE state='running'")
        resources.collect()
    task = asyncio.create_task(supervise())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        store.close()


app = FastAPI(
    title="PAO 2.0 · 本机聊天工作站",
    version="2.0.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    description="回环地址同源访问。所有写入需携带 X-PAO: 2。先确认空目录，再进行持久化操作。",
)
app.state.worker_issue = ""
for module in (bots, chat, dispatch, resources, platform):
    app.include_router(module.router, prefix="/api")


@app.middleware("http")
async def local_only(request: Request, call_next):
    host = request.headers.get("host", "")
    origin = request.headers.get("origin", "")
    if (
        host.split(":")[0] not in ("localhost", "127.0.0.1", "testserver")
        or (origin and origin != "http://" + host)
        or request.headers.get("sec-fetch-site") == "cross-site"
        or (request.method != "GET" and request.headers.get("X-PAO") != "2")
    ):
        return JSONResponse({"detail": "仅允许本机同源应用访问"}, 403)
    if app.state.worker_issue and request.url.path in ("/api/preview", "/api/send"):
        return JSONResponse({"detail": app.state.worker_issue}, 503)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    if not request.url.path.startswith("/api/"):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
        )
    return response


@app.exception_handler(RequestValidationError)
async def invalid_command(request, exc):
    # The default 422 response repeats the invalid request body, including private fields.
    return JSONResponse({"detail": "输入格式有误，请检查必填项目与长度"}, 422)


@app.exception_handler(OSError)
@app.exception_handler(sqlite3.Error)
async def storage_error(request, exc):
    return JSONResponse(
        {"detail": "本机存储不可用或忙碌，请检查原目录、文件权限和剩余空间"}, 503
    )


@app.get("/api/state")
def state():
    agents = discover()
    if not store.initialized():
        return {
            "initialized": False,
            "bots": [],
            "agents": agents,
            "skills": [],
            "conversations": [],
            "last": "",
            "installation": "",
            "cursor": 0,
            "settings": store.defaults(store.default_root()),
        }
    with store.db() as c:
        org = bots.one(c, "SELECT * FROM installation")
        return {
            "initialized": True,
            "agents": agents,
            "bots": [
                bots.bot(c, r)
                for r in c.execute("SELECT * FROM bots ORDER BY position")
            ],
            "skills": resources.skills(c),
            "conversations": chat.conversations(c),
            "settings": store.settings(c),
            "last": org["last"],
            "installation": org["id"],
            "cursor": c.execute("SELECT coalesce(max(seq),0) FROM events").fetchone()[
                0
            ],
        }


@app.post("/api/discover")
def discover():
    agents = adapters.discover()
    if app.state.worker_issue:
        return [
            entry | {"available": False, "detail": app.state.worker_issue}
            for entry in agents
        ]
    return agents


@app.get("/api/events")
def events(after: int = 0):
    with store.db() as c:
        return [
            dict(r)
            for r in c.execute(
                """SELECT e.seq,e.run_id,e.kind,r.conversation_id,r.root_id FROM events e
            JOIN runs r ON r.id=e.run_id WHERE e.seq>? ORDER BY e.seq LIMIT 200""",
                (after,),
            )
        ]


dist = Path(__file__).resolve().parents[1] / "web" / "dist"
if (dist / "index.html").is_file():
    app.mount("/", StaticFiles(directory=dist, html=True))
