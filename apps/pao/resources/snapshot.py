"""Offline same-format snapshots. No credentials, external projects, live claims or caches."""

import json
import os
import sqlite3
import stat
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi import HTTPException

from .. import store
from . import instructions
from .attachments import read_attachment
from .io import (
    absolute,
    directory,
    file_stat,
    identity,
    key,
    move,
    parts,
    public,
    regular,
    require,
    segment,
    sha,
    write_new,
)
from .package import scan

FORMAT = "PAO-2.0"
DATABASE_LIMIT = 512 * 1024 * 1024
MAX_ENTRIES = 30000


def verify_schema(c):
    def schema(db):
        return [
            tuple(r)
            for r in db.execute(
                "SELECT type,name,sql FROM sqlite_schema ORDER BY type,name"
            )
        ]

    with closing(sqlite3.connect(":memory:")) as expected:
        for folder in (Path(__file__).parent.parent, Path(__file__).parent):
            expected.executescript((folder / "schema.sql").read_text())
        require(
            c.execute("PRAGMA user_version").fetchone()[0] == 200
            and schema(c) == schema(expected),
            "快照与当前 2.0 结构不符",
        )


def _verify(c):
    verify_schema(c)
    require(
        c.execute("PRAGMA integrity_check").fetchall()[0][0] == "ok"
        and not c.execute("PRAGMA foreign_key_check").fetchone(),
        "数据库完整性检查失败",
    )
    require(
        not c.execute("""SELECT 1 FROM runs WHERE state NOT IN
        ('done','failed','undelivered','stopped')""").fetchone()
        and not c.execute(
            "SELECT 1 FROM operations WHERE state IN ('running','unknown')"
        ).fetchone()
        and not c.execute("SELECT 1 FROM recycling").fetchone(),
        "仍有运行、清理或核验中的操作，请先处理",
    )


def _roots(c):
    root = Path(store.settings(c)["workspace_root"])
    locations = {}
    for row in c.execute("SELECT * FROM resource_dirs WHERE kind='workspace'"):
        location = Path(row["path"])
        slug = segment(location.name)
        path = Path("workspaces") / slug
        if location.parent != root:
            path = (
                path.parent
                / ("generation-" + sha(str(location.parent).encode())[:16])
                / slug
            )
        require(path not in locations.values(), "受管工作区位置冲突")
        locations[location] = path
    return locations


def _copy_tree(source, destination, relative, entries, links=None):
    parts(relative)
    require(len(entries) < MAX_ENTRIES, "快照文件数量过多")
    with (
        directory(source) as fd,
        directory(destination / relative, create=True) as output,
    ):
        entries[relative] = None
        names = set()
        for name in sorted(os.listdir(fd)):
            in_package = (
                relative.startswith("skills/") or "/.agents/skills/" in relative
            )
            if not in_package and (
                not public(name)
                or name.startswith(".pao-")
                or name in (".DS_Store", "__pycache__")
            ):
                continue
            require(
                key(name) not in names and len(entries) < MAX_ENTRIES,
                "目录名称冲突或文件过多",
            )
            names.add(key(name))
            child = relative + "/" + segment(name)
            info = file_stat(fd, name)
            if links and source / name in links:
                require(
                    identity(info) == links[source / name]
                    and stat.S_ISLNK(info.st_mode),
                    "技能目录引用已变化",
                )
                continue
            if stat.S_ISDIR(info.st_mode):
                _copy_tree(source / name, destination, child, entries, links)
            else:
                data, _ = regular(fd, name)
                mode = (
                    0o700
                    if info.st_mode & 0o111
                    else (0o600 if info.st_mode & 0o200 else 0o400)
                )
                write_new(output, name, data, mode)
                entries[child] = [sha(data), mode]


def backup():
    root = store.root()
    target = root / "backups" / ("pao-" + uuid4().hex)
    with (
        directory(target.parent, create=True) as parent,
        TemporaryDirectory(dir=target.parent) as temp,
    ):
        stage = Path(temp)
        entries = {}
        # Hold a writer reservation, use a separate reader for SQLite's consistent backup API.
        with store.db(write=True) as c:
            _verify(c)
            with (
                store.db() as reader,
                closing(sqlite3.connect(stage / "pao.sqlite")) as snapshot,
            ):
                reader.backup(snapshot)
            with directory(stage) as fd:
                os.chmod("pao.sqlite", 0o600, dir_fd=fd)
                entries["pao.sqlite"] = [
                    sha(regular(fd, "pao.sqlite", DATABASE_LIMIT)[0]),
                    0o600,
                ]
            links = {}
            for row in c.execute("SELECT * FROM resource_dirs WHERE kind='dsh'"):
                path = Path(row["path"])
                verified = instructions.inspect(path, row["identity"])
                if verified["skills"]:
                    links[path / ".agents" / "skills"] = verified["skills"][1]
            for source, relative in _roots(c).items():
                item = c.execute(
                    "SELECT identity FROM resource_dirs WHERE path=?", (str(source),)
                ).fetchone()
                with directory(source, item[0]):
                    _copy_tree(source, stage, relative.as_posix(), entries, links)
            for row in c.execute("SELECT * FROM resource_dirs WHERE kind='private'"):
                relative = Path(row["path"]).relative_to(root)
                with (
                    directory(root / relative, row["identity"]),
                    directory(stage / relative, create=True),
                ):
                    entries[str(relative)] = None
            for row in c.execute("SELECT * FROM skills"):
                relative = "skills/" + segment(row["name"])
                scan(root / relative, expected=row["identity"], digest=row["sha256"])
                _copy_tree(root / relative, stage, relative, entries)
            for row in c.execute("SELECT * FROM attachments"):
                _, data, _ = read_attachment(c, row["bot_id"], row["id"])
                path = stage.joinpath(*parts(row["path"]))
                require(public(path.name), "快照不包含凭据或私有配置附件，请先检查附件")
                with directory(path.parent) as fd:
                    write_new(fd, path.name, data, 0o400)
                    entries[row["path"]] = [row["sha256"], 0o400]
            require(len(entries) <= MAX_ENTRIES, "快照文件数量过多")
        with directory(stage) as fd:
            manifest = {"format": FORMAT, "entries": entries}
            write_new(fd, "manifest.json", store.encode(manifest).encode())
        move(parent, stage.name, parent, target.name)
    return target


def _copy_snapshot(source, stage):
    with directory(source) as fd:
        manifest = json.loads(regular(fd, "manifest.json", 16 * 1024 * 1024)[0])
    entries = manifest.get("entries")
    require(
        manifest.get("format") == FORMAT
        and isinstance(entries, dict)
        and "pao.sqlite" in entries
        and len(entries) <= MAX_ENTRIES,
        "请选择当前格式的完整快照",
    )
    seen = set()
    for relative, item in entries.items():
        path = parts(relative)
        require(
            key(relative) not in seen
            and (
                relative == "pao.sqlite"
                or (
                    len(path) > 1
                    and path[0] in ("bots", "skills", "workspaces")
                    and all(public(p) for p in path)
                )
            ),
            "快照路径不安全或存在冲突",
        )
        seen.add(key(relative))
        if item is None:
            with directory(source / relative), directory(stage / relative, create=True):
                continue
        digest, mode = item
        require(
            mode in (0o400, 0o600, 0o700)
            and (relative != "pao.sqlite" or mode == 0o600),
            "文件权限无效",
        )
        with (
            directory((source / relative).parent) as fd,
            directory((stage / relative).parent, create=True) as output,
        ):
            data, _ = regular(
                fd,
                path[-1],
                DATABASE_LIMIT if relative == "pao.sqlite" else 32 * 1024 * 1024,
            )
            require(sha(data) == digest, "快照文件摘要不符")
            write_new(output, path[-1], data, mode)


def _bind_snapshot(c, stage, target):
    """Re-establish only the local mount and inode evidence, retaining message/turn history."""
    config = store.settings(c)
    source = Path(config["data_root"])
    locations = _roots(c)
    c.execute("PRAGMA defer_foreign_keys=ON")
    c.execute("UPDATE bots SET validation=NULL")
    c.execute("UPDATE scopes SET active_run=NULL")
    for row in c.execute("SELECT rowid,* FROM resource_dirs").fetchall():
        path = Path(row["path"])
        if row["kind"] == "external":
            c.execute(
                "UPDATE resource_dirs SET identity='' WHERE rowid=?", (row["rowid"],)
            )
            continue
        if row["kind"] == "private":
            local = path.relative_to(source)
            require(local.parts[0] == "bots", "私有目录归属无效")
        else:
            base = next((loc for loc in locations if path.is_relative_to(loc)), None)
            require(base, "找不到受管工作区")
            local = locations[base] / path.relative_to(base)
        parts(str(local))
        if row["kind"] == "dsh":
            require(path.parent in locations, "指令目录必须在受管工作区下")
            stamp = instructions.restore(stage / local, row["identity"])
        else:
            with directory(stage / local) as fd:
                stamp = identity(os.fstat(fd))
        c.execute(
            "UPDATE resource_dirs SET path=?,identity=? WHERE rowid=?",
            (str(target / local), stamp, row["rowid"]),
        )
    for before, local in locations.items():
        new = str(target / local)
        c.execute(
            "UPDATE conversations SET workspace=?,workspace_root=? WHERE workspace=?",
            (new, str((target / local).parent), str(before)),
        )
        c.execute("UPDATE runs SET workspace=? WHERE workspace=?", (new, str(before)))
        c.execute(
            "UPDATE artifacts SET workspace=? WHERE workspace=?", (new, str(before))
        )
        for row in c.execute(
            "SELECT rowid,* FROM deployments WHERE workspace=?", (str(before),)
        ).fetchall():
            pkg = scan(
                stage / local / ".agents" / "skills" / segment(row["name"]),
                digest=row["sha256"],
            )
            c.execute(
                "UPDATE deployments SET workspace=?,identity=? WHERE rowid=?",
                (new, pkg.identity, row["rowid"]),
            )
        for row in c.execute(
            "SELECT * FROM artifacts WHERE workspace=?", (new,)
        ).fetchall():
            path = (stage / local).joinpath(*parts(row["path"]))
            if path.exists():
                with directory(path.parent) as fd:
                    data, info = regular(fd, path.name)
                if sha(data) == row["sha256"]:
                    c.execute(
                        "UPDATE artifacts SET identity=? WHERE id=?",
                        (identity(info), row["id"]),
                    )
    for row in c.execute("SELECT * FROM skills").fetchall():
        item = scan(stage / "skills" / segment(row["name"]), digest=row["sha256"])
        c.execute(
            "UPDATE skills SET identity=? WHERE name=?", (item.identity, row["name"])
        )
    for row in c.execute("SELECT * FROM attachments").fetchall():
        path = stage.joinpath(*parts(row["path"]))
        with directory(path.parent) as fd:
            data, info = regular(fd, path.name)
            require(sha(data) == row["sha256"], "附件摘要不符")
        c.execute(
            "UPDATE attachments SET identity=? WHERE id=?", (identity(info), row["id"])
        )
    config.update(data_root=str(target), workspace_root=str(target / "workspaces"))
    c.execute("UPDATE installation SET settings=?", (store.encode(config),))
    _verify(c)


def restore(path, destination):
    source, target = absolute(path), absolute(destination)
    require(
        not source.is_relative_to(target)
        and not target.is_relative_to(source)
        and (not store.initialized() or not target.is_relative_to(store.root())),
        "请选择当前数据和快照范围以外的空目录",
    )
    with (
        directory(target.parent) as parent,
        TemporaryDirectory(dir=target.parent) as temp,
    ):
        stage = Path(temp)
        if target.exists():
            with directory(target) as fd:
                require(
                    not os.listdir(fd) and os.fstat(fd).st_uid == os.getuid(),
                    "恢复位置必须是自己的空目录",
                )
        try:
            _copy_snapshot(source, stage)
            with closing(sqlite3.connect(stage / "pao.sqlite")) as c:
                c.row_factory = sqlite3.Row
                c.execute("PRAGMA trusted_schema=OFF")
                c.execute("PRAGMA foreign_keys=ON")
                _verify(c)
                c.execute("BEGIN IMMEDIATE")
                _bind_snapshot(c, stage, target)
                c.commit()
        except (
            sqlite3.Error,
            ValueError,
            TypeError,
            AttributeError,
            KeyError,
            IndexError,
        ) as exc:
            raise HTTPException(422, "快照无法按当前格式完整打开") from exc
        if not target.exists():
            move(parent, stage.name, parent, target.name)
        else:
            with directory(target) as fd:
                require(
                    not os.listdir(fd) and os.fstat(fd).st_uid == os.getuid(),
                    "恢复位置必须是自己的空目录",
                )
                require(
                    identity(file_stat(parent, target.name)) == identity(os.fstat(fd)),
                    "恢复位置已变化",
                )
                move(parent, stage.name, parent, target.name, exchange=True)
                try:
                    os.rmdir(stage.name, dir_fd=parent)
                except OSError:
                    move(parent, stage.name, parent, target.name, exchange=True)
                    raise
    return target
