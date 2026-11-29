"""Validate and persist message-bound UTF-8 inputs in the message transaction."""

from fastapi import HTTPException

from .runtime import digest

MAX_FILE_BYTES = 65536
MAX_MESSAGE_BYTES = 262144
MAX_FILES = 10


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
