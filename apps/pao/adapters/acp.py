"""Official DSH CLI over ACP stdio.

ACP exposes no account or sandbox attestation. A local operator can explicitly
pin a verified, isolated CLI installation, Profile and model allowlist in a
0600 PAO_ACP_CONFIG. No fallback to the Desktop profile or implicit grants.
"""

import base64
import hashlib
import json
import os
import select
import shutil
import stat
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

from apps.api import workspace_files as fs

from .common import Refused, check, check_instructions, content, validate

NAME = "DSH · CLI (ACP)"
UNAVAILABLE = "请核对独立 CLI、ACP 配置和账号"
MAX_FRAME = 16 * 1024 * 1024


def _source(path):
    return (
        "Desktop 随附 CLI"
        if any(s.endswith(".app") for s in path.parts)
        else "本机 CLI"
    )


def _config():
    value = os.environ.get("PAO_ACP_CONFIG")
    if not value:
        cli = shutil.which("dsh")
        if cli:
            raise Refused(
                f"{_source(Path(cli).resolve())} · 未指定已核验的 PAO_ACP_CONFIG"
            )
        raise Refused("未找到 dsh。请先配置支持 ACP 的 CLI")
    path = Path(value)
    with fs.absolute_directory(path.parent) as directory:
        raw, _ = fs.regular(directory, path.name, limit=65536)
    config = json.loads(raw)
    executable = Path(config["executable"])
    home = Path(config["home"])
    check(
        executable.is_absolute()
        and executable.resolve(strict=True) == executable
        and os.access(executable, os.X_OK)
        and stat.S_ISREG(executable.stat().st_mode)
        and not executable.stat().st_mode & 0o022,
        "ACP 可执行程序位置或权限变化",
    )
    with executable.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    check(digest == config["sha256"], "ACP 程序来源已变化，请重新核验")
    with fs.absolute_directory(home) as directory:
        fs.check(os.fstat(directory), folder=True)
    with fs.absolute_directory(home / ".dsh/profiles/acp") as directory:
        fs.check(os.fstat(directory), folder=True)
        profile, _ = fs.regular(directory, "cordis.patch.yml", limit=1048576)
    check(
        hashlib.sha256(profile).hexdigest() == config["profile_sha256"],
        "ACP Profile 配置已变化，请重新核验",
    )
    check(
        home != Path.home().resolve()
        and config["account"]
        and config["version"]
        and config["models"],
        "请为 ACP 配置独立 HOME、账号别名、版本及模型",
    )
    return config, f"{config['account']} · {hashlib.sha256(raw).hexdigest()[:16]}"


class Client:
    """Only one request is in flight. Reject unknown callbacks and non-RPC output."""

    def __init__(self, process):
        self.process = process
        self.sequence = 0
        self.buffer = bytearray()

    def write(self, payload):
        frame = (
            json.dumps({"jsonrpc": "2.0", **payload}, ensure_ascii=False).encode()
            + b"\n"
        )
        check(len(frame) <= MAX_FRAME, "ACP 输入过大")
        # A stalled CLI must not hang the worker on an inline image.
        fd = self.process.stdin.fileno()
        os.set_blocking(fd, False)
        pending = memoryview(frame)
        deadline = time.monotonic() + 12
        while pending:
            check(time.monotonic() < deadline, "ACP 写入超时，需核验接收状态")
            if select.select([], [fd], [], 0.25)[1]:
                pending = pending[os.write(fd, pending) :]

    def _read(self):
        if b"\n" not in self.buffer:
            if not select.select([self.process.stdout], [], [], 0.25)[0]:
                return None
            data = os.read(self.process.stdout.fileno(), 65536)
            check(
                data and len(self.buffer) + len(data) <= MAX_FRAME, "ACP 输出中断或过大"
            )
            self.buffer.extend(data)
            if b"\n" not in self.buffer:
                return None
        line, _, rest = self.buffer.partition(b"\n")
        self.buffer = rest
        message = json.loads(line)
        check(
            isinstance(message, dict) and message.get("jsonrpc") == "2.0",
            "ACP 标准输出含非协议内容",
        )
        return message

    def call(self, method, params, *, update=None, stopped=None):
        self.sequence += 1
        self.write({"id": self.sequence, "method": method, "params": params})
        deadline = time.monotonic() + (600 if stopped else 12)
        cancelled = False
        while time.monotonic() < deadline:
            if stopped and not cancelled and stopped():
                self.write(
                    {
                        "method": "session/cancel",
                        "params": {"sessionId": params["sessionId"]},
                    }
                )
                cancelled = True
            message = self._read()
            if message is None:
                continue
            if "method" in message:
                if "id" in message:
                    if message["method"] == "session/request_permission":
                        self.write(
                            {
                                "id": message["id"],
                                "result": {"outcome": {"outcome": "cancelled"}},
                            }
                        )
                    else:
                        self.write(
                            {
                                "id": message["id"],
                                "error": {"code": -32601, "message": "Disabled"},
                            }
                        )
                elif update and message["method"] == "session/update":
                    item = message["params"]
                    if item["sessionId"] == params["sessionId"]:
                        update(item["update"])
                continue
            check(
                message["id"] == self.sequence and "result" in message,
                "ACP 无法确认本次请求，请核验原会话",
            )
            return message["result"]
        raise Refused("ACP 等待原请求超时")


@contextmanager
def _connect(config):
    env = {
        name: os.environ[name]
        for name in ("PATH", "LANG", "TMPDIR")
        if name in os.environ
    }
    env["HOME"] = config["home"]
    with subprocess.Popen(
        [config["executable"], "--profile", "acp"],
        cwd=config["home"],
        env=env,
        umask=0o077,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as process:
        try:
            client = Client(process)
            response = client.call(
                "initialize",
                {
                    "protocolVersion": 1,
                    "clientCapabilities": {},
                    "clientInfo": {"name": "pao", "version": "2.0"},
                },
            )
            check(
                response["protocolVersion"] == 1
                and response["agentInfo"]["name"] == "deepseek-harness-acp",
                "未确认 DSH ACP 身份或协议",
            )
            yield client, response["agentCapabilities"]
        finally:
            process.stdin.close()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()


def _options(config, identity, caps):
    check("close" in caps.get("sessionCapabilities", {}), "当前 ACP 不支持会话释放")
    images = (
        caps.get("promptCapabilities", {}).get("image") is True
        and config.get("images") is True
    )
    models = [
        {"id": entry["id"], "efforts": entry["efforts"]} for entry in config["models"]
    ]
    return {
        "id": "acp",
        "name": NAME,
        "identity": identity,
        "available": True,
        "detail": f"{_source(Path(config['executable']))} {config['version']} · 仅明确完全访问 · 逐次工具请求一律拒绝",
        "permissions": ["full"],
        "models": models,
        "skill_discovery": "guide"
        if config.get("skill_discovery") == "guide"
        else "native",
        "attachments": ["image"] if images else [],
        "resume": "resume" in caps["sessionCapabilities"],
        "stop": True,
    }


def discover():
    config, identity = _config()
    with _connect(config) as (_, caps):
        return _options(config, identity, caps)


def _configure(client, request, session, options):
    provider, name = request["model"].split("/", 1)
    model = json.dumps([provider, name], ensure_ascii=False, separators=(",", ":"))
    for key, desired in (
        ("model", model),
        ("reasoning_effort", request.get("effort") or ""),
    ):
        option = next((item for item in options if item["id"] == key), None)
        if option is None and key == "reasoning_effort" and not desired:
            continue
        check(option, "ACP 未返回请求的模型或思考选项")
        if option["currentValue"] != desired:
            check(not request.get("native"), "已恢复会话的模型或思考强度已变化")
            options = client.call(
                "session/set_config_option",
                {
                    "sessionId": session,
                    "configId": key,
                    "value": desired,
                },
            )["configOptions"]
    effective = {item["id"]: item["currentValue"] for item in options}
    check(
        effective["model"] == model
        and effective.get("reasoning_effort", "") == (request.get("effort") or ""),
        "ACP 配置回读不符",
    )


def _prompt(client, session, blocks, emit, stopped):
    output = []

    def update(item):
        kind = item["sessionUpdate"]
        if kind == "agent_message_chunk" and item["content"]["type"] == "text":
            output.append(item["content"]["text"])
        elif kind == "tool_call":
            emit({"kind": "tool", "text": "ACP 工具调用"})
        elif (
            kind == "usage_update"
            and type(item.get("used")) is int
            and type(item.get("size")) is int
            and 0 <= item["used"] <= item["size"]
            and item["size"] > 0
        ):
            emit({"kind": "usage", "used": item["used"], "total": item["size"]})

    check(not stopped(), "提交前已停止")
    emit({"kind": "written"})
    result = client.call(
        "session/prompt",
        {"sessionId": session, "prompt": blocks},
        update=update,
        stopped=stopped,
    )
    # Prompt errors and ambiguous cancellation may leave queued work in DSH.
    check(
        result.get("stopReason")
        in ("end_turn", "max_tokens", "max_turn_requests", "refusal"),
        "ACP 未提供可归属的接收证据，请勿重发",
    )
    emit({"kind": "accepted", "turn": str(client.sequence)})
    text = "".join(output)
    if result["stopReason"] != "end_turn" or not text.strip():
        return {"kind": "failed", "text": "ACP 已终止本轮，未返回完整正文"}
    return {"kind": "done", "text": text}


def run(request, emit, stopped):
    config, identity = _config()
    with _connect(config) as (client, caps):
        options = _options(config, identity, caps)
        validate(request, options)
        check_instructions(request)
        if request.get("instructions"):
            emit({"kind": "instructions", "text": "已核验工作目录的 AGENTS.md"})
        blocks = (
            [{"type": "text", "text": request["prompt"]}]
            if request["prompt"].strip()
            else []
        )
        for file in request.get("files", []):
            check(
                "image" in options["attachments"]
                and file["mime"]
                in {"image/png", "image/jpeg", "image/gif", "image/webp"},
                "当前 ACP 不支持该附件",
            )
            blocks.append(
                {
                    "type": "image",
                    "mimeType": file["mime"],
                    "data": base64.b64encode(content(file, 8 * 1024 * 1024)).decode(
                        "ascii"
                    ),
                }
            )
        params = {"cwd": request["workspace"], "mcpServers": []}
        session = request.get("native")
        if session:
            check(options["resume"], "ACP 不支持恢复原会话")
            result = client.call("session/resume", {**params, "sessionId": session})
        else:
            result = client.call("session/new", params)
            session = result["sessionId"]
        try:
            if not request.get("native"):
                emit({"kind": "session", "native": session})
            _configure(client, request, session, result["configOptions"])
            check_instructions(request)
            terminal = _prompt(client, session, blocks, emit, stopped)
        finally:
            client.call("session/close", {"sessionId": session})
        emit(terminal)


def verify(request, emit):
    emit(
        {"kind": "unknown", "text": "标准 ACP 不支持跨进程按原请求核验，已阻止重复发送"}
    )


def archive(request):
    # session/close only releases resources. ACP provides no permanent removal.
    return False
