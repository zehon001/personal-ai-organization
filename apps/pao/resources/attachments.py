"""Bounded uploads. Access requires both the bot and its current file manifest."""

import io
import stat
import warnings
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from fastapi import HTTPException, Response
from PIL import Image

from .. import store
from .io import (
    accessible,
    directory,
    identity,
    occupied,
    regular,
    require,
    segment,
    sha,
    write_new,
)
from .workspace import pinned, private

UPLOAD_LIMIT = 8 * 1024 * 1024
MESSAGE_LIMIT = 24 * 1024 * 1024
IMAGE_TYPES = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "GIF": "image/gif",
    "WEBP": "image/webp",
}


def media(data):
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            with Image.open(io.BytesIO(data), formats=list(IMAGE_TYPES)) as img:
                require(img.width * img.height <= 24_000_000, "图片尺寸过大")
                mime = IMAGE_TYPES[img.format]
                img.verify()
                return mime
        except (Image.DecompressionBombWarning, Image.DecompressionBombError) as exc:
            raise HTTPException(413, "图片尺寸过大") from exc
        except (OSError, ValueError, SyntaxError):
            pass
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if b"\0" not in data:
        try:
            data.decode("utf-8")
            return "text/plain"
        except UnicodeError:
            pass
    return "application/octet-stream"


def upload(c, bot_id, conversation_id, name, data, content_type):
    segment(name)
    require(data and len(data) <= UPLOAD_LIMIT, "附件为空或超过 8 MiB", 413)
    mime = media(data)
    if mime == "text/plain" and Path(name).suffix.lower() in (".md", ".markdown"):
        mime = "text/markdown"
    if content_type.startswith("image/") or Path(name).suffix.lower() in (
        ".png",
        ".gif",
        ".jpg",
        ".jpeg",
        ".webp",
    ):
        require(mime in IMAGE_TYPES.values(), "图片无效，仅支持 PNG、JPEG、GIF、WebP")
    parent = private(c, bot_id, conversation_id, "attachments")
    with directory(parent, pinned(c, bot_id, parent)["identity"]) as fd:
        filename = name
        for n in range(2, 1002):
            if not occupied(fd, filename):
                break
            filename = f"{Path(name).stem} ({n}){Path(name).suffix}"
        else:
            raise HTTPException(409, "重名文件过多，请改名")
        info = write_new(fd, filename, data, 0o400)
        stored, check = regular(fd, filename)
        require(stored == data and info == identity(check), "受管副本校验失败")
    file_id = uuid4().hex
    c.execute(
        "INSERT INTO attachments VALUES (?,?,?,?,?,?,?,?,?)",
        (
            file_id,
            bot_id,
            conversation_id,
            name,
            mime,
            str((parent / filename).relative_to(store.root())),
            info,
            len(data),
            sha(data),
        ),
    )
    return meta(c, bot_id, [file_id])[0]


def _attachment(c, bot_id, file_id):
    row = c.execute(
        "SELECT * FROM attachments WHERE bot_id=? AND id=?", (bot_id, file_id)
    ).fetchone()
    require(row, "当前 Bot 无此附件", 404)
    return row


def meta(c, bot_id, ids):
    return [
        {k: row[k] for k in ("id", "name", "mime", "size", "sha256")}
        for row in (_attachment(c, bot_id, file_id) for file_id in ids)
    ]


def read_attachment(c, bot_id, file_id):
    row = _attachment(c, bot_id, file_id)
    path = store.root() / row["path"]
    require(path.is_relative_to(store.root() / "bots"), "附件位置异常")
    item = pinned(c, bot_id, path.parent)
    with directory(path.parent, item["identity"]) as fd:
        data, info = regular(fd, path.name, UPLOAD_LIMIT)
        require(
            identity(info) == row["identity"]
            and sha(data) == row["sha256"]
            and not info.st_mode & (stat.S_IWGRP | stat.S_IWOTH | stat.S_IWUSR),
            "附件已变动，请重新选择",
        )
    return row["name"], data, str(path)


def files(c, bot_id, ids):
    require(
        len(ids) <= 12 and len(set(ids)) == len(ids),
        "每条消息最多 12 个不重复的附件",
        422,
    )
    result = meta(c, bot_id, ids)
    require(
        sum(item["size"] for item in result) <= MESSAGE_LIMIT,
        "消息附件合计超过 24 MiB",
        413,
    )
    with accessible():
        for item in result:
            _, _, item["path"] = read_attachment(c, bot_id, item["id"])
    return result


def serve(name, data, download):
    mime = media(data)
    inline = not download and (mime == "text/plain" or mime in IMAGE_TYPES.values())
    disposition = "inline" if inline else "attachment"
    return Response(
        data,
        media_type=mime if inline else "application/octet-stream",
        headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(name, safe='')}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )
