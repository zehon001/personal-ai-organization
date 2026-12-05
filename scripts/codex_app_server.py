"""Start a PAO-owned Codex App Server using the local CLI's signed-in account."""

import argparse
import fcntl
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from time import monotonic, sleep

from apps.api import codex_protocol as protocol
from apps.api import workspace_files as fs
from apps.api.runtime_contract import AdapterError


def arguments(binary, endpoint, disabled_servers):
    address = (
        f"unix://{endpoint.root / protocol.SOCKET_NAME}"
        if endpoint.transport == "unix"
        else f"ws://127.0.0.1:{endpoint.port}"
    )
    command = [binary, "app-server", "--strict-config", "--listen", address]
    if endpoint.transport == "ws":
        command += [
            "--ws-auth",
            "capability-token",
            "--ws-token-file",
            str(endpoint.root / protocol.KEY_FILE),
        ]
    for name in disabled_servers:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise ValueError("Codex MCP 服务名称无效")
    settings = {
        "analytics.enabled": "false",
        "approval_policy": '"never"',
        "chatgpt_base_url": json.dumps(protocol.CHATGPT_BASE_URL),
        "default_permissions": json.dumps(protocol.PERMISSION_PROFILE),
        "permissions": (
            "{"
            + protocol.PERMISSION_PROFILE
            + '={filesystem={":minimal"="read"},network={enabled=false}}}'
        ),
        "model_provider": json.dumps(protocol.PROVIDER),
        "project_doc_max_bytes": "0",
        "project_root_markers": "[]",
        "shell_environment_policy.inherit": '"none"',
        "sqlite_home": json.dumps(str(endpoint.root / "native-state")),
        "web_search": '"disabled"',
        "features.code_mode_host": "true",
        "features.skip_host_skill_discovery": "true",
        **{f"features.{name}": "false" for name in protocol.DISABLED_FEATURES},
        **{f"mcp_servers.{name}.enabled": "false" for name in disabled_servers},
    }
    for key, value in settings.items():
        command += ["-c", f"{key}={value}"]
    return command


@contextmanager
def server(binary, endpoint, environment, disabled_servers=()):
    with subprocess.Popen(
        arguments(binary, endpoint, disabled_servers),
        cwd=endpoint.root,
        env=environment,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        umask=0o077,
    ) as process:
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()


def wait_for_config(endpoint, process):
    deadline = monotonic() + 10
    while process.poll() is None and monotonic() < deadline:
        try:
            with endpoint.client() as client:
                return protocol.effective_config(client)
        except AdapterError as error:
            if error.code != "permission_denied":
                raise
            sleep(0.1)
        except protocol.TRANSPORT_ERRORS:
            sleep(0.1)
    raise RuntimeError("Codex App Server 启动后未返回配置")


@contextmanager
def launcher(endpoint, binary) -> Iterator[subprocess.Popen]:
    environment = {
        name: os.environ[name]
        for name in (
            "HOME",
            "LANG",
            "LOGNAME",
            "PATH",
            "TMPDIR",
            "USER",
            "XDG_RUNTIME_DIR",
        )
        if name in os.environ
    }
    version = subprocess.check_output(
        [binary, "--version"], cwd=endpoint.root, env=environment, text=True, timeout=3
    ).strip()
    if not version.endswith(f" {protocol.CLI_VERSION}"):
        raise RuntimeError(f"PAO 需要已验收的 Codex CLI {protocol.CLI_VERSION}")
    # Inspect credentials and settings through the local protocol. No thread or tool
    # starts while reading ambient configuration.
    with server(binary, endpoint, environment) as process:
        config = wait_for_config(endpoint, process)
        disabled_servers = protocol.enabled_mcp(config)
        if not disabled_servers:
            protocol.check_config(config)
            yield process
            return
    with server(binary, endpoint, environment, disabled_servers) as process:
        protocol.check_config(wait_for_config(endpoint, process))
        yield process


def endpoint_directory() -> Path:
    value = os.environ.get("PAO_CODEX_STATE_DIR")
    if not value:
        raise ValueError("请设置 PAO_CODEX_STATE_DIR 为本机私有绝对目录")
    root = Path(value)
    if not root.is_absolute():
        raise ValueError("PAO_CODEX_STATE_DIR 需要绝对目录")
    root.mkdir(mode=0o700, exist_ok=True)
    return protocol.private_directory(root)


def stop(*_):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--transport",
        choices=("unix", "ws"),
        default="unix" if hasattr(socket, "AF_UNIX") else "ws",
    )
    parser.add_argument(
        "--port", type=int, default=45368, help="认证回环 WebSocket 端口"
    )
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, stop)
    try:
        binary = shutil.which(os.environ.get("PAO_CODEX_BINARY", "codex"))
        if not binary:
            raise RuntimeError("没有找到 Codex CLI")
        root = endpoint_directory()
        port = args.port if args.transport == "ws" else None
        if port is not None and not 0 < port < 65536:
            raise ValueError("认证回环端口无效")
        endpoint = protocol.Endpoint(root, args.transport, port)
        with fs.absolute_directory(root) as fd:
            lock_fd = os.open(
                "launcher.lock", os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=fd
            )
            with os.fdopen(lock_fd) as lock:
                fs.check(os.fstat(lock.fileno()), folder=False)
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                try:
                    fs.publish(
                        fd,
                        protocol.KEY_FILE,
                        secrets.token_urlsafe(32).encode(),
                        mode=0o400,
                    )
                except FileExistsError:
                    pass
                with launcher(endpoint, str(Path(binary).resolve())) as process:
                    with endpoint.client() as client:
                        endpoint.account(client)
                    fs.publish(
                        fd,
                        protocol.ENDPOINT_FILE,
                        json.dumps(
                            {"transport": endpoint.transport, "port": port}
                        ).encode(),
                        replace=True,
                    )
                    print(
                        f"PAO Codex App Server ready ({endpoint.transport})", flush=True
                    )
                    return process.wait()
    except KeyboardInterrupt:
        return 0
    except (
        AdapterError,
        RuntimeError,
        subprocess.SubprocessError,
        *protocol.TRANSPORT_ERRORS,
    ) as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    raise SystemExit(main())
