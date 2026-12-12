"""A binding pins skill bytes independently from the published bot version."""

import os
import stat
from pathlib import Path

from fastapi import HTTPException

from .. import store
from .io import (
    absolute,
    accessible,
    directory,
    file_stat,
    iso,
    occupied,
    require,
    segment,
)
from .package import publish, remove, scan
from .workspace import _own, bot, busy, pinned, record, workspace


def library(name):
    return store.root() / "skills" / segment(name)


def bindings(c, bot_id):
    return dict(
        c.execute(
            "SELECT name,sha256 FROM skill_bindings WHERE bot_id=? ORDER BY name",
            (bot_id,),
        )
    )


def _skill(c, name):
    row = c.execute("SELECT * FROM skills WHERE name=?", (name,)).fetchone()
    require(row, f"技能 {name} 不在库中", 404)
    return row


def item(c, row, verify=False):
    error = ""
    if verify:
        try:
            with accessible():
                scan(
                    library(row["name"]), expected=row["identity"], digest=row["sha256"]
                )
        except HTTPException as exc:
            error = exc.detail
    users = c.execute(
        "SELECT bot_id FROM skill_bindings WHERE name=? ORDER BY bot_id", (row["name"],)
    )
    return {
        "name": row["name"],
        "description": row["description"],
        "sha256": row["sha256"],
        "enabled": bool(row["enabled"]),
        "valid": not error,
        "error": error,
        "source": row["source"],
        "imported_at": row["imported_at"],
        "bindings": [u[0] for u in users],
    }


def skills(c, verify=False):
    return [
        item(c, row, verify)
        for row in c.execute("SELECT * FROM skills ORDER BY imported_at DESC")
    ]


def source_path(value):
    path = absolute(value)
    if store.initialized() and path.is_relative_to(store.root()):
        require(
            path.is_relative_to(store.root() / "staging")
            and path != store.root() / "staging",
            "请从 PAO 私有目录之外导入",
        )
    return path


def inspect(path):
    with directory(path) as fd:
        if occupied(fd, "SKILL.md"):
            candidates = [path]
        else:
            names = sorted(os.listdir(fd))
            require(len(names) <= 256, "请选择更具体的技能目录")
            candidates = [
                path / name
                for name in names
                if not name.startswith(".")
                and stat.S_ISDIR(file_stat(fd, name).st_mode)
            ]
    require(candidates, "没有找到技能目录或 SKILL.md")
    result = []
    for candidate in candidates:
        entry = {
            "name": candidate.name,
            "path": str(candidate),
            "description": "",
            "sha256": "",
            "error": "",
            "conflict": False,
        }
        try:
            with accessible():
                pkg = scan(candidate)
                entry.update(description=pkg.description, sha256=pkg.digest)
        except HTTPException as exc:
            entry["error"] = exc.detail
        result.append(entry)
    if store.initialized():
        with store.db() as c:
            hashes = dict(c.execute("SELECT name,sha256 FROM skills"))
            for entry in result:
                current = hashes.get(entry["name"])
                entry["conflict"] = bool(current and current != entry["sha256"])
    return result


def install(c, pkg, replace=False):
    name = pkg.path.name
    path = library(name)
    existing = c.execute("SELECT * FROM skills WHERE name=?", (name,)).fetchone()
    previous = None
    if existing:
        previous = scan(path, expected=existing["identity"], digest=existing["sha256"])
        if pkg.digest == existing["sha256"]:
            return item(c, existing)
        require(replace, "同名技能内容不同，请核对使用者并确认更新")
    with directory(path.parent, create=True):
        identity = publish(pkg, path, previous)
    source = (
        "agent_install"
        if pkg.path.is_relative_to(store.root() / "staging")
        else "local_import"
    )
    c.execute(
        """INSERT INTO skills VALUES(?,?,?,?,?,1,?) ON CONFLICT(name) DO UPDATE SET
        description=excluded.description,source=excluded.source,sha256=excluded.sha256,
        imported_at=excluded.imported_at,identity=excluded.identity""",
        (name, pkg.description, source, pkg.digest, iso(), identity),
    )
    return item(c, _skill(c, name))


def delete_skill(c, name, digest):
    row = _skill(c, name)
    require(row["sha256"] == digest, "技能已更新，请重新确认")
    require(
        not c.execute("SELECT 1 FROM skill_bindings WHERE name=?", (name,)).fetchone(),
        "仍有 Bot 绑定此技能，请先逐个解绑",
    )
    require(
        not c.execute("SELECT 1 FROM deployments WHERE name=?", (name,)).fetchone(),
        "工作区仍有此技能副本，请先等待执行释放并同步",
    )
    path = library(name)
    scan(path, expected=row["identity"], digest=digest)
    c.execute(
        "INSERT INTO recycling(kind,path,identity,digest,parent) VALUES('skill',?,?,?,'')",
        (str(path), row["identity"], digest),
    )
    c.execute("DELETE FROM skills WHERE name=?", (name,))


def _sync(c, bot_id, path, deploy, *, unbind=False):
    parent = Path(path) / ".agents" / "skills"
    deployed = {
        r["name"]: r
        for r in c.execute(
            "SELECT * FROM deployments WHERE workspace=? AND bot_id=?", (path, bot_id)
        )
    }
    wanted = {
        r["name"]: r
        for r in c.execute(
            """
        SELECT b.name,b.sha256,s.sha256 AS current,s.identity FROM skill_bindings b
        JOIN skills s ON b.name=s.name WHERE b.bot_id=? AND s.enabled ORDER BY b.name""",
            (bot_id,),
        )
    }
    owner = record(c, bot_id, path)
    if owner:
        pinned(c, bot_id, path, working=True)
    else:
        require(not deploy and path == workspace(c, bot_id), "工作区尚未创建")
    if not wanted and not deployed:
        return []
    if owner and owner["kind"] != "workspace":
        require(not wanted, "外部工作区不会自动写入技能，请改用受管目录或解除绑定")
    old = {}
    for name, row in deployed.items():
        target = parent / name
        if target.exists() or target.is_symlink():
            try:
                old[name] = scan(target, expected=row["identity"], digest=row["sha256"])
            except (OSError, HTTPException):
                if unbind and name not in wanted:
                    # Treat a manually changed copy as a user file. It is no longer ours to remove.
                    c.execute(
                        "DELETE FROM deployments WHERE bot_id=? AND workspace=? AND name=?",
                        (bot_id, path, name),
                    )
                    continue
                raise HTTPException(
                    409, f"工作区技能 {name} 已变化，请核实手工修改"
                ) from None
    changes = {}
    for name, row in wanted.items():
        if name in old and old[name].digest == row["sha256"]:
            continue
        if name not in deployed and parent.exists():
            with directory(parent) as fd:
                require(
                    not occupied(fd, name), f"工作区已有同名技能 {name}，保留原文件"
                )
        require(
            row["current"] == row["sha256"], f"{name} 原副本缺失，请确认是否更新绑定"
        )
        changes[name] = scan(
            library(name), expected=row["identity"], digest=row["sha256"]
        )
    obsolete = set(deployed) - set(wanted)
    if deploy and (changes or obsolete):
        require(not busy(c, path), "工作区被执行占用，技能待同步")
        if changes:
            for folder in (parent.parent, parent):
                if not folder.exists():
                    _own(c, bot_id, folder, "skill_parent")
                elif record(c, bot_id, folder):
                    pinned(c, bot_id, folder)
                else:
                    with directory(folder):
                        pass
        for name, pkg in changes.items():
            identity = publish(pkg, parent / name, old.get(name))
            c.execute(
                "INSERT OR REPLACE INTO deployments VALUES(?,?,?,?,?)",
                (bot_id, path, name, pkg.digest, identity),
            )
        for name in obsolete:
            if name in old:
                remove(parent / name, old[name])
            c.execute(
                "DELETE FROM deployments WHERE workspace=? AND bot_id=? AND name=?",
                (path, bot_id, name),
            )
    return [
        {
            "name": name,
            "sha256": row["sha256"],
            "status": "待同步" if not deploy and name in changes else "已就位",
        }
        for name, row in wanted.items()
    ]


def prepare(c, bot_id, path, deploy=False):
    with accessible():
        return _sync(c, bot_id, str(path), deploy)


def bind(c, bot_id, names, refresh):
    bot(c, bot_id)
    existing = bindings(c, bot_id)
    require(
        len(set(names)) == len(names) <= 64 and set(refresh) <= set(names),
        "技能选择无效",
    )
    for name in names:
        if name in existing and name not in refresh:
            continue
        row = _skill(c, name)
        require(row["enabled"], "请先启用此技能")
        scan(library(name), expected=row["identity"], digest=row["sha256"])
        c.execute(
            "INSERT OR REPLACE INTO skill_bindings VALUES(?,?,?)",
            (bot_id, name, row["sha256"]),
        )
    for name in set(existing) - set(names):
        c.execute(
            "DELETE FROM skill_bindings WHERE bot_id=? AND name=?", (bot_id, name)
        )
    path = workspace(c, bot_id, True)
    if not busy(c, path):
        _sync(c, bot_id, path, True, unbind=True)
    return bindings(c, bot_id)
