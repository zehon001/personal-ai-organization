"""Immutable, version-scoped DSH working directories within a managed Bot workspace."""

import json
import os
import stat
from pathlib import Path
from tempfile import TemporaryDirectory

from .io import (
    accessible,
    descend,
    directory,
    file_stat,
    identity,
    move,
    occupied,
    regular,
    require,
    sha,
    write_new,
)
from .workspace import pinned, record

NAME = "AGENTS.md"
LIMIT = 1_000_000
# This is the only link PAO creates in a DSH directory. Never follow it for file I/O.
SKILL_TARGET = "../../.agents/skills"


def _read(fd, expected, *, managed=True):
    data, info = regular(fd, NAME, LIMIT)
    require(
        sha(data) == expected
        and info.st_uid == os.getuid()
        and stat.S_IMODE(info.st_mode) in ((0o400,) if managed else (0o400, 0o600)),
        "AGENTS.md 与会话固定版本不符，已停止发送并保留原文件",
    )
    return identity(info)


def _link(fd):
    with descend(fd, [".agents"]) as parent:
        info = file_stat(parent, "skills")
        require(
            stat.S_ISLNK(info.st_mode)
            and info.st_uid == os.getuid()
            and os.readlink("skills", dir_fd=parent) == SKILL_TARGET,
            "DSH 技能目录引用已变化",
        )
        return [identity(os.fstat(parent)), identity(info)]


def _connect_skills(path, fd):
    require(not occupied(fd, ".agents"), "DSH 运行目录中的 .agents 已被占用")
    with TemporaryDirectory(dir=path, prefix=".pao-link-") as stage:
        name = Path(stage).name
        with descend(fd, [name]) as parent:
            os.symlink(SKILL_TARGET, "skills", dir_fd=parent)
        move(fd, name, fd, ".agents")


def _target(bot):
    # Check each component without following links out of the authorized Bot root.
    with directory(bot / ".agents" / "skills"):
        pass


def _manifest(fd, expected):
    return {
        "directory": identity(os.fstat(fd)),
        "file": _read(fd, expected),
        "sha256": expected,
        "skills": _link(fd) if occupied(fd, ".agents") else None,
    }


def inspect(path, stamp):
    """Check directory, file and optional skill link against the original registration."""
    saved = json.loads(stamp)
    with directory(path, saved["directory"]) as fd:
        require(
            _manifest(fd, saved["sha256"]) == saved, "DSH 指令文件或技能引用已被替换"
        )
    return saved


def restore(path, stamp):
    """Recreate only the fixed relative link. A snapshot cannot supply its target."""
    saved = json.loads(stamp)
    with directory(path) as fd:
        if saved["skills"]:
            _target(path.parent)
            with descend(fd, [".agents"]) as parent:
                os.symlink(SKILL_TARGET, "skills", dir_fd=parent)
        return json.dumps(_manifest(fd, saved["sha256"]))


def prepare(c, bid, plan, *, phase):
    """Preview is read-only. Admission creates once. A worker may only verify."""
    instructions = plan["instructions"]
    if instructions["channel"] != NAME:
        return
    bot = Path(plan["workspace"])
    cwd = Path(instructions["cwd"])
    expected = instructions["sha256"]
    data = instructions["text"].encode()
    require(
        sha(data) == expected and len(data) <= LIMIT, "角色指令摘要不符或超出宿主限制"
    )
    with accessible():
        if not plan["root"]:
            # Even an authorized custom cwd is not PAO-owned.
            require(cwd == bot, "自定义目录与指令目录不一致")
            owner = pinned(c, bid, bot, working=True)
            with directory(bot, owner["identity"]) as fd:
                require(
                    occupied(fd, NAME),
                    "自定义目录缺少与固定版本一致的 AGENTS.md。不会自动写入，请使用受管工作区",
                )
                _read(fd, expected, managed=False)
            return

        require(cwd.parent == bot, "DSH 指令目录不属于此 Bot")
        if phase == "preview" and not record(c, bid, bot):
            # New workspace generation: the Bot directory itself does not exist yet.
            return
        owner = pinned(c, bid, bot, working=True)
        require(owner["kind"] == "workspace", "DSH 指令只能写入受管工作区")
        saved = record(c, bid, cwd)
        needs_link = bool(plan["skills"])
        with directory(bot, owner["identity"]) as base:
            if saved:
                require(saved["kind"] == "dsh", "指令目录归属不符")
                manifest = inspect(cwd, saved["identity"])
                require(manifest["sha256"] == expected, "DSH 指令与发布版不符")
                if manifest["skills"]:
                    _target(bot)
                if not needs_link or manifest["skills"]:
                    return
            else:
                require(
                    not occupied(base, cwd.name),
                    "DSH 指令目录已被占用，不会覆盖已有文件",
                )
            if phase == "preview":
                return
            require(phase == "admit", "DSH 指令尚未就位，已停止派发")
            if needs_link:
                _target(bot)
            if saved:
                with directory(cwd, manifest["directory"]) as fd:
                    _connect_skills(cwd, fd)
                    stamp = json.dumps(_manifest(fd, expected))
            else:
                # Publish the complete bundle without adopting a pre-existing directory.
                with TemporaryDirectory(dir=bot, prefix=".pao-dsh-") as stage:
                    name = Path(stage).name
                    with descend(base, [name]) as fd:
                        write_new(fd, NAME, data, 0o400)
                        if needs_link:
                            _connect_skills(stage, fd)
                        stamp = json.dumps(_manifest(fd, expected))
                        move(base, name, base, cwd.name)
            c.execute(
                """INSERT INTO resource_dirs VALUES(?,'',?,'dsh',?)
                ON CONFLICT(bot_id,path) DO UPDATE SET identity=excluded.identity""",
                (bid, str(cwd), stamp),
            )
