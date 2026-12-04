"""Organization-authorized file operations. DSH has no network entry point or credential."""

import hashlib
import json
import os
import re
import secrets
import stat
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4, uuid5

from fastapi import HTTPException
from pydantic import Field

from apps.extensions.assets import inspect_content

from . import agent_sessions, chat_images, core, db
from . import managed_workspaces as work
from . import workspace_domain as domain
from . import workspace_files as fs
from .models import Input

TEXT_LIMIT = 1024 * 1024
ROOTS = ("identity", "memory", "knowledge", "skills", "shared", "quarantine")
AREAS = ("input", "output", "tmp")
WRITABLE = ("shared/inbox/", "shared/reference/", "output/", "tmp/")
HOST_PATH = re.compile(
    r"""file://|(?:^|[\s"'(=：，、])(?:/(?!/)[^/\s"'<>]+|[A-Za-z]:[\\/]|~/|\\\\[^\\\s]+\\)""",
    re.IGNORECASE,
)
TEXT_MIMES = {
    ".md": "text/markdown",
    ".txt": "text/plain",
    ".csv": "text/csv",
    ".json": "application/json",
    ".log": "text/plain",
}
IMAGE_MIMES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


class ScopeInput(Input):
    project_id: str | None = Field(min_length=1, max_length=100)
    generation: int = Field(gt=0)
    session_id: UUID | None = None


class WriteInput(ScopeInput):
    path: str = Field(max_length=512)
    operation: Literal["create_text", "replace_text"] = "create_text"
    text: str = Field(max_length=TEXT_LIMIT)
    expected_sha256: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")


class PathInput(ScopeInput):
    path: str = Field(max_length=512)
    expected_sha256: str = Field(pattern="^[a-f0-9]{64}$")


class MoveInput(PathInput):
    destination: str = Field(max_length=512)


@dataclass
class Scope:
    row: dict
    project: str | None
    session: dict | None = None
    invocation: UUID | None = None
    actor: str = "owner"
    run_id: UUID | None = None

    @property
    def sid(self):
        return self.session["id"] if self.session else None

    @property
    def task_run(self):
        return (self.session or {}).get("task_run_id") or self.run_id


def authorize(conn, bot, project, session=None, generation=None):
    domain.lock(conn, bot)
    if project is not None:
        db.authorize_project(conn, project, bot)
    member = core.row(conn, "bots", bot)
    row = domain.resolve_binding(conn, bot)
    if not row or member["lifecycle"] in (
        "paused",
        "archived",
        "retired",
    ):
        raise HTTPException(403, "成员工作区未开放")
    domain.writable(row)
    if generation is not None and generation != row["generation"]:
        raise HTTPException(409, "工作区代次已变化")
    s = agent_sessions.session(conn, session) if session else None
    if s and (
        s["bot_id"] != row["bot_id"]
        or s["project_id"] != project
        or s["workspace_binding_id"] != row["id"]
    ):
        raise HTTPException(403, "会话不属于此工作区范围")
    return Scope(row, project, s)


def safe_text(data):
    if len(data) > TEXT_LIMIT:
        raise ValueError("文本超过 1 MiB")
    text = data.decode("utf-8")
    if "\0" in text or HOST_PATH.search(text):
        raise ValueError("内容含有本机路径或无效文本")
    inspect_content(text)
    return text


def logical(path, *, empty=False):
    try:
        bits = fs.parts(path, empty=empty)
    except ValueError:
        raise HTTPException(403, "逻辑路径无效") from None
    if any(n.startswith((".", "~")) or ":" in n for n in bits):
        raise HTTPException(403, "此逻辑路径未开放")
    inspect_content(path)
    return bits


def physical(scope, path):
    bits = logical(path)
    head, *rest = bits
    if head in ("identity", "profile", "memory", "knowledge", "skills"):
        return ("identity" if head == "profile" else head, *rest)
    namespace = (
        uuid5(db.OWNER, scope.project).hex
        if scope.project is not None
        else "organization"
    )
    if head == "shared" and rest and rest[0] in ("inbox", "reference"):
        return ("shared", rest[0], namespace, *rest[1:])
    if head == "quarantine":
        return (".pao", "quarantine", namespace, *rest)
    if (
        head in AREAS
        and scope.run_id
        and not (scope.session or {}).get("working_directory")
    ):
        return (*work.session_parts("task", scope.run_id), head, *rest)
    if head in AREAS and scope.session and scope.session["working_directory"]:
        cwd = Path(scope.session["working_directory"])
        root = domain.location(scope.row)
        if not cwd.is_relative_to(root / "sessions"):
            raise HTTPException(409, "历史会话固定在旧目录，请为文件操作新建会话")
        return (*cwd.relative_to(root).parts, head, *rest)
    raise HTTPException(403, "路径超出当前授权范围")


def audit(
    conn,
    scope,
    operation,
    path,
    *,
    size=None,
    sha=None,
    status="completed",
    decision="allow",
    tool_id=None,
    ident=None,
):
    s = scope.session or {}
    return conn.execute(
        """INSERT INTO workspace_file_operations(id,owner_id,bot_id,project_id,binding_id,generation,session_id,invocation_id,
              task_run_id,conversation_id,actor,operation,logical_path,byte_count,sha256,policy_decision,status,runtime_tool_call_id)
              VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (
            ident or uuid4(),
            db.OWNER,
            scope.row["bot_id"],
            scope.project,
            scope.row["id"],
            scope.row["generation"],
            scope.sid,
            scope.invocation,
            s.get("task_run_id") or scope.run_id,
            s.get("conversation_id"),
            scope.actor,
            operation,
            path,
            size,
            sha,
            decision,
            status,
            tool_id,
        ),
    ).fetchone()["id"]


@contextmanager
def guarded(bot, operation, project=None, session=None):
    try:
        yield
    except (HTTPException, OSError, ValueError) as exc:
        # The caller's transaction rolls back. The independent denial contains no untrusted path or body.
        with db.transaction() as log:
            row = domain.resolve_binding(log, bot)
            if row:
                linked = (
                    log.execute(
                        """SELECT * FROM agent_sessions WHERE id=%s AND owner_id=%s AND bot_id=%s
                        AND project_id IS NOT DISTINCT FROM %s""",
                        (session, db.OWNER, bot, project),
                    ).fetchone()
                    if session
                    else None
                )
                audit(
                    log,
                    Scope(
                        row,
                        project
                        if log.execute(
                            "SELECT 1 FROM projects WHERE id=%s", (project,)
                        ).fetchone()
                        else None,
                        session=linked,
                    ),
                    operation,
                    "",
                    status="refused",
                    decision="deny",
                )
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(409, "文件类型、路径、内容或完整性检查失败") from None


def mime_for(path):
    ext = Path(path).suffix.lower()
    return TEXT_MIMES.get(ext) or IMAGE_MIMES.get(ext) or "application/octet-stream"


def inspect_bytes(data, mime, *, upload=False):
    if len(data) > fs.MAX_FILE:
        raise ValueError("文件超过上限")
    if mime in IMAGE_MIMES.values():
        if upload:
            return chat_images.normalize(data, mime)[0]
        chat_images.normalize(data, mime)
    elif mime == "application/octet-stream":
        # Opaque attachments are download-only. Inspect embedded strings without executing a parser.
        strings = data.decode("utf-8", errors="replace")
        inspect_content(strings)
        if HOST_PATH.search(strings):
            raise ValueError("文件含有本机路径")
    else:
        safe_text(data)
    return data


def details(name, info, sha=None):
    folder = stat.S_ISDIR(info.st_mode)
    return {
        "name": name,
        "directory": folder,
        "bytes": 0 if folder else info.st_size,
        "modified_at": info.st_mtime,
        "sha256": sha,
        "mime": None if folder else mime_for(name),
    }


def list_files(conn, scope, path):
    logical(path, empty=True)
    if path in ("", "shared"):
        names = (
            (*ROOTS, *(AREAS if scope.sid else ()))
            if not path
            else ("inbox", "reference")
        )
        rows = [
            {
                "name": n,
                "directory": True,
                "bytes": 0,
                "modified_at": None,
                "sha256": None,
                "mime": None,
            }
            for n in names
        ]
    else:
        bits = physical(scope, path)
        try:
            with (
                domain.bot_directory(scope.row) as (fd, _),
                fs.directory(fd, bits) as at,
            ):
                rows = []
                for name in sorted(os.listdir(at)):
                    logical(name)
                    info = os.stat(name, dir_fd=at, follow_symlinks=False)
                    fs.check(info, folder=stat.S_ISDIR(info.st_mode))
                    rows.append(details(name, info))
        except FileNotFoundError:
            if path not in ("shared/inbox", "shared/reference", "quarantine"):
                raise
            rows = []
    audit(conn, scope, "list", path)
    return rows


def load(scope, path):
    bits = physical(scope, path)
    with domain.bot_directory(scope.row) as (fd, _), fs.directory(fd, bits[:-1]) as at:
        data, info = fs.regular(at, bits[-1])
    mime = mime_for(path)
    inspect_bytes(data, mime)
    return data, details(bits[-1], info, hashlib.sha256(data).hexdigest())


def read(conn, scope, path, operation):
    if operation == "stat":
        bits = ("shared",) if path == "shared" else physical(scope, path)
        try:
            with (
                domain.bot_directory(scope.row) as (fd, _),
                fs.directory(fd, bits) as at,
            ):
                meta = details(bits[-1] if path != "shared" else path, os.fstat(at))
        except NotADirectoryError:
            pass
        except FileNotFoundError:
            if path not in ("quarantine", "shared/inbox", "shared/reference"):
                raise
            meta = {
                "name": path.split("/")[-1],
                "directory": True,
                "bytes": 0,
                "mime": None,
                "modified_at": None,
                "sha256": None,
            }
            audit(conn, scope, operation, path)
            return b"", meta
        else:
            meta["name"] = path.split("/")[-1]
            audit(conn, scope, operation, path)
            return b"", meta
    data, meta = load(scope, path)
    if operation == "read_text":
        meta["text"] = safe_text(data)
    if scope.sid and path.startswith("output/"):
        stage = conn.execute(
            """SELECT id FROM workspace_file_stages WHERE binding_id=%s AND generation=%s AND
              project_id IS NOT DISTINCT FROM %s AND session_id=%s AND logical_path=%s AND sha256=%s AND state='committed' ORDER BY version DESC LIMIT 1""",
            (
                scope.row["id"],
                scope.row["generation"],
                scope.project,
                scope.sid,
                path,
                meta["sha256"],
            ),
        ).fetchone()
        meta["stage_id"] = stage["id"] if stage else None
    audit(conn, scope, operation, path, size=len(data), sha=meta["sha256"])
    return data, meta


def check_writable(path):
    if not path.startswith(WRITABLE):
        raise HTTPException(403, "此目录只读")


def stage(conn, scope, path, data, op, expected=None, *, ident=None):
    logical(path)
    physical(scope, path)
    if op == "upload":
        if len(logical(path)) != 2 or not path.startswith("quarantine/"):
            raise HTTPException(403, "上传文件只能进入隔离区")
    else:
        check_writable(path)
        if mime_for(path) not in TEXT_MIMES.values():
            raise HTTPException(422, "请选择文本文件类型")
    if (op == "replace_text") != bool(expected):
        raise HTTPException(422, "替换文件需要原 SHA-256")
    mime = mime_for(path)
    data = inspect_bytes(data, mime, upload=op == "upload")
    if len(data) > fs.MAX_FILE:
        raise ValueError("文件超过上限")
    sha = hashlib.sha256(data).hexdigest()
    ident = ident or uuid4()
    conn.execute(
        """UPDATE workspace_file_stages SET payload=NULL,state='expired' WHERE binding_id=%s
             AND state='staged' AND created_at<now()-interval '15 minutes'""",
        (scope.row["id"],),
    )
    pending = conn.execute(
        """SELECT coalesce(sum(byte_count),0) n,count(*) count FROM workspace_file_stages
            WHERE binding_id=%s AND state='staged'""",
        (scope.row["id"],),
    ).fetchone()
    with domain.bot_directory(scope.row) as (fd, _):
        used = work.verify_tree(fd, scope.row["quota_bytes"])
    if (
        used + pending["n"] + len(data) > scope.row["quota_bytes"]
        or pending["count"] >= 64
    ):
        raise HTTPException(409, "暂存或工作区配额不足")
    conn.execute(
        """INSERT INTO workspace_file_stages(id,binding_id,generation,project_id,session_id,invocation_id,actor,operation,
        logical_path,mime,payload,sha256,byte_count,expected_sha256,task_run_id) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (
            ident,
            scope.row["id"],
            scope.row["generation"],
            scope.project,
            scope.sid,
            scope.invocation,
            scope.actor,
            op,
            path,
            mime,
            data,
            sha,
            len(data),
            expected,
            scope.run_id or (scope.session or {}).get("task_run_id"),
        ),
    )
    audit(conn, scope, op, path, size=len(data), sha=sha, status="staged")
    return {
        "id": ident,
        "state": "staged",
        "path": path,
        "sha256": sha,
        "bytes": len(data),
    }


def staged(conn, scope, ident):
    row = conn.execute(
        """SELECT *,created_at>now()-interval '15 minutes' fresh FROM workspace_file_stages WHERE id=%s AND
        binding_id=%s AND generation=%s AND project_id IS NOT DISTINCT FROM %s AND session_id IS NOT DISTINCT FROM %s
        AND actor=%s AND task_run_id IS NOT DISTINCT FROM %s AND invocation_id IS NOT DISTINCT FROM %s FOR UPDATE""",
        (
            ident,
            scope.row["id"],
            scope.row["generation"],
            scope.project,
            scope.sid,
            scope.actor,
            scope.task_run,
            scope.invocation,
        ),
    ).fetchone()
    if not row:
        raise HTTPException(403, "操作不属于本次授权")
    return row


def operation_receipt(conn, scope, key, generation):
    """Look up an Owner's original stage without requiring or writing its old generation."""
    prior = conn.execute(
        "SELECT response FROM command_receipts WHERE key=%s", (str(key),)
    ).fetchone()
    if (
        not prior
        or not isinstance(prior["response"], dict)
        or not prior["response"].get("id")
    ):
        return None
    try:
        ident = UUID(str(prior["response"]["id"]))
    except (ValueError, TypeError):
        return None
    row = conn.execute(
        """SELECT *,created_at>now()-interval '15 minutes' fresh FROM workspace_file_stages
           WHERE id=%s AND binding_id=%s AND generation=%s AND project_id IS NOT DISTINCT FROM %s
           AND session_id IS NOT DISTINCT FROM %s AND actor='owner' AND invocation_id IS NULL
           AND task_run_id IS NOT DISTINCT FROM %s""",
        (ident, scope.row["id"], generation, scope.project, scope.sid, scope.task_run),
    ).fetchone()
    if not row:
        raise HTTPException(403, "原操作不属于此工作区范围")
    return {
        "id": row["id"],
        "state": "expired"
        if row["state"] == "staged" and not row["fresh"]
        else row["state"],
        "path": row["logical_path"],
        "sha256": row["sha256"],
        "bytes": row["byte_count"],
        "receipt_id": row["receipt_id"],
        "version": row["version"],
    }


def commit(conn, scope, ident, *, cancel=False):
    row = staged(conn, scope, ident)
    path = row["logical_path"]
    if cancel and row["state"] == "staged":
        conn.execute(
            "UPDATE workspace_file_stages SET state='cancelled',payload=NULL WHERE id=%s",
            (ident,),
        )
        audit(conn, scope, "cancel", path)
        return {"id": ident, "state": "cancelled"}
    if row["state"] == "committed" and not cancel:
        return {
            "id": ident,
            "state": "committed",
            "path": path,
            "sha256": row["sha256"],
            "receipt_id": row["receipt_id"],
            "version": row["version"],
        }
    if row["state"] != "staged" or not row["fresh"] or cancel:
        raise HTTPException(409, "暂存已结束或已过期")
    data = bytes(row["payload"])
    inspect_bytes(data, row["mime"])
    if hashlib.sha256(data).hexdigest() != row["sha256"]:
        raise ValueError("暂存校验失败")
    bits = physical(scope, path)
    with domain.bot_directory(scope.row) as (fd, _):
        history_path = f".pao/versions/{ident}"
        additions = {"/".join(bits): len(data), history_path + "/intent": 64}
        try:
            with fs.directory(fd, bits[:-1]) as origin:
                previous, _ = fs.regular(origin, bits[-1])
            previous_hash = hashlib.sha256(previous).hexdigest()
        except FileNotFoundError:
            previous = previous_hash = None
        if previous_hash != row["expected_sha256"]:
            # Reject an unrelated conflict before creating either a target directory or a receipt.
            try:
                with fs.directory(fd, fs.parts(history_path)) as history:
                    matches = fs.regular(history, "intent")[0] == row["sha256"].encode()
            except FileNotFoundError:
                matches = False
            if not matches or previous_hash != row["sha256"]:
                raise HTTPException(409, "同名文件已存在或版本已变化")
        elif previous is not None:
            additions[history_path + "/previous"] = len(previous)
        fs.reserve(fd, scope.row["quota_bytes"], additions)
        # Crash recovery recognizes only a file already published by this exact staged operation.
        with fs.directory(fd, (".pao", "versions", str(ident)), create=True) as history:
            try:
                intent = fs.regular(history, "intent")[0]
            except FileNotFoundError:
                intent = None
            with fs.directory(fd, bits[:-1], create=True) as at:
                try:
                    old, _ = fs.regular(at, bits[-1])
                    prior = hashlib.sha256(old).hexdigest()
                except FileNotFoundError:
                    old = prior = None
                resumed = intent == row["sha256"].encode() and prior == row["sha256"]
                if not resumed:
                    if prior != row["expected_sha256"]:
                        raise HTTPException(409, "同名文件已存在或版本已变化")
                    if old is not None:
                        fs.immutable_file(history, "previous", old)
                    fs.immutable_file(history, "intent", row["sha256"].encode())
                    fs.publish(at, bits[-1], data, replace=prior is not None)
                if fs.regular(at, bits[-1])[0] != data:
                    raise ValueError("提交后校验失败")
            used = work.verify_tree(fd, scope.row["quota_bytes"])
    version = conn.execute(
        """SELECT coalesce(max(version),0)+1 v FROM workspace_file_stages WHERE binding_id=%s AND
                 project_id IS NOT DISTINCT FROM %s AND session_id IS NOT DISTINCT FROM %s AND task_run_id IS NOT DISTINCT FROM %s AND logical_path=%s""",
        (scope.row["id"], scope.project, scope.sid, scope.task_run, path),
    ).fetchone()["v"]
    op_id = audit(
        conn,
        scope,
        row["operation"],
        path,
        size=len(data),
        sha=row["sha256"],
        status="committed",
        ident=uuid5(ident, "commit"),
    )
    conn.execute(
        "UPDATE workspace_file_stages SET state='committed',payload=NULL,receipt_id=%s,version=%s WHERE id=%s",
        (op_id, version, ident),
    )
    conn.execute(
        "UPDATE bot_workspace_bindings SET used_bytes=%s WHERE id=%s",
        (used, scope.row["id"]),
    )
    return {
        "id": ident,
        "state": "committed",
        "path": path,
        "sha256": row["sha256"],
        "receipt_id": op_id,
        "version": version,
    }


def relocate(conn, scope, source, target, expected, action, ident):
    logical_path = target if action == "restore" else source
    if action != "restore":
        if not source.startswith("quarantine/"):
            check_writable(source)
        origin = physical(scope, source)
    else:
        origin = (".pao", "trash", str(ident))
    if action != "trash":
        if not (action == "restore" and target.startswith("quarantine/")):
            check_writable(target)
        destination = physical(scope, target)
    else:
        destination = (".pao", "trash", str(ident))
    if action == "move" and mime_for(source) != mime_for(target):
        raise HTTPException(422, "移动时须保留文件类型")
    if origin == destination:
        raise HTTPException(409, "目标与来源相同")
    marker_name = action + "-" + str(ident)
    fingerprint = (
        hashlib.sha256(
            json.dumps(
                [
                    action,
                    source,
                    target,
                    expected,
                    str(scope.row["id"]),
                    scope.row["generation"],
                    scope.project,
                    str(scope.sid),
                ],
                separators=(",", ":"),
            ).encode()
        )
        .hexdigest()
        .encode()
    )
    with (
        domain.bot_directory(scope.row) as (root, _),
        fs.directory(root, origin[:-1]) as src,
    ):
        try:
            data, original = fs.regular(src, origin[-1])
        except FileNotFoundError:
            # Only the original operation can finish a durable rename after a lost DB commit.
            with fs.directory(root, (".pao", "moves")) as records:
                if fs.regular(records, marker_name)[0] != fingerprint:
                    raise ValueError("移动回执不匹配")
            with fs.directory(root, destination[:-1]) as dst:
                data, _ = fs.regular(dst, destination[-1])
        else:
            if hashlib.sha256(data).hexdigest() != expected:
                raise HTTPException(409, "文件版本已变化")
            inspect_bytes(data, mime_for(logical_path))
            fs.reserve(
                root,
                scope.row["quota_bytes"],
                {
                    "/".join(destination): len(data),
                    ".pao/moves/" + marker_name: len(fingerprint),
                },
                remove=("/".join(origin),),
            )
            with fs.directory(root, destination[:-1], create=True) as dst:
                try:
                    os.stat(destination[-1], dir_fd=dst, follow_symlinks=False)
                except FileNotFoundError:
                    pass
                else:
                    raise HTTPException(409, "移动目标已存在")
                with fs.directory(root, (".pao", "moves"), create=True) as records:
                    fs.immutable_file(records, marker_name, fingerprint)
                fs.rename_new(src, origin[-1], dst, destination[-1])
                os.fsync(src)
                os.fsync(dst)
                data, arrived = fs.regular(dst, destination[-1])
                if (original.st_dev, original.st_ino) != (
                    arrived.st_dev,
                    arrived.st_ino,
                ):
                    raise ValueError("移动期间文件身份发生变化")
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError("文件指纹已变化")
    if action == "trash":
        conn.execute(
            """INSERT INTO workspace_trash(id,binding_id,generation,project_id,session_id,logical_path,sha256)
            VALUES(%s,%s,%s,%s,%s,%s,%s)""",
            (
                ident,
                scope.row["id"],
                scope.row["generation"],
                scope.project,
                scope.sid,
                source,
                expected,
            ),
        )
    if action == "restore":
        conn.execute(
            "UPDATE workspace_trash SET restored_at=now() WHERE id=%s", (ident,)
        )
    op_id = audit(conn, scope, action, logical_path, size=len(data), sha=expected)
    return {"id": ident, "receipt_id": op_id, "path": logical_path, "sha256": expected}


def trash_rows(conn, scope):
    return conn.execute(
        """SELECT id,logical_path,sha256 FROM workspace_trash WHERE binding_id=%s AND project_id IS NOT DISTINCT FROM %s
         AND session_id IS NOT DISTINCT FROM %s AND restored_at IS NULL ORDER BY created_at DESC""",
        (scope.row["id"], scope.project, scope.sid),
    ).fetchall()


def issue_capability(conn, scope, invocation):
    # Internal only. No HTTP issuer, transport or tool registration exists for DSH.
    if (
        not scope.sid
        or not conn.execute(
            """SELECT 1 FROM agent_invocations i JOIN agent_sessions s ON s.id=i.agent_session_id
          WHERE s.id=%s AND s.lease_id=i.claim_token AND i.id=%s AND i.status='running'
            AND s.closed_at IS NULL AND s.lease_expires_at>now()""",
            (scope.sid, invocation),
        ).fetchone()
    ):
        raise HTTPException(403, "调用没有活动租约")
    token = secrets.token_urlsafe(32)
    conn.execute(
        """INSERT INTO workspace_file_capabilities(digest,owner_id,bot_id,project_id,binding_id,generation,
        session_id,invocation_id,task_run_id,conversation_id,roots,operations,expires_at)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now()+interval '2 minutes')""",
        (
            hashlib.sha256(token.encode()).hexdigest(),
            db.OWNER,
            scope.row["bot_id"],
            scope.project,
            scope.row["id"],
            scope.row["generation"],
            scope.sid,
            invocation,
            scope.session["task_run_id"],
            scope.session["conversation_id"],
            ["input", "output", "tmp", "shared/reference"],
            ["list", "read_text", "create_text", "replace_text", "promote"],
        ),
    )
    return token


def revoke_capability(conn, scope, invocation):
    return conn.execute(
        """UPDATE workspace_file_capabilities SET revoked_at=now()
        WHERE owner_id=%s AND binding_id=%s AND project_id IS NOT DISTINCT FROM %s AND session_id=%s
        AND invocation_id=%s AND revoked_at IS NULL""",
        (db.OWNER, scope.row["id"], scope.project, scope.sid, invocation),
    ).rowcount


def capability(conn, token, invocation, operation, path):
    row = conn.execute(
        """SELECT c.* FROM workspace_file_capabilities c JOIN agent_invocations i ON i.id=c.invocation_id
        JOIN agent_sessions s ON s.id=c.session_id AND s.id=i.agent_session_id AND s.lease_id=i.claim_token WHERE c.digest=%s
        AND c.owner_id=%s AND c.invocation_id=%s AND i.status='running' AND s.closed_at IS NULL AND s.lease_expires_at>now()
        AND c.revoked_at IS NULL AND c.expires_at>now() FOR UPDATE OF c""",
        (hashlib.sha256(token.encode()).hexdigest(), db.OWNER, invocation),
    ).fetchone()
    if (
        not row
        or operation not in row["operations"]
        or not any(path == r or path.startswith(r + "/") for r in row["roots"])
    ):
        raise HTTPException(403, "文件授权无效")
    scope = authorize(
        conn, row["bot_id"], row["project_id"], row["session_id"], row["generation"]
    )
    physical(scope, path)
    if operation in ("create_text", "replace_text", "promote") and not path.startswith(
        ("output/", "tmp/")
    ):
        raise HTTPException(403, "授权目录只读")
    if operation == "promote" and not path.startswith("output/"):
        raise HTTPException(403, "仅可提交本会话输出")
    scope.actor, scope.invocation = "agent", invocation
    return scope
