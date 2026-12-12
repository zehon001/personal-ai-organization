"""Download public HTTPS Git objects. No checkout, hooks, filters or inherited Git config."""

import ipaddress
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile

from fastapi import HTTPException

from .. import store
from .io import (
    accessible,
    directory,
    key,
    move,
    parts,
    public,
    require,
    segment,
    write_new,
)
from .package import MAX_PACKAGE

_TIMEOUT = 45
# Limit each pack and stdout file in the child, including its remote-helper processes.
_EXEC = """
import os,resource,sys
resource.setrlimit(resource.RLIMIT_FSIZE,(40<<20,40<<20))
os.execv(sys.argv[1],sys.argv[1:])
"""
_DNS = """
import json,socket,sys
print(json.dumps([r[4][0] for r in socket.getaddrinfo(sys.argv[1],443,type=socket.SOCK_STREAM)]))
"""


def _parse(url, subdir):
    match = re.fullmatch(
        r"https://([a-zA-Z0-9.-]{3,253})/([a-zA-Z0-9._/-]{1,512})", url
    )
    require(match, "需要无凭据的 HTTPS Git 仓库地址", 422)
    host, path = match.groups()
    labels = host.split(".")
    require(
        len(labels) >= 2
        and re.fullmatch("[a-zA-Z]{2,63}", labels[-1])
        and all(
            re.fullmatch("[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", s)
            for s in labels
        ),
        "仓库地址需要有效公网域名",
        422,
    )
    name = segment(parts(path.removesuffix("/"))[-1].removesuffix(".git"))
    require(public(name), "仓库名称不适用")
    selected = parts(subdir) if subdir else ()
    require(all(public(p) for p in selected), "不能取得私有配置目录")
    return host, name, selected


def _resolve(host):
    try:
        result = subprocess.run(
            [sys.executable, "-I", "-c", _DNS, host],
            capture_output=True,
            timeout=6,
            check=True,
            env={},
        )
        addresses = [ipaddress.ip_address(s) for s in json.loads(result.stdout)]
    except (ValueError, subprocess.SubprocessError) as exc:
        raise HTTPException(409, "无法核验仓库域名") from exc
    require(
        addresses and all(ip.is_global and not ip.is_multicast for ip in addresses),
        "仅允许连接公网仓库",
    )
    address = min(addresses, key=lambda ip: ip.version)
    return f"{host}:443:{address if address.version == 4 else f'[{address}]'}"


def _git(cwd, deadline, *args, data=b""):
    env = {
        "HOME": str(cwd),
        "PATH": "/usr/bin:/bin",
        "LC_ALL": "C",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_ATTR_NOSYSTEM": "1",
        "GIT_ALLOW_PROTOCOL": "https",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_ALLOC_LIMIT": "96m",
        "GIT_NO_REPLACE_OBJECTS": "1",
    }
    command = [
        sys.executable,
        "-I",
        "-c",
        _EXEC,
        "/usr/bin/git",
        "--literal-pathspecs",
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "http.followRedirects=false",
        "-c",
        "http.lowSpeedLimit=1024",
        "-c",
        "http.lowSpeedTime=10",
        "-c",
        "fetch.unpackLimit=1",
        "-c",
        "fetch.fsckObjects=true",
        "-c",
        "credential.helper=",
        "-c",
        "promisor.acceptFromServer=none",
        *args,
    ]
    with TemporaryFile(dir=cwd) as output:
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=output,
            stderr=subprocess.DEVNULL,
            env=env,
            cwd=cwd,
            start_new_session=True,
        )
        try:
            process.communicate(
                input=data, timeout=max(0.01, deadline - time.monotonic())
            )
        except subprocess.TimeoutExpired as exc:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            raise HTTPException(408, "仓库获取超时") from exc
        require(process.returncode == 0, "无法获取仓库，请检查公开访问权限、体积和地址")
        output.seek(0)
        return output.read()


def _transfer(cwd, deadline, url, host):
    require(
        b"http.curloptResolve" in _git(cwd, deadline, "help", "--config").splitlines(),
        "本机 Git 无法固定仓库地址，请升级后重试",
    )
    pinned = _resolve(host)
    _git(cwd, deadline, "init", "--bare", "--template=", ".")
    _git(
        cwd,
        deadline,
        "-c",
        f"http.curloptResolve={pinned}",
        "fetch",
        "--quiet",
        "--no-tags",
        "--no-recurse-submodules",
        "--no-auto-maintenance",
        "--depth=1",
        url,
        "HEAD",
    )
    return (
        _git(cwd, deadline, "rev-parse", "--verify", "FETCH_HEAD^{commit}")
        .decode()
        .strip()
    )


def _extract(cwd, deadline, revision, selected, output):
    rows = _git(
        cwd,
        deadline,
        "ls-tree",
        "-r",
        "-l",
        "-z",
        "--full-tree",
        revision,
        "--",
        *(["/".join(selected)] if selected else []),
    )
    items = []
    names = set()
    total = 0
    for row in rows.rstrip(b"\0").split(b"\0"):
        require(row and len(items) < 2048, "目录为空或文件数量超过 2048")
        meta, name = row.split(b"\t", 1)
        mode, kind, oid, size = meta.split()
        require(
            kind == b"blob" and mode in (b"100644", b"100755"),
            "不能导入链接或子模块，请明确选择技能子目录",
        )
        path = parts(name.decode("utf-8"))
        require(
            path[: len(selected)] == selected
            and len(path) > len(selected)
            and all(public(p) for p in path),
            "仓库包含私有配置或路径无效，请缩小范围",
        )
        require(key(name.decode()) not in names, "仓库存在同名文件")
        names.add(key(name.decode()))
        total += int(size)
        require(total <= MAX_PACKAGE, "仓库所选目录超过 32 MiB")
        items.append((oid, int(size), path, 0o700 if mode == b"100755" else 0o600))
    contents = _git(
        cwd,
        deadline,
        "cat-file",
        "--batch",
        data=b"".join(oid + b"\n" for oid, *_ in items),
    )
    offset = 0
    for oid, size, path, mode in items:
        require(time.monotonic() < deadline, "仓库解包超时")
        header = oid + b" blob " + str(size).encode() + b"\n"
        require(
            contents.startswith(header, offset)
            and offset + len(header) + size < len(contents),
            "提交对象内容不完整",
        )
        offset += len(header)
        with directory(output.joinpath(*path[:-1]), create=True) as fd:
            write_new(fd, path[-1], contents[offset : offset + size], mode)
        offset += size + 1
    require(offset == len(contents), "提交对象校验失败")


def fetch(base: Path, url: str, subdir: str) -> tuple[Path, str]:
    host, name, selected = _parse(url, subdir)
    require(base.parent == store.root() / "staging", "需要独立的受管暂存区")
    deadline = time.monotonic() + _TIMEOUT
    with accessible(), directory(base) as parent:
        require(
            os.fstat(parent).st_uid == os.getuid()
            and not os.fstat(parent).st_mode & 0o077
            and not os.listdir(parent),
            "暂存区必须独占且为空",
        )
        with TemporaryDirectory(dir=base) as temp:
            cwd = Path(temp)
            revision = _transfer(cwd, deadline, url, host)
            require(re.fullmatch("[0-9a-f]{40}", revision), "无法核验仓库提交")
            try:
                _extract(cwd, deadline, revision, selected, cwd / "contents")
            except (ValueError, UnicodeError) as exc:
                raise HTTPException(422, "无法读取仓库文件清单") from exc
            with directory(cwd) as fd:
                move(fd, "contents", parent, name)
    return base.joinpath(name, *selected), revision
