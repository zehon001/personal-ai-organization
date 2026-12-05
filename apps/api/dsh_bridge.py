"""Verify DSH Desktop's local discovery record before using its scoped socket."""

import hashlib
import json
import logging
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

PROFILE_ID = r"^[0-9a-f]{32}$"
MARKETPLACE = (
    "https://raw.githubusercontent.com/zehon001/dsh-plugins/main/marketplace.json"
)
LOG = logging.getLogger(__name__)


class DSHErr(HTTPException):
    def __init__(self, detail, *, code="", status=503, output_tokens=0):
        self.code = code
        self.output_tokens = output_tokens
        super().__init__(status, detail)


class Bridge(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    plugin: str
    plugin_version: str = Field(alias="pluginVersion", min_length=1)
    protocol_version: int = Field(alias="protocolVersion")
    instance_id: str = Field(alias="instanceId", pattern=PROFILE_ID)
    connection_id: str = Field(alias="connectionId")
    profile: str = Field(min_length=1, max_length=140)
    profile_directory: str = Field(alias="profileDirectory")
    transport: str
    socket_path: str = Field(alias="socketPath")
    workspace_root: str = Field(alias="workspaceRoot")
    agent_preset: str = Field(alias="agentPreset", min_length=1)
    session_prefix: str = Field(alias="sessionPrefix", min_length=1)


class Issue(BaseModel):
    profile_id: str | None = None
    code: str
    message: str
    action: str


@dataclass
class Discovery:
    bridges: list[Bridge]
    issues: list[Issue]


ADVICE = {
    "bridge/not-found": "在 DSH Desktop 的插件配置里启用本机会话桥接，保存后重试。",
    "bridge/invalid-discovery": "在 DSH Desktop 关闭并重新启用本机会话桥接，再检测一次。",
    "bridge/version": "从 DSH 正式市场更新 DSH Agent 桥接插件，重启 DSH Desktop 后重试。",
    "bridge/unsafe-discovery": "确认 PAO 和 DSH Desktop 由同一个系统用户启动，再在 DSH 重新启用桥接。",
    "bridge/socket-missing": "打开相应的 DSH Profile，确认会话桥接已启用，再检测一次。",
    "bridge/stale-discovery": "DSH 连接记录和当前监听不一致。等待 DSH 启动完成后重试。",
    "bridge/unavailable": "确认相应的 DSH Profile 正在运行，再检测一次。",
    "bridge/legacy-profile": "在运行连接中为这条旧登记选择对应的 DSH Profile。",
}


def discovery_root():
    return Path.home().resolve() / ".dsh-session-bridge"


def require_private(path, kind, mode):
    info = path.lstat()
    if (
        not kind(info.st_mode)
        or info.st_uid != os.getuid()
        or stat.S_IMODE(info.st_mode) != mode
    ):
        raise PermissionError(f"unexpected type, owner or mode: {path}")


def request(socket_path, method, args=None, *, timeout=8):
    try:
        with httpx.Client(
            transport=httpx.HTTPTransport(uds=socket_path),
            base_url="http://localhost",
            timeout=timeout,
            trust_env=False,
        ) as client:
            response = client.post(
                f"/api/{method}",
                json={
                    "type": "client-request",
                    "method": method,
                    "rpcId": str(uuid4()),
                    "payload": {"args": args or {}},
                },
            )
        response.raise_for_status()
        result = response.json()["result"]
        if not isinstance(result, dict) or type(result.get("ok")) is not bool:
            raise ValueError("invalid DSH RPC envelope")
    except (OSError, httpx.HTTPError, KeyError, ValueError, TypeError) as error:
        LOG.warning("DSH RPC %s failed: %s", method, error, exc_info=True)
        raise DSHErr(
            "无法连接 DSH Desktop 的本机会话桥接", code="bridge/unavailable"
        ) from error
    return result


def validated_bridge(root, profile_id):
    directory = root / profile_id
    manifest = directory / "bridge.json"
    try:
        require_private(directory, stat.S_ISDIR, 0o700)
        require_private(manifest, stat.S_ISREG, 0o600)
        fd = os.open(manifest, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as source:
            info = os.fstat(source.fileno())
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) != 0o600
            ):
                raise PermissionError(f"unexpected discovery file: {manifest}")
            content = source.read(16385)
            if len(content) > 16384:
                raise ValueError("DSH discovery record exceeds 16 KiB")
            record = json.loads(content)
        bridge = Bridge.model_validate(record)
        if bridge.protocol_version != 1 or bridge.transport != "unix-http":
            raise DSHErr("DSH 桥接协议版本或传输方式不受支持", code="bridge/version")
        if (
            bridge.plugin != "dsh-agent-bridge"
            or bridge.instance_id != profile_id
            or hashlib.sha256(os.fsencode(bridge.profile_directory)).hexdigest()[:32]
            != profile_id
            or not all(
                Path(path).is_absolute()
                for path in (
                    bridge.socket_path,
                    bridge.workspace_root,
                    bridge.profile_directory,
                )
            )
            or str(UUID(bridge.connection_id)) != bridge.connection_id
        ):
            raise ValueError("discovery identity does not match the DSH protocol")
    except FileNotFoundError as error:
        raise DSHErr(
            "未发现此 DSH Profile 的桥接记录", code="bridge/not-found"
        ) from error
    except (ValidationError, ValueError, TypeError) as error:
        raise DSHErr(
            "DSH 桥接发现记录无法校验", code="bridge/invalid-discovery"
        ) from error
    try:
        socket_path = Path(bridge.socket_path)
        require_private(socket_path.parent, stat.S_ISDIR, 0o700)
        require_private(socket_path, stat.S_ISSOCK, 0o600)
    except FileNotFoundError as error:
        raise DSHErr(
            "发现了 DSH 桥接记录，但对应的 socket 不存在", code="bridge/socket-missing"
        ) from error
    response = request(bridge.socket_path, "bridge/handshake", timeout=1.5)
    try:
        matched = (
            response["ok"] is True
            and Bridge.model_validate(response.get("value")) == bridge
        )
    except ValidationError:
        matched = False
    if not matched:
        raise DSHErr("DSH 桥接握手与发现记录不一致", code="bridge/stale-discovery")
    return bridge


def read_bridge(root, profile_id):
    try:
        require_private(root, stat.S_ISDIR, 0o700)
        return validated_bridge(root, profile_id)
    except FileNotFoundError as error:
        raise DSHErr("未发现 DSH 本机会话桥接", code="bridge/not-found") from error
    except OSError as error:
        raise DSHErr(
            "DSH 桥接目录、文件或 socket 的类型、所有者或权限校验失败",
            code="bridge/unsafe-discovery",
        ) from error


def issue(error, profile_id=None):
    if error.__cause__ and error.code not in ("bridge/not-found", "bridge/unavailable"):
        LOG.warning(
            "DSH discovery failed (%s): %s", error.code, error.__cause__, exc_info=error
        )
    return Issue(
        profile_id=profile_id,
        code=error.code,
        message=error.detail,
        action=ADVICE.get(error.code, ADVICE["bridge/unavailable"]),
    )


def discover():
    root = discovery_root()
    try:
        require_private(root, stat.S_ISDIR, 0o700)
        profiles = sorted(
            path.name for path in root.iterdir() if re.fullmatch(PROFILE_ID, path.name)
        )
    except FileNotFoundError:
        profiles = []
    except OSError as error:
        LOG.warning("Cannot inspect DSH discovery directory: %s", error, exc_info=True)
        return Discovery(
            [],
            [
                issue(
                    DSHErr(
                        "DSH 桥接发现目录的所有者或权限校验失败",
                        code="bridge/unsafe-discovery",
                    )
                )
            ],
        )
    bridges, issues = [], []
    for profile_id in profiles:
        try:
            bridges.append(read_bridge(root, profile_id))
        except DSHErr as error:
            issues.append(issue(error, profile_id))
    if not bridges and not issues:
        issues.append(issue(DSHErr("未发现 DSH 本机会话桥接", code="bridge/not-found")))
    return Discovery(bridges, issues)


def require(profile_id=None):
    if profile_id == "":
        raise DSHErr("此旧连接尚未关联 DSH Profile", code="bridge/legacy-profile")
    if profile_id is not None:
        if not re.fullmatch(PROFILE_ID, profile_id):
            raise DSHErr("无效的 DSH Profile", code="bridge/invalid-discovery")
        return read_bridge(discovery_root(), profile_id)
    discovery = discover()
    if len(discovery.bridges) == 1:
        return discovery.bridges[0]
    if discovery.bridges:
        raise DSHErr("发现多个 DSH Profile，请选择连接", code="bridge/legacy-profile")
    problem = discovery.issues[0]
    raise DSHErr(problem.message, code=problem.code)
