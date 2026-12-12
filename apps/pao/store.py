"""Single-owner installation locator, process lock and short SQLite transactions."""

import fcntl
import hashlib
import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException

_guard = threading.Lock()
_lock = None
_location = None
_file_id = None


def identifier():
    return uuid4().hex


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def require(ok, reason, code=409):
    if not ok:
        raise HTTPException(code, reason)


def locator():
    return (
        Path(os.getenv("PAO_LOCATOR", "~/.config/pao/location")).expanduser().absolute()
    )


def default_root():
    return Path(os.getenv("PAO_DEFAULT_ROOT", "~/.pao")).expanduser().absolute()


def defaults(path):
    return {
        "data_root": str(path),
        "workspace_root": str(path / "workspaces"),
        "owner": "我",
        "default_agent": "",
        "default_permission": "read",
        "default_model": "",
        "default_effort": "",
        "disabled": [],
        "groups": [],
        "revision": 0,
        "restore_last": True,
        "show_intro": True,
    }


def initialized():
    return _location is not None


def root():
    require(initialized(), "请先确认启用空数据目录")
    return _location


def settings(c):
    return json.loads(c.execute("SELECT settings FROM installation").fetchone()[0])


def _identity(path):
    stat = path.stat(follow_symlinks=False)
    require(
        path.is_file()
        and not path.is_symlink()
        and stat.st_uid == os.getuid()
        and stat.st_nlink == 1,
        "数据文件归属异常",
    )
    return stat.st_dev, stat.st_ino


def _connect(path):
    conn = sqlite3.connect(
        path.as_uri() + "?mode=rw", uri=True, isolation_level=None, timeout=4
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA synchronous=FULL")
    conn.execute("PRAGMA trusted_schema=OFF")
    return conn


@contextmanager
def db(write=False):
    path = root() / "pao.sqlite"
    require(
        path.resolve() == path and _identity(path) == _file_id,
        "原数据目录已变化，请恢复原位置",
    )
    conn = _connect(path)
    try:
        if not write:
            conn.execute("PRAGMA query_only=ON")
        conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield conn
        conn.commit()
    finally:
        conn.close()


def _acquire(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except OSError:
        os.close(fd)
        raise HTTPException(409, "此数据目录已由另一实例使用") from None


def open_existing(worker=False):
    global _location, _lock, _file_id
    with _guard:
        if initialized():
            return
        restored = os.getenv("PAO_RESTORED_ROOT")
        if restored:
            path = Path(restored).expanduser()
        else:
            if not os.path.lexists(locator()):
                return
            require(not locator().is_symlink(), "定位文件异常")
            path = Path(locator().read_text())
        require(
            path.is_absolute() and path.resolve() == path and path.is_dir(),
            f"请恢复原数据目录 {path}",
        )
        file = path / "pao.sqlite"
        require(
            path.stat().st_uid == os.getuid()
            and path.stat().st_mode & 0o077 == 0
            and file.is_file(),
            f"请检查原目录 {path} 的权限和数据库",
        )
        identity = _identity(file)
        lock = None if worker else _acquire(path)
        try:
            conn = _connect(file)
            try:
                from .resources import snapshot

                snapshot.verify_schema(conn)
                require(
                    conn.execute("PRAGMA user_version").fetchone()[0] == 200
                    and conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
                    and settings(conn)["data_root"] == str(path),
                    "无法打开，请检查当前格式与位置",
                )
            finally:
                conn.close()
        except Exception:
            if lock is not None:
                os.close(lock)
            raise
        _location, _lock, _file_id = path, lock, identity


def initialize(value):
    global _location, _lock, _file_id
    from .resources import SCHEMA

    with _guard:
        path = Path(value).expanduser()
        require(
            path.is_absolute()
            and ".." not in path.parts
            and path.resolve() == path
            and path != Path.home(),
            "请指定无链接的绝对路径",
        )
        if initialized():
            require(path == root(), "已启用的数据目录不可更换")
            return
        loc = locator()
        require(
            not os.path.lexists(loc) and not loc.is_relative_to(path),
            "请检查数据目录定位文件",
        )
        path.mkdir(parents=True, mode=0o700, exist_ok=True)
        lock = _acquire(path)
        try:
            require(
                not any(path.iterdir()) and path.stat().st_uid == os.getuid(),
                "目录非空或无法独占，请选择干净目录",
            )
            require(
                path.stat().st_mode & 0o077 == 0,
                "请选择仅当前用户可访问的空目录（权限 0700）",
            )
            file = path / "pao.sqlite"
            os.close(os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
            c = _connect(file)
            try:
                require(
                    c.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal",
                    "数据目录不支持 WAL",
                )
                c.executescript(
                    "BEGIN IMMEDIATE;PRAGMA user_version=200;"
                    + Path(__file__).with_name("schema.sql").read_text()
                    + SCHEMA
                )
                c.execute(
                    "INSERT INTO installation(id,settings) VALUES(?,?)",
                    (identifier(), encode(defaults(path))),
                )
                c.commit()
            finally:
                c.close()
            loc.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            tmp = loc.with_name(identifier())
            try:
                with tmp.open("x") as stream:
                    stream.write(str(path))
                    stream.flush()
                    os.fsync(stream.fileno())
                os.link(tmp, loc)
            finally:
                tmp.unlink(missing_ok=True)
            _location, _lock, _file_id = path, lock, _identity(file)
        except Exception:
            os.close(lock)
            raise


def close():
    global _location, _lock, _file_id
    if _lock is not None:
        os.close(_lock)
    _location = _lock = _file_id = None
