"""Organization-owned directories. All names below the private root are opened by descriptor."""

import hashlib
import json
import os
import stat
from datetime import datetime
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel

from . import db
from . import workspace_domain as domain
from . import workspace_files as fs
from .workspace_domain import bot_directory
from .workspace_domain import resolve_binding as binding
from .workspace_files import directory, immutable_file

LAYOUT = (
    ".pao/manifests",
    ".pao/trash",
    ".pao/migration-conflicts",
    "identity",
    "memory/exports",
    "skills",
    "shared/inbox",
    "shared/reference",
    "reports",
    "profile",
    "memory-export",
    "knowledge",
    "shared",
    "sessions/chat",
    "sessions/task",
    "artifacts",
    "tmp",
)


class Binding(BaseModel):
    id: UUID
    configured_parent: str | None
    absolute_path: str | None
    generation: int
    schema_version: int
    migration_state: str
    migration_id: UUID | None
    manifest_hash: str | None
    root_key: str
    legacy_paths: dict[str, str] = {}
    status: str
    quota_bytes: int
    used_bytes: int
    last_verified_at: datetime | None
    failure_summary: str | None


class FileEntry(BaseModel):
    name: str
    directory: bool
    bytes: int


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


def entries(fd):
    for name in os.listdir(fd):
        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        folder = stat.S_ISDIR(info.st_mode)
        fs.exact_name(fd, name)
        fs.check(info, folder=folder)
        yield FileEntry(
            name=name, directory=folder, bytes=0 if folder else info.st_size
        )


def verify_tree(fd, quota):
    return sum(entry["bytes"] for entry in fs.scan(fd, quota).values())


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
    with directory(fd, ("identity",)) as profiles:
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
    for current in conn.execute(
        """SELECT id,working_directory FROM agent_sessions
                WHERE bot_id=%s AND closed_at IS NULL AND native_workspace_id IS NOT NULL
                AND lease_id IS NULL AND status IN ('ready','idle')""",
        (bot_id,),
    ):
        try:
            with fs.absolute_directory(current["working_directory"]) as at:
                fs.check(os.fstat(at), folder=True)
        except (ValueError, OSError):
            conn.execute(
                """UPDATE agent_sessions SET status='needs_reset',failure_code='scope-changed',
                         failure_summary='原会话目录已失效，请显式重置上下文' WHERE id=%s""",
                (current["id"],),
            )
    if row["migration_state"] != "current":
        return row
    if row["absolute_path"] is None and any(
        os.path.lexists(path) for path in domain.legacy_studio(conn, bot_id).values()
    ):
        # An older installation may have created Studio data before its first organization binding.
        conn.execute(
            "UPDATE bot_workspace_bindings SET schema_version=1,migration_state='required' WHERE id=%s",
            (row["id"],),
        )
        return binding(conn, bot_id)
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


def execution_directory(conn, bot_id, project, kind, ident, epoch=None):
    if project is not None or kind != "sandbox":
        db.authorize_project(conn, project, bot_id)
    row = reconcile(conn, bot_id)
    domain.writable(row)
    if kind not in ("chat", "task", "sandbox"):
        raise HTTPException(422, "无效的执行目录类型")
    parts = ("sessions", kind, str(UUID(str(ident))))
    if epoch is not None:
        parts += (str(UUID(str(epoch))),)
    with bot_directory(row) as (fd, path), directory(fd, parts, create=True) as at:
        for child in ("input", "output", "tmp"):
            with directory(at, (child,), create=True):
                pass
        try:
            fs.publish(at, "STATE.md", "# 工作进度\n".encode())
        except FileExistsError:
            fs.regular(at, "STATE.md")
        return row, str(path.joinpath(*parts))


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
    if row["migration_state"] != "current":
        raise HTTPException(409, "旧工作区按只读保留")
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
