"""Shared, database-free checks for the worker's immutable dispatch plan."""

import hashlib
import os
from pathlib import Path

from apps.api import workspace_files as fs


class Refused(Exception):
    """Only these explicit, public error strings may reach send details."""


def check(condition, message):
    if not condition:
        raise Refused(message)


def validate(request, connection):
    check(connection["available"], connection["detail"])
    check(request["identity"] == connection["identity"], "连接身份发生变化，请重新预览")
    check(request["permission"] in connection["permissions"], "所选权限当前不可用")
    models = [m for m in connection["models"] if m["id"] == request["model"]]
    check(len(models) == 1, "模型已变化，请重新选择")
    levels = models[0]["efforts"]
    check(
        request.get("effort") in levels if levels else not request.get("effort"),
        "该模型无法使用所选思考强度",
    )
    workspace = Path(request["workspace"])
    bot = Path(request.get("bot_workspace", workspace))
    root = Path(request.get("root") or bot)
    check(root in (bot, bot.parent), "未授权登记该工作区根目录")
    check(
        workspace == bot
        or (
            request.get("root")
            and workspace.parent == bot
            and request["agent"] in ("desktop", "acp")
        ),
        "原生指令目录超出授权工作区",
    )
    check(
        workspace.is_absolute() and workspace.resolve(strict=True) == workspace,
        "工作目录无效或存在符号链接",
    )
    check(request["prompt"].strip() or request.get("files"), "缺少发送内容")
    check(bool(request["key"]), "缺少原请求标识")


def content(file, limit):
    """Re-open the exact private object instead of trusting the preview."""
    path = Path(file["path"])
    with fs.absolute_directory(path.parent) as directory:
        fs.check(os.fstat(directory), folder=True)
        data, _ = fs.regular(directory, path.name, limit=limit)
    check(hashlib.sha256(data).hexdigest() == file["sha256"], "附件已变化，请重新预览")
    return data


def check_instructions(request):
    """Verify the current bytes again at the adapter boundary, just before host I/O."""
    plan = request.get("instructions")
    if not plan:
        # Platform calls use their own empty directory and no Bot profile.
        check("bot_workspace" not in request, "缺少会话指令")
        return
    check(
        plan["cwd"] == request["workspace"]
        and hashlib.sha256(plan["text"].encode()).hexdigest() == plan["sha256"],
        "角色指令与确认内容不一致",
    )
    if request["agent"] == "codex":
        check(plan["channel"] == "developerInstructions", "Codex 指令渠道无效")
        return
    check(plan["channel"] == "AGENTS.md", "DSH 指令渠道无效")
    path = Path(plan["cwd"])
    with fs.absolute_directory(path) as fd:
        data, info = fs.regular(fd, "AGENTS.md", limit=1_000_000)
    check(
        data == plan["text"].encode()
        and (not request["root"] or info.st_mode & 0o777 == 0o400),
        "AGENTS.md 已变化，已停止提交",
    )
