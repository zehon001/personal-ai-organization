"""Manage private Bot and project workspace bundles for desktop DSH."""

import hashlib
import logging
import os
import re
import shutil
import stat
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from fastapi import HTTPException
from pydantic import Field

from . import bot_studio, db, dsh_agent, managed_workspaces
from . import models as m

ROOT = dsh_agent.ROOT / "bot-workspaces"
FILES = ("AGENTS.md", "PERSON.md", "TASK.md", "STATE.md", "memory")
SCOPE_NAME = re.compile(r"(?:project-[0-9a-f]{24}|sandbox(?:-[0-9a-f]{24})?)")
MANAGED_MARKER = ".pao-workspace"
LAST_SESSION = ".pao-last-session"
LOG = logging.getLogger(__name__)


class WorkspaceSettings(m.Input):
    directory: str | None = Field(default=None, max_length=4096)
    session_title: str = Field(default="", max_length=120)
    reuse_session: bool = True
    archive_after_run: bool = False


class WorkspaceView(WorkspaceSettings):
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
    active, default = directories(bot_id, settings)
    return WorkspaceView(
        **{name: settings[name] for name in WorkspaceSettings.model_fields},
        binding=managed_workspaces.binding(conn, bot_id),
        active_directory=str(active),
        default_directory=str(default),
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
        if not path.is_absolute():
            raise ValueError
        path = path.resolve(strict=True)
        if (
            not path.is_dir()
            or path.stat().st_uid != os.getuid()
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


@contextmanager
def filesystem():
    try:
        yield
    except OSError:
        raise HTTPException(409, "无法读写 Bot 工作区，请检查目录是否可用") from None


def private_mkdir(path):
    path.mkdir(mode=0o700, exist_ok=True)
    dsh_agent.private_directory(path)


def managed_root(path, default, *, create=False):
    if not create and not (path.exists() or path.is_symlink()):
        return False
    if path == default:
        private_mkdir(ROOT)
    elif parent_directory(path.parent) != path.parent:
        raise HTTPException(409, "已选工作区目录的位置已变化")
    if create:
        private_mkdir(path)
    else:
        dsh_agent.private_directory(path)
    marker = path / MANAGED_MARKER
    if create and not any(path.iterdir()):
        write_file(marker, path.name)
    if (
        marker.is_symlink()
        or not marker.is_file()
        or marker.read_text(encoding="utf-8") != path.name
    ):
        raise HTTPException(409, "Bot 工作区专用目录已被占用")
    return True


def project_directory(root, project, *, sandbox=False):
    if project is None:
        return root / "sandbox"
    key = hashlib.sha256(project.encode()).hexdigest()[:24]
    purpose = "sandbox" if sandbox else "project"
    return root / f"{purpose}-{key}"


def scopes(root):
    return {
        entry.name: entry
        for entry in root.iterdir()
        if SCOPE_NAME.fullmatch(entry.name)
        and entry.is_dir()
        and not entry.is_symlink()
    }


def write_file(path, content, *, preserve=False):
    if preserve and (path.exists() or path.is_symlink()):
        return
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as file:
        temp = Path(file.name)
        try:
            file.write(content)
            file.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def write_bundle(root, profile, project=None):
    name = profile.identity.display_name
    responsibilities = "\n".join(f"- {item}" for item in profile.role.responsibilities)
    write_file(
        root / "AGENTS.md",
        "# 工作区约定\n\n读取 PERSON.md、TASK.md 和 STATE.md 了解角色与进度。\n"
        "遵循 PAO 提供的项目范围和已发布的 Bot Profile。\n",
    )
    write_file(
        root / "PERSON.md",
        f"# {name}\n\n{profile.role.mission}\n\n{responsibilities}\n\n{profile.persona.summary}\n",
    )
    write_file(
        root / "TASK.md",
        "# 当前任务\n\n"
        + (f"项目：{project}\n\n" if project else "")
        + "执行内容来自本次 PAO 对话或沙盒测试。\n",
    )
    write_file(root / "STATE.md", "# 工作进度\n\n暂无记录。\n", preserve=True)
    memory = root / "memory"
    private_mkdir(memory)
    write_file(memory / "MEMORY.md", "# 持久记忆\n", preserve=True)


def move_bundle(source, target):
    for name in FILES:
        origin, destination = source / name, target / name
        if (origin.exists() or origin.is_symlink()) and not (
            destination.exists() or destination.is_symlink()
        ):
            shutil.move(origin, destination)


def sync_location(bot_id, settings):
    active, default = directories(bot_id, settings)
    managed_root(active, default, create=True)
    last = settings["built_directory"]
    sources = (Path(last), default) if last and Path(last) != default else (default,)
    for source in sources:
        if source == active or not managed_root(source, default):
            continue
        move_bundle(source, active)
        for name, origin in scopes(source).items():
            dsh_agent.private_directory(origin)
            target = active / name
            private_mkdir(target)
            move_bundle(origin, target)
    return active


def mark_built(conn, bot_id, directory):
    conn.execute(
        """INSERT INTO bot_workspaces(bot_id,built_at,built_directory) VALUES(%s,now(),%s)
           ON CONFLICT(bot_id) DO UPDATE SET built_at=excluded.built_at,built_directory=excluded.built_directory""",
        (bot_id, str(directory)),
    )


def scope_projects(conn, bot_id, profile):
    projects = {"sandbox": None}
    for row in conn.execute(
        """SELECT b.project_id FROM current_bot_memberships b
           JOIN current_owner_projects p ON p.project_id=b.project_id
           WHERE b.bot_id=%s AND p.owner_id=%s""",
        (bot_id, db.OWNER),
    ):
        project = row["project_id"]
        if project in profile.permissions.project_allowlist:
            for sandbox in (False, True):
                projects[project_directory(ROOT, project, sandbox=sandbox).name] = (
                    project
                )
    return projects


def prepare(conn, bot_id, profile, project, *, sandbox=False):
    lock(conn, bot_id)
    settings = stored(conn, bot_id)
    with filesystem():
        active = sync_location(bot_id, settings)
        if not (active / "AGENTS.md").exists():
            write_bundle(active, profile)
        directory = project_directory(active, project, sandbox=sandbox)
        private_mkdir(directory)
        write_bundle(directory, profile, project)
    mark_built(conn, bot_id, active)
    return WorkspacePlan(
        str(directory),
        settings["generation"],
        settings["session_title"],
        settings["reuse_session"],
        settings["archive_after_run"],
    )


def build(conn, bot):
    require_idle(conn, bot)
    bot_id = bot["id"]
    profile = bot_studio.BotProfile.model_validate(
        bot_studio.draft(conn, bot)["profile"]
    )
    projects = scope_projects(conn, bot_id, profile)
    with filesystem():
        active = sync_location(bot_id, stored(conn, bot_id))
        write_bundle(active, profile)
        for name, scope in scopes(active).items():
            if name in projects:
                dsh_agent.private_directory(scope)
                write_bundle(scope, profile, projects[name])
    mark_built(conn, bot_id, active)
    return view(conn, bot_id)


def clear_bundle(directory):
    for name in FILES:
        path = directory / name
        if path.is_dir() and not path.is_symlink() and name == "memory":
            shutil.rmtree(path)
        elif not path.is_dir() or path.is_symlink():
            path.unlink(missing_ok=True)


def record_run(bot_id, config, outcome):
    path = config.get("workspace_path")
    if not path:
        return
    try:
        with db.command() as conn:
            lock(conn, bot_id)
            if config.get("managed"):
                managed_workspaces.lock(conn, bot_id)
            if stored(conn, bot_id)["generation"] != config["workspace_generation"]:
                return
            directory = Path(path)
            dsh_agent.private_directory(directory)
            progress = directory / "STATE.md"
            stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
            # The DSH runtime may have its own content in STATE.md. Keep it when appending.
            descriptor = os.open(
                progress, os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK
            )
            with os.fdopen(descriptor, "a", encoding="utf-8") as fp:
                info = os.fstat(fp.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise OSError("Invalid STATE.md")
                fp.write(f"\n- {stamp} · {outcome}\n")
            if not config.get("archive_after_run"):
                write_file(directory / LAST_SESSION, config["session_id"])
    except (HTTPException, OSError):
        LOG.warning("无法写入 Bot 工作区的执行进度")


def archive_last_session(scope):
    marker = scope / LAST_SESSION
    if marker.is_symlink() or not marker.is_file():
        return
    session_id = marker.read_text(encoding="utf-8").strip()
    try:
        dsh_agent.call(
            "session/archive", {"sessionId": session_id, "workspacePath": str(scope)}
        )
    except dsh_agent.DSHErr as error:
        if error.code != "bridge/session-scope":
            LOG.warning("重置工作区时归档上次 DSH 会话失败 %s", error.code)
    marker.unlink()


def reset(conn, bot):
    require_idle(conn, bot)
    bot_id = bot["id"]
    settings = stored(conn, bot_id)
    profile = bot_studio.BotProfile.model_validate(
        bot_studio.draft(conn, bot)["profile"]
    )
    projects = scope_projects(conn, bot_id, profile)
    active, default = directories(bot_id, settings)
    roots = {active, default}
    if settings["built_directory"]:
        roots.add(Path(settings["built_directory"]))
    with filesystem():
        existing = [
            root
            for root in sorted(roots)
            if managed_root(root, default, create=root in (active, default))
        ]
        for root in existing:
            for name, scope in scopes(root).items():
                dsh_agent.private_directory(scope)
                archive_last_session(scope)
                clear_bundle(scope)
                if root in (active, default) and name in projects:
                    write_bundle(scope, profile, projects[name])
            clear_bundle(root)
            if root in (active, default):
                write_bundle(root, profile)
    conn.execute(
        """INSERT INTO bot_workspaces(bot_id,built_directory,generation) VALUES(%s,%s,1)
           ON CONFLICT(bot_id) DO UPDATE SET built_at=NULL,built_directory=excluded.built_directory,
               generation=bot_workspaces.generation+1""",
        (bot_id, str(active)),
    )
    return view(conn, bot_id)
