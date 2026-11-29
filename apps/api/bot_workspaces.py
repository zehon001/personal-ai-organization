"""Manage private Bot and project workspace bundles for desktop DSH."""

import hashlib
import logging
import os
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import Field

from . import (
    bot_studio,
    db,
    dsh_agent,
    managed_workspaces,
)
from . import models as m
from . import (
    workspace_domain as domain,
)
from . import (
    workspace_files as fs,
)
from .profile_schema import profile_introduction

ROOT = dsh_agent.ROOT / "bot-workspaces"
LOG = logging.getLogger(__name__)


class WorkspaceSettings(m.Input):
    directory: str | None = Field(default=None, max_length=4096)
    session_title: str = Field(default="", max_length=120)
    reuse_session: bool = True
    archive_after_run: bool = False


class WorkspaceView(WorkspaceSettings):
    pending_migration_id: UUID | None = None
    binding: managed_workspaces.Binding | None = None
    active_directory: str
    default_directory: str
    built_at: datetime | None
    busy: bool


class DirectoryChoice(m.Input):
    directory: str | None


@dataclass(frozen=True)
class WorkspacePlan:
    path: str
    generation: int
    session_title: str
    reuse_session: bool
    archive_after_run: bool


def lock(conn, bot_id):
    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s, 85))", (str(bot_id),)
    )


def stored(conn, bot_id):
    return conn.execute(
        "SELECT * FROM bot_workspaces WHERE bot_id=%s", (bot_id,)
    ).fetchone() or {
        **WorkspaceSettings().model_dump(),
        "built_at": None,
        "built_directory": None,
        "generation": 0,
    }


def busy(conn, bot_id):
    return conn.execute(
        """SELECT EXISTS (SELECT 1 FROM chat_invocations WHERE bot_id=%s AND status IN ('queued','running'))
               OR EXISTS (SELECT 1 FROM profile_sandbox_tests WHERE bot_id=%s AND status IN ('queued','running'))
               AS busy""",
        (bot_id, bot_id),
    ).fetchone()["busy"]


def directories(bot_id, settings):
    default = ROOT / str(bot_id)
    parent = settings["directory"]
    return (Path(parent) / f".pao-bot-{bot_id}" if parent else default), default


def view(conn, bot_id):
    settings = stored(conn, bot_id)
    row = managed_workspaces.require_binding(conn, bot_id)
    active = domain.location(row)
    pending = conn.execute(
        """SELECT id FROM workspace_migrations
           WHERE binding_id=%s AND base_generation=%s AND state='planned'
           ORDER BY created_at DESC, id DESC LIMIT 1""",
        (row["id"], row["generation"]),
    ).fetchone()
    return WorkspaceView(
        **{
            name: settings[name]
            for name in WorkspaceSettings.model_fields
            if name != "directory"
        },
        directory=row["configured_parent"],
        pending_migration_id=pending["id"] if pending else None,
        binding=row,
        active_directory=str(active),
        default_directory=str(
            domain.configured_root() / "bots" / (str(bot_id) + "-" + str(row["id"]))
        ),
        built_at=settings["built_at"],
        busy=busy(conn, bot_id),
    )


def require_idle(conn, bot):
    bot_studio.editable(bot)
    lock(conn, bot["id"])
    if busy(conn, bot["id"]):
        raise HTTPException(409, "Bot 执行中暂时无法修改工作区")


def parent_directory(value):
    try:
        path = Path(value)
        with fs.absolute_directory(path) as parent:
            info = os.fstat(parent)
        if (
            info.st_uid != os.getuid()
            or info.st_mode & 0o022
            or not os.access(path, os.W_OK | os.X_OK)
            or path.is_relative_to(dsh_agent.ROOT.resolve())
            or any(part.startswith(".pao-bot-") for part in path.parts)
        ):
            raise ValueError
    except (OSError, RuntimeError, ValueError):
        raise HTTPException(422, "请选择当前用户可写的独立文件夹") from None
    return path


def save(conn, bot, patch):
    require_idle(conn, bot)
    bot_id = bot["id"]
    old = stored(conn, bot_id)
    changes = patch.model_dump(exclude_unset=True)
    if changes.get("directory") is not None:
        changes["directory"] = str(parent_directory(changes["directory"]))
    if "directory" in changes:
        row = managed_workspaces.require_binding(conn, bot_id)
        if changes.pop("directory") != row["configured_parent"]:
            raise HTTPException(409, "更换父目录需要创建迁移计划")
    if "session_title" in changes:
        changes["session_title"] = changes["session_title"].strip()
    settings = {**old, **changes}
    invalidates_session = any(
        old[key] != settings[key]
        for key in ("directory", "reuse_session", "archive_after_run")
    )
    conn.execute(
        """INSERT INTO bot_workspaces(bot_id,directory,session_title,reuse_session,archive_after_run,generation)
           VALUES(%s,%s,%s,%s,%s,%s)
           ON CONFLICT(bot_id) DO UPDATE SET directory=excluded.directory,session_title=excluded.session_title,
               reuse_session=excluded.reuse_session,archive_after_run=excluded.archive_after_run,generation=excluded.generation""",
        (
            bot_id,
            settings["directory"],
            settings["session_title"],
            settings["reuse_session"],
            settings["archive_after_run"],
            old["generation"] + invalidates_session,
        ),
    )
    return view(conn, bot_id)


def choose_directory():
    try:
        result = subprocess.run(
            [
                "/usr/bin/osascript",
                "-e",
                'POSIX path of (choose folder with prompt "选择工作区目录")',
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=300,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise HTTPException(503, "系统目录选择窗口无法打开或已超时") from None
    if result.returncode:
        if "(-128)" in result.stderr:
            return DirectoryChoice(directory=None)
        raise HTTPException(503, "系统目录选择失败")
    return DirectoryChoice(directory=str(parent_directory(result.stdout.rstrip("\n"))))


def prepare(conn, bot_id, profile, project, *, sandbox=False):
    settings = stored(conn, bot_id)
    _, path = managed_workspaces.execution_directory(
        conn, bot_id, project, "sandbox", uuid4()
    )
    return WorkspacePlan(
        path,
        settings["generation"],
        settings["session_title"],
        settings["reuse_session"],
        settings["archive_after_run"],
    )


def build(conn, bot):
    require_idle(conn, bot)
    row = managed_workspaces.reconcile(conn, bot["id"])
    domain.writable(row)
    profile = bot_studio.BotProfile.model_validate(
        bot_studio.draft(conn, bot)["profile"]
    )
    from . import workspace_gateway as gateway

    texts = {
        "AGENTS.md": "# 工作区约定\n遵循 PAO 的项目授权和已发布 Profile。\n",
        "PERSON.md": f"# {profile.identity.display_name}\n\n{profile_introduction(profile)}\n",
    }
    with (
        domain.bot_directory(row) as (root, _),
        fs.directory(root, ("identity",)) as at,
    ):
        for name, content in texts.items():
            data = content.encode()
            gateway.safe_text(data)
            sha = hashlib.sha256(data).hexdigest()
            try:
                existing, _ = fs.regular(at, name)
            except FileNotFoundError:
                existing = None
            # The original identity document may have come from an earlier workspace.
            # Publish later builds as immutable, content-addressed versions.
            subtree = () if existing in (None, data) else ("versions", sha)
            logical = "/".join(("identity", *subtree, name))
            fs.reserve(root, row["quota_bytes"], {logical: len(data)})
            if existing != data:
                with fs.directory(at, subtree, create=True) as dest:
                    fs.immutable_file(dest, name, data)
            gateway.audit(
                conn,
                gateway.Scope(row, None, actor="system"),
                "build_identity",
                logical,
                size=len(data),
                sha=sha,
            )
    conn.execute(
        """INSERT INTO bot_workspaces(bot_id,built_at) VALUES(%s,now())
                    ON CONFLICT(bot_id) DO UPDATE SET built_at=excluded.built_at""",
        (bot["id"],),
    )
    return view(conn, bot["id"])


def reset(conn, bot):
    require_idle(conn, bot)
    conn.execute(
        """INSERT INTO bot_workspaces(bot_id,generation) VALUES(%s,1)
                    ON CONFLICT(bot_id) DO UPDATE SET built_at=NULL,generation=bot_workspaces.generation+1""",
        (bot["id"],),
    )
    return view(conn, bot["id"])


def record_run(bot_id, config, outcome):
    if not config.get("workspace_path"):
        return
    try:
        with db.command() as conn:
            managed_workspaces.lock(conn, bot_id)
            row = domain.resolve_binding(conn, bot_id)
            if (
                not row
                or row["migration_state"] != "current"
                or row["status"] != "ready"
            ):
                return
            path = Path(config["workspace_path"])
            root = domain.location(row)
            if not path.is_relative_to(root / "sessions"):
                return
            with (
                domain.bot_directory(row) as (fd, _),
                fs.directory(fd, path.relative_to(root).parts) as at,
            ):
                progress, _ = fs.regular(at, "STATE.md")
                line = (
                    datetime.now(UTC).strftime("\n- %Y-%m-%d %H:%M UTC · ")
                    + outcome
                    + "\n"
                )
                content = progress + line.encode()
                if (
                    managed_workspaces.verify_tree(fd, row["quota_bytes"])
                    + len(line.encode())
                    <= row["quota_bytes"]
                ):
                    fs.publish(at, "STATE.md", content, replace=True)
    except (HTTPException, OSError, ValueError):
        LOG.warning("无法写入 Bot 工作区的执行进度")
