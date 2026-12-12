"""Freeze a content/identity manifest before local record deletion; collect after commit."""

import errno
import json
import os
from pathlib import Path

from fastapi import HTTPException

from .. import store
from . import instructions
from .attachments import read_attachment
from .io import directory, file_stat, identity, regular, require, sha
from .package import remove, scan
from .workspace import busy, conversation, record


def _references(c, bot_id, conversation_id):
    target, other = [], set()
    for row in c.execute(
        """
        SELECT conversation_id, files FROM inputs WHERE bot_id=?
        UNION ALL
        SELECT m.conversation_id, m.files FROM messages m
        JOIN conversations x ON x.id=m.conversation_id WHERE x.bot_id=?""",
        (bot_id, bot_id),
    ):
        ids = json.loads(row["files"])
        if not conversation_id or conversation_id == row["conversation_id"]:
            target.extend(ids)
        else:
            other.update(ids)
    return target, other


def cleanup(c, bot_id, conversation_id="", execute=False):
    if conversation_id:
        conversation(c, bot_id, conversation_id)
    args = (bot_id, conversation_id, conversation_id)
    owned = "bot_id=? AND (?='' OR conversation_id=?)"
    require(
        not c.execute(
            f"""SELECT 1 FROM runs WHERE {owned}
        AND state NOT IN ('done','failed','undelivered','stopped')""",
            args,
        ).fetchone(),
        "存在未结束或待核验的执行",
    )
    refs, shared = _references(c, bot_id, conversation_id)
    targets = set(refs)
    plan = []
    retained = []
    workspaces = []
    roles = []
    exclusive = []
    protected = set()
    total = 0
    for row in c.execute(
        "SELECT * FROM attachments WHERE bot_id=? ORDER BY id", (bot_id,)
    ):
        if (
            conversation_id
            and row["conversation_id"] != conversation_id
            and row["id"] not in targets
        ):
            continue
        path = store.root() / row["path"]
        if row["id"] in shared:
            targets.add(row["id"])
            protected.update(path.parents)
            continue
        exclusive.append(row["id"])
        try:
            read_attachment(c, bot_id, row["id"])
            parent = record(c, bot_id, path.parent)["identity"]
            plan.append(("file", str(path), row["identity"], row["sha256"], parent))
            total += row["size"]
        except (OSError, HTTPException):
            retained.append(f"附件不可核验 · {row['name']}")
    if not conversation_id:
        for row in c.execute(
            "SELECT * FROM deployments WHERE bot_id=? ORDER BY workspace,name",
            (bot_id,),
        ):
            path = Path(row["workspace"]) / ".agents" / "skills" / row["name"]
            try:
                with directory(path.parent) as fd:
                    parent = identity(os.fstat(fd))
                    scan(path, expected=row["identity"], digest=row["sha256"])
                plan.append(
                    ("skill", str(path), row["identity"], row["sha256"], parent)
                )
            except (OSError, HTTPException):
                retained.append(f"技能副本已变化 · {path}")

    planned = {entry[1] for entry in plan}
    dirs = c.execute(
        f"SELECT * FROM resource_dirs WHERE {owned} ORDER BY length(path) DESC,path",
        args,
    )
    for row in dirs:
        path = Path(row["path"])
        if row["kind"] == "external":
            retained.append(f"外部工作区 · {path}")
            continue
        if row["kind"] == "workspace":
            require(not busy(c, path), "工作区仍被占用")
            workspaces.append(str(path))
        if path in protected:
            if execute:
                c.execute(
                    "UPDATE resource_dirs SET conversation_id='' WHERE bot_id=? AND path=?",
                    (bot_id, str(path)),
                )
            continue
        try:
            expected = row["identity"]
            if row["kind"] == "dsh":
                stamp = instructions.inspect(path, expected)
                expected = stamp["directory"]
                name = str(path / instructions.NAME)
                roles.append(name)
                plan.append(
                    ("instructions", name, stamp["file"], stamp["sha256"], expected)
                )
                planned.add(name)
                if stamp["skills"]:
                    local, link = stamp["skills"]
                    folder = path / ".agents"
                    with directory(folder, local) as fd:
                        plan.append(
                            ("skill_link", str(folder / "skills"), link, "", local)
                        )
                        if os.listdir(fd) == ["skills"]:
                            plan.append(("dir", str(folder), local, "", expected))
                            planned.add(str(folder))
            with directory(path, expected) as fd:
                remaining = [p for p in os.listdir(fd) if str(path / p) not in planned]
            if remaining:
                retained.append(
                    f"保留 {len(remaining)} 项用户文件或未登记内容 · {path}"
                )
            else:
                plan.append(("dir", str(path), expected, "", ""))
                planned.add(str(path))
        except (OSError, HTTPException):
            retained.append(f"目录不可核验 · {path}")
    if execute:
        c.executemany(
            "INSERT INTO recycling(kind,path,identity,digest,parent) VALUES(?,?,?,?,?)",
            plan,
        )
        c.executemany(
            "DELETE FROM attachments WHERE id=?", [(file_id,) for file_id in exclusive]
        )
        c.execute(f"DELETE FROM resource_dirs WHERE {owned}", args)
    return {
        "attachments": len(refs),
        "exclusive": sum(p[0] == "file" for p in plan),
        "shared": len(targets & shared),
        "bytes": total,
        "workspaces": workspaces,
        "instructions": roles,
        "retained": retained,
        "manifest": store.digest(
            [plan, exclusive, sorted(targets), sorted(targets & shared)]
        ),
    }


def _collect_one(c, row):
    path = Path(row["path"])
    with directory(path.parent, row["parent"] or None) as fd:
        require(identity(file_stat(fd, path.name)) == row["identity"], "身份变化")
        if row["kind"] == "skill_link":
            require(
                path.name == "skills"
                and path.parent.name == ".agents"
                and os.readlink(path.name, dir_fd=fd) == instructions.SKILL_TARGET,
                "技能目录引用已变更",
            )
            os.unlink(path.name, dir_fd=fd)
        elif row["kind"] in ("file", "instructions"):
            require(
                not c.execute(
                    "SELECT 1 FROM attachments WHERE identity=?", (row["identity"],)
                ).fetchone(),
                "文件仍被引用",
            )
            require(sha(regular(fd, path.name)[0]) == row["digest"], "内容变化")
            os.unlink(path.name, dir_fd=fd)
        elif row["kind"] == "skill":
            for table in ("skills", "deployments"):
                require(
                    not c.execute(
                        f"SELECT 1 FROM {table} WHERE identity=?", (row["identity"],)
                    ).fetchone(),
                    "副本仍在使用",
                )
            remove(path, scan(path, expected=row["identity"], digest=row["digest"]))
        else:
            require(
                row["kind"] == "dir"
                and not c.execute(
                    "SELECT 1 FROM resource_dirs WHERE identity=?", (row["identity"],)
                ).fetchone()
                and not busy(c, path),
                "目录仍有引用或占用",
            )
            os.rmdir(path.name, dir_fd=fd)


def collect():
    issues = []
    with store.db() as c:
        queue = [row[0] for row in c.execute("SELECT id FROM recycling ORDER BY id")]
    for task in queue:
        with store.db(write=True) as c:
            row = c.execute("SELECT * FROM recycling WHERE id=?", (task,)).fetchone()
            if not row:
                continue
            try:
                _collect_one(c, row)
            except FileNotFoundError:
                pass
            except HTTPException as exc:
                issues.append(f"已保留 {row['path']} · {exc.detail}")
            except OSError as exc:
                if exc.errno != errno.ENOTEMPTY:
                    issues.append(f"待重试 · {row['path']}")
                    continue
                issues.append(f"目录非空，已保留 · {row['path']}")
            c.execute("DELETE FROM recycling WHERE id=?", (task,))
    return issues
