"""Bot-scoped, immutable image assets referenced by versioned Profiles."""

import hashlib
import os
import re
from contextlib import contextmanager
from pathlib import Path

from fastapi import HTTPException
from pydantic import BaseModel

from . import chat_images
from . import workspace_files as fs

ROOT = Path(__file__).resolve().parents[2] / ".local"
ID = re.compile(r"avatar-[a-f0-9]{64}")
FIELD = "role_card.identity.avatar_asset_id"
MAX_BYTES = 5 * 1024 * 1024


class AvatarUpload(BaseModel):
    avatar_asset_id: str


def byte_limit():
    return min(MAX_BYTES, chat_images.byte_limit())


def managed(asset_id):
    return bool(asset_id and ID.fullmatch(asset_id))


@contextmanager
def bot_directory(bot_id, *, create=False):
    location = Path(os.environ.get("PAO_AVATAR_ROOT", ROOT))
    if create:
        location.mkdir(mode=0o700, exist_ok=True)
    with fs.absolute_directory(location) as root:
        fs.check(os.fstat(root), folder=True)
        with fs.directory(root, ("bot-avatars", str(bot_id)), create=create) as bot:
            yield bot


def identifier(data):
    return "avatar-" + hashlib.sha256(data).hexdigest()


def store(bot_id, source, mime):
    if len(source) > byte_limit():
        raise chat_images.invalid("头像超过上传大小上限")
    data, _, _ = chat_images.normalize(
        source, mime, output_mime="image/png", thumbnail=(512, 512)
    )
    asset_id = identifier(data)
    try:
        with bot_directory(bot_id, create=True) as bot:
            fs.immutable_file(bot, asset_id + ".png", data)
    except (OSError, ValueError):
        raise HTTPException(409, "头像保存失败，请检查本地存储") from None
    return AvatarUpload(avatar_asset_id=asset_id)


def read(bot_id, asset_id):
    if not managed(asset_id):
        raise FileNotFoundError
    with bot_directory(bot_id) as bot:
        data, _ = fs.regular(bot, asset_id + ".png")
    if identifier(data) != asset_id:
        raise ValueError("头像内容与引用不符")
    return data


def present(bot_id, asset_id):
    try:
        read(bot_id, asset_id)
    except (OSError, ValueError):
        return False
    return True


def download(bot_id, asset_id):
    try:
        data = read(bot_id, asset_id)
    except FileNotFoundError:
        raise HTTPException(404, "此成员没有该头像") from None
    except (OSError, ValueError):
        raise HTTPException(409, "头像校验失败") from None
    return chat_images.image_response(data, "image/png")
