"""Directory ownership and generation checks for PAO's private and working files."""

import json
import os
import shutil
import stat
from pathlib import Path

from fastapi import HTTPException

from .. import store
from .io import (
    absolute,
    accessible,
    descend,
    directory,
    file_stat,
    identity,
    iso,
    key,
    occupied,
    parts,
    public,
    regular,
    require,
    segment,
    sha,
)


def bot(c, bot_id):
    item = c.execute("SELECT * FROM bots WHERE id=?", (bot_id,)).fetchone()
    require(item, "找不到此 Bot", 404)
    return item


def conversation(c, bot_id, conversation_id):
    item = c.execute(
        "SELECT directory FROM conversations WHERE id=? AND bot_id=?",
        (conversation_id, bot_id),
    ).fetchone()
    require(item, "找不到此 Bot 下的会话", 404)
    return segment(item["directory"])


def busy(c, path):
    return bool(
        c.execute(
            """
        SELECT 1 FROM runs WHERE workspace=?
        AND state NOT IN ('done','failed','undelivered','stopped') LIMIT 1""",
            (str(path),),
        ).fetchone()
    )


def record(c, bot_id, path):
    return c.execute(
        "SELECT * FROM resource_dirs WHERE bot_id=? AND path=?", (bot_id, str(path))
    ).fetchone()


def pinned(c, bot_id, path, *, working=False):
    row = record(c, bot_id, path)
    require(
        row and (not working or row["kind"] in ("workspace", "external")),
        "目录未登记到当前 Bot",
    )
    with directory(Path(path), row["identity"]):
        return row


def _own(c, bot_id, path, kind, conversation_id=""):
    existing = record(c, bot_id, path)
    if existing:
        require(
            existing["kind"] == kind and existing["conversation_id"] == conversation_id,
            "此位置归属不符",
        )
        return pinned(c, bot_id, path)
    with directory(path.parent) as parent:
        if kind == "external":
            info = file_stat(parent, path.name)
        else:
            require(not occupied(parent, path.name), "目标目录已占用，不会接管已有目录")
            os.mkdir(path.name, 0o700, dir_fd=parent)
            info = file_stat(parent, path.name)
        with directory(path, identity(info)):
            c.execute(
                "INSERT INTO resource_dirs VALUES (?,?,?,?,?)",
                (bot_id, conversation_id, str(path), kind, identity(info)),
            )
    return record(c, bot_id, path)


def private(c, bot_id, conversation_id="", *leaf):
    base = store.root() / "bots" / segment(bot(c, bot_id)["slug"])
    pinned(c, bot_id, base)
    if conversation_id:
        name = conversation(c, bot_id, conversation_id)
        base /= "conversations"
        _own(c, bot_id, base, "private")
        base /= name
        _own(c, bot_id, base, "private", conversation_id)
    for item in leaf:
        base /= segment(item)
        _own(c, bot_id, base, "private", conversation_id)
    return base


def session_directory(c, bot_id, conversation_id, name):
    with accessible():
        require(conversation_id, "缺少会话")
        return private(c, bot_id, conversation_id, "sessions", name)


def _overlap(a, b):
    a, b = key(str(a)) + "/", key(str(b)) + "/"
    return a.startswith(b) or b.startswith(a)


def workspace_root(path):
    parent = absolute(path)
    root = store.root()
    require(
        parent == root / "workspaces" or not _overlap(root, parent),
        "工作区根不能与 PAO 私有数据重叠",
    )
    require(
        all(public(name) for name in parent.parts[1:]), "工作区不能位于私有配置目录内"
    )
    return parent


def check_workspace(c, bot_id, preference, create=False):
    """Read-only by default. A new default directory is reserved with mkdir, never adopted."""
    slug = segment(bot(c, bot_id)["slug"])
    root = store.root()
    managed = not preference
    if managed:
        parent = workspace_root(store.settings(c)["workspace_root"])
        path = parent / slug
        kind = "workspace"
    else:
        path = absolute(preference)
        require(
            not _overlap(root, path) and all(public(name) for name in path.parts[1:]),
            "自定义工作区与 PAO 数据或私有配置重叠",
        )
        kind = "external"

    with accessible():
        if create:
            private_root = root / "bots" / slug
            if record(c, bot_id, private_root):
                pinned(c, bot_id, private_root)
            elif os.path.lexists(private_root.parent):
                with directory(private_root.parent) as fd:
                    require(not occupied(fd, slug), "Bot 私有目录已被占用")
        registered = record(c, bot_id, path)
        if registered:
            require(registered["kind"] == kind, "不能更改既有目录的归属")
            pinned(c, bot_id, path, working=True)
        else:
            for row in c.execute(
                "SELECT path,kind FROM resource_dirs WHERE kind IN ('workspace','external')"
            ):
                if managed or row["kind"] == "workspace":
                    require(not _overlap(path, row["path"]), "不能与其他受管工作区重叠")
            if managed:
                ancestor = parent
                while not ancestor.exists():
                    require(not ancestor.is_symlink(), "目录链接无效")
                    ancestor = ancestor.parent
                with directory(ancestor) as fd:
                    if ancestor == parent:
                        require(
                            not occupied(fd, slug),
                            "Bot 工作目录已被占用，请选择其他位置",
                        )
                    require(
                        os.access(".", os.W_OK | os.X_OK, dir_fd=fd), "工作区根不可写"
                    )
            else:
                with directory(path) as fd:
                    require(
                        os.access(".", os.R_OK | os.X_OK, dir_fd=fd),
                        "请核对工作区访问权限",
                    )
            if create:
                if managed:
                    with directory(parent, create=True):
                        pass
                _own(c, bot_id, path, kind)
        if create:
            with directory(root) as fd:
                if not occupied(fd, "bots"):
                    os.mkdir("bots", 0o700, dir_fd=fd)
            _own(c, bot_id, root / "bots" / slug, "private")
    return str(path)


def workspace(c, bot_id, create=False):
    row = bot(c, bot_id)
    profile = json.loads(row["published"] or row["draft"])
    return check_workspace(c, bot_id, profile["workspace"], create)


def safe_path(relative):
    components = parts(relative)
    require(all(public(p) for p in components), "不能访问私有配置文件")
    return components


def work_file(c, bot_id, path, relative):
    item = pinned(c, bot_id, path, working=True)
    *segments, filename = safe_path(relative)
    with directory(Path(path), item["identity"]) as base, descend(base, segments) as fd:
        return regular(fd, filename)


def register_artifact(c, bot_id, run_id, relative_path):
    """Only explicit output events from a running execution create artifact records."""
    run = c.execute(
        "SELECT * FROM runs WHERE bot_id=? AND id=?", (bot_id, run_id)
    ).fetchone()
    require(
        run and run["state"] not in ("done", "failed", "undelivered", "stopped"),
        "产物不属于活动执行",
    )
    with accessible():
        data, info = work_file(c, bot_id, run["workspace"], relative_path)
    c.execute(
        """
        INSERT OR IGNORE INTO artifacts(bot_id,conversation_id,run_id,workspace,path,sha256,identity,size,modified)
        VALUES (?,?,?,?,?,?,?,?,?)""",
        (
            bot_id,
            run["conversation_id"],
            run_id,
            run["workspace"],
            relative_path,
            sha(data),
            identity(info),
            len(data),
            iso(info.st_mtime),
        ),
    )


def artifact(c, bot_id, artifact_id):
    row = c.execute(
        "SELECT * FROM artifacts WHERE id=? AND bot_id=?", (artifact_id, bot_id)
    ).fetchone()
    require(row, "产物不存在", 404)
    with accessible():
        data, info = work_file(c, bot_id, row["workspace"], row["path"])
        require(
            identity(info) == row["identity"] and sha(data) == row["sha256"],
            "产物与登记时不一致，保留原文件",
        )
    return row["path"], data


def overview(c, bot_id, subdir):
    path = Path(workspace(c, bot_id))
    item = record(c, bot_id, path)
    require(item, "工作区尚未创建，请检查偏好或创建新会话")
    files = []
    components = safe_path(subdir) if subdir else ()
    with (
        directory(path, item["identity"]) as base,
        descend(base, components) as current,
    ):
        free = shutil.disk_usage(base).free
        names = os.listdir(current)
        require(len(names) <= 4096, "目录条目过多，请缩小范围")
        for name in names:
            if not public(name) or name.startswith(".pao-"):
                continue
            info = file_stat(current, name)
            folder = stat.S_ISDIR(info.st_mode)
            if not folder and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
                continue
            files.append(
                {
                    "path": "/".join((*components, name)),
                    "size": 0 if folder else info.st_size,
                    "modified": iso(info.st_mtime),
                    "dir": folder,
                    "error": "",
                }
            )
    artifacts = []
    for row in c.execute(
        """SELECT *, row_number() OVER (PARTITION BY workspace, path ORDER BY id)
        AS version FROM artifacts WHERE bot_id=? ORDER BY id DESC LIMIT 100""",
        (bot_id,),
    ):
        error = ""
        try:
            artifact(c, bot_id, row["id"])
        except HTTPException as exc:
            error = str(exc.detail)
        artifacts.append(
            {
                "id": str(row["id"]),
                "path": row["path"],
                "size": row["size"],
                "modified": row["modified"],
                "version": row["version"],
                "run_id": row["run_id"],
                "conversation_id": row["conversation_id"],
                "dir": False,
                "error": error,
            }
        )
    return {
        "path": str(path),
        "managed": item["kind"] == "workspace",
        "identity": item["identity"],
        "free": free,
        "busy": busy(c, path),
        "files": sorted(files, key=lambda x: (not x["dir"], x["path"])),
        "artifacts": artifacts,
    }
