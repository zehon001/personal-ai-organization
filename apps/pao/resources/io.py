"""Confine all traversals to open directory descriptors, including cleanup."""

from __future__ import annotations

import ctypes
import hashlib
import os
import re
import stat
import sys
import unicodedata
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException

DIR = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
READ = os.O_NOFOLLOW | os.O_RDONLY | os.O_NONBLOCK
MAX_FILE = 32 * 1024 * 1024


def require(ok, reason, status=409):
    if not ok:
        raise HTTPException(status, reason)


def iso(timestamp=None):
    date = (
        datetime.fromtimestamp(timestamp, UTC)
        if timestamp is not None
        else datetime.now(UTC)
    )
    return date.isoformat()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def identity(info):
    return f"{info.st_dev}:{info.st_ino}:{getattr(info, 'st_birthtime_ns', 0)}"


def key(name):
    return unicodedata.normalize("NFC", name).casefold()


def segment(name):
    require(
        isinstance(name, str)
        and name
        and name not in (".", "..")
        and not name.endswith((" ", "."))
        and not any(ch in name for ch in "/\\:")
        and not any(unicodedata.category(c).startswith("C") for c in name)
        and len(os.fsencode(name)) <= 255,
        "路径含不安全的名称",
        422,
    )
    return name


def parts(path):
    names = path.split("/")
    require(len(names) <= 32 and len(path) <= 2048, "路径层级过深", 422)
    return tuple(segment(name) for name in names)


def absolute(value):
    try:
        path = Path(value).expanduser()
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(422, "请选择有效目录") from exc
    require(
        path.is_absolute() and path.anchor == "/" and ".." not in path.parts,
        "请输入不包含上级跳转的绝对目录",
        422,
    )
    if sys.platform == "darwin" and path.parts[1:2] in (("var",), ("tmp",)):
        path = Path("/private") / path.relative_to("/")
    require(
        len(path.parts) >= 3
        and path != Path.home()
        and path.parts[1].lower()
        not in {"etc", "usr", "bin", "sbin", "sys", "system", "proc", "dev", "library"}
        and path.parts[:3] != ("/", "private", "etc"),
        "不能使用系统目录或主目录",
        422,
    )
    for name in path.parts[1:]:
        segment(name)
    return path


_PRIVATE = re.compile(
    r"(^\.(env(\..*)?|git|hg|svn|ssh|gnupg|aws|kube|npmrc|netrc|pypirc|docker|codex|dsh|config)$"
    r"|^id_(ed25519|rsa|ecdsa)|\.(pem|p12|pfx|key|keychain|sqlite|sqlite-wal)$"
    r"|^(tokens?|credentials?|auth|secrets?)\.(json|ya?ml|toml)$)",
    re.IGNORECASE,
)


def public(name):
    return not _PRIVATE.search(name)


def file_stat(fd, name):
    return os.stat(segment(name), dir_fd=fd, follow_symlinks=False)


def occupied(fd, name):
    target = key(segment(name))
    return any(key(existing) == target for existing in os.listdir(fd))


@contextmanager
def directory(path: Path, expected=None, *, create=False):
    require(path.anchor == "/", "需要绝对目录")
    fd = os.open("/", DIR)
    try:
        for name in path.parts[1:]:
            segment(name)
            if create:
                try:
                    os.mkdir(name, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(name, DIR, dir_fd=fd)
            os.close(fd)
            fd = child
        require(
            expected is None or identity(os.fstat(fd)) == expected,
            "目录身份已变化，请核验原位置",
        )
        yield fd
    finally:
        os.close(fd)


@contextmanager
def descend(parent, components):
    """Never re-resolve an authenticated workspace path by name."""
    fd = os.dup(parent)
    try:
        for name in components:
            child = os.open(segment(name), DIR, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def regular(fd, name, limit=MAX_FILE):
    info = file_stat(fd, name)
    require(
        stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "仅可读取无链接的普通文件"
    )
    require(info.st_size <= limit, "文件过大，超过本地读取限制", 413)
    with os.fdopen(os.open(name, READ, dir_fd=fd), "rb") as stream:
        before = os.fstat(stream.fileno())
        require(identity(info) == identity(before), "文件身份已变")
        data = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
        require(
            after.st_nlink == 1
            and after.st_ctime_ns == info.st_ctime_ns
            and len(data) == after.st_size <= limit,
            "读取过程中文件变化，请重试",
        )
    return data, info


def move(src_fd, src, dst_fd, dst, *, exchange=False):
    """Atomic rename, refusing to clobber any concurrent destination."""
    segment(src)
    segment(dst)
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        call, flag = libc.renameatx_np, 2 if exchange else 4
    else:
        call, flag = libc.renameat2, 2 if exchange else 1
    if call(src_fd, os.fsencode(src), dst_fd, os.fsencode(dst), flag):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))
    os.fsync(dst_fd)
    if src_fd != dst_fd:
        os.fsync(src_fd)


def write_new(fd, name, data, mode=0o600):
    segment(name)
    temp = ".pao-" + uuid4().hex
    raw = os.open(
        temp, os.O_CREAT | os.O_WRONLY | os.O_EXCL | os.O_NOFOLLOW, mode, dir_fd=fd
    )
    original = identity(os.fstat(raw))
    try:
        with os.fdopen(raw, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(raw)
        move(fd, temp, fd, name)
    except BaseException:
        try:
            if identity(file_stat(fd, temp)) == original:
                os.unlink(temp, dir_fd=fd)
        except FileNotFoundError:
            pass
        raise
    return original


@contextmanager
def accessible():
    try:
        yield
    except FileNotFoundError as exc:
        raise HTTPException(404, "未找到原文件或目录，请检查位置") from exc
    except FileExistsError as exc:
        raise HTTPException(409, "目标位置已有文件或目录，已停止写入") from exc
    except OSError as exc:
        raise HTTPException(409, "位置不可访问，请核对权限、链接和可用空间") from exc
