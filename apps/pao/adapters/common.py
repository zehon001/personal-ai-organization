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
    root = Path(request.get("root") or workspace)
    check(root in (workspace, workspace.parent), "未授权登记该工作区根目录")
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
