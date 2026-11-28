"""Descriptor-relative I/O shared by inventory, migration and the Workspace File Gateway."""

import hashlib
import os
import stat
import unicodedata
from contextlib import contextmanager
from pathlib import Path

DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
READ = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
MAX_DEPTH = 12
MAX_ENTRIES = 8192
MAX_FILE = 8 * 1024 * 1024


def parts(path, *, empty=False):
    if empty and path == "":
        return ()
    items = path.split("/")
    if (
        len(items) > MAX_DEPTH
        or len(path) > 1024
        or any(p in ("", ".", "..") or len(os.fsencode(p)) > 255 for p in items)
        or "\\" in path
        or path != unicodedata.normalize("NFC", path)
        or any(unicodedata.category(c).startswith("C") for c in path)
    ):
        raise ValueError("逻辑路径无效")
    return tuple(items)


def check(info, *, folder):
    if info.st_uid != os.getuid() or info.st_mode & 0o7077:
        raise ValueError("工作区所有者或权限异常")
    if not (
        stat.S_ISDIR(info.st_mode)
        if folder
        else stat.S_ISREG(info.st_mode)
        and info.st_nlink == 1
        and info.st_size <= MAX_FILE
    ):
        raise ValueError("工作区文件类型、链接数或大小异常")


def exact_name(fd, name):
    if parts(name) != (name,):
        raise ValueError("文件名无效")
    for other in os.listdir(fd):
        if (
            other != name
            and unicodedata.normalize("NFC", other).casefold() == name.casefold()
        ):
            raise ValueError("文件名存在归一化或大小写冲突")


@contextmanager
def absolute_directory(path):
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts or path == Path("/"):
        raise ValueError("工作区位置无效")
    fd = os.open("/", DIR)
    try:
        for part in path.parts[1:]:
            child = os.open(part, DIR, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


@contextmanager
def directory(parent, components, *, create=False):
    fd = os.dup(parent)
    try:
        for part in components:
            if parts(part) != (part,):
                raise ValueError("目录名无效")
            exact_name(fd, part)
            if create:
                try:
                    os.mkdir(part, mode=0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(part, DIR, dir_fd=fd)
            os.close(fd)
            fd = child
            check(os.fstat(fd), folder=True)
        yield fd
    finally:
        os.close(fd)


def regular(fd, name, limit=MAX_FILE):
    if parts(name) != (name,):
        raise ValueError("文件名无效")
    exact_name(fd, name)
    original = os.stat(name, dir_fd=fd, follow_symlinks=False)
    check(original, folder=False)
    with os.fdopen(os.open(name, READ, dir_fd=fd), "rb") as stream:
        info = os.fstat(stream.fileno())
        check(info, folder=False)
        if (original.st_dev, original.st_ino) != (info.st_dev, info.st_ino):
            raise ValueError("打开期间文件身份发生变化")
        if info.st_size > limit:
            raise ValueError("文件超过读取限制")
        data = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
        check(after, folder=False)
        if (info.st_ctime_ns, info.st_size) != (after.st_ctime_ns, len(data)):
            raise ValueError("读取期间文件已变化")
        return data, info


def scan(fd, quota):
    entries = {}
    total = 0

    def visit(at, prefix):
        nonlocal total
        check(os.fstat(at), folder=True)
        names = set()
        for name in sorted(os.listdir(at)):
            path = "/".join((*prefix, name))
            components = parts(path)
            normalized = name.casefold()
            if normalized in names or len(entries) >= MAX_ENTRIES:
                raise ValueError("目录存在重名或超出条目限制")
            names.add(normalized)
            info = os.stat(name, dir_fd=at, follow_symlinks=False)
            folder = stat.S_ISDIR(info.st_mode)
            check(info, folder=folder)
            digest = None
            if not folder:
                data, info = regular(at, name)
                total += len(data)
                if total > quota:
                    raise ValueError("工作区超出配额")
                digest = hashlib.sha256(data).hexdigest()
            entries[path] = {
                "type": "directory" if folder else "file",
                "owner": "self",
                "mode": stat.S_IMODE(info.st_mode),
                "links": info.st_nlink,
                "mtime_ns": info.st_mtime_ns,
                "bytes": 0 if folder else info.st_size,
                "sha256": digest,
            }
            if folder:
                with directory(at, (name,)) as child:
                    visit(child, components)

    visit(fd, ())
    return entries


def rename_new(src_fd, src, dst_fd, dst):
    """Atomic no-clobber publication for macOS and Linux."""
    import ctypes
    import sys

    exact_name(dst_fd, dst)
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        call, flag = libc.renameatx_np, 4  # RENAME_EXCL
    else:
        call, flag = libc.renameat2, 1  # RENAME_NOREPLACE
    if call(src_fd, os.fsencode(src), dst_fd, os.fsencode(dst), flag) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def publish(fd, name, data, *, mode=0o600, replace=False):
    from uuid import uuid4

    if parts(name) != (name,) or len(data) > MAX_FILE:
        raise ValueError("文件名或大小无效")
    exact_name(fd, name)
    temp = ".pao-tmp-" + uuid4().hex
    raw = os.open(
        temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, mode, dir_fd=fd
    )
    try:
        with os.fdopen(raw, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fchmod(raw, mode)
            os.fsync(raw)
        if replace:
            os.replace(temp, name, src_dir_fd=fd, dst_dir_fd=fd)
        else:
            rename_new(fd, temp, fd, name)
        os.fsync(fd)
    finally:
        try:
            os.unlink(temp, dir_fd=fd)
        except FileNotFoundError:
            pass


def immutable_file(fd, name, data, mode=0o400):
    try:
        saved, info = regular(fd, name)
    except FileNotFoundError:
        publish(fd, name, data, mode=mode)
    else:
        if saved != data or stat.S_IMODE(info.st_mode) != mode:
            raise ValueError("已登记文件的内容或权限发生变化")


def reserve(fd, quota, additions, *, remove=()):
    """Check physical depth, entry count and final bytes before creating directories or content."""
    entries = scan(fd, quota)
    sizes = {path: item["bytes"] for path, item in entries.items()}
    for path in remove:
        sizes.pop(path, None)
    for path, size in additions.items():
        components = parts(path)
        for end in range(1, len(components)):
            sizes.setdefault("/".join(components[:end]), 0)
        sizes[path] = size
    if len(sizes) > MAX_ENTRIES or sum(sizes.values()) > quota:
        raise ValueError("工作区条目或容量超限")
