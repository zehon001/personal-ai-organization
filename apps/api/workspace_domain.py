"""Resolve every workspace consumer to the organization binding."""

import json
import os
from contextlib import contextmanager
from pathlib import Path

from fastapi import HTTPException

from . import db, dsh_agent
from . import workspace_files as fs


def resolve_binding(conn, bot_id):
    row = conn.execute(
        """SELECT b.*, coalesce(m.sources, '{}'::jsonb) AS legacy_paths FROM bot_workspace_bindings b
           LEFT JOIN workspace_migrations m ON m.id=b.migration_id WHERE b.bot_id=%s AND b.owner_id=%s""",
        (bot_id, db.OWNER),
    ).fetchone()
    if row and row["schema_version"] == 1:
        row["legacy_paths"] = {
            "organization": str(location(row)),
            **legacy_studio(conn, bot_id),
        }
    return row


def legacy_studio(conn, bot_id):
    from . import bot_workspaces as studio

    prefs = studio.stored(conn, bot_id)
    active, default = studio.directories(bot_id, prefs)
    paths = {"studio-active": str(active), "studio-default": str(default)}
    if prefs["built_directory"]:
        paths["studio-built"] = prefs["built_directory"]
    return paths


def configured_root():
    return Path(os.environ.get("PAO_WORKSPACE_ROOT", dsh_agent.ROOT / "workspaces"))


def location(row):
    parent = (
        Path(row["configured_parent"])
        if row["configured_parent"]
        else configured_root() / "bots"
    )
    name = row["storage_name"] or (
        str(row["bot_id"])
        if row["schema_version"] == 1
        else f"{row['bot_id']}-{row['id']}"
    )
    if fs.parts(name) != (name,):
        raise ValueError("工作区定位无效")
    path = parent / name
    if row["absolute_path"] and path != Path(row["absolute_path"]):
        raise ValueError("工作区定位与登记不符")
    return path


def marker(row):
    return json.dumps(
        {"binding": str(row["id"]), "bot": str(row["bot_id"])}, sort_keys=True
    ).encode()


@contextmanager
def parent_directory(row, create):
    path = location(row)
    if row["configured_parent"]:
        with fs.absolute_directory(path.parent) as at:
            yield at
    else:
        root = configured_root()
        with (
            fs.absolute_directory(root.parent) as base,
            fs.directory(base, (root.name, "bots"), create=create) as at,
        ):
            yield at


@contextmanager
def bot_directory(row, *, create=False):
    path = location(row)
    with parent_directory(row, create) as parent:
        fresh = False
        if create:
            try:
                os.mkdir(path.name, 0o700, dir_fd=parent)
                fresh = True
            except FileExistsError:
                pass
        with fs.directory(parent, (path.name,)) as root:
            if row["schema_version"] == 2:
                with fs.directory(root, (".pao",), create=fresh) as ident:
                    if fresh:
                        fs.immutable_file(ident, "workspace.json", marker(row))
                    elif fs.regular(ident, "workspace.json")[0] != marker(row):
                        raise ValueError("目录已属于其他 Binding")
            yield root, path


def writable(row):
    if row["migration_state"] != "current":
        raise HTTPException(
            409, "旧工作区待迁移。请在工作区概览生成迁移计划，核对文件后点击“应用迁移”。"
        )
    if row["status"] != "ready":
        raise HTTPException(409, "工作区未就绪")
