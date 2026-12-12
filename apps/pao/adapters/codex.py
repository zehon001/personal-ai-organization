"""Codex App Server v2, with the repository's isolated local transport."""

import base64
import time
from contextlib import contextmanager
from uuid import NAMESPACE_URL, uuid5

from apps.api import codex_protocol as protocol

from .common import Refused, check, check_instructions, content, validate

NAME = "Codex"
UNAVAILABLE = "请检查 PAO_CODEX_STATE_DIR、本机受控 App Server 及登录状态"


@contextmanager
def _connect(request=None):
    endpoint = protocol.Endpoint.configured()
    with endpoint.client() as client:
        cwd = request.get("workspace") if request else None
        protocol.check_config(protocol.effective_config(client, cwd))
        identity = "ChatGPT · " + endpoint.account(client)[:16]
        check(not request or request["identity"] == identity, "Codex 登录身份已变化")
        yield client, identity


def _options(client, identity):
    models = []
    cursor = None
    for _ in range(10):
        page = client.call("model/list", {"limit": 100, "cursor": cursor})
        for model in page["data"]:
            if model["hidden"]:
                continue
            levels = [
                entry["reasoningEffort"] for entry in model["supportedReasoningEfforts"]
            ]
            levels.sort(key=lambda level: level != model.get("defaultReasoningEffort"))
            models.append(
                {
                    "id": model["model"],
                    "efforts": levels,
                    "image": "image" in model.get("inputModalities", []),
                }
            )
        cursor = page.get("nextCursor")
        if not cursor:
            break
    check(models and not cursor, "Codex 尚无完整模型目录")
    return {
        "id": "codex",
        "name": NAME,
        "identity": identity,
        "available": True,
        "models": models,
        "permissions": ["read"],
        "attachments": ["image"] if all(m["image"] for m in models) else [],
        "resume": True,
        "stop": True,
        "detail": f"本机 App Server {protocol.CLI_VERSION} · 正文增量 · 只读且禁用网络",
    }


def discover():
    with _connect() as (client, identity):
        return _options(client, identity)


def _read(client, request):
    thread = client.call(
        "thread/read", {"threadId": request["native"], "includeTurns": False}
    )["thread"]
    check(
        thread["id"] == request["native"] and thread["cwd"] == request["workspace"],
        "Codex 原会话或工作目录不符",
    )
    return thread


def _parameters(request):
    return {
        "cwd": request["workspace"],
        "approvalPolicy": "never",
        "model": request["model"],
        "permissions": protocol.PERMISSION_PROFILE,
        "runtimeWorkspaceRoots": [request["workspace"]],
    }


def _session(client, request, emit):
    params = _parameters(request)
    check_instructions(request)
    if request.get("instructions"):
        params["developerInstructions"] = request["instructions"]["text"]
    ident = request.get("native")
    if ident:
        current = _read(client, request)
        check(
            current["status"]["type"] in ("idle", "notLoaded"), "原 Codex 会话尚未空闲"
        )
        if request.get("previous_key"):
            previous = next(_turns(client, ident), None)
            check(
                previous and _client_match(previous, request["previous_key"]),
                "原 Codex 会话历史已变化，请重新交接",
            )
        response = client.call(
            "thread/resume", {**params, "threadId": ident, "excludeTurns": True}
        )
    else:
        response = client.call(
            "thread/start",
            {
                **params,
                "modelProvider": protocol.PROVIDER,
                "ephemeral": False,
                "dynamicTools": [],
            },
        )
    thread = response["thread"]
    check(
        (not ident or thread["id"] == ident)
        and thread["id"]
        and thread["cwd"] == response["cwd"] == params["cwd"]
        and response["model"] == params["model"]
        and response["modelProvider"] == protocol.PROVIDER
        and response["approvalPolicy"] == "never"
        and response["sandbox"] == {"type": "readOnly", "networkAccess": False}
        and response["activePermissionProfile"]["id"] == protocol.PERMISSION_PROFILE
        and response["runtimeWorkspaceRoots"] == params["runtimeWorkspaceRoots"]
        and not response.get("instructionSources"),
        "Codex 未确认只读权限、目录和模型",
    )
    if not ident:
        emit({"kind": "session", "native": thread["id"]})
    if "developerInstructions" in params:
        emit(
            {
                "kind": "instructions",
                "text": "Codex 会话接口已返回，指令通过 developerInstructions 提供",
            }
        )
    return thread["id"]


def _turns(client, ident):
    cursor = None
    for _ in range(20):
        page = client.call(
            "thread/turns/list",
            {
                "threadId": ident,
                "itemsView": "full",
                "sortDirection": "desc",
                "limit": 10,
                "cursor": cursor,
            },
        )
        yield from page["data"]
        cursor = page.get("nextCursor")
        if not cursor:
            return
    raise Refused("Codex 历史过长，未能确认原轮次")


def _message_id(key):
    return str(uuid5(NAMESPACE_URL, "pao-2/turn/" + key))


def _client_match(turn, key):
    users = [item for item in turn["items"] if item["type"] == "userMessage"]
    return len(users) == 1 and users[0].get("clientId") == _message_id(key)


def _input(request, options):
    blocks = (
        [{"type": "text", "text": request["prompt"]}]
        if request["prompt"].strip()
        else []
    )
    for file in request.get("files", []):
        check(
            "image" in options["attachments"]
            and file["mime"] in {"image/png", "image/jpeg", "image/webp"},
            "Codex 模型未确认该图片格式",
        )
        encoded = base64.b64encode(content(file, 8 * 1024 * 1024)).decode("ascii")
        blocks.append(
            {"type": "image", "url": "data:" + file["mime"] + ";base64," + encoded}
        )
    return blocks


def _result(turn):
    if turn["status"] == "interrupted":
        return {"kind": "stopped", "text": "Codex 已确认中断"}
    if turn["status"] == "failed":
        return {"kind": "failed", "text": "Codex 已确认本轮失败"}
    check(
        turn["status"] == "completed" and turn.get("itemsView") == "full",
        "Codex 尚无可核实的完整终态",
    )
    messages = [item for item in turn["items"] if item["type"] == "agentMessage"]
    text = "\n\n".join(
        item["text"] for item in messages if item.get("phase") == "final_answer"
    )
    if (
        len(messages) == 1
        and not messages[0].get("phase")
        and messages[0] == turn["items"][-1]
    ):
        text = messages[0]["text"]
    if not text.strip():
        return {"kind": "failed", "text": "Codex 已结束，未返回正文"}
    return {"kind": "done", "text": text}


def _observe(client, ident, turn_id, emit, stopped):
    cancelled = False
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        if not cancelled and stopped():
            client.call(
                "turn/interrupt", {"threadId": ident, "turnId": turn_id}, retain=True
            )
            cancelled = True
        try:
            event = client.event(0.35)
        except TimeoutError:
            continue
        method, params = event.get("method"), event.get("params", {})
        if method and "id" in event:
            client.deny(event)
            continue
        if (
            params.get("threadId") != ident
            or params.get("turnId", params.get("turn", {}).get("id")) != turn_id
        ):
            continue
        if method == "item/agentMessage/delta":
            emit({"kind": "delta", "text": params["delta"]})
        elif method == "item/started" and params["item"]["type"] == "dynamicToolCall":
            emit({"kind": "tool", "text": "已拒绝未授权的工具调用"})
        elif method == "turn/completed":
            turn = params["turn"]
            check(turn["id"] == turn_id, "Codex 轮次不符")
            if turn["status"] == "completed" and turn.get("itemsView") != "full":
                turn = next(t for t in _turns(client, ident) if t["id"] == turn_id)
            return _result(turn)
    raise Refused("等待 Codex 本轮结果超时，请核验原请求")


def run(request, emit, stopped):
    with _connect(request) as (client, identity):
        options = _options(client, identity)
        validate(request, options)
        blocks = _input(request, options)
        ident = _session(client, request, emit)
        check(not stopped(), "提交前已停止")
        emit({"kind": "written"})
        result = client.call(
            "turn/start",
            {
                **_parameters(request),
                "threadId": ident,
                "input": blocks,
                "effort": request.get("effort") or None,
                "clientUserMessageId": _message_id(request["key"]),
            },
            retain=True,
        )
        turn_id = result["turn"]["id"]
        check(bool(turn_id), "缺少 Codex 轮次标识")
        emit({"kind": "accepted", "turn": turn_id})
        emit(_observe(client, ident, turn_id, emit, stopped))


def verify(request, emit):
    with _connect(request) as (client, _):
        ident = _read(client, request)["id"]
        if request.get("turn"):
            turn = next(t for t in _turns(client, ident) if t["id"] == request["turn"])
        else:
            candidates = [
                t for t in _turns(client, ident) if _client_match(t, request["key"])
            ]
            check(len(candidates) == 1, "无法确认唯一 Codex 轮次")
            turn = candidates[0]
            users = [item for item in turn["items"] if item["type"] == "userMessage"]
            blocks = users[0]["content"]
            check(
                not request.get("files")
                and len(blocks) == 1
                and blocks[0]["type"] == "text"
                and blocks[0]["text"] == request["prompt"],
                "无法确认原请求内容",
            )
        emit({"kind": "accepted", "turn": turn["id"]})
        emit(_result(turn))


def archive(request):
    with _connect(request) as (client, _):
        thread = _read(client, request)
        if thread["status"]["type"] == "active":
            return False
        client.call("thread/archive", {"threadId": thread["id"]})
        return True
