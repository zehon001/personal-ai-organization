"""Immutable Profile instructions and private native workspace copies."""

import hashlib
import os
import stat

from . import chat_prompt, dsh_agent
from . import workspace_files as fs
from .profile_schema import profile_for

ROOT = dsh_agent.ROOT
NAME = "AGENTS.md"
SNAPSHOT_KEY = "agents_md_sha256"


def immutable_file(fd, content):
    try:
        fs.immutable_file(fd, NAME, content)
    except FileExistsError:
        fs.immutable_file(fd, NAME, content)


def published(bot, version):
    markdown = version.get("archived_instructions") or chat_prompt.agents_markdown(
        profile_for(version)
    )
    content = markdown.encode("utf-8")
    if len(content) > 1_000_000:
        raise dsh_agent.DSHErr(
            "Profile 指令超过 DSH 的 AGENTS.md 加载上限",
            code="profile-instructions",
            status=422,
        )
    try:
        ROOT.mkdir(mode=0o700, exist_ok=True)
        with fs.absolute_directory(ROOT) as root:
            fs.check(os.fstat(root), folder=True)
            with fs.directory(
                root,
                ("profile-instructions", str(bot["id"]), str(version["id"])),
                create=True,
            ) as at:
                immutable_file(at, content)
    except (ValueError, OSError):
        raise dsh_agent.DSHErr(
            "已发布 Profile 的 AGENTS.md 保存或校验失败",
            code="profile-instructions",
            status=409,
        ) from None
    return content


def write_file(cwd, content):
    try:
        with fs.absolute_directory(cwd) as at:
            fs.check(os.fstat(at), folder=True)
            immutable_file(at, content)
    except (ValueError, OSError):
        raise workspace_error() from None
    return hashlib.sha256(content).hexdigest()


def verify_file(cwd, expected):
    try:
        with fs.absolute_directory(cwd) as at:
            fs.check(os.fstat(at), folder=True)
            content, info = fs.regular(at, NAME)
        if (
            stat.S_IMODE(info.st_mode) != 0o400
            or hashlib.sha256(content).hexdigest() != expected
        ):
            raise ValueError("AGENTS.md content or mode changed")
    except (ValueError, OSError):
        raise workspace_error() from None


def workspace_error():
    return dsh_agent.DSHErr(
        "会话的 AGENTS.md 缺失、已变更或目录不可写，请显式重置上下文",
        code="scope-changed",
        status=409,
    )
