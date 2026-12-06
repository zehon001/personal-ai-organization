"""Scoped local adapter for the running DSH Desktop host."""

import hashlib
import json
import logging
import os
import stat
import time
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Literal, get_args
from uuid import uuid5

from fastapi import HTTPException
from pydantic import Field, computed_field

from . import db, dsh_bridge, workspace_files
from . import models as m

DSHErr = dsh_bridge.DSHErr
ROOT = Path(__file__).resolve().parents[2] / ".local"
BRIDGE = ContextVar[dsh_bridge.Bridge | None]("dsh_bridge", default=None)
PermissionMode = Literal["read-only", "workspace-write", "danger-full-access"]
PERMISSION_MODES = get_args(PermissionMode)
PERMISSION = "read-only"
DANGER_PERMISSION = "danger-full-access"
PROVIDER = "dsh-agent"
ADAPTER = "dsh"
RUNTIME = "dsh-agent-v1"
DEFAULT_MODEL = "dsh-default"
TURN_TIMEOUT_SECONDS = 600
MAX_OUTPUT_CHARACTERS = 12000
MAX_OUTPUT_TOKENS = 12000
LOG = logging.getLogger(__name__)
SESSION_UNAVAILABLE = {
    "archived": "Agent 会话已在 DSH 归档",
    "missing": "Agent 会话已从 DSH 移除",
}


class ModelConfigurationError(DSHErr):
    """User-facing advice assembled from the validated model catalog."""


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
    error_code: str | None = None


@contextmanager
def use_bridge(bridge):
    token = BRIDGE.set(bridge)
    try:
        yield
    finally:
        BRIDGE.reset(token)


def bridge_connection():
    return BRIDGE.get() or dsh_bridge.require()


def rpc(method, args=None, *, timeout=8):
    bridge = bridge_connection()
    result = dsh_bridge.request(bridge.socket_path, method, args, timeout=timeout)
    if not result.get("ok"):
        code = str(result.get("error", {}).get("code", ""))
        detail = {
            "bridge/default-model-changed": "桌面 DSH 默认模型已变更，请重试",
            "bridge/model-unavailable": "所选 DSH 模型已不可用，请刷新目录后重新选择",
            "bridge/permission-unavailable": "所选 DSH 权限预设不可用，请刷新后重选",
            "bridge/session-scope": "DSH 会话的项目工作区或权限预设不匹配",
            "bridge/workspace-scope": "DSH 工作区目录尚未登记",
            "bridge/private-directory": "DSH 工作区须为当前用户的私有目录",
            "bridge/unsupported-operation": "当前 DSH 桥接版本不支持此操作",
        }.get(code, f"DSH 拒绝操作 {method}（{code or '未知状态'}）")
        LOG.info("DSH RPC %s rejected (%s)", method, code)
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
                reasoning=(model.get("reasoning") or {}).get("defaultEffort"),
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
                reasoning=default.get("reasoningEffort", matched_default.reasoning),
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
            error_code=error.code,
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
    except (KeyError, TypeError, AttributeError):
        raise DSHErr("DSH 返回的权限目录格式不受支持") from None
    if PERMISSION not in options:
        raise DSHErr("桌面 DSH 缺少只读权限预设")
    modes = [mode for mode in PERMISSION_MODES if mode in options]
    return modes, native.get("defaultPreset") if native.get(
        "defaultPreset"
    ) in modes else None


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
    root = Path(bridge_connection().workspace_root)
    try:
        private_directory(root)
        if directory is None:
            # Existing queued jobs can still refer to the earlier project layout.
            digest = uuid5(db.OWNER, f"dsh-project:{project}").hex[:12]
            prefix = (
                project
                if project and project.isascii() and project.replace("-", "").isalnum()
                else "project"
            )
            directory = root / f"{prefix}-{digest}"
            directory.mkdir(mode=0o700, exist_ok=True)
        else:
            directory = Path(directory)
            private_directory(directory)
        if directory.parent != root:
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
    except OSError as error:
        LOG.warning("Unable to register DSH workspace: %s", error, exc_info=True)
        raise DSHErr(
            "无法访问 DSH 工作区目录", code="bridge/workspace-scope"
        ) from error
    path = str(directory)
    item = call("workspace/create", {"path": path})["workspace"]
    if item["path"] != path:
        raise DSHErr("DSH 工作区路径不匹配")
    return item


def native_registration(session_id, workspace_id, path):
    bridge = bridge_connection()
    if not session_id.startswith(bridge.session_prefix):
        return None
    profile = Path(bridge.profile_directory)
    evidence = registry_entry(profile / "storages", session_id, workspace_id, path)
    if evidence is not None:
        return evidence
    # Hosts can share their storage root across Profiles. A miss there proves nothing.
    if profile.parent.name == "profiles":
        return registry_entry(
            profile.parent.parent / "storages",
            session_id,
            workspace_id,
            path,
            shared=True,
        )
    return None


def registry_entry(storage, session_id, workspace_id, path, *, shared=False):
    try:
        with workspace_files.absolute_directory(storage) as at:
            fd = os.open("workspace.json", workspace_files.READ, dir_fd=at)
            with os.fdopen(fd, "rb") as source:
                workspace_files.check(os.fstat(source.fileno()), folder=False)
                data = json.load(source)
        if data["unit"] != {"name": "workspace", "version": 2}:
            return None
        workspaces = data["tables"]["workspaces"]
        archives = data["global"]["archivedSessionIds"]
        if not isinstance(archives, list):
            return None
        workspace = workspaces.get(workspace_id)
        if session_id in archives:
            return "archived"
        if workspace and session_id in workspace["sessionIds"]:
            return "registered" if workspace["path"] == path else "mismatch"
        if not shared:
            return (
                "mismatch"
                if any(
                    session_id in entry["sessionIds"] for entry in workspaces.values()
                )
                else "missing"
            )
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def verify_scope(session_id, path, *, workspace_id=None, check_lifecycle=False):
    try:
        with workspace_files.absolute_directory(path) as at:
            workspace_files.check(os.fstat(at), folder=True)
    except (OSError, ValueError):
        raise DSHErr(
            "原工作目录不可用，请重置上下文", code="scope-changed", status=409
        ) from None
    try:
        projection = call("session/projections", {"sessionId": session_id})
    except DSHErr as error:
        if check_lifecycle and error.code in ("session/not-found", "session/missing"):
            raise DSHErr(
                SESSION_UNAVAILABLE["missing"], code="missing", status=409
            ) from None
        if check_lifecycle and error.code == "bridge/session-scope":
            evidence = native_registration(session_id, workspace_id, path)
            if evidence in SESSION_UNAVAILABLE:
                raise DSHErr(
                    SESSION_UNAVAILABLE[evidence], code=evidence, status=409
                ) from None
        raise
    values = (projection or {}).get("values", {})
    if (
        (projection or {}).get("kind") != "sequenced"
        or values.get("workingDirectory") != path
        or values.get("agentPreset") != bridge_connection().agent_preset
    ):
        raise DSHErr("DSH 会话已超出项目工作区", code="scope-changed", status=403)
    return values.get("permissions", {}).get("currentValue")


def set_session_permission(
    session_id, workspace_id, directory, previous_permission, permission
):
    require_permission_mode(previous_permission)
    require_permission_mode(permission)
    if not isinstance(workspace_id, str) or not workspace_id:
        raise DSHErr("会话缺少原生 DSH 工作区绑定", code="scope-changed", status=409)
    # A retry can find DSH at the target after the PAO transaction rolled back.
    if verify_scope(session_id, directory) not in (previous_permission, permission):
        raise DSHErr("DSH 会话当前权限已变化", code="scope-changed", status=409)
    call(
        "session/permission",
        {
            "sessionId": session_id,
            "workspaceId": workspace_id,
            "permission": permission,
        },
    )
    applied = verify_scope(session_id, directory)
    if applied != permission:
        raise DSHErr("DSH 会话未应用所选权限", code="scope-changed", status=409)
    return applied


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
    require_permission_mode(permission)
    preset = bridge_connection().agent_preset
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
                "agentPreset": preset,
                "permission": permission,
            },
        )
        if (
            created.get("sessionId") != session_id
            or created.get("agentPreset") != preset
        ):
            raise DSHErr("DSH 没有建立预期的专用会话")
        call("session/rename", {"sessionId": session_id, "title": title})
    if verify_scope(session_id, item["path"]) != permission:
        raise DSHErr(
            "DSH 会话权限与快照不匹配，请显式重置上下文",
            code="scope-changed",
            status=403,
        )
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
    follow_default = model_ref in (None, DEFAULT_MODEL)
    if follow_default:
        selection = resolved.effective_selection
        if selection is None:
            raise ModelConfigurationError(
                "此 DSH Profile 暂无可用的默认模型。请刷新目录或固定一个可用模型。",
                code="dsh-default-model-unavailable",
                status=422,
            )
    else:
        selection = next(
            (model for model in resolved.models if model.profile_id == model_ref), None
        )
        if selection is None:
            raise ModelConfigurationError(
                "固定的 DSH 模型已不在目录中。请刷新目录后重新选择。",
                code="dsh-model-unavailable",
                status=422,
            )
    effort = selection.reasoning if reasoning is None else reasoning
    if effort is None:
        return selection
    option = next(
        (
            model
            for model in resolved.models
            if same_model(model, selection.provider, selection.model)
        ),
        None,
    )
    if not option or effort not in option.efforts:
        levels = "、".join(option.efforts) if option and option.efforts else ""
        advice = f"可选档位为 {levels}。" if levels else "此模型暂无可选档位。"
        policy = "Profile 当前默认模型" if follow_default else "固定模型"
        raise ModelConfigurationError(
            f"{policy} {selection.model} 不支持推理档 {effort}。{advice}请返回运行配置重新选择。",
            code="reasoning-unavailable",
            status=422,
        )
    return Selection(
        provider=selection.provider, model=selection.model, reasoning=effort
    )


def require_permission_mode(permission):
    if permission not in PERMISSION_MODES:
        raise DSHErr(
            "所选 DSH 权限预设不受支持",
            code="bridge/permission-unavailable",
            status=422,
        )


def session_configuration(state, model_ref, thinking_level, permission):
    selection = resolve_model(state, model_ref, thinking_level)
    require_permission_mode(permission)
    if permission not in state.permissions:
        raise DSHErr(
            "所选 DSH 权限预设不可用，请刷新后重选",
            code="bridge/permission-unavailable",
            status=422,
        )
    return {
        "selection": selection.model_dump(include=set(Selection.model_fields)),
        "permission": permission,
        "follow_default": model_ref in (None, DEFAULT_MODEL),
        "follow_default_reasoning": thinking_level is None,
    }


def attachment_address(config):
    return {
        "sessionId": config["session_id"],
        "workspaceId": config["workspace_id"],
        "permission": config.get("permission", PERMISSION),
    }


def require_attachment_support(config):
    try:
        capabilities = call(
            "session/attachmentCapabilities", attachment_address(config)
        )
    except DSHErr as error:
        if error.code == "bridge/unsupported-operation":
            raise DSHErr(
                "当前 DSH 桥接尚未支持原生附件，请更新桥接后重试",
                code="attachments-unsupported",
                status=422,
            ) from None
        raise
    if (
        not isinstance(capabilities, dict)
        or capabilities.get("version") != 1
        or not all(
            capabilities.get(key) is True
            for key in ("native_files", "scoped_attachment_read", "native_handle_paths")
        )
    ):
        raise DSHErr(
            "当前 DSH 会话没有受限附件读取能力，请更新桥接或重置会话",
            code="attachments-unsupported",
            status=422,
        )


def release_attachments(config, request_id):
    return call(
        "session/releaseAttachments",
        {**attachment_address(config), "requestId": request_id},
    )


def native_turn(config, request_id, prompt, active):
    if not active():
        return None
    session_id = config["session_id"]
    permission = config.get("permission", PERMISSION)
    require_permission_mode(permission)
    directory = config.get("workspace_path")
    if config.get("agents_md_sha256"):
        from . import dsh_instructions

        dsh_instructions.verify_file(directory, config["agents_md_sha256"])
    if config.get("managed"):
        workspace_id = config["workspace_id"]
        if (
            not workspace_id
            or verify_scope(
                session_id, directory, workspace_id=workspace_id, check_lifecycle=True
            )
            != permission
        ):
            raise DSHErr("原 Agent 会话不可恢复，请重置上下文", code="scope-changed")
    else:
        workspace_id = ensure_session(
            config["project_id"],
            session_id,
            config["title"],
            None,
            workspace_id=config["workspace_id"],
            directory=directory,
            permission=permission,
        )
    text = "\n\n".join(row["content"] for row in prompt if row.get("content"))
    files = [item for row in prompt for item in row.get("attachment_files", [])]
    if not active():
        return None
    if config.get("managed"):
        from apps.extensions.assets import inspect_content

        try:
            inspect_content(text)
        except HTTPException:
            raise DSHErr(
                "输入含疑似凭据，请脱敏后重试", code="unsafe-input", status=422
            ) from None
    content = [{"type": "text", "text": text}]
    if files:
        require_attachment_support(config)
        prepared = call(
            "session/prepareAttachments",
            {
                **attachment_address(config),
                "requestId": request_id,
                "messageId": config["message_id"],
                "files": files,
            },
        )
        receipts = prepared.get("files", []) if isinstance(prepared, dict) else []
        indexed = (
            {
                receipt.get("attachmentId"): receipt
                for receipt in receipts
                if isinstance(receipt, dict)
                and isinstance(receipt.get("attachmentId"), str)
            }
            if isinstance(receipts, list)
            else {}
        )
        if (
            not isinstance(prepared, dict)
            or prepared.get("version") != 1
            or len(indexed) != len(files)
            or len(receipts) != len(files)
            or any(
                not (receipt := indexed.get(item["attachmentId"]))
                or receipt.get("sha256") != item["sha256"]
                or receipt.get("bytes") != item["bytes"]
                or not isinstance(receipt.get("receiptId"), str)
                or not receipt["receiptId"]
                for item in files
            )
        ):
            raise DSHErr(
                "DSH 附件回执与当前消息不匹配", code="attachment-mismatch", status=409
            )
        content.extend(
            {"type": "file", "receiptId": indexed[item["attachmentId"]]["receiptId"]}
            for item in files
        )
        if not active():
            return None
    observe = config.get("observe", lambda *_: None)
    observe("dispatching")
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
            "content": content,
        },
    )
    if not receipt.get("accepted"):
        raise DSHErr("DSH 未接收本轮消息")
    try:
        observe("accepted")
    except HTTPException:
        call("session/cancel", {"sessionId": session_id})
        raise
    observed_turn = None
    observe_tool = config.get("observe_tool")
    observed_tools = {}
    reported_tools = set()
    address = {"kind": "session", "sessionId": session_id}
    until = time.monotonic() + min(
        config.get("timeout", TURN_TIMEOUT_SECONDS), TURN_TIMEOUT_SECONDS
    )
    answer = None
    try:
        while time.monotonic() < until:
            if not active():
                return None
            page = call("session/events", {"address": address, "maxMessages": 64})
            if observed_turn is None:
                observed_turn = request_turn(page, request_id)
                if observed_turn is not None:
                    observe("turn.started")
            if observe_tool and observed_turn is not None:
                for record in page["records"]:
                    event = record.get("event", {})
                    kind, data = event.get("type"), event.get("data", {})
                    if data.get("turn") != observed_turn:
                        continue
                    if kind == "tool/call":
                        call_id, name = data.get("callId"), data.get("name")
                        if not isinstance(call_id, str) or not isinstance(name, str):
                            continue
                        observed_tools[call_id] = name
                    elif kind == "tool/result":
                        call_id = (
                            data.get("message", {}).get("source", {}).get("callId")
                        )
                        if (
                            not isinstance(call_id, str)
                            or call_id not in observed_tools
                        ):
                            continue
                    else:
                        continue
                    source = (kind, call_id)
                    if source not in reported_tools:
                        observe_tool(kind, call_id, observed_tools[call_id])
                        reported_tools.add(source)
            answer = turn_result(
                page, request_id, observed_turn, config.get("reported_usage")
            )

            if answer is not None:
                text, tokens = answer
                if directory:
                    text = text.replace(directory, "[Bot 工作区]")
                return text.replace(str(ROOT), "[PAO 私有目录]"), tokens
            time.sleep(0.4)
        raise DSHErr("DSH 等待回复超时", code="timeout")
    finally:
        if answer is None:
            try:
                call("session/cancel", {"sessionId": session_id})
            except DSHErr:
                pass


def request_turn(page, request_id):
    turn = None
    for record in page["records"]:
        event = record.get("event", {})
        data = event.get("data", {})
        if event.get("type") == "turn/start":
            turn = data["turn"]
        if (
            event.get("type") == "user/message"
            and data.get("source", {}).get("rpcId") == request_id
        ):
            return data.get("turn", turn)
    return None


def turn_result(page, request_id, matched=None, reported_usage=None):
    matched = matched if matched is not None else request_turn(page, request_id)
    text = []
    tokens = 0
    cache_read_tokens = 0
    cache_usage_complete = True
    for record in page["records"]:
        event = record.get("event", {})
        kind = event.get("type")
        data = event.get("data", {})
        if matched is None or data.get("turn") != matched:
            continue
        if kind == "assistant/message":
            text.extend(
                part["text"]
                for part in data["message"].get("content", [])
                if part.get("type") == "text"
            )
            usage = data.get("usage") or {}
            tokens += usage.get("outputTokens", 0) or 0
            reads = usage.get("cacheReadTokens")
            if type(reads) is int and reads >= 0:
                cache_read_tokens += reads
            else:
                cache_usage_complete = False
        elif kind == "turn/end":
            result = "\n\n".join(text).strip()
            reason = data.get("reason", {}).get("kind")
            if reason == "aborted":
                raise DSHErr(
                    "原生轮次已中断",
                    code="turn-interrupted",
                    status=409,
                    output_tokens=tokens,
                )
            if not result or reason != "completed":
                raise DSHErr(
                    "DSH 本轮未返回完整文本，请检查模型或在 DSH 中查看运行状态",
                    code="turn-failed",
                    output_tokens=tokens,
                )
            if len(result) > MAX_OUTPUT_CHARACTERS or tokens > MAX_OUTPUT_TOKENS:
                raise DSHErr(
                    "DSH 回复超过单次输出上限，请缩短请求后重试",
                    code="turn-failed",
                    output_tokens=tokens,
                )
            if reported_usage is not None and cache_usage_complete:
                reported_usage["cached_input_tokens"] = cache_read_tokens
            return result, tokens
    return None
