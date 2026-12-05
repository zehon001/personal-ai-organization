"""Codex App Server implementation of the PAO Agent execution contract."""

import hashlib
import os
from collections import defaultdict
from contextlib import contextmanager
from time import monotonic
from typing import Literal

from pydantic import Field

from . import codex_protocol as protocol
from . import workspace_files as fs
from .codex_receipts import ZERO_USAGE, Receipts, ThreadReference, TurnReference, Usage
from .runtime_contract import (
    AdapterError,
    AgentRuntimeAdapter,
    NativeConfiguration,
    NativeSessionInvalid,
    Preparation,
    RuntimeEvent,
    RuntimeHealth,
    RuntimeResult,
    unsupported,
)

READ_TOOL = "pao_read_workspace_text"
INSTRUCTIONS = ".pao-codex-instructions"
MAX_INSTRUCTIONS = 1_000_000
MAX_TOOL_TEXT = 64 * 1024
TOOL_SPEC = {
    "type": "function",
    "name": READ_TOOL,
    "deferLoading": False,
    "description": "Read a UTF-8 text file in this PAO session's input, output or tmp directory.",
    "inputSchema": {
        "type": "object",
        "properties": {"path": {"type": "string", "maxLength": 512}},
        "required": ["path"],
        "additionalProperties": False,
    },
}


class CodexConfiguration(NativeConfiguration):
    adapter_config_version: Literal[1] = 1
    provider: Literal["openai"] = protocol.PROVIDER
    model: str | None = Field(default=None, min_length=1, max_length=160)
    thinking_level: str | None = Field(default=None, min_length=1, max_length=48)
    native_permission: Literal["read-only"] = "read-only"
    tools: list[Literal["pao_read_workspace_text"]] = Field(
        default_factory=list, max_length=1
    )
    session_parameters: dict[str, None] = Field(default_factory=dict, max_length=0)
    adapter_configuration: dict[str, None] = Field(default_factory=dict, max_length=0)


def require_budget():
    if os.environ.get("PAO_CODEX_MAX_COST"):
        raise AdapterError("configuration_error", "Codex 无法保证已配置的硬费用限额")


@contextmanager
def connection(*, target=None, check=True):
    try:
        endpoint = protocol.Endpoint.configured()
        with endpoint.client() as client:
            if check:
                cwd = target.session.workspace.directory if target else None
                protocol.check_config(protocol.effective_config(client, cwd))
            if target and (
                endpoint.account(client)
                != target.prepared.native_configuration.get("account")
            ):
                raise AdapterError(
                    "permission_denied", "Codex 本机账号与固定运行实例不匹配"
                )
            yield endpoint, client
    except protocol.TRANSPORT_ERRORS as error:
        raise AdapterError(
            "runtime_unavailable", "无法连接或核验本机 Codex App Server"
        ) from error


def catalog(client):
    data = []
    cursor = None
    for _ in range(10):
        page = client.call("model/list", {"cursor": cursor, "limit": 100}, timeout=1)
        data.extend(model for model in page["data"] if not model["hidden"])
        cursor = page.get("nextCursor")
        if not cursor:
            return data
    raise AdapterError("configuration_error", "Codex 模型目录超过受支持的查询范围")


def final_result(invocation, turn, usage):
    status = turn["status"]
    output_tokens = usage.outputTokens if usage else None
    if status == "failed":
        raise AdapterError(
            "execution_failed",
            "Codex 原生轮次已确认失败",
            dispatch="terminal",
            output_tokens=output_tokens,
        )
    if status == "interrupted":
        return RuntimeResult(
            invocation_id=invocation.id,
            attempt=invocation.attempt,
            text="",
            status="interrupted",
            output_tokens=output_tokens,
            cached_input_tokens=usage.cachedInputTokens if usage else None,
        )
    if status == "completed":
        items = turn["items"]
        messages = [item for item in items if item["type"] == "agentMessage"]
        text = "\n\n".join(
            item["text"] for item in messages if item.get("phase") == "final_answer"
        )
        if (
            len(messages) == 1
            and messages[0].get("phase") is None
            and items[-1] is messages[0]
            and turn.get("itemsView") == "full"
        ):
            text = messages[0]["text"]
        if text.strip():
            return RuntimeResult(
                invocation_id=invocation.id,
                attempt=invocation.attempt,
                text=text,
                output_tokens=output_tokens,
                cached_input_tokens=usage.cachedInputTokens if usage else None,
            )
    raise AdapterError(
        "unknown_outcome", "Codex 原轮次尚无可结算的回执", dispatch="accepted"
    )


def turn_input(invocation):
    return "\n\n".join((*invocation.context, invocation.text))


class TurnUsage:
    """Count only matching cumulative usage across the observed turn."""

    def __init__(self, previous):
        self.previous = previous
        self.latest = previous
        self.verified = True
        self.updated = False

    def observe(self, value):
        total = Usage.model_validate(value["total"])
        last = Usage.model_validate(value["last"])
        if total == self.latest:
            return
        if not self.updated and self.previous is None and total == last:
            self.previous = self.latest = ZERO_USAGE
        if self.latest is None or total.difference(self.latest) != last:
            self.verified = False
        self.latest = total
        self.updated = True

    def result(self):
        if self.verified and self.updated:
            result = self.latest.difference(self.previous)
            if min(result.model_dump().values()) >= 0:
                return result
        return None


class CodexRuntimeAdapter(AgentRuntimeAdapter):
    adapter_id = "codex-app-server"
    configuration_model = CodexConfiguration

    def describe(self):
        return {
            "native_session": True,
            "native_workspace": False,
            "session_inspection": True,
            "session_close": True,
            "reconcile": True,
            "resume": True,
            "interrupt": True,
            "working_directory": True,
            "streaming": True,
            "tool_events": True,
            "file_tools": True,
            "file_input": False,
            "native_attachments": False,
            "permission_mode": True,
            "read_only": True,
            "permission_update": False,
            "model_override": True,
            "token_usage": True,
            "vision": False,
            "structured_output": False,
            "approval_policy": False,
        }

    def health(self):
        try:
            with connection() as (endpoint, client):
                endpoint.account(client, timeout=1)
                available = bool(catalog(client))
        except AdapterError as error:
            return RuntimeHealth(
                enabled=True,
                status="unavailable",
                reason="disconnected",
                error=error.error,
            )
        return RuntimeHealth(
            enabled=True,
            status="ready" if available else "unavailable",
            reason=None if available else "no_models",
            observed_capabilities=self.describe() if available else {},
            observed_permission_modes=["read-only"] if available else None,
        )

    def configuration_choices(self):
        try:
            with connection() as (_, client):
                models = catalog(client)
        except AdapterError:
            models = []
        return {
            "model": [
                {
                    "value": model["model"],
                    "label": model["displayName"],
                    "provider": protocol.PROVIDER,
                    "thinking_levels": [
                        option["reasoningEffort"]
                        for option in model["supportedReasoningEfforts"]
                    ],
                }
                for model in models
            ],
            "native_permission": ["read-only"],
            "tools": [
                {
                    "value": READ_TOOL,
                    "label": "读取本会话文本",
                    "description": "需授予工作区读取权限",
                }
            ],
        }

    def check_policy(self, tools, configuration, policy):
        if any(tool not in configuration.tools for tool in tools):
            raise AdapterError(
                "permission_denied", "Codex 固定会话的工作区读取授权已撤销"
            )
        if tools and policy.file_access == "none":
            raise AdapterError(
                "permission_denied", "Codex 工作区读取需要 Profile 文件读取权限"
            )

    def prepare(self, request, health):
        if (
            request.scope.adapter_id != self.adapter_id
            or not request.scope.workspace_binding_id
        ):
            raise AdapterError(
                "configuration_error", "Codex 需要已授权的 Session 工作区"
            )
        require_budget()
        config = self.validate_configuration(request.configuration)
        self.check_policy(config.tools, config, request.policy)
        if health.status != "ready":
            if health.error:
                raise AdapterError(health.error.code, health.error.message)
            raise AdapterError("runtime_unavailable", "本机 Codex 当前不可用")
        with connection() as (endpoint, client):
            account = endpoint.account(client)
            models = catalog(client)
        selected = next(
            (model for model in models if model["model"] == config.model)
            if config.model
            else (model for model in models if model["isDefault"]),
            None,
        )
        if selected is None:
            raise AdapterError("configuration_error", "选择的 Codex 模型当前不可用")
        effort = config.thinking_level or selected["defaultReasoningEffort"]
        if not any(
            opt["reasoningEffort"] == effort
            for opt in selected["supportedReasoningEfforts"]
        ):
            raise AdapterError("configuration_error", "Codex 模型不支持选择的思考强度")
        return Preparation(
            model_label=selected["model"],
            permission_snapshot={
                "permission": "read-only",
                "allowed_tools": config.tools,
            },
            native_configuration={
                "protocol": protocol.PROTOCOL_VERSION,
                "account": account,
                "model": selected["model"],
                "effort": effort,
            },
        )

    def authorize_prepared(self, prepared, current_configuration, policy):
        config = self.validate_configuration(current_configuration)
        self.check_policy(prepared.permission_snapshot["allowed_tools"], config, policy)

    def workspace(self, target):
        prepared, session = target.prepared, target.session
        ws = session.workspace
        if (
            prepared.adapter_id != self.adapter_id
            or not ws
            or ws.binding_id != prepared.workspace_binding_id
            or session.native_workspace_id is not None
            or prepared.native_configuration.get("protocol")
            != protocol.PROTOCOL_VERSION
            or prepared.permission_snapshot.get("permission") != "read-only"
        ):
            raise AdapterError("permission_denied", "Codex 执行目录或固定权限不匹配")
        return ws

    def prepare_session(self, target, profile_version):
        ws = self.workspace(target)
        if ws.instructions_sha256:
            return target.session
        data = profile_version["instruction_markdown"].encode()
        if len(data) > MAX_INSTRUCTIONS:
            raise AdapterError("configuration_error", "Profile 指令超过 Codex 输入上限")
        try:
            with fs.absolute_directory(ws.directory) as fd:
                fs.check(os.fstat(fd), folder=True)
                fs.immutable_file(fd, INSTRUCTIONS, data)
        except (OSError, ValueError) as error:
            raise AdapterError(
                "permission_denied", "Codex 无法固定 Profile 指令"
            ) from error
        return target.session.model_copy(
            update={
                "workspace": ws.model_copy(
                    update={"instructions_sha256": hashlib.sha256(data).hexdigest()}
                )
            }
        )

    def instructions(self, target):
        ws = self.workspace(target)
        try:
            with fs.absolute_directory(ws.directory) as fd:
                data, _ = fs.regular(fd, INSTRUCTIONS, limit=MAX_INSTRUCTIONS)
        except (OSError, ValueError) as error:
            raise AdapterError(
                "permission_denied", "Codex 固定 Profile 指令无法读回"
            ) from error
        if hashlib.sha256(data).hexdigest() != ws.instructions_sha256:
            raise AdapterError("permission_denied", "Codex 固定 Profile 指令指纹不符")
        return data.decode("utf-8")

    def parameters(self, target):
        cwd = self.workspace(target).directory
        return {
            "cwd": cwd,
            "approvalPolicy": "never",
            "model": target.prepared.native_configuration["model"],
            "permissions": protocol.PERMISSION_PROFILE,
            "runtimeWorkspaceRoots": [cwd],
        }

    def check_thread(self, target, remote, ident=None):
        params = self.parameters(target)
        thread = remote["thread"]
        if (
            (ident is not None and thread["id"] != ident)
            or thread["cwd"] != params["cwd"]
            or remote["cwd"] != params["cwd"]
            or remote["model"] != params["model"]
            or remote["modelProvider"] != protocol.PROVIDER
            or remote["approvalPolicy"] != "never"
            or remote["sandbox"] != {"type": "readOnly", "networkAccess": False}
            or (remote.get("activePermissionProfile") or {}).get("id")
            != protocol.PERMISSION_PROFILE
            or remote.get("runtimeWorkspaceRoots") != params["runtimeWorkspaceRoots"]
            or remote.get("instructionSources")
        ):
            raise AdapterError(
                "permission_denied", "Codex 未确认固定的模型、工作区和权限"
            )

    def read_native(self, client, target, ident):
        try:
            row = client.call(
                "thread/read", {"threadId": ident, "includeTurns": False}
            )["thread"]
        except protocol.RpcRejected as error:
            if error.code == -32600 and error.message.startswith("thread not loaded:"):
                raise NativeSessionInvalid(
                    "runtime_unavailable", "Codex 原生线程已失效，请显式重置"
                ) from error
            raise
        if row["id"] != ident or row["cwd"] != self.workspace(target).directory:
            raise AdapterError("permission_denied", "Codex 原生线程范围不同")
        return row

    def attach(self, client, target, ident):
        result = client.call(
            "thread/resume",
            {
                **self.parameters(target),
                "threadId": ident,
                "excludeTurns": True,
                "developerInstructions": self.instructions(target),
            },
        )
        self.check_thread(target, result, ident)

    def native_reference(self, store, target):
        row = store.thread(target)
        if not target.session.native_session_id or row is None:
            raise AdapterError("configuration_error", "Codex 固定线程映射缺失")
        return row

    def create_session(self, target):
        self.workspace(target)
        with connection(target=target) as (endpoint, client):
            store = Receipts(endpoint.root)
            row = store.thread(target)
            if row is None:
                result = client.call(
                    "thread/start",
                    {
                        **self.parameters(target),
                        "modelProvider": protocol.PROVIDER,
                        "developerInstructions": self.instructions(target),
                        "ephemeral": False,
                        "dynamicTools": [TOOL_SPEC]
                        if target.prepared.permission_snapshot["allowed_tools"]
                        else [],
                    },
                )
                self.check_thread(target, result)
                row = ThreadReference(
                    scope=store.scope(target), thread_id=result["thread"]["id"]
                )
                # Naming the native thread persists it before the first turn.
                client.call(
                    "thread/name/set",
                    {"threadId": str(row.thread_id), "name": target.session.title},
                )
                store.save_thread(target, row)
        return target.session.model_copy(
            update={"native_session_id": str(row.thread_id)}
        )

    def inspect_session(self, target):
        self.workspace(target)
        with connection(target=target) as (endpoint, client):
            ref = self.native_reference(Receipts(endpoint.root), target)
            return self.read_native(client, target, str(ref.thread_id))["status"][
                "type"
            ]

    def resume_session(self, target):
        self.workspace(target)
        with connection(target=target) as (endpoint, client):
            ref = self.native_reference(Receipts(endpoint.root), target)
            ident = str(ref.thread_id)
            self.read_native(client, target, ident)
            self.attach(client, target, ident)
        return "ready"

    def close_session(self, target):
        self.workspace(target)
        with connection(target=target, check=False) as (endpoint, client):
            ref = self.native_reference(Receipts(endpoint.root), target)
            ident = str(ref.thread_id)
            self.read_native(client, target, ident)
            try:
                client.call("thread/archive", {"threadId": ident})
            except protocol.RpcRejected as error:
                if error.code != -32600 or not error.message.startswith(
                    "no rollout found"
                ):
                    raise
                cwd = self.workspace(target).directory
                archived = client.call(
                    "thread/list",
                    {
                        "archived": True,
                        "includedThreadIds": [ident],
                        "cwd": cwd,
                        "limit": 1,
                    },
                )
                if not any(
                    row["id"] == ident and row["cwd"] == cwd for row in archived["data"]
                ):
                    raise

    def invoke(self, invocation, sink, *, active=None):
        require_budget()
        if invocation.attachments:
            raise unsupported("Codex 此运行版本不支持原生附件")
        target = invocation.target
        self.workspace(target)

        def event(kind, **values):
            sink(
                RuntimeEvent(
                    invocation_id=invocation.id,
                    attempt=invocation.attempt,
                    kind=kind,
                    **values,
                )
            )

        dispatched = False
        accepted = False
        try:
            with connection(target=target) as (endpoint, client):
                store = Receipts(endpoint.root)
                thread = self.native_reference(store, target)
                if store.turn(invocation):
                    raise AdapterError(
                        "unknown_outcome", "原 Codex 轮次已受理，请查询回执"
                    )
                ident = str(thread.thread_id)
                self.attach(client, target, ident)
                if active and not active():
                    raise AdapterError("execution_failed", "Codex 调用已在派发前结束")
                event("dispatching")
                dispatched = True
                reply = client.call(
                    "turn/start",
                    {
                        **self.parameters(target),
                        "threadId": ident,
                        "input": [{"type": "text", "text": turn_input(invocation)}],
                        "effort": target.prepared.native_configuration["effort"],
                        "clientUserMessageId": str(invocation.id),
                    },
                    retain=True,
                )
                turn = TurnReference(
                    scope=thread.scope,
                    thread_id=thread.thread_id,
                    turn_id=reply["turn"]["id"],
                )
                accepted = True
                store.save_turn(invocation, turn)
                event("execution_accepted")
                return self.read_turn(
                    client, store, thread, turn, invocation, event, active
                )
        except AdapterError as error:
            if not dispatched or error.error.dispatch == "terminal":
                raise
            raise AdapterError(
                "unknown_outcome",
                "请按原调用标识核验 Codex 结果",
                dispatch="accepted" if accepted else "possibly_dispatched",
            ) from error

    def read_turn(self, client, store, thread, turn, invocation, emit, active):
        ident, turn_id = str(thread.thread_id), str(turn.turn_id)
        deadline = monotonic() + invocation.timeout_seconds
        next_check = 0
        stop = False
        counters = defaultdict(int)
        usage = TurnUsage(thread.last_usage)
        while monotonic() < deadline:
            now = monotonic()
            if active and not stop and now >= next_check:
                next_check = now + 1
                try:
                    stop = not active()
                except AdapterError:
                    stop = True
                if stop:
                    try:
                        client.call(
                            "turn/interrupt",
                            {"threadId": ident, "turnId": turn_id},
                            retain=True,
                        )
                    except protocol.RpcRejected:
                        pass  # A terminal notification or read-only reconciliation decides the result.
            try:
                value = client.event(min(0.5, deadline - now))
            except TimeoutError:
                continue
            params = value.get("params", {})
            method = value.get("method")
            belongs = (
                params.get("threadId") == ident
                and params.get("turnId", params.get("turn", {}).get("id")) == turn_id
            )
            if method and "id" in value:
                if method == "item/tool/call" and belongs and not stop:
                    self.tool_response(client, value, invocation)
                else:
                    client.deny(value)
            if not belongs:
                continue
            if method == "turn/completed":
                result = usage.result()
                store.save_turn(
                    invocation, turn.model_copy(update={"usage": result}), replace=True
                )
                store.save_thread(
                    invocation.target,
                    thread.model_copy(
                        update={"last_usage": usage.latest if usage.updated else None}
                    ),
                    replace=True,
                )
                native = params["turn"]
                if native["status"] == "completed" and (
                    not native["items"] or native.get("itemsView") != "full"
                ):
                    native = self.original_turn(client, turn)
                return final_result(invocation, native, result)
            if method == "thread/tokenUsage/updated":
                usage.observe(params["tokenUsage"])
            if not stop:
                self.emit_event(emit, method, params, turn_id, counters)
        raise AdapterError("unknown_outcome", "Codex 在等待期限内未返回原轮次终态")

    def emit_event(self, emit, method, params, turn_id, counters):
        if method == "turn/started":
            emit("execution_started")
        elif method == "item/agentMessage/delta":
            item_id, delta = params["itemId"], params["delta"]
            for start in range(0, len(delta), 4096):
                index = counters[item_id]
                counters[item_id] += 1
                emit(
                    "output_delta",
                    source_id=f"{turn_id}:{item_id}:{index}",
                    delta=delta[start : start + 4096],
                )
        elif method in ("item/started", "item/completed"):
            item = params["item"]
            if item["type"] == "dynamicToolCall" and item["tool"] == READ_TOOL:
                emit(
                    "tool_started" if method == "item/started" else "tool_completed",
                    source_id=f"{turn_id}:{item['id']}",
                    tool_name=READ_TOOL,
                )

    def tool_response(self, client, request, invocation):
        from fastapi import HTTPException

        from . import db, execution_ledger, workspace_gateway
        from .agent_execution import saved_request, verify_dispatch

        params = request["params"]
        args = params["arguments"]
        success = False
        text = "当前调用无权读取该文件"
        if (
            params["tool"] == READ_TOOL
            and params.get("namespace") is None
            and READ_TOOL
            in invocation.target.prepared.permission_snapshot["allowed_tools"]
            and isinstance(args, dict)
            and set(args) == {"path"}
            and isinstance(args["path"], str)
            and args["path"].startswith(("input/", "output/", "tmp/"))
            and len(args["path"]) <= 512
        ):
            try:
                with db.command() as conn:
                    item, row = execution_ledger.load(conn, invocation.id)
                    if (
                        item["attempt"] != invocation.attempt
                        or item["status"] != "running"
                        or item["claim_token"] != row["lease_id"]
                        or not execution_ledger.lease_live(row)
                        or item["cancel_requested_at"]
                        or row["id"] != invocation.target.session.pao_session_id
                    ):
                        raise AdapterError(
                            "permission_denied", "Codex 文件调用没有活动授权"
                        )
                    verify_dispatch(
                        conn, row, saved_request(conn, item, row), continuing=True
                    )
                    scope = workspace_gateway.authorize(
                        conn,
                        row["bot_id"],
                        row["project_id"],
                        row["id"],
                        row["workspace_generation"],
                    )
                    scope.actor, scope.invocation = "agent", invocation.id
                    data, meta = workspace_gateway.read(
                        conn, scope, args["path"], "read_text"
                    )
                    if len(data) > MAX_TOOL_TEXT:
                        raise ValueError("文件超过工具上限")
                    text, success = meta["text"], True
            except (AdapterError, HTTPException, OSError, ValueError):
                pass
        client.send(
            {
                "id": request["id"],
                "result": {
                    "success": success,
                    "contentItems": [{"type": "inputText", "text": text}],
                },
            }
        )

    def native_turns(self, client, thread_id):
        cursor = None
        cursors = set()
        while True:
            page = client.call(
                "thread/turns/list",
                {
                    "threadId": str(thread_id),
                    "itemsView": "full",
                    "sortDirection": "desc",
                    "limit": 10,
                    "cursor": cursor,
                },
            )
            yield from page["data"]
            cursor = page.get("nextCursor")
            if cursor is None:
                return
            if not isinstance(cursor, str) or cursor in cursors:
                raise AdapterError("unknown_outcome", "无法完整核验原 Codex 线程")
            cursors.add(cursor)

    def original_turn(self, client, turn):
        for native in self.native_turns(client, turn.thread_id):
            if native["id"] == str(turn.turn_id) and native.get("itemsView") == "full":
                return native
        raise AdapterError("unknown_outcome", "未找到原 Codex 轮次的确认回执")

    def recover_turn(self, client, thread, invocation):
        from . import db, execution_ledger

        # The stored dispatch and input distinguish this attempt from other invocations.
        with db.transaction() as conn:
            item, row = execution_ledger.load(conn, invocation.id)
            if (
                item["dispatched_at"] is None
                or execution_ledger.runtime_invocation(item, row) != invocation
            ):
                raise AdapterError(
                    "unknown_outcome", "缺少原 Codex 轮次标识及对应的派发事实"
                )

        match = None
        for native in self.native_turns(client, thread.thread_id):
            if native.get("itemsView") != "full":
                raise AdapterError(
                    "unknown_outcome", "原 Codex 线程存在未完整读取的轮次"
                )
            users = [item for item in native["items"] if item["type"] == "userMessage"]
            if not any(user.get("clientId") == str(invocation.id) for user in users):
                continue
            if match is not None or len(users) != 1:
                raise AdapterError("unknown_outcome", "原 Codex 轮次归属存在歧义")
            content = users[0]["content"]
            if (
                len(content) != 1
                or content[0]["type"] != "text"
                or content[0]["text"] != turn_input(invocation)
            ):
                raise AdapterError("unknown_outcome", "原 Codex 轮次输入与派发事实不符")
            match = native
        if match is None:
            raise AdapterError("unknown_outcome", "未找到原 Codex 调用的客户端消息标识")
        return match

    def original(self, endpoint, client, invocation):
        store = Receipts(endpoint.root)
        self.native_reference(store, invocation.target)
        turn = store.turn(invocation)
        if turn is None:
            raise AdapterError("unknown_outcome", "缺少原 Codex 轮次标识")
        self.read_native(client, invocation.target, str(turn.thread_id))
        return turn

    def interrupt(self, invocation) -> Literal["requested"]:
        self.workspace(invocation.target)
        with connection(target=invocation.target, check=False) as (endpoint, client):
            turn = self.original(endpoint, client, invocation)
            client.call(
                "turn/interrupt",
                {"threadId": str(turn.thread_id), "turnId": str(turn.turn_id)},
            )
        return "requested"

    def reconcile(self, invocation):
        self.workspace(invocation.target)
        with connection(target=invocation.target, check=False) as (endpoint, client):
            store = Receipts(endpoint.root)
            thread = self.native_reference(store, invocation.target)
            self.read_native(client, invocation.target, str(thread.thread_id))
            turn = store.turn(invocation)
            if turn is not None:
                return final_result(
                    invocation, self.original_turn(client, turn), turn.usage
                )
            native = self.recover_turn(client, thread, invocation)
            turn = TurnReference(
                scope=thread.scope, thread_id=thread.thread_id, turn_id=native["id"]
            )
            try:
                store.save_turn(invocation, turn)
            except FileExistsError:
                saved = store.turn(invocation)
                if saved is None or saved.turn_id != turn.turn_id:
                    raise AdapterError(
                        "unknown_outcome", "原 Codex 轮次关联发生变化"
                    ) from None
                turn = saved
            return final_result(invocation, native, turn.usage)


codex_runtime = CodexRuntimeAdapter()
