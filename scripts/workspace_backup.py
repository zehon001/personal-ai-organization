"""Backup authoritative and retained workspaces, with a separately portable integrity manifest."""

import hashlib
import io
import os
import stat
import tarfile
from contextlib import contextmanager
from pathlib import Path

from psycopg.rows import dict_row

from apps.api import (
    workspace_domain as domain,
)
from apps.api import (
    workspace_files as fs,
)


@contextmanager
def freeze(conn):
    # Acquire writer locks on a different connection before the exporter's first snapshot.
    conn.execute("SELECT pg_advisory_xact_lock(71305)")
    for (bot,) in conn.execute(
        "SELECT bot_id FROM bot_workspace_bindings ORDER BY bot_id"
    ):
        domain.lock(conn, bot)
    yield


def locations(conn, row):
    paths = {str(domain.location(row)): row["root_key"]} if row["absolute_path"] else {}
    plans = conn.execute(
        """SELECT * FROM workspace_migrations WHERE binding_id=%s AND applied_at IS NOT NULL ORDER BY applied_at""",
        (row["id"],),
    ).fetchall()
    for p in plans:
        prefix = f"retained/{row['bot_id']}/{p['id']}/"
        for name, source in p["sources"].items():
            if p["manifest"][name] is not None:
                paths.setdefault(source, prefix + name)
        target = domain.migration_target(row, p)
        paths.setdefault(target["absolute_path"], prefix + "copy")
    if row["schema_version"] == 1 or not row["absolute_path"]:
        for name, source in domain.legacy_studio(conn, row["bot_id"]).items():
            if os.path.lexists(source):
                paths.setdefault(source, f"retained/{row['bot_id']}/legacy/{name}")
    return paths


def readable_file(parent, name):
    original = os.stat(name, dir_fd=parent, follow_symlinks=False)
    if (
        original.st_uid != os.getuid()
        or not stat.S_ISREG(original.st_mode)
        or original.st_nlink != 1
        or original.st_size > fs.MAX_FILE
    ):
        raise ValueError("备份源文件的所有者、类型或大小异常")
    with os.fdopen(os.open(name, fs.READ, dir_fd=parent), "rb") as stream:
        current = os.fstat(stream.fileno())
        if (current.st_dev, current.st_ino) != (original.st_dev, original.st_ino):
            raise ValueError("备份源文件的身份已变化")
        data = stream.read(fs.MAX_FILE + 1)
        after = os.fstat(stream.fileno())
        if len(data) != original.st_size or after.st_ctime_ns != original.st_ctime_ns:
            raise ValueError("备份期间文件已变化")
        return data, original


def archive_entries(root, quota):
    count = consumed = 0

    def visit(fd, location):
        nonlocal count, consumed
        info = os.fstat(fd)
        if info.st_uid != os.getuid():
            raise ValueError("备份源目录的所有者异常")
        yield location, info, None
        for name in sorted(os.listdir(fd)):
            child = location + "/" + name if location else name
            fs.parts(child)
            fs.exact_name(fd, name)
            count += 1
            if count > fs.MAX_ENTRIES:
                raise ValueError("工作区备份超出目录限制")
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if stat.S_ISDIR(info.st_mode):
                at = os.open(name, fs.DIR, dir_fd=fd)
                try:
                    yield from visit(at, child)
                finally:
                    os.close(at)
            else:
                data, info = readable_file(fd, name)
                consumed += len(data)
                if consumed > quota:
                    raise ValueError("工作区备份超出已登记配额")
                yield child, info, data

    return visit(root, "")


def write_archive(conn, destination):
    manifest = {}
    with (
        conn.cursor(row_factory=dict_row) as cur,
        tarfile.open(destination, "x:gz") as archive,
    ):
        roots = cur.execute(
            "SELECT * FROM bot_workspace_bindings ORDER BY bot_id"
        ).fetchall()
        for row in roots:
            for path, prefix in locations(cur, row).items():
                with fs.absolute_directory(path) as fd:
                    for logical, original, data in archive_entries(
                        fd, row["quota_bytes"]
                    ):
                        name = prefix + ("/" + logical if logical else "")
                        if name in manifest:
                            raise ValueError("工作区归档定位重叠")
                        mode = stat.S_IMODE(original.st_mode)
                        restored_mode = mode & 0o700
                        digest = (
                            hashlib.sha256(data).hexdigest()
                            if data is not None
                            else None
                        )
                        info = tarfile.TarInfo(name)
                        info.mode, info.size = (
                            mode,
                            len(data) if data is not None else 0,
                        )
                        info.mtime = original.st_mtime_ns // 1_000_000_000
                        info.pax_headers["PAO.mtime_ns"] = str(original.st_mtime_ns)
                        if data is None:
                            info.type = tarfile.DIRTYPE
                        archive.addfile(
                            info, io.BytesIO(data) if data is not None else None
                        )
                        manifest[name] = {
                            "type": "directory" if data is None else "file",
                            "mode": mode,
                            "restore_mode": restored_mode,
                            "bytes": info.size,
                            "sha256": digest,
                            "mtime_ns": original.st_mtime_ns,
                        }
                        if not logical:
                            manifest[name]["source_path"] = str(path)
    destination.chmod(0o600)
    return manifest


def verify_restore(archive_path, target, manifest):
    target.mkdir(mode=0o700)
    restored = {}
    directories = []
    with (
        tarfile.open(archive_path, "r:gz") as archive,
        fs.absolute_directory(target) as root,
    ):
        for entry in archive:
            name = entry.name
            bits = tuple(name.split("/"))
            if (
                name in restored
                or name not in manifest
                or len(bits) > fs.MAX_DEPTH + 5
                or any(fs.parts(p) != (p,) for p in bits)
            ):
                raise ValueError("归档路径、重复条目或清单异常")
            spec = manifest[name]
            mode = spec["restore_mode"]
            if (
                entry.mode != spec["mode"]
                or mode != entry.mode & 0o700
                or entry.size != spec["bytes"]
                or entry.pax_headers.get("PAO.mtime_ns") != str(spec["mtime_ns"])
            ):
                raise ValueError("归档权限或大小不符")
            if entry.isdir() and spec["type"] == "directory":
                with fs.directory(root, bits, create=True):
                    pass
                directories.append((name, bits, mode, spec["mtime_ns"]))
                digest = None
            elif entry.isreg() and spec["type"] == "file" and entry.size <= fs.MAX_FILE:
                with (
                    archive.extractfile(entry) as source,
                    fs.directory(root, bits[:-1], create=True) as parent,
                ):
                    data = source.read(fs.MAX_FILE + 1)
                    fs.publish(parent, bits[-1], data, mode=mode)
                    os.utime(
                        bits[-1],
                        dir_fd=parent,
                        follow_symlinks=False,
                        ns=(spec["mtime_ns"], spec["mtime_ns"]),
                    )
                    saved, info = fs.regular(parent, bits[-1])
                    if (
                        info.st_mtime_ns != spec["mtime_ns"]
                        or stat.S_IMODE(info.st_mode) != mode
                    ):
                        raise ValueError("恢复文件的元数据不符")
                    digest = hashlib.sha256(saved).hexdigest()
            else:
                raise ValueError("归档文件类型无效")
            restored[name] = {**spec, "sha256": digest}
        for name, bits, mode, mtime in reversed(directories):
            with fs.directory(root, bits) as at:
                os.fchmod(at, mode)
                os.utime(at, ns=(mtime, mtime))
                info = os.fstat(at)
                if stat.S_IMODE(info.st_mode) != mode or info.st_mtime_ns != mtime:
                    raise ValueError("恢复目录的元数据不符")
    if manifest != restored:
        raise ValueError("恢复后的目录清单或内容指纹不一致")
    return len(restored)


def main():
    import argparse
    import json

    parser = argparse.ArgumentParser(
        description="把已有工作区归档恢复到一个新建的私有目录，并校验清单"
    )
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--manifest-sha256", help="原备份回执的 SHA-256")
    args = parser.parse_args()
    raw = args.manifest.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if args.manifest_sha256 and digest != args.manifest_sha256:
        parser.error("清单与备份回执的 SHA-256 不符")
    count = verify_restore(args.archive, args.output.absolute(), json.loads(raw))
    print(json.dumps({"workspace_entries_verified": count, "manifest_sha256": digest}))


if __name__ == "__main__":
    main()
