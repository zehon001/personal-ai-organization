"""Scoped local adapter for the running DSH Desktop host."""

import hashlib
import json
import logging
import os
import stat
import time
from pathlib import Path
from uuid import uuid4, uuid5

import httpx
from fastapi import HTTPException
from pydantic import Field, computed_field

from . import db
from . import models as m

ROOT = Path(__file__).resolve().parents[2] / ".local"
SOCKET = ROOT / "dsh-desktop.sock"
PRESET = "pao-chat"
PERMISSION = "read-only"
PROVIDER = "dsh-agent"
ADAPTER = "dsh"
RUNTIME = "dsh-agent-v1"
DEFAULT_MODEL = "dsh-default"
TURN_TIMEOUT_SECONDS = 600
LOG = logging.getLogger(__name__)


class Selection(m.Input):
    provider: m.Short
    model: m.Short
    reasoning: m.Short | None = None


class Settings(m.Input):
    enabled: bool
    selection: Selection | None = None


class ModelOption(Selection):
    label: str
    efforts: list[str]

    @computed_field
    @property
    def profile_id(self) -> str:
        key = json.dumps([self.provider, self.model], ensure_ascii=False).encode()
        return "dsh-model-" + hashlib.sha256(key).hexdigest()[:24]


class Status(Settings):
    connected: bool
    models: list[ModelOption]
    effective_selection: Selection | None = None
    permission: str = PERMISSION
    permissions: list[str] = Field(default_factory=lambda: [PERMISSION])
    default_permission: str | None = PERMISSION
    message: str | None = None


class DSHErr(HTTPException):
    def __init__(self, detail, *, code="", status=503):
        self.code = code
        super().__init__(status, detail)


def rpc(method, args=None, *, timeout=8):
    try:
        with httpx.Client(
            transport=httpx.HTTPTransport(uds=str(SOCKET)),
            base_url="http://localhost",
            timeout=timeout,
            trust_env=False,
        ) as client:
            response = client.post(
                "/api/" + method,
                json={
                    "type": "client-request",
                    "method": method,
                    "rpcId": str(uuid4()),
                    "payload": {"args": args or {}},
                },
            )
        response.raise_for_status()
        result = response.json()["result"]
    except (OSError, httpx.HTTPError, KeyError, ValueError, TypeError):
        raise DSHErr("无法连接桌面 DSH，请确认桌面应用和 PAO 适配器已启动") from None
    if not result.get("ok"):
        code = str(result.get("error", {}).get("code", ""))
        detail = {
            "bridge/default-model-changed": "桌面 DSH 默认模型已变更，请重试",
            "bridge/model-unavailable": "所选 DSH 模型已不可用，请刷新目录后重新选择",
            "bridge/permission-unavailable": "所选 DSH 权限预设不可用，请刷新后重选",
            "bridge/session-scope": "DSH 会话的项目工作区或权限预设不匹配",
            "bridge/workspace-scope": "DSH 工作区目录尚未登记",
            "bridge/private-directory": "DSH 工作区须为当前用户的私有目录",
            "bridge/unsupported-operation": "请在桌面 DSH 管理插件",
        }.get(code, f"DSH 拒绝操作 {method}（{code or '未知状态'}）")
        raise DSHErr(
            detail, code=code, status=403 if code == "bridge/session-scope" else 409
        )
    return result.get("value")


def call(method, request):
    return rpc(method, {"request": request})


def catalog():
    native = rpc("session/modelCatalog")
    try:
        models = [
            ModelOption(
                provider=group["id"],
                model=model["id"],
                label=model.get("name") or model["id"],
                efforts=[
                    item["id"]
                    for item in (model.get("reasoning") or {}).get("efforts", [])
                ],
            )
            for group in native["groups"]
            if group["id"] in native["routableProviders"]
            for model in group["models"]
        ]
        default = native.get("default")
        matched_default = next(
            (
                item
                for item in models
                if default and same_model(item, default["provider"], default["model"])
            ),
            None,
        )
        resolved = (
            Selection(
                provider=matched_default.provider,
                model=matched_default.model,
                reasoning=default.get("reasoningEffort"),
            )
            if matched_default
            else None
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        raise DSHErr("DSH 返回的模型目录格式不受支持") from None
    return models, resolved


def same_model(model, provider, ident):
    return model.provider == provider and model.model == ident


def enabled(_c):
    return True


def status(_c):
    try:
        models, default = catalog()
        permissions, default_permission = permission_catalog()
        return Status(
            enabled=True,
            connected=True,
            models=models,
            effective_selection=default,
            permissions=permissions,
            default_permission=default_permission,
            message=None if default else "桌面 DSH 已连接，默认模型当前不可用",
        )
    except DSHErr as error:
        return Status(
            enabled=True,
            connected=False,
            models=[],
            message=error.detail,
        )


def permission_catalog():
    try:
        native = rpc("permissionPresets/catalog")
    except DSHErr as error:
        if error.code == "bridge/unsupported-operation":
            return [PERMISSION], PERMISSION
        raise
    try:
        options = [option["value"] for option in native["options"]]
        default = native.get("defaultPreset")
    except (KeyError, TypeError, AttributeError):
        raise DSHErr("DSH 返回的权限目录格式不受支持") from None
    return options, default if default in options else None


def save(c, data):
    if not data.enabled or data.selection is not None:
        raise HTTPException(
            422, "请在 Bot Studio 为各 Bot 选择模型，桌面 DSH 管理默认模型"
        )
    return status(c)


def private_directory(directory):
    info = directory.lstat()
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_mode & 0o077
        or directory.resolve() != directory
    ):
        raise DSHErr("DSH 工作区须为当前用户的私有目录", status=422)


def workspace(project, directory=None):
    root = ROOT / "dsh-workspaces"
    try:
        root.mkdir(mode=0o700, exist_ok=True)
        private_directory(root)
        if directory is None:
            # Existing queued jobs can still refer to the earlier project layout.
            digest = uuid5(db.OWNER, f"dsh-project:{project}").hex[:12]
            prefix = (
                project
                if project.isascii() and project.replace("-", "").isalnum()
                else "project"
            )
            directory = root / f"{prefix}-{digest}"
            directory.mkdir(mode=0o700, exist_ok=True)
        else:
            directory = Path(directory)
            private_directory(directory)
            grants = root / ".targets"
            grants.mkdir(mode=0o700, exist_ok=True)
            private_directory(grants)
            grant = grants / hashlib.sha256(os.fsencode(directory)).hexdigest()
            try:
                grant.symlink_to(directory, target_is_directory=True)
            except FileExistsError:
                if grant.readlink() != directory or grant.lstat().st_uid != os.getuid():
                    raise DSHErr("DSH 工作区登记与实际目录不匹配", status=409) from None
        private_directory(directory)
    except OSError:
        raise DSHErr("无法访问 DSH 工作区目录") from None
    path = str(directory)
    item = call("workspace/create", {"path": path})["workspace"]
    if item["path"] != path:
        raise DSHErr("DSH 工作区路径不匹配")
    return item


def verify_scope(session_id, path):
    projection = call("session/projections", {"sessionId": session_id})
    values = (projection or {}).get("values", {})
    if (projection or {}).get("kind") != "sequenced" or values.get(
        "workingDirectory"
    ) != path:
        raise DSHErr("DSH 会话已超出项目工作区", status=403)
    return values.get("permissions", {}).get("currentValue")


def ensure_session(
    project,
    session_id,
    title,
    selection,
    *,
    workspace_id=None,
    directory=None,
    permission=PERMISSION,
    follow_default=True,
    follow_default_reasoning=True,
):
    item = (
        workspace(project, directory) if directory is not None else workspace(project)
    )
    if workspace_id is not None and item["workspaceId"] != workspace_id:
        raise DSHErr("DSH 工作区绑定已变化", status=409)
    if session_id not in item["sessionIds"]:
        created = call(
            "session/create",
            {
                "workspaceId": item["workspaceId"],
                "sessionId": session_id,
                "agentPreset": PRESET,
                "permission": permission,
            },
        )
        if (
            created.get("sessionId") != session_id
            or created.get("agentPreset") != PRESET
        ):
            raise DSHErr("DSH 没有建立预期的专用会话")
        call("session/rename", {"sessionId": session_id, "title": title})
    if verify_scope(session_id, item["path"]) != permission:
        call(
            "session/permission",
            {
                "sessionId": session_id,
                "workspaceId": item["workspaceId"],
                "permission": permission,
            },
        )
        if verify_scope(session_id, item["path"]) != permission:
            raise DSHErr("DSH 会话未应用所选权限", status=403)
    if selection is not None:
        result = call(
            "session/selectModel",
            {
                "sessionId": session_id,
                "workspaceId": item["workspaceId"],
                "selection": selection,
                "followDefault": follow_default,
                "followDefaultReasoning": follow_default_reasoning,
                "permission": permission,
            },
        )
        selected = result.get("selected") or {}
        if (selected.get("provider"), selected.get("model")) != (
            selection["provider"],
            selection["model"],
        ) or selected.get("reasoningEffort") != selection.get("reasoning"):
            raise DSHErr("DSH 会话未应用所选模型")
    return item["workspaceId"]


def resolve_model(resolved, model_ref, reasoning=None):
    if not resolved.enabled or not resolved.connected:
        raise DSHErr(resolved.message or "无法连接桌面 DSH")
    if model_ref in (None, DEFAULT_MODEL):
        selection = resolved.effective_selection
        if selection is None:
            raise DSHErr("桌面 DSH 默认模型当前不可用，请从目录选择模型")
    else:
        selection = next(
            (model for model in resolved.models if model.profile_id == model_ref), None
        )
        if selection is None:
            raise DSHErr("所选 DSH 模型已不可用，请刷新目录后重新选择", status=422)
    if reasoning is None:
        return selection
    option = next(
        (
            model
            for model in resolved.models
            if same_model(model, selection.provider, selection.model)
        ),
        None,
    )
    if not option or reasoning not in option.efforts:
        raise DSHErr(
            "所选 DSH 模型不支持此思考强度，请重新选择",
            code="reasoning-unavailable",
            status=422,
        )
    return Selection(
        provider=selection.provider, model=selection.model, reasoning=reasoning
    )


def session_configuration(state, model):
    selection = resolve_model(state, model.model_profile_id, model.reasoning_effort)
    permission = (
        model.dsh_permission
        if model.dsh_permission is not None
        else state.default_permission
    )
    if not permission or permission not in state.permissions:
        raise DSHErr(
            "所选 DSH 权限预设不可用，请刷新后重选",
            code="bridge/permission-unavailable",
            status=422,
        )
    return {
        "selection": selection.model_dump(include=set(Selection.model_fields)),
        "permission": permission,
        "follow_default": model.model_profile_id in (None, DEFAULT_MODEL),
        "follow_default_reasoning": model.reasoning_effort is None,
    }


def session_title(profile, title):
    return f"{profile.identity.display_name} · {title}"[:120]


def create_chat(c, chat_id, project, title, model, plan):
    config = session_configuration(status(c), model)
    session_id = f"session-pao-{uuid5(chat_id, f'{plan.generation}:{plan.path}')}"
    workspace_id = ensure_session(
        project,
        session_id,
        plan.session_title or title,
        config["selection"],
        directory=plan.path,
        permission=config["permission"],
        follow_default=config["follow_default"],
        follow_default_reasoning=config["follow_default_reasoning"],
    )
    return (
        workspace_id,
        session_id,
        {
            **config["selection"],
            "workspace_path": plan.path,
            "workspace_generation": plan.generation,
        },
    )


def route(chat, user, bot_id, profile, config, plan, *, attempt):
    explicit = any(
        block["type"] == "mention" for block in user["content"].get("blocks", [])
    )
    no_history = (
        "recent_messages" not in profile.context.context_sections
        or not profile.context.max_history_messages
    )
    scope = chat["dsh_selection"] or {}
    same_workspace = (
        bot_id == chat["bot_id"]
        and scope.get("workspace_path") == plan.path
        and scope.get("workspace_generation") == plan.generation
    )
    fresh = not plan.reuse_session or plan.archive_after_run
    separate = explicit or no_history or fresh
    split = f"{user['id']}:{attempt}" if separate else user["thread_id"]
    use_anchor = (
        same_workspace
        and chat["dsh_session_id"]
        and user["thread_id"] is None
        and (
            not separate
            or (
                fresh
                and not explicit
                and not no_history
                and user["sequence"] == 1
                and attempt == 1
            )
        )
    )
    session_id = (
        chat["dsh_session_id"]
        if use_anchor
        else f"session-pao-{uuid5(chat['id'], f'{bot_id}:{split}:{plan.generation}:{plan.path}')}"
    )
    return {
        **config,
        "session_id": session_id,
        "workspace_id": chat["dsh_workspace_id"] if same_workspace else None,
        "workspace_path": plan.path,
        "workspace_generation": plan.generation,
        "archive_after_run": plan.archive_after_run,
        "title": plan.session_title or session_title(profile, chat["title"]),
        "project_id": chat["project_id"],
    }


def native_turn(config, request_id, prompt, active):
    if not active():
        return None
    session_id = config["session_id"]
    permission = config.get("permission", PERMISSION)
    directory = config.get("workspace_path")
    workspace_id = ensure_session(
        config["project_id"],
        session_id,
        config["title"],
        None,
        workspace_id=config["workspace_id"],
        directory=directory,
        permission=permission,
    )
    instructions, *messages = prompt
    context = "\n\n".join(f"[{row['role']}]\n{row['content']}" for row in messages[:-1])
    text = (
        f"Bot 配置\n{instructions['content']}\n\n"
        + (f"引用\n{context}\n\n" if context else "")
        + f"用户消息\n{messages[-1]['content']}"
    )
    if not active():
        return None
    receipt = call(
        "session/prompt",
        {
            "sessionId": session_id,
            "workspaceId": workspace_id,
            "requestId": request_id,
            "selection": config["selection"],
            "followDefault": config.get("follow_default", True),
            "followDefaultReasoning": config.get("follow_default_reasoning", True),
            "permission": permission,
            "mode": "queue",
            "content": [
                {"type": "text", "text": "用户对话内容。按 Bot 配置回应。\n\n" + text}
            ],
        },
    )
    if not receipt.get("accepted"):
        raise DSHErr("DSH 未接收本轮消息")
    address = {"kind": "session", "sessionId": session_id}
    until = time.monotonic() + TURN_TIMEOUT_SECONDS
    answer = None
    stopped = False
    try:
        while time.monotonic() < until:
            if not active():
                stopped = True
                return None
            page = call("session/events", {"address": address, "maxMessages": 64})
            answer = turn_result(page, request_id)
            if answer is not None:
                text, tokens = answer
                if directory:
                    text = text.replace(directory, "[Bot 工作区]")
                return text.replace(str(ROOT), "[PAO 私有目录]"), tokens
            time.sleep(0.4)
        raise DSHErr("DSH 等待回复超时")
    finally:
        if answer is None:
            try:
                call("session/cancel", {"sessionId": session_id})
            except DSHErr:
                pass
        if not stopped and config.get("archive_after_run"):
            try:
                call(
                    "session/archive",
                    {"sessionId": session_id, "workspaceId": workspace_id},
                )
            except DSHErr as error:
                LOG.warning("DSH 工作区会话归档失败 %s", error.code)


def turn_result(page, request_id):
    turn = matched = None
    text = []
    tokens = 0
    for record in page["records"]:
        event = record.get("event", {})
        kind = event.get("type")
        data = event.get("data", {})
        if kind == "turn/start":
            turn = data["turn"]
        elif (
            kind == "user/message" and data.get("source", {}).get("rpcId") == request_id
        ):
            matched = turn
        if matched is None or data.get("turn") != matched:
            continue
        if kind == "assistant/message":
            text.extend(
                part["text"]
                for part in data["message"].get("content", [])
                if part.get("type") == "text"
            )
            tokens += data.get("usage", {}).get("outputTokens", 0) or 0
        elif kind == "turn/end":
            result = "\n\n".join(text).strip()
            if not result or data.get("reason", {}).get("kind") != "completed":
                raise DSHErr(
                    "DSH 本轮未返回完整文本，请检查模型或在 DSH 中查看运行状态"
                )
            if len(result) > 12000:
                raise DSHErr("DSH 回复超过本地消息长度上限，请缩短请求后重试")
            return result, tokens
    return None
