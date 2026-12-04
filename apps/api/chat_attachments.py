"""Message-bound inputs and disposable, read-only projections for a native turn."""

import os
import stat
from uuid import UUID

from fastapi import HTTPException
from pydantic import TypeAdapter, ValidationError

from .runtime import digest

MAX_FILE_BYTES = 65536
MAX_MESSAGE_BYTES = 262144
MAX_FILES = 10


def resolve_refs(conn, chat, thread_id, recipients, references):
    from . import core, models
    from . import workspace_gateway as gateway

    def text_input(name, mime, content):
        try:
            return models.AttachmentInput(name=name, mime_type=mime, content=content)
        except ValidationError:
            raise HTTPException(
                422, "所选文件不符合聊天附件的名称、UTF-8 文本或 64 KiB 限制"
            ) from None

    resolved = []
    for ref in references:
        if ref.kind == "history":
            attachment = core.row(conn, "message_attachments", ref.attachment_id)
            source = core.row(conn, "messages", attachment["message_id"])
            core.conversation(conn, source["conversation_id"])
            if (
                source["conversation_id"] != chat["id"]
                or source["thread_id"] != thread_id
            ):
                raise HTTPException(403, "历史附件不属于当前 Conversation／Thread")
            bots = {
                r["bot_id"]
                for r in conn.execute(
                    "SELECT bot_id FROM chat_invocations WHERE user_message_id=%s",
                    (source["id"],),
                )
            }
            if not set(recipients) <= bots:
                raise HTTPException(403, "当前接收 Bot 没有原附件的会话授权")
            if (
                attachment["checksum"] != ref.checksum
                or digest(attachment["content"]) != ref.checksum
            ):
                raise HTTPException(409, "历史附件校验值已变化")
            resolved.append(
                text_input(
                    attachment["name"], attachment["mime_type"], attachment["content"]
                )
            )
        else:
            if set(recipients) != {ref.bot_id} or ref.project_id != chat["project_id"]:
                raise HTTPException(403, "Workspace 文件与接收 Bot 或项目范围不一致")
            scope = gateway.authorize(
                conn, ref.bot_id, ref.project_id, ref.session_id, ref.generation
            )
            if scope.session and scope.session["kind"] == "chat":
                source_thread = (
                    scope.session["scope_key"].removeprefix("thread:")
                    if scope.session["scope_key"].startswith("thread:")
                    else None
                )
                if scope.session["conversation_id"] != chat["id"] or source_thread != (
                    str(thread_id) if thread_id else None
                ):
                    raise HTTPException(403, "会话文件不属于目标 Conversation／Thread")
            data, meta = gateway.read(conn, scope, ref.path, "read_text")
            if meta["sha256"] != ref.sha256:
                raise HTTPException(409, "选中的 Workspace 文件版本已变化，请重新选择")
            if not meta["name"].endswith((".txt", ".md")):
                raise HTTPException(422, "聊天仅支持 .txt / .md 文件")
            if not 1 <= len(data) <= MAX_FILE_BYTES:
                raise HTTPException(422, "聊天附件须在 1 字节至 64 KiB 之间")
            resolved.append(
                text_input(
                    meta["name"],
                    "text/markdown" if meta["name"].endswith(".md") else "text/plain",
                    gateway.safe_text(data),
                )
            )
    validate(resolved)
    return resolved


def recheck_sources(conn, job, user):
    from . import core, models

    refs = user["content"].get("attachment_sources", [])
    if refs:
        adapter = TypeAdapter(list[models.AttachmentRef])
        try:
            parsed = adapter.validate_python(refs)
        except ValidationError:
            raise HTTPException(409, "附件来源记录损坏，请核验原消息") from None
        resolve_refs(
            conn,
            core.conversation(conn, job["conversation_id"]),
            user["thread_id"],
            [job["bot_id"]],
            parsed,
        )


def validate(attachments, image_count=0):
    from apps.extensions.assets import inspect_content

    if len(attachments) + image_count > MAX_FILES:
        raise HTTPException(422, "每条消息最多 10 个附件（含图片）")
    total = 0
    for item in attachments:
        inspect_content(item.name, item.content)
        try:
            size = len(item.content.encode("utf-8"))
        except UnicodeEncodeError:
            raise HTTPException(422, "附件必须是有效的 UTF-8 文本") from None
        suffix = ".md" if item.mime_type == "text/markdown" else ".txt"
        if (
            not item.name.endswith(suffix)
            or not 1 <= size <= MAX_FILE_BYTES
            or any(ord(ch) < 32 and ch not in "\n\t\r" for ch in item.content)
        ):
            raise HTTPException(
                422, "只支持 64 KiB 以内、类型与扩展名匹配的 UTF-8 .txt 或 .md 附件"
            )
        if (
            "EICAR-STANDARD-ANTIVIRUS-TEST-FILE" in item.content
            or "<script" in item.content.lower()
        ):
            raise HTTPException(422, "文本附件未通过内容检查")
        total += size
    if total > MAX_MESSAGE_BYTES:
        raise HTTPException(422, "单条消息的文本附件总大小不能超过 256 KiB")


def insert(conn, message_id, attachments):
    return [
        conn.execute(
            """INSERT INTO message_attachments(message_id,name,mime_type,content,byte_size,checksum)
               VALUES(%s,%s,%s,%s,%s,%s) RETURNING id,message_id,name,mime_type,byte_size,checksum,scanned_at""",
            (
                message_id,
                item.name,
                item.mime_type,
                item.content,
                len(item.content.encode("utf-8")),
                digest(item.content),
            ),
        ).fetchone()
        for item in attachments
    ]


def _inputs(conn, job, session, *, staging):
    from . import agent_sessions, db, workspace_gateway
    from . import workspace_domain as domain

    linked = conn.execute(
        """SELECT i.user_message_id,i.reply_message_id,i.conversation_id,i.bot_id,i.attempt,
                  i.agent_invocation_id,m.thread_id,m.sender_type,a.agent_session_id,
                  a.status AS native_status,a.outcome_certainty,a.claim_token
           FROM chat_invocations i JOIN messages m ON m.id=i.user_message_id
           JOIN agent_invocations a ON a.id=i.agent_invocation_id
           WHERE i.id=%s""",
        (job["invocation_id"],),
    ).fetchone()
    if not linked or any(
        str(linked[column]) != str(job[field])
        for column, field in (
            ("user_message_id", "user_message_id"),
            ("reply_message_id", "message_id"),
            ("conversation_id", "conversation_id"),
            ("bot_id", "bot_id"),
            ("agent_invocation_id", "agent_invocation_id"),
            ("attempt", "attempt"),
        )
    ):
        raise HTTPException(403, "附件不属于本次消息调用")
    current = (
        agent_sessions.session(conn, session["id"])
        if staging
        else conn.execute(
            "SELECT * FROM agent_sessions WHERE id=%s AND owner_id=%s",
            (session["id"], db.OWNER),
        ).fetchone()
    )
    if not current:
        raise HTTPException(403, "附件会话不属于当前所有者")
    expected_key = (
        f"thread:{linked['thread_id']}"
        if linked["thread_id"]
        else f"message:{linked['user_message_id']}:{linked['attempt']}"
    )
    if (
        linked["sender_type"] != "owner"
        or current["kind"] != "chat"
        or current["id"] != linked["agent_session_id"]
        or current["conversation_id"] != linked["conversation_id"]
        or current["bot_id"] != linked["bot_id"]
        or current["project_id"] != job["project_id"]
        or current["scope_key"]
        not in ((expected_key,) if linked["thread_id"] else ("main", expected_key))
    ):
        raise HTTPException(403, "附件超出当前 Agent 会话范围")
    if staging and (
        current["closed_at"]
        or current["lease_id"] != linked["claim_token"]
        or not linked["claim_token"]
        or not conn.execute(
            "SELECT %s > clock_timestamp() AS live", (current["lease_expires_at"],)
        ).fetchone()["live"]
        or linked["native_status"] != "running"
    ):
        raise HTTPException(409, "附件暂存需要当前调用的活动会话租约")
    generation = current["workspace_generation"]
    if generation is None:
        raise HTTPException(409, "历史会话缺少工作区代次，请重置上下文")
    if staging:
        scope = workspace_gateway.authorize(
            conn,
            current["bot_id"],
            current["project_id"],
            current["id"],
            generation,
        )
    else:
        # Revoking access must still allow removal of this Owner's exact private projection.
        domain.lock(conn, current["bot_id"])
        binding = domain.resolve_binding(conn, current["bot_id"])
        if (
            not binding
            or binding["id"] != current["workspace_binding_id"]
            or binding["generation"] != generation
        ):
            raise HTTPException(409, "附件所属工作区绑定或代次已变化")
        scope = workspace_gateway.Scope(binding, current["project_id"], current)
    files = conn.execute(
        "SELECT * FROM message_attachments WHERE message_id=%s ORDER BY scanned_at,id",
        (linked["user_message_id"],),
    ).fetchall()
    folder = str(UUID(str(linked["user_message_id"])))
    inputs = []
    for item in files:
        data = item["content"].encode("utf-8")
        sha = digest(item["content"])
        if len(data) != item["byte_size"] or sha != item["checksum"]:
            raise HTTPException(409, "消息附件完整性检查失败")
        suffix = ".md" if item["mime_type"] == "text/markdown" else ".txt"
        inputs.append(
            (
                {
                    "attachmentId": str(item["id"]),
                    "name": item["name"],
                    "mimeType": item["mime_type"],
                    "bytes": len(data),
                    "sha256": sha,
                    "path": f"input/{folder}/{item['id']}{suffix}",
                },
                data,
            )
        )
    return scope, linked, folder, inputs


def _remove_known(at, inputs):
    from . import workspace_files as fs

    for descriptor, expected in inputs:
        name = descriptor["path"].rsplit("/", 1)[1]
        try:
            saved, info = fs.regular(at, name, MAX_FILE_BYTES)
        except FileNotFoundError:
            continue
        if saved != expected or stat.S_IMODE(info.st_mode) != 0o400:
            raise ValueError("附件临时文件内容或权限已变化")
        os.unlink(name, dir_fd=at)


def stage_inputs(conn, job, session):
    """Project only this invocation's source message; repeated calls verify the same files."""
    from . import managed_workspaces as work
    from . import workspace_domain as domain
    from . import workspace_files as fs
    from . import workspace_gateway as gateway

    scope, _, folder, inputs = _inputs(conn, job, session, staging=True)
    if not inputs:
        return []
    try:
        bits = gateway.physical(scope, "input")
        with domain.bot_directory(scope.row) as (root, _):
            fs.reserve(
                root,
                scope.row["quota_bytes"],
                {
                    "/".join(
                        (*bits, folder, descriptor["path"].rsplit("/", 1)[1])
                    ): len(data)
                    for descriptor, data in inputs
                },
            )
            with fs.directory(root, bits) as parent:
                fresh = folder not in os.listdir(parent)
                created = []
                try:
                    with fs.directory(parent, (folder,), create=True) as at:
                        for descriptor, data in inputs:
                            name = descriptor["path"].rsplit("/", 1)[1]
                            try:
                                fs.regular(at, name, MAX_FILE_BYTES)
                            except FileNotFoundError:
                                created.append((descriptor, data))
                            try:
                                fs.immutable_file(at, name, data)
                            except FileExistsError:
                                fs.immutable_file(at, name, data)
                except (ValueError, OSError):
                    try:
                        with fs.directory(parent, (folder,)) as at:
                            _remove_known(at, created)
                        if fresh:
                            os.rmdir(folder, dir_fd=parent)
                    except (ValueError, OSError):
                        pass
                    raise
            used = work.verify_tree(root, scope.row["quota_bytes"])
        conn.execute(
            "UPDATE bot_workspace_bindings SET used_bytes=%s WHERE id=%s",
            (used, scope.row["id"]),
        )
    except (ValueError, OSError):
        raise HTTPException(
            409, "附件临时文件路径、权限、完整性或配额检查失败"
        ) from None
    return [descriptor for descriptor, _ in inputs]


def cleanup_inputs(conn, job, session):
    """Remove disposable projections only after the native invocation has a known terminal state."""
    from . import managed_workspaces as work
    from . import workspace_domain as domain
    from . import workspace_files as fs
    from . import workspace_gateway as gateway

    scope, linked, folder, inputs = _inputs(conn, job, session, staging=False)
    if (
        not inputs
        or linked["native_status"] not in ("completed", "failed", "interrupted")
        or linked["outcome_certainty"] == "unknown"
    ):
        return
    try:
        bits = gateway.physical(scope, "input")
        with domain.bot_directory(scope.row) as (root, _):
            with fs.directory(root, bits) as parent:
                try:
                    with fs.directory(parent, (folder,)) as at:
                        _remove_known(at, inputs)
                    os.rmdir(folder, dir_fd=parent)
                except FileNotFoundError:
                    pass
            used = work.verify_tree(root, scope.row["quota_bytes"])
        conn.execute(
            "UPDATE bot_workspace_bindings SET used_bytes=%s WHERE id=%s",
            (used, scope.row["id"]),
        )
    except (ValueError, OSError):
        raise HTTPException(409, "附件临时文件清理或完整性检查失败") from None
