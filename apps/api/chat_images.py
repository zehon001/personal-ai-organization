"""Validate, normalize and bind image bytes to the authorized chat."""

import base64
import hashlib
import io
import os
from datetime import datetime
from uuid import UUID

from fastapi import HTTPException, Response
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel

from . import core, db

FORMATS = {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WEBP"}
MAX_PIXELS = 16_000_000


class ImageUpload(BaseModel):
    id: UUID
    mime_type: str
    byte_size: int
    checksum: str
    width: int
    height: int
    created_at: datetime


def byte_limit():
    return min(
        10 * 1024 * 1024, max(1, int(os.environ.get("PAO_MAX_IMAGE_BYTES", "10485760")))
    )


def invalid(message):
    return HTTPException(422, [{"path": "file", "message": message}])


def normalize(source, mime, *, output_mime=None, thumbnail=None):
    if mime not in FORMATS:
        raise invalid("请选择 PNG、JPEG 或 WebP 图片")
    if not source or len(source) > byte_limit():
        raise invalid(f"图片大小须在 1 字节至 {byte_limit() // 1024} KiB 之间")
    if b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE" in source:
        raise invalid("图片未通过内容检查")
    try:
        with Image.open(io.BytesIO(source), formats=[FORMATS[mime]]) as original:
            width, height = original.size
            if width * height > MAX_PIXELS or max(width, height) > 8192:
                raise invalid("图片像素数或尺寸超过上限")
            if getattr(original, "is_animated", False):
                raise invalid("请选择静态图片")
            original.verify()
        with Image.open(io.BytesIO(source), formats=[FORMATS[mime]]) as original:
            oriented = ImageOps.exif_transpose(original)
            target = output_mime or mime
            clean = oriented.convert("RGB" if target == "image/jpeg" else "RGBA")
            if thumbnail is not None:
                clean.thumbnail(thumbnail, Image.Resampling.LANCZOS)
            width, height = clean.size
            clean.info.clear()
            output = io.BytesIO()
            clean.save(output, format=FORMATS[target])
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        OSError,
        ValueError,
        SyntaxError,
    ):
        raise invalid("图片签名、MIME 或编码校验失败") from None
    raw = output.getvalue()
    if len(raw) > byte_limit():
        raise invalid("图片清理后超过存储上限")
    return raw, width, height


def store(conn, chat, source, mime):
    data, width, height = normalize(source, mime)
    return conn.execute(
        """INSERT INTO image_attachments(owner_id,conversation_id,project_id,mime_type,
             byte_size,checksum,width,height,bytes) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)
           RETURNING id,mime_type,byte_size,checksum,width,height,created_at""",
        (
            db.OWNER,
            chat["id"],
            chat["project_id"],
            mime,
            len(data),
            hashlib.sha256(data).hexdigest(),
            width,
            height,
            data,
        ),
    ).fetchone()


def bind(conn, chat, message_id, images):
    for item in images:
        updated = conn.execute(
            """UPDATE image_attachments SET message_id=%s WHERE id=%s AND owner_id=%s AND conversation_id=%s
               AND project_id IS NOT DISTINCT FROM %s AND message_id IS NULL
               AND created_at>=now()-interval '24 hours' RETURNING id""",
            (
                message_id,
                item["attachment_id"],
                db.OWNER,
                chat["id"],
                chat["project_id"],
            ),
        ).fetchone()
        if not updated:
            raise HTTPException(
                403, "图片不在当前会话授权范围、已使用或已过期，请重新上传"
            )


def data_for(conn, image_id):
    item = core.row(conn, "image_attachments", image_id)
    chat = core.conversation(conn, item["conversation_id"])
    if chat["project_id"] != item["project_id"]:
        raise HTTPException(403, "图片项目范围已变化")
    if item["message_id"] is None:
        raise HTTPException(404, "图片尚未绑定消息")
    if hashlib.sha256(item["bytes"]).hexdigest() != item["checksum"]:
        raise HTTPException(409, "图片校验失败")
    return item


def pending(conn, image_id, conversation_id):
    chat = core.conversation(conn, conversation_id)
    item = conn.execute(
        """SELECT * FROM image_attachments WHERE id=%s AND owner_id=%s
          AND conversation_id=%s AND project_id IS NOT DISTINCT FROM %s
          AND message_id IS NULL AND created_at>=now()-interval '24 hours'""",
        (image_id, db.OWNER, chat["id"], chat["project_id"]),
    ).fetchone()
    if not item:
        raise HTTPException(
            409, "原图片已使用、过期或不在当前会话授权范围，请重新选择或明确移除"
        )
    if hashlib.sha256(item["bytes"]).hexdigest() != item["checksum"]:
        raise HTTPException(409, "图片校验失败")
    return item


def download(conn, image_id, conversation_id=None):
    item = (
        pending(conn, image_id, conversation_id)
        if conversation_id
        else data_for(conn, image_id)
    )
    return image_response(item["bytes"], item["mime_type"])


def image_response(data, media_type):
    return Response(
        data,
        media_type=media_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


def vision_input(conn, blocks):
    result = []
    for item in blocks:
        if item["type"] == "image":
            image = data_for(conn, item["attachment_id"])
            uri = (
                "data:"
                + image["mime_type"]
                + ";base64,"
                + base64.b64encode(image["bytes"]).decode()
            )
            result.append({"type": "image_url", "image_url": {"url": uri}})
    return result


def cleanup():
    with db.transaction() as conn:
        conn.execute(
            """DELETE FROM image_attachments WHERE id IN (
               SELECT id FROM image_attachments WHERE message_id IS NULL AND created_at<now()-interval '24 hours'
               ORDER BY created_at LIMIT 100 FOR UPDATE SKIP LOCKED)
               AND message_id IS NULL"""
        )
