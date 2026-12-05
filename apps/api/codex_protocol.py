"""Local transport for the versioned Codex App Server protocol."""

import hashlib
import hmac
import json
import os
import re
import stat
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

from websockets.exceptions import WebSocketException
from websockets.sync.client import connect, unix_connect

from . import workspace_files as fs
from .runtime_contract import AdapterError

CLI_VERSION = "0.173.0-alpha.4.1"
PROTOCOL_VERSION = 2
PERMISSION_PROFILE = "pao-controlled"
PROVIDER = "openai"
CHATGPT_BASE_URL = "https://chatgpt.com/backend-api/"
SOCKET_NAME = "app.sock"
ENDPOINT_FILE = "endpoint.json"
KEY_FILE = "local.key"

DISABLED_FEATURES = (
    "apps",
    "browser_use",
    "browser_use_external",
    "code_mode",
    "code_mode_only",
    "computer_use",
    "hooks",
    "image_generation",
    "in_app_browser",
    "multi_agent",
    "multi_agent_v2",
    "plugins",
    "request_permissions_tool",
    "shell_snapshot",
    "shell_tool",
    "view_image",
)


class RpcRejected(Exception):
    """RPC rejected. Protocol payloads are kept out of user-visible errors."""

    def __init__(self, error):
        super().__init__("Codex RPC rejected")
        self.code = error.get("code")
        self.message = error.get("message", "")


class Client:
    def __init__(self, wire):
        self.wire = wire
        self.sequence = 0
        self.notifications = deque()

    def start(self):
        result = self.call(
            "initialize",
            {
                "clientInfo": {
                    "name": "pao",
                    "title": "Personal AI Organization",
                    "version": "1",
                },
                "capabilities": {"experimentalApi": True},
            },
            timeout=1,
        )
        if f"/{CLI_VERSION} " not in result.get("userAgent", ""):
            raise AdapterError("configuration_error", "Codex App Server 版本未验收")
        self.send({"method": "initialized"})

    def send(self, value):
        self.wire.send(json.dumps(value, ensure_ascii=False, separators=(",", ":")))

    def read(self, timeout):
        value = json.loads(self.wire.recv(timeout=timeout))
        if not isinstance(value, dict):
            raise TypeError("Invalid Codex RPC envelope")
        return value

    def call(self, method, params, *, timeout=5, retain=False):
        self.sequence += 1
        ident = self.sequence
        self.send({"id": ident, "method": method, "params": params})
        deadline = monotonic() + timeout
        while monotonic() < deadline:
            value = self.read(max(0, deadline - monotonic()))
            if value.get("id") == ident and "method" not in value:
                if "error" in value:
                    raise RpcRejected(value["error"])
                return value["result"]
            if retain:
                self.notifications.append(value)
            elif "id" in value and "method" in value:
                self.deny(value)
        raise TimeoutError

    def event(self, timeout):
        if self.notifications:
            return self.notifications.popleft()
        return self.read(timeout)

    def deny(self, value):
        self.send(
            {
                "id": value["id"],
                "error": {"code": -32601, "message": "Server request is disabled"},
            }
        )


def state_directory():
    value = os.environ.get("PAO_CODEX_STATE_DIR")
    if not value:
        raise AdapterError("runtime_unavailable", "尚未配置本机 Codex App Server")
    return private_directory(Path(value))


def private_directory(path):
    with fs.absolute_directory(path) as fd:
        fs.check(os.fstat(fd), folder=True)
    return path


def private_bytes(root, name, limit):
    with fs.absolute_directory(root) as fd:
        fs.check(os.fstat(fd), folder=True)
        return fs.regular(fd, name, limit=limit)[0]


@dataclass(frozen=True)
class Endpoint:
    root: Path
    transport: str
    port: int | None = None

    @classmethod
    def configured(cls):
        root = state_directory()
        value = json.loads(private_bytes(root, ENDPOINT_FILE, 1024))
        return cls(root, value["transport"], value.get("port"))

    @contextmanager
    def client(self):
        options = {
            "compression": None,
            "open_timeout": 0.7,
            "close_timeout": 0.15,
            "max_size": 16 * 1024 * 1024,
        }
        if self.transport == "unix" and self.port is None:
            path = self.root / SOCKET_NAME
            if path.lstat().st_uid != os.getuid():
                raise AdapterError("permission_denied", "Codex 本机套接字所有者异常")
            # The CLI publishes an owner-only rendezvous for its physical socket.
            path = path.resolve(strict=True)
            private_directory(path.parent)
            info = path.lstat()
            if (
                not stat.S_ISSOCK(info.st_mode)
                or info.st_uid != os.getuid()
                or info.st_mode & 0o077
            ):
                raise AdapterError("permission_denied", "Codex 本机套接字权限异常")
            connection = unix_connect(path, uri="ws://localhost/", **options)
        elif (
            self.transport == "ws" and type(self.port) is int and 0 < self.port < 65536
        ):
            token = private_bytes(self.root, KEY_FILE, 128).decode("ascii")
            if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
                raise AdapterError("configuration_error", "Codex 本机身份验证配置无效")
            connection = connect(
                f"ws://127.0.0.1:{self.port}/",
                proxy=None,
                additional_headers={"Authorization": f"Bearer {token}"},
                **options,
            )
        else:
            raise AdapterError("configuration_error", "Codex 本机传输配置无效")
        with connection as wire:
            client = Client(wire)
            client.start()
            yield client

    def account(self, client, *, timeout=3):
        result = client.call("account/read", {"refreshToken": False}, timeout=timeout)
        account = result.get("account") or {}
        email = account.get("email")
        if account.get("type") != "chatgpt" or not email:
            raise AdapterError("runtime_unavailable", "Codex 需要本机 ChatGPT 登录")
        identity = json.dumps(
            [email.strip().lower(), account.get("workspaceName")], ensure_ascii=False
        )
        return hmac.new(
            private_bytes(self.root, KEY_FILE, 128),
            identity.encode(),
            hashlib.sha256,
        ).hexdigest()


def effective_config(client, cwd=None, *, timeout=3):
    params = {"includeLayers": False}
    if cwd is not None:
        params["cwd"] = str(cwd)
    return client.call("config/read", params, timeout=timeout)["config"]


def enabled_mcp(config):
    return [
        name
        for name, entry in config.get("mcp_servers", {}).items()
        if entry.get("enabled", True)
    ]


def check_config(config):
    features = config.get("features", {})
    profile = config.get("permissions", {}).get(PERMISSION_PROFILE, {})
    filesystem = {
        key: mode
        for key, mode in profile.get("filesystem", {}).items()
        if mode is not None
    }
    if (
        any(features.get(name) is not False for name in DISABLED_FEATURES)
        or features.get("code_mode_host") is not True
        or features.get("skip_host_skill_discovery") is not True
        or config.get("approval_policy") != "never"
        or config.get("web_search") != "disabled"
        or config.get("default_permissions") != PERMISSION_PROFILE
        or config.get("project_doc_max_bytes") != 0
        or config.get("project_root_markers") != []
        or config.get("model_provider") != PROVIDER
        or config.get("chatgpt_base_url") != CHATGPT_BASE_URL
        or config.get("shell_environment_policy", {}).get("inherit") != "none"
        or filesystem != {":minimal": "read"}
        or profile.get("extends")
        or profile.get("workspace_roots")
        or profile.get("network", {}).get("enabled") is not False
        or enabled_mcp(config)
        or config.get("model_instructions_file")
        or config.get("model_catalog_json")
    ):
        raise AdapterError("permission_denied", "Codex 进程未应用 PAO 的隔离配置")


TRANSPORT_ERRORS = (
    OSError,
    WebSocketException,
    RpcRejected,
    ValueError,
    KeyError,
    TypeError,
)
