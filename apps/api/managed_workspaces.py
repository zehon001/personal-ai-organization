"""Organization-owned directories. All names below the private root are opened by descriptor."""

import hashlib
import json
import os
import stat
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel

from . import db, dsh_agent

DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
LAYOUT = (
    "profile",
    "memory-export",
    "knowledge",
    "shared",
    "sessions/chat",
    "sessions/task",
    "artifacts",
    "tmp",
)
BROWSABLE = {"profile", "shared"}
MAX_DEPTH = 12
MAX_ENTRIES = 8192
MAX_FILE = 8 * 1024 * 1024


class Binding(BaseModel):
    id: UUID
    root_key: str
    status: str
    quota_bytes: int
    used_bytes: int
    last_verified_at: datetime | None
    failure_summary: str | None


class FileEntry(BaseModel):
    name: str
    directory: bool
    bytes: int


def binding(conn, bot_id):
    return conn.execute(
        "SELECT * FROM bot_workspace_bindings WHERE bot_id=%s AND owner_id=%s",
        (bot_id, db.OWNER),
    ).fetchone()


def lock(conn, bot_id):
    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s,86))", (str(bot_id),)
    )


def require_binding(conn, bot_id):
    lock(conn, bot_id)
    conn.execute(
        """INSERT INTO bot_workspace_bindings(bot_id,owner_id,root_key)
                    SELECT id,%s,'bots/'||id FROM bots WHERE id=%s ON CONFLICT(bot_id) DO NOTHING""",
        (db.OWNER, bot_id),
    )
    result = binding(conn, bot_id)
    if not result:
        raise HTTPException(404, "未找到成员工作区")
    return result


def configured_root():
    path = Path(os.environ.get("PAO_WORKSPACE_ROOT", dsh_agent.ROOT / "workspaces"))
    if not path.is_absolute() or path.resolve() != path:
        raise ValueError("根目录必须使用规范绝对路径")
    path.mkdir(mode=0o700, exist_ok=True)
    dsh_agent.private_directory(path)
    if not os.access(path, os.W_OK | os.X_OK):
        raise ValueError("根目录不可写")
    return path


@contextmanager
def directory(parent, parts, *, create=False):
    fd = os.dup(parent)
    try:
        for part in parts:
            if not part or part in (".", "..") or "/" in part or "\\" in part:
                raise ValueError("路径无效")
            if create:
                try:
                    os.mkdir(part, mode=0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(part, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
            info = os.fstat(fd)
            if info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise ValueError("目录权限或所有者异常")
        yield fd
    finally:
        os.close(fd)


@contextmanager
def bot_directory(row, *, create=False):
    root = configured_root()
    expected = root / "bots" / str(row["bot_id"])
    if row["absolute_path"] and row["absolute_path"] != str(expected):
        raise ValueError("工作区位置已变化")
    fd = os.open(root, DIRECTORY)
    try:
        with directory(fd, ("bots", str(row["bot_id"])), create=create) as bot_fd:
            yield bot_fd, expected
    finally:
        os.close(fd)


def entries(fd):
    for name in os.listdir(fd):
        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        folder = stat.S_ISDIR(info.st_mode)
        if (
            info.st_uid != os.getuid()
            or info.st_mode & 0o077
            or not (
                folder
                or (
                    stat.S_ISREG(info.st_mode)
                    and info.st_nlink == 1
                    and info.st_size <= MAX_FILE
                )
            )
        ):
            raise ValueError("工作区含不允许的文件或链接")
        yield FileEntry(
            name=name, directory=folder, bytes=0 if folder else info.st_size
        )


def verify_tree(fd, quota):
    size = count = 0

    def walk(at, depth):
        nonlocal size, count
        if depth > MAX_DEPTH:
            raise ValueError("超出目录深度限制")
        for item in entries(at):
            size += item.bytes
            count += 1
            if size > quota or count > MAX_ENTRIES:
                raise ValueError("超出工作区配额")
            if item.directory:
                with directory(at, (item.name,)) as child:
                    walk(child, depth + 1)

    walk(fd, 0)
    return size


def immutable_file(fd, name, data):
    try:
        handle = os.open(
            name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o400, dir_fd=fd
        )
    except FileExistsError:
        handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        with os.fdopen(handle, "rb") as saved:
            info = os.fstat(saved.fileno())
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_nlink != 1
                or info.st_uid != os.getuid()
                or info.st_mode & 0o277
                or saved.read(len(data) + 1) != data
            ):
                raise ValueError("快照完整性校验失败")
    else:
        with os.fdopen(handle, "wb") as saved:
            saved.write(data)


def profile_snapshot(conn, fd, bot):
    if not bot["current_profile_version_id"]:
        return
    row = conn.execute(
        "SELECT id,version_number,profile FROM bot_profile_versions WHERE id=%s AND bot_id=%s",
        (bot["current_profile_version_id"], bot["id"]),
    ).fetchone()
    from apps.extensions.assets import inspect_content

    serialized = json.dumps(row["profile"], ensure_ascii=False, sort_keys=True)
    inspect_content(serialized)
    content = serialized.encode()
    name = f"v{row['version_number']}-{row['id']}.json"
    with directory(fd, ("profile",)) as profiles:
        immutable_file(profiles, name, content)
        immutable_file(
            profiles, name + ".sha256", hashlib.sha256(content).hexdigest().encode()
        )


def reconcile(conn, bot_id, *, repair=False):
    row = require_binding(conn, bot_id)
    bot = conn.execute("SELECT * FROM bots WHERE id=%s", (bot_id,)).fetchone()
    if row["status"] == "archived" or bot["lifecycle"] in (
        "retired",
        "archived",
        "paused",
    ):
        return row
    create = row["absolute_path"] is None or repair
    path, used, failure = row["absolute_path"], row["used_bytes"], None
    try:
        with bot_directory(row, create=create) as (fd, expected):
            for part in LAYOUT:
                with directory(fd, part.split("/"), create=create):
                    pass
            profile_snapshot(conn, fd, bot)
            used = verify_tree(fd, row["quota_bytes"])
            path = str(expected)
    except (OSError, ValueError, HTTPException):
        failure = "目录缺失、权限、完整性或配额检查失败"
    state = "degraded" if failure else "ready"
    result = conn.execute(
        """UPDATE bot_workspace_bindings SET absolute_path=%s,status=%s,used_bytes=%s,
             last_verified_at=now(),failure_summary=%s WHERE id=%s RETURNING *""",
        (path, state, used, failure, row["id"]),
    ).fetchone()
    if state != row["status"]:
        db.emit(
            conn,
            "workspace." + state,
            "bot",
            bot_id,
            payload={"workspace_id": row["id"]},
        )
    return result


def reconcile_due(conn):
    rows = conn.execute("""SELECT bot_id FROM bot_workspace_bindings WHERE status IN ('provisioning','ready','degraded')
               AND (last_verified_at IS NULL OR last_verified_at<now()-interval '5 minutes')
               ORDER BY last_verified_at NULLS FIRST,bot_id LIMIT 8 FOR UPDATE SKIP LOCKED""").fetchall()
    for row in rows:
        reconcile(conn, row["bot_id"])


def execution_directory(conn, bot_id, project, kind, ident):
    db.authorize_project(conn, project, bot_id)
    row = reconcile(conn, bot_id)
    if row["status"] != "ready" or kind not in ("chat", "task"):
        raise HTTPException(409, "工作区未就绪")
    parts = ("sessions", kind, str(UUID(str(ident))))
    with bot_directory(row) as (fd, path), directory(fd, parts, create=True) as at:
        try:
            state = os.open(
                "STATE.md",
                os.O_WRONLY | os.O_NOFOLLOW | os.O_CREAT | os.O_EXCL,
                0o600,
                dir_fd=at,
            )
        except FileExistsError:
            pass
        else:
            with os.fdopen(state, "w") as stream:
                stream.write("# 工作进度\n")
        return row, str(path.joinpath(*parts))


def files(conn, bot_id, path):
    row = require_binding(conn, bot_id)
    if not row["absolute_path"]:
        raise HTTPException(409, "工作区尚未建立")
    parts = path.split("/") if path else []
    if parts and (
        parts[0] not in BROWSABLE
        or len(parts) > MAX_DEPTH
        or any(p in ("", ".", "..") or "\\" in p or "\x00" in p for p in parts)
    ):
        raise HTTPException(403, "该路径未开放浏览")
    try:
        with bot_directory(row) as (fd, _), directory(fd, parts) as at:
            return sorted(
                (x for x in entries(at) if parts or x.name in BROWSABLE),
                key=lambda x: x.name,
            )
    except (ValueError, OSError, HTTPException):
        raise HTTPException(409, "文件目录不可用") from None


def archive(conn, bot_id):
    row = require_binding(conn, bot_id)
    if row["status"] != "archived":
        if conn.execute(
            """SELECT EXISTS(SELECT 1 FROM tasks WHERE assignee_bot_id=%s AND
              status NOT IN ('completed','failed','cancelled')) OR EXISTS(SELECT 1 FROM chat_invocations
              WHERE bot_id=%s AND status IN ('queued','running')) OR EXISTS(SELECT 1 FROM agent_sessions
              WHERE bot_id=%s AND closed_at IS NULL) AS busy""",
            (bot_id, bot_id, bot_id),
        ).fetchone()["busy"]:
            raise HTTPException(409, "成员仍有活动任务或调用")
        conn.execute(
            "UPDATE bot_workspace_bindings SET status='archived' WHERE id=%s",
            (row["id"],),
        )
        db.emit(
            conn,
            "workspace.archived",
            "bot",
            bot_id,
            payload={"workspace_id": row["id"]},
        )
    return binding(conn, bot_id)


class CleanupResult(BaseModel):
    eligible_files: int
    deleted_files: int


def cleanup(conn, bot_id, apply):
    """Only the tmp subtree is disposable. Session directories, artifacts and the binding remain durable."""
    row = require_binding(conn, bot_id)
    if not conn.execute(
        """SELECT 1 FROM bot_workspace_bindings WHERE id=%s AND status='archived'
        AND archived_at+make_interval(days=>retention_days)<=now()""",
        (row["id"],),
    ).fetchone():
        raise HTTPException(409, "归档保留期尚未结束")
    if conn.execute(
        """SELECT 1 FROM agent_sessions WHERE bot_id=%s AND closed_at IS NULL UNION ALL
        SELECT 1 FROM tasks WHERE assignee_bot_id=%s AND status NOT IN ('completed','failed','cancelled') UNION ALL
        SELECT 1 FROM artifacts a JOIN tasks t ON t.id=a.task_id WHERE t.assignee_bot_id=%s LIMIT 1""",
        (bot_id, bot_id, bot_id),
    ).fetchone():
        raise HTTPException(409, "工作区仍有会话、任务或产物引用")

    def remove(fd):
        count = 0
        for entry in entries(fd):
            if entry.directory:
                with directory(fd, (entry.name,)) as child:
                    count += remove(child)
                if apply:
                    os.rmdir(entry.name, dir_fd=fd)
            else:
                if apply:
                    os.unlink(entry.name, dir_fd=fd)
                count += 1
        return count

    try:
        with bot_directory(row) as (fd, _), directory(fd, ("tmp",)) as temp:
            verify_tree(temp, row["quota_bytes"])
            count = remove(temp)
    except (OSError, ValueError):
        raise HTTPException(409, "临时文件完整性检查失败") from None
    if apply:
        db.emit(conn, "workspace.tmp_cleaned", "bot", bot_id, payload={"count": count})
    return CleanupResult(eligible_files=count, deleted_files=count if apply else 0)
