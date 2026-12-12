"""DSH Desktop scoped bridge. Session creation and prompt acceptance are separate."""

import hashlib
import json
import os
import re
import stat
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from apps.api import dsh_bridge as bridge
from apps.api import workspace_files as fs

from .common import Refused, check, check_instructions, content, validate

NAME = "DSH · Desktop"
UNAVAILABLE = "请打开 DSH Desktop 并启用本机会话桥接"
PERMISSIONS = {
    "read": "read-only",
    "workspace": "workspace-write",
    "full": "danger-full-access",
}
FILE_TYPES = {"text/plain": ".txt", "text/markdown": ".md"}


def _rpc(host, method, **params):
    result = bridge.request(host.socket_path, method, {"request": params})
    if not result["ok"]:
        code = result.get("error", {}).get("code")
        raise Refused(
            {
                "bridge/permission-unavailable": "DSH 权限预设已变化",
                "bridge/model-unavailable": "DSH 所选模型已不可用",
                "bridge/session-scope": "原生会话不可用，请核对原工作区和权限",
                "bridge/workspace-scope": "DSH 工作区登记无效",
                "bridge/private-directory": "DSH 需要当前用户独占的私有工作目录",
            }.get(code, "DSH 未确认操作，请检查桥接和原会话")
        )
    return result["value"]


def _identity(host):
    # Changed bridge builds, Profile or agent preset require a fresh choice.
    facts = [
        host.instance_id,
        host.plugin_version,
        host.agent_preset,
        host.session_prefix,
    ]
    return (
        host.profile
        + " · "
        + hashlib.sha256(json.dumps(facts).encode()).hexdigest()[:12]
    )


def _host(identity=None):
    profiles = bridge.discover().bridges
    name = os.environ.get("PAO_DSH_PROFILE")
    if name:
        profiles = [item for item in profiles if item.profile == name]
    check(profiles, UNAVAILABLE)
    check(len(profiles) == 1, "多个 DSH Profile 可用，请用 PAO_DSH_PROFILE 指定名称")
    host = profiles[0]
    check(
        identity is None or identity == _identity(host),
        "DSH Profile 或桥接已变化，请重新选择",
    )
    return host


def _model_id(provider, model):
    return f"{provider}/{model}"


def _options(host):
    catalog = _rpc(host, "session/modelCatalog")
    modes = {p["value"] for p in _rpc(host, "permissionPresets/catalog")["options"]}
    models = []
    for group in catalog["groups"]:
        if group["id"] not in catalog["routableProviders"]:
            continue
        for item in group["models"]:
            reasoning = item.get("reasoning") or {}
            levels = [option["id"] for option in reasoning.get("efforts", [])]
            levels.sort(key=lambda value: value != "low")
            models.append(
                {
                    "id": _model_id(group["id"], item["id"]),
                    "efforts": levels,
                }
            )
    supported = [key for key, value in PERMISSIONS.items() if value in modes]
    check(models and supported, "DSH 暂无可路由的模型或权限")
    return {
        "id": "desktop",
        "name": NAME,
        "identity": _identity(host),
        "available": True,
        "models": models,
        "permissions": supported,
        "attachments": ["text"],
        "resume": True,
        "stop": True,
        "detail": f"本机桥接 {host.plugin_version} · Profile {host.profile} · 轮次事件 · TXT / Markdown",
    }


def discover():
    return _options(_host())


def _grant(host, path, *, remove=False):
    """Bind by canonical path. Never replace an existing link or user file."""
    root = Path(host.workspace_root)
    if not remove:
        with fs.absolute_directory(path) as directory:
            fs.check(os.fstat(directory), folder=True)
    if path.parent == root:
        return
    digest = hashlib.sha256(os.fsencode(path)).hexdigest()
    with fs.absolute_directory(root) as directory:
        fs.check(os.fstat(directory), folder=True)
        with fs.directory(directory, (".targets",), create=not remove) as grants:
            if not remove:
                try:
                    os.symlink(path, digest, dir_fd=grants)
                except FileExistsError:
                    pass
            try:
                info = os.stat(digest, dir_fd=grants, follow_symlinks=False)
            except FileNotFoundError:
                if remove:
                    return
                raise
            check(
                stat.S_ISLNK(info.st_mode)
                and info.st_uid == os.getuid()
                and os.readlink(digest, dir_fd=grants) == str(path),
                "工作区授权链接与目录不符",
            )
            if remove:
                os.unlink(digest, dir_fd=grants)


def _register(host, path):
    _grant(host, Path(path))
    item = _rpc(host, "workspace/create", path=str(path))["workspace"]
    check(item["path"] == str(path) and item["workspaceId"], "工作区登记结果不匹配")
    return item


def register_workspace(identity, path):
    return _register(_host(identity), path)["workspaceId"]


def _registry(host):
    profile = Path(host.profile_directory)
    roots = [profile / "storages"]
    if profile.parent.name == "profiles":
        roots.append(profile.parent.parent / "storages")
    for root in roots:
        try:
            with fs.absolute_directory(root) as directory:
                fs.check(os.fstat(directory), folder=True)
                data = json.loads(fs.regular(directory, "workspace.json")[0])
        except FileNotFoundError:
            continue
        check(
            data["unit"] == {"name": "workspace", "version": 2}, "无法确认 DSH 登记清单"
        )
        state = data["global"]
        entries = data["tables"]["workspaces"]
        check(
            not state.get("pendingMutation")
            and set(state["workspaceIds"]) == set(entries),
            "DSH 登记正在更新，请稍后核验",
        )
        return entries, set(state["archivedSessionIds"])
    raise Refused("无法读取 DSH 工作区登记清单")


def inventory(identity, paths):
    """Read only the registration facts for explicitly requested test paths."""
    entries, archived = _registry(_host(identity))
    wanted = {str(Path(path)) for path in paths}
    return [
        {
            "id": ident,
            "path": item["path"],
            "sessions": [s for s in item["sessionIds"] if s not in archived],
        }
        for ident, item in entries.items()
        if item["path"] in wanted
    ]


def archived(identity, session_ids):
    """Verify PAO session archival separately from workspace deregistration."""
    host = _host(identity)
    _, records = _registry(host)
    return {s: s in records for s in session_ids if s.startswith(host.session_prefix)}


def unregister_grant(identity, path):
    """Revoke an exact PAO-created grant after its sessions have been archived."""
    check(
        not any(row["sessions"] for row in inventory(identity, [path])),
        "工作区仍有未归档的会话",
    )
    _grant(_host(identity), Path(path), remove=True)


def _selection(request):
    provider, model = request["model"].split("/", 1)
    result = {"provider": provider, "model": model}
    if request.get("effort"):
        result["reasoning"] = request["effort"]
    return result


def _check_model(request, selected):
    expected = _selection(request)
    check(
        selected.get("provider") == expected["provider"]
        and selected.get("model") == expected["model"]
        and selected.get("reasoningEffort") == expected.get("reasoning"),
        "DSH 原生模型或思考强度与选择不符",
    )


def _scope(host, request, session, *, check_model=True):
    check(session.startswith(host.session_prefix), "会话不属于所选 DSH Profile")
    projection = _rpc(host, "session/projections", sessionId=session)
    values = projection["values"]
    check(
        projection["kind"] == "sequenced"
        and values["workingDirectory"] == request["workspace"]
        and values["agentPreset"] == host.agent_preset
        and values["permissions"]["currentValue"] == PERMISSIONS[request["permission"]],
        "DSH 原生目录、预设或权限已变化",
    )
    if check_model:
        _check_model(request, values["modelSelection"]["next"])


def _events(host, session):
    page = _rpc(
        host,
        "session/events",
        address={"kind": "session", "sessionId": session},
        maxMessages=64,
    )
    return [row["event"] for row in page["records"]]


# DSH also records context injection as user/message, without a user request ID.
_CONTEXT = {"agent-instructions", "runtime-context", "model-selection"}


def _latest(events):
    turn = None
    key = None
    for event in events:
        data = event["data"]
        if event["type"] == "turn/start":
            turn, key = data["turn"], None
        if (
            event["type"] == "user/message"
            and data.get("source", {}).get("kind") not in _CONTEXT
        ):
            turn, key = data.get("turn", turn), data.get("source", {}).get("rpcId")
    return turn, key


def _session(host, request, emit):
    path = request["workspace"]
    bot = request.get("bot_workspace", path)
    session = request.get("native")
    if session:
        _scope(host, request, session)
        history = _events(host, session)
        turn, key = _latest(history)
        check(
            turn is not None
            and key
            and key != request["key"]
            and key == request.get("previous_key")
            and any(
                e["type"] == "turn/end" and e["data"]["turn"] == turn for e in history
            ),
            "DSH 最近轮次尚未结束或历史已变化，请核验后重新交接",
        )
        entries = inventory(request["identity"], [path])
        check(
            len(entries) == 1 and session in entries[0]["sessions"],
            "原生会话登记已变化",
        )
        workspace_id = entries[0]["id"]
    else:
        root = request.get("root")
        if root and root != path:
            _register(host, root)
        if bot not in (root, path):
            _register(host, bot)
        workspace_id = _register(host, path)["workspaceId"]
        session = host.session_prefix + str(uuid4())
    address = {
        "sessionId": session,
        "workspaceId": workspace_id,
        "permission": PERMISSIONS[request["permission"]],
    }
    model = {
        "selection": _selection(request),
        "followDefault": False,
        "followDefaultReasoning": False,
    }
    if not request.get("native"):
        result = _rpc(host, "session/create", **address, agentPreset=host.agent_preset)
        check(
            result["sessionId"] == session
            and result["agentPreset"] == host.agent_preset,
            "DSH 未创建指定原生会话",
        )
        emit({"kind": "session", "native": session})
        _rpc(
            host,
            "session/rename",
            sessionId=session,
            title=f"{Path(bot).name} · {session[-6:]}",
        )
        selected = _rpc(host, "session/selectModel", **address, **model)
        _check_model(request, selected["selected"])
    _scope(host, request, session)
    return address, model


def checked_attachments(files, managed):
    """Same checks for a prospective preview and for a worker dispatch."""
    check(managed, "自定义工作区未授权写入 DSH 临时输入")
    check(1 <= len(files) <= 10, "DSH 每轮最多接收 10 个文本文件")
    blobs = []
    for item in files:
        suffix = FILE_TYPES.get(item["mime"])
        check(
            suffix
            and item["name"].endswith(suffix)
            and len(item["name"].encode("utf-16-le")) <= 240
            and re.fullmatch(r"[^/\\\x00-\x1f\x7f]+", item["name"]),
            "DSH 只支持小写 .txt 或 .md，文件名最长 120 个字符",
        )
        check(
            0 < item.get("size", 1) <= 65536,
            "DSH 单件文本附件需在 1 字节至 64 KiB 之间",
        )
        data = content(item, 65536)
        check(
            data and not re.search(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]", data),
            "DSH 需要非空 UTF-8 文本",
        )
        data.decode("utf-8")
        blobs.append(data)
    check(sum(map(len, blobs)) <= 262144, "DSH 文本附件合计最多 256 KiB")
    return blobs


@contextmanager
def _staged_files(request):
    """The Desktop file tool requires exact private input/<UUID>/<UUID> paths."""
    files = request["files"]
    blobs = checked_attachments(
        files, request.get("root") and request["root"] != request["workspace"]
    )
    message = str(uuid4())
    manifest = []
    with fs.absolute_directory(request["workspace"]) as work:
        fs.check(os.fstat(work), folder=True)
        created = False
        try:
            os.mkdir("input", mode=0o700, dir_fd=work)
            created = True
        except FileExistsError:
            pass
        try:
            with fs.directory(work, ("input",)) as parent:
                os.mkdir(message, mode=0o700, dir_fd=parent)
                with fs.directory(parent, (message,)) as directory:
                    owned = {}
                    try:
                        for item, data in zip(files, blobs, strict=True):
                            suffix = FILE_TYPES[item["mime"]]
                            ident = str(uuid4())
                            name = ident + suffix
                            fs.publish(directory, name, data, mode=0o400)
                            owned[name] = os.stat(
                                name, dir_fd=directory, follow_symlinks=False
                            )
                            manifest.append(
                                {
                                    "attachmentId": ident,
                                    "name": item["name"],
                                    "mimeType": item["mime"],
                                    "bytes": len(data),
                                    "sha256": item["sha256"],
                                    "path": f"input/{message}/{name}",
                                }
                            )
                        yield {"messageId": message, "files": manifest}
                    finally:
                        for name, expected in owned.items():
                            actual = os.stat(
                                name, dir_fd=directory, follow_symlinks=False
                            )
                            check(
                                os.path.samestat(expected, actual)
                                and expected.st_ctime_ns == actual.st_ctime_ns,
                                "临时输入已变化，保留现场",
                            )
                            os.unlink(name, dir_fd=directory)
                        os.rmdir(message, dir_fd=parent)
        finally:
            if created:
                try:
                    os.rmdir("input", dir_fd=work)
                except OSError:
                    # Other sessions may still have their own input subdirectories.
                    pass


@contextmanager
def _files(host, address, request, emit):
    if not request.get("files"):
        yield []
        return
    capabilities = _rpc(host, "session/attachmentCapabilities", **address)
    check(
        capabilities.get("version") == 1
        and all(
            capabilities.get(key) is True
            for key in ("native_files", "native_handle_paths", "scoped_attachment_read")
        ),
        "当前 DSH 会话不支持原生受限附件",
    )
    with _staged_files(request) as manifest:
        emit({"kind": "attachment", "text": "开始准备 DSH 原生附件，文件交付待核验"})
        try:
            prepared = _rpc(
                host,
                "session/prepareAttachments",
                **address,
                requestId=request["key"],
                **manifest,
            )
            receipts = {row["attachmentId"]: row for row in prepared["files"]}
            check(
                prepared["version"] == 1
                and len(receipts) == len(manifest["files"]) == len(prepared["files"]),
                "DSH 附件回执数量不匹配",
            )
            ordered = []
            for item in manifest["files"]:
                row = receipts[item["attachmentId"]]
                check(
                    row["sha256"] == item["sha256"]
                    and row["bytes"] == item["bytes"]
                    and row["receiptId"],
                    "DSH 附件回执指纹不符",
                )
                ordered.append({"type": "file", "receiptId": row["receiptId"]})
            emit(
                {
                    "kind": "attachment",
                    "text": f"DSH 已接收并核验 {len(ordered)} 个附件",
                }
            )
            yield ordered
        finally:
            released = _rpc(
                host, "session/releaseAttachments", **address, requestId=request["key"]
            )
            check(released.get("released") is True, "DSH 未确认撤销临时附件授权")
            emit({"kind": "attachment", "text": "已撤销临时读取授权，宿主可能保留文件"})


def _turn(events, key):
    current = None
    matched = []
    for event in events:
        data = event["data"]
        if event["type"] == "turn/start":
            current = data["turn"]
        if (
            event["type"] == "user/message"
            and data.get("source", {}).get("kind") not in _CONTEXT
            and data.get("source", {}).get("rpcId") == key
        ):
            matched.append(data.get("turn", current))
    check(len(matched) <= 1, "原请求匹配到多个轮次，请在 DSH 核验")
    return matched[0] if matched else None


def _injected(events, turn, request):
    """Count only matching instruction evidence within the acknowledged turn."""
    plan = request.get("instructions")
    if not plan:
        return False
    current = None
    for event in events:
        data = event["data"]
        if event["type"] == "turn/start":
            current = data["turn"]
        if (
            event["type"] == "user/message"
            and data.get("turn", current) == turn
            and data.get("source", {}).get("kind") == "agent-instructions"
            and any(
                block.get("type") == "text"
                and "AGENTS.md" in block["text"]
                and plan["text"] in block["text"]
                for block in data.get("content", [])
            )
        ):
            return True
    return False


def _result(events, turn, emit, seen):
    texts = []
    for event in events:
        kind, data = event["type"], event["data"]
        if data.get("turn") != turn:
            continue
        if kind == "tool/call":
            name = data.get("name")
            ident = data.get("callId")
            if ident and ident not in seen:
                seen.add(ident)
                emit(
                    {
                        "kind": "tool",
                        "text": "读取消息附件"
                        if name == "read_message_attachment"
                        else "DSH 工具调用",
                    }
                )
        elif kind == "assistant/message":
            texts.extend(
                block["text"]
                for block in data["message"]["content"]
                if block.get("type") == "text"
            )
        elif kind == "turn/end":
            reason = data.get("reason", {}).get("kind")
            text = "\n\n".join(texts)
            if reason == "aborted":
                return {"kind": "stopped", "text": "DSH 已确认中断"}
            if reason == "completed" and text.strip():
                return {"kind": "done", "text": text}
            return {"kind": "failed", "text": "DSH 本轮未返回完整文本"}
    return None


def _observe(host, request, session, emit, stopped):
    deadline = time.monotonic() + 600
    cancellation_sent = False
    tools = set()
    injected = False
    while True:
        events = _events(host, session)
        turn = _turn(events, request["key"])
        if turn is not None:
            if not injected and _injected(events, turn, request):
                emit(
                    {
                        "kind": "context",
                        "text": "DSH 已注入 AGENTS.md，内容与固定发布版一致",
                    }
                )
                injected = True
            result = _result(events, turn, emit, tools)
            if stopped is None:
                emit({"kind": "accepted", "turn": request["key"]})
            if result:
                return result
            # The bridge cancels a session, not a turn. Never interrupt a later turn.
            if (
                stopped
                and not cancellation_sent
                and stopped()
                and _latest(events) == (turn, request["key"])
            ):
                _rpc(host, "session/cancel", sessionId=session)
                cancellation_sent = True
        if stopped is None or time.monotonic() >= deadline:
            return {"kind": "unknown", "text": "DSH 尚无可核对的原请求终态"}
        time.sleep(0.35)


def run(request, emit, stopped):
    host = _host(request["identity"])
    validate(request, _options(host))
    check_instructions(request)
    if request.get("instructions"):
        emit({"kind": "instructions", "text": "已核验工作目录的 AGENTS.md"})
    address, model = _session(host, request, emit)
    if stopped():
        raise Refused("提交前已停止")
    with _files(host, address, request, emit) as files:
        if stopped():
            result = {"kind": "undelivered", "text": "已在提交正文前停止"}
        else:
            message = (
                [{"type": "text", "text": request["prompt"]}]
                if request["prompt"].strip()
                else []
            )
            _scope(host, request, address["sessionId"])
            check_instructions(request)
            emit({"kind": "written"})
            receipt = _rpc(
                host,
                "session/prompt",
                **address,
                **model,
                requestId=request["key"],
                mode="queue",
                content=message + files,
            )
            if receipt.get("accepted") is False:
                result = {"kind": "undelivered", "text": "DSH 明确拒绝了本轮请求"}
            else:
                check(receipt.get("accepted") is True, "缺少 DSH 接收回执")
                emit({"kind": "accepted", "turn": request["key"]})
                result = _observe(host, request, address["sessionId"], emit, stopped)
    emit(result)


def verify(request, emit):
    host = _host(request["identity"])
    session = request["native"]
    _scope(host, request, session, check_model=False)
    emit(_observe(host, request, session, emit, None))


def archive(request):
    host = _host(request["identity"])
    session = request["native"]
    path = request["workspace"]
    check(session.startswith(host.session_prefix), "会话不属于此 DSH Profile")
    projection = _rpc(host, "session/projections", sessionId=session)
    check(
        projection["kind"] == "sequenced"
        and projection["values"]["workingDirectory"] == path
        and projection["values"]["agentPreset"] == host.agent_preset,
        "归档前会话归属已变化",
    )
    # session/archive also stops active work. Refuse to use it as cancellation.
    events = _events(host, session)
    turn, _ = _latest(events)
    check(
        turn is None
        or any(e["type"] == "turn/end" and e["data"]["turn"] == turn for e in events),
        "原生会话尚有活动，请先停止并核验",
    )
    result = _rpc(host, "session/archive", sessionId=session, workspacePath=path)
    return result.get("archived") is True
