"""A single supervised worker process with concurrent, independently fenced scopes."""

import fcntl
import json
import os
import signal
import stat
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

from fastapi import HTTPException

from . import adapters, resources, store
from .bots import one
from .chat import BUSY
from .dispatch import connection
from .resources import instructions
from .store import db, encode, require

FINISHED = {"done", "failed", "stopped", "undelivered", "unknown"}
exit_requested = threading.Event()


@contextmanager
def exclusive():
    # Never flock the SQLite file: macOS database locks conflict with flock.
    path = store.root() / ".worker.lock"
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        require(
            stat.S_ISREG(info.st_mode)
            and info.st_uid == os.getuid()
            and info.st_nlink == 1
            and not info.st_mode & 0o077,
            "执行锁不是当前用户独占的普通文件",
        )
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(os.path.samestat(info, path.lstat()), "执行锁已变化")
        yield
    finally:
        os.close(fd)


def _exposed(c, row):
    return (
        row["written"]
        or row["accepted"]
        or c.execute(
            "SELECT 1 FROM events WHERE run_id=? AND kind='attachment' LIMIT 1",
            (row["id"],),
        ).fetchone()
    )


def _release(c, row, state, text):
    c.execute(
        "UPDATE runs SET state=?,activity=?,epoch=epoch+1,stop=0 WHERE id=?",
        (state, text, row["id"]),
    )
    c.execute(
        "INSERT INTO events(run_id,kind,text,created) VALUES(?,?,?,?)",
        (row["id"], state, text, time.time()),
    )


def reclaim():
    """Only the worker holding the process lock can invalidate previous claims."""
    with db(True) as c:
        rows = c.execute(f"""SELECT id,state,written,accepted,stop FROM runs
            WHERE {BUSY} AND state IN ('running','checking')""").fetchall()
        for row in rows:
            if row["state"] == "checking":
                # Read-only host checks can resume. Never enqueue the prompt again.
                _release(c, row, "verifying", "继续核验原请求")
            elif _exposed(c, row):
                _release(c, row, "unknown", "执行进程中断，请核验原请求")
            elif row["stop"]:
                _release(c, row, "stopped", "派发前已取消")
            else:
                _release(c, row, "undelivered", "执行进程在派发前中断，可手动重试")


def unavailable():
    """Fail only unclaimed work on repeated supervisor errors. Keep receipts intact."""
    try:
        with exclusive():
            reclaim()
    except (OSError, HTTPException):
        # An unrelated holder must keep its claims. Only settle unclaimed rows.
        pass
    with db(True) as c:
        rows = c.execute(f"""SELECT id,state,stop FROM runs WHERE {BUSY}
            AND state IN ('queued','verifying')""").fetchall()
        for row in rows:
            if row["state"] == "verifying":
                _release(c, row, "unknown", "执行进程暂不可用，恢复后请重新核验")
            elif row["stop"]:
                _release(c, row, "stopped", "派发前已取消")
            else:
                _release(
                    c,
                    row,
                    "undelivered",
                    "执行进程暂不可用，本次未派发。恢复后可手动重试",
                )


def claim(*, sending=True, verifying=True):
    # Poll only the partial index for live scopes. Acquire a writer only if work
    # was observed, then recheck its ownership and cancellation under the lock.
    where = f"""{BUSY} AND ((state='queued' AND (? OR stop=1))
             OR (state='verifying' AND ?))"""
    with db() as c:
        found = c.execute(
            f"SELECT id FROM runs WHERE {where} ORDER BY started LIMIT 1",
            (sending, verifying),
        ).fetchone()
    if not found:
        return None
    with db(True) as c:
        row = c.execute(
            f"SELECT * FROM runs WHERE id=? AND {where}",
            (found["id"], sending, verifying),
        ).fetchone()
        if not row:
            return None
        new = "running" if row["state"] == "queued" else "checking"
        activity = "正在连接" if new == "running" else "正在核验"
        c.execute(
            "UPDATE runs SET state=?,epoch=epoch+1,activity=? WHERE id=?",
            (new, activity, row["id"]),
        )
        c.execute(
            "INSERT INTO events(run_id,kind,text,created) VALUES(?,?,?,?)",
            (row["id"], new, activity, time.time()),
        )
        return dict(row) | {"epoch": row["epoch"] + 1}


def record(rid, epoch, event):
    kind = event["kind"]
    text = event.get("text", "")
    with db(True) as c:
        r = one(c, "SELECT * FROM runs WHERE id=?", (rid,))
        require(
            epoch == r["epoch"] and r["state"] in ("running", "checking"),
            "执行已结束或已由其他进程接替",
        )
        if kind == "written":
            require(
                r["state"] == "running" and not r["written"] and not r["stop"],
                "处理权或停止状态已变化，不能提交",
            )
        if kind == "accepted":
            require(
                not r["turn"] or r["turn"] == event.get("turn", r["turn"]),
                "原生回执与原请求不符",
            )
        scope = r["conversation_id"], r["root_id"]
        native = event.get("native") or r["native"]
        if native:
            require(
                not r["native"] or native == r["native"], "宿主返回的会话身份发生变化"
            )
            keys = r["agent"], r["identity"], native
            c.execute(
                "INSERT OR IGNORE INTO native_sessions VALUES(?,?,?,?,?)",
                (*keys, *scope),
            )
            owner = one(
                c,
                "SELECT conversation_id,root_id FROM native_sessions WHERE agent=? AND identity=? AND native=?",
                keys,
            )
            require(tuple(owner) == scope, "原生会话已属于其他聊天范围")
            c.execute("UPDATE runs SET native=? WHERE id=?", (native, rid))
        if kind == "written":
            c.execute(
                "UPDATE runs SET written=1,activity='等待接收回执' WHERE id=?", (rid,)
            )
        elif kind == "accepted":
            require(native, "缺少原生会话标识")
            c.execute(
                "UPDATE runs SET written=1,accepted=1,turn=?,activity='已接收，正在处理' WHERE id=?",
                (event.get("turn", r["turn"]), rid),
            )
            c.execute(
                "UPDATE scopes SET active_run=? WHERE conversation_id=? AND root_id=?",
                (rid, *scope),
            )
        elif kind == "usage":
            c.execute(
                "UPDATE runs SET usage=? WHERE id=?",
                (encode({"used": event["used"], "total": event["total"]}), rid),
            )
        elif kind == "delta":
            require(r["accepted"] and r["state"] == "running", "当前请求不能追加正文")
            c.execute(
                "UPDATE messages SET content=content||? WHERE id=?",
                (text, r["reply_id"]),
            )
            c.execute("UPDATE runs SET activity='正在生成' WHERE id=?", (rid,))
        elif kind == "artifact":
            resources.register_artifact(c, r["bot_id"], rid, event["path"])
        elif kind in ("tool", "attachment"):
            c.execute("UPDATE runs SET activity=? WHERE id=?", (text, rid))
        elif kind in FINISHED:
            if (
                kind in ("done", "failed")
                and not r["accepted"]
                or kind == "undelivered"
                and r["accepted"]
                or kind == "stopped"
                and r["written"]
                and not r["accepted"]
            ):
                kind, text = "unknown", "回执不完整，需要核验"
            if kind == "done" and text:
                c.execute(
                    "UPDATE messages SET content=? WHERE id=?", (text, r["reply_id"])
                )
            c.execute(
                "UPDATE runs SET state=?,activity=?,stop=0 WHERE id=?",
                (kind, "" if kind == "done" else text, rid),
            )
            c.execute(
                "UPDATE conversations SET updated=? WHERE id=?", (time.time(), scope[0])
            )
        c.execute(
            "INSERT INTO events(run_id,kind,text,created) VALUES(?,?,?,?)",
            (rid, kind, "" if kind in ("delta", "done") else text, time.time()),
        )


def _preflight(row, request):
    agents = adapters.discover()
    with db() as c:
        p = json.loads(row["preview"])
        agent = connection(c, agents, p["selection"])
        require(agent == p["capabilities"], "连接能力已变化，本次未派发。请重新预览")
        require(
            all(request.get(k) == v for k, v in p["selection"].items())
            and request["key"] == row["id"]
            and request["bot_workspace"] == row["workspace"] == p["workspace"]
            and request["instructions"] == p["instructions"]
            and request["workspace"] == p["instructions"]["cwd"]
            and request["root"] == p["root"]
            and request["prompt"] == p["prompt"],
            "本轮请求与确认内容不一致，请重新预览",
        )
        instructions.prepare(c, row["bot_id"], p, phase="verify")
        manifest = resources.prepare(c, row["bot_id"], row["workspace"])
        require(
            all(x["status"] == "已就位" for x in manifest)
            and {x["name"]: x["sha256"] for x in manifest} == p["fingerprints"],
            "技能已变化，请重新预览",
        )
        require(
            request["files"]
            == resources.files(c, row["bot_id"], [f["id"] for f in p["files"]]),
            "附件已变化，请重新预览",
        )


def execute(row):
    rid = row["id"]
    epoch = row["epoch"]
    verify = row["state"] == "verifying"

    def emit(event):
        record(rid, epoch, event)

    def stopped():
        with db() as c:
            current = c.execute(
                "SELECT stop,epoch,state FROM runs WHERE id=?", (rid,)
            ).fetchone()
            return (
                not current
                or bool(current["stop"])
                or current["epoch"] != epoch
                or current["state"] != "running"
            )

    preflight = not verify
    try:
        request = json.loads(row["request"]) | {
            "native": row["native"],
            "turn": row["turn"],
        }
        if verify:
            # Read-only verification uses the original receipt even if the current
            # model catalog is unavailable. Never dispatch an unverified request.
            adapters.verify(request, emit)
        elif stopped():
            emit({"kind": "stopped", "text": "派发前已取消"})
        else:
            _preflight(row, request)
            if stopped():
                emit({"kind": "stopped", "text": "派发前已取消"})
            else:
                preflight = False
                adapters.run(request, emit, stopped)
    except Exception as error:  # noqa: BLE001 - only public preflight errors may be recorded
        if preflight:
            reason = (
                error.detail
                if isinstance(error, HTTPException)
                else "无法核验连接能力或发送内容，本次未派发"
            )
        else:
            reason = "调用中断，请核对原请求"
    else:
        reason = "未收到明确终态"
    with db() as c:
        current = c.execute("SELECT * FROM runs WHERE id=?", (rid,)).fetchone()
        if (
            not current
            or current["epoch"] != epoch
            or current["state"] not in ("running", "checking")
        ):
            return
        if verify or _exposed(c, current):
            kind = "unknown"
        elif current["stop"]:
            kind, reason = "stopped", "派发前已取消"
        else:
            kind = "undelivered"
    emit({"kind": kind, "text": reason})


def serve(parent, supervised):
    reclaim()
    futures = {}
    heartbeat = 0
    # Four chats cannot starve recovery or a queued cancellation.
    with ThreadPoolExecutor(max_workers=5) as pool:
        while not exit_requested.is_set() and os.getppid() == parent:
            for task in list(futures):
                if task.done():
                    del futures[task]
                    task.result()
            if supervised and time.monotonic() >= heartbeat:
                print("ready", flush=True)
                heartbeat = time.monotonic() + 1
            checks = sum(futures.values())
            row = claim(sending=len(futures) - checks < 4, verifying=not checks)
            if row is None:
                exit_requested.wait(0.25)
            elif row["state"] == "queued" and row["stop"]:
                record(
                    row["id"], row["epoch"], {"kind": "stopped", "text": "派发前已取消"}
                )
            else:
                futures[pool.submit(execute, row)] = row["state"] == "verifying"


def main():
    parent = os.getppid()
    supervised = len(sys.argv) > 1 and sys.argv[1] == "--supervised"
    store.open_existing(worker=True)
    if supervised:
        require(
            str(parent) == sys.argv[2] and str(store.root()) == sys.argv[3],
            "所属实例已变化",
        )
    signal.signal(signal.SIGTERM, lambda *_: exit_requested.set())
    try:
        with exclusive():
            serve(parent, supervised)
    finally:
        store.close()


if __name__ == "__main__":
    try:
        main()
    except BlockingIOError:
        raise SystemExit("当前数据目录已有执行进程") from None
