"""Export private, managed Bot directories and verify a restore into a fresh directory."""

import hashlib
import os
import stat
import tarfile

from psycopg.rows import dict_row

from apps.api import managed_workspaces as work


def write_archive(c, destination):
    manifest = {}
    with c.cursor(row_factory=dict_row) as cur:
        roots = cur.execute(
            "SELECT * FROM bot_workspace_bindings WHERE absolute_path IS NOT NULL ORDER BY bot_id"
        ).fetchall()
    with tarfile.open(destination, "x:gz") as archive:

        def copy(fd, relative):
            for entry in work.entries(fd):
                name = relative + "/" + entry.name
                if entry.directory:
                    info = tarfile.TarInfo(name)
                    info.type, info.mode = tarfile.DIRTYPE, 0o700
                    archive.addfile(info)
                    manifest[name] = None
                    with work.directory(fd, (entry.name,)) as child:
                        copy(child, name)
                    continue
                raw = os.open(
                    entry.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd
                )
                with os.fdopen(raw, "rb") as stream:
                    meta = os.fstat(raw)
                    if (
                        not stat.S_ISREG(meta.st_mode)
                        or meta.st_nlink != 1
                        or meta.st_uid != os.getuid()
                        or meta.st_mode & 0o077
                        or meta.st_size > work.MAX_FILE
                    ):
                        raise ValueError("备份源含不允许的文件")
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                    stream.seek(0)
                    info = tarfile.TarInfo(name)
                    info.mode, info.size = stat.S_IMODE(meta.st_mode), meta.st_size
                    archive.addfile(info, stream)
                    manifest[name] = digest

        for row in roots:
            work.lock(c, row["bot_id"])
            with work.bot_directory(row) as (fd, _):
                work.verify_tree(fd, row["quota_bytes"])
                copy(fd, row["root_key"])
    destination.chmod(0o600)
    return manifest


def verify_restore(archive_path, target, manifest):
    target.mkdir(mode=0o700)
    restored = {}
    with tarfile.open(archive_path, "r:gz") as archive:
        for entry in archive:
            name = entry.name
            if (
                name in restored
                or name not in manifest
                or any(p in (".", "..", "") for p in name.split("/"))
            ):
                raise ValueError("归档包含无效路径")
            path = target / name
            if entry.isdir():
                path.mkdir(mode=0o700, parents=True, exist_ok=True)
                restored[name] = None
            elif entry.isreg() and entry.size <= work.MAX_FILE:
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with archive.extractfile(entry) as src, path.open("xb") as dst:
                    dst.write(src.read(work.MAX_FILE + 1))
                path.chmod(entry.mode & 0o700)
                with path.open("rb") as saved:
                    restored[name] = hashlib.file_digest(saved, "sha256").hexdigest()
            else:
                raise ValueError("归档文件类型无效")
    if manifest != restored:
        raise ValueError("恢复后的目录清单或内容指纹不一致")
    return len(restored)
