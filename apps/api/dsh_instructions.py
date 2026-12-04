"""Materialize and verify the fixed DSH instruction file in its authorized cwd."""

import hashlib
import os
import stat

from . import dsh_agent
from . import workspace_files as fs

NAME = "AGENTS.md"
SNAPSHOT_KEY = "agents_md_sha256"


def immutable_file(fd, content):
    try:
        fs.immutable_file(fd, NAME, content)
    except FileExistsError:
        fs.immutable_file(fd, NAME, content)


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
