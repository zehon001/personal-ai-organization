"""Validate the entire chosen tree without executing skill code."""

from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import yaml
from fastapi import HTTPException

from .. import store
from .io import (
    directory,
    file_stat,
    identity,
    key,
    move,
    occupied,
    public,
    regular,
    require,
    segment,
    sha,
    write_new,
)

MAX_PACKAGE = 32 * 1024 * 1024


def metadata(data, name):
    require(len(data) <= 512 * 1024, "SKILL.md 大于 512 KiB")
    try:
        lines = data.decode("utf-8-sig").splitlines()
        require(lines and lines[0].strip() == "---", "SKILL.md 缺少 YAML 元数据")
        end = lines.index("---", 1)
        header = "\n".join(lines[1:end])
        require(
            len(header) <= 16384 and any(line.strip() for line in lines[end + 1 :]),
            "SKILL.md 元数据过长或缺少正文",
        )
        require(
            not any(
                isinstance(
                    token,
                    (
                        yaml.tokens.AnchorToken,
                        yaml.tokens.AliasToken,
                        yaml.tokens.TagToken,
                    ),
                )
                for token in yaml.scan(header)
            ),
            "技能元数据中不允许锚点、别名或自定义标签",
        )
        node = yaml.compose(header, Loader=yaml.BaseLoader)
        require(
            isinstance(node, yaml.MappingNode)
            and len({k.value for k, _ in node.value}) == len(node.value),
            "技能元数据必须为无重复字段的映射",
        )
        fields = yaml.safe_load(header)
    except (UnicodeError, ValueError, TypeError, yaml.YAMLError, RecursionError) as exc:
        raise HTTPException(422, "SKILL.md 需要有效的 UTF-8 YAML 元数据") from exc
    require(
        fields.get("name") == name
        and len(name) <= 64
        and re.fullmatch("[a-z0-9]+(-[a-z0-9]+)*", name),
        "name 必须与文件夹同名，使用小写字母、数字和单连字符，最多 64 字符",
    )
    description = fields.get("description")
    require(
        isinstance(description, str) and 0 < len(description.strip()) <= 1024,
        "请填写 1 至 1024 字符的 description",
    )
    return description.strip()


@dataclass
class Package:
    path: Path
    identity: str
    description: str
    digest: str
    entries: dict[str, tuple[bytes | None, int, str]]


def scan(path, name=None, expected=None, digest=None):
    entries = {}
    size = 0

    def walk(parent, level):
        nonlocal size
        require(level <= 12, "技能包目录层级过深")
        with directory(parent, expected if parent == path else None) as fd:
            ident = identity(os.fstat(fd))
            names = set()
            for filename in sorted(os.listdir(fd)):
                segment(filename)
                require(
                    key(filename) not in names and len(entries) < 2048,
                    "目录名称冲突或技能文件过多",
                )
                require(public(filename), f"请移除私有配置或凭据文件 {filename}")
                names.add(key(filename))
                child = parent / filename
                relative = child.relative_to(path).as_posix()
                info = file_stat(fd, filename)
                if stat.S_ISDIR(info.st_mode):
                    entries[relative] = (None, 0o700, identity(info))
                    require(walk(child, level + 1) == identity(info), "目录身份已变化")
                else:
                    data, current = regular(fd, filename, MAX_PACKAGE - size)
                    size += len(data)
                    require(
                        not re.search(
                            rb"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----", data
                        ),
                        f"请移除包含私钥的文件 {filename}",
                    )
                    entries[relative] = (
                        data,
                        0o700 if current.st_mode & 0o111 else 0o600,
                        identity(current),
                    )
            return ident

    ident = walk(path, 0)
    contents = entries.get("SKILL.md")
    require(contents and contents[0] is not None, "缺少 SKILL.md")
    description = metadata(contents[0], name or path.name)
    value = store.digest(
        {
            p: [sha(data) if data is not None else None, mode]
            for p, (data, mode, _) in entries.items()
        }
    )
    require(digest is None or value == digest, "技能内容已变化，请重新核验")
    return Package(path, ident, description, value, entries)


def remove(path, package):
    """Remove only entries from the verified manifest. Never recursively delete by path."""
    with directory(path, package.identity):
        for relative, (data, _, ident) in reversed(package.entries.items()):
            entry = path / relative
            with directory(entry.parent) as fd:
                require(
                    identity(file_stat(fd, entry.name)) == ident, "技能文件身份已变化"
                )
                if data is None:
                    os.rmdir(entry.name, dir_fd=fd)
                else:
                    require(regular(fd, entry.name)[0] == data, "技能内容已变化")
                    os.unlink(entry.name, dir_fd=fd)
    with directory(path.parent) as fd:
        require(
            identity(file_stat(fd, path.name)) == package.identity, "技能目录身份已变化"
        )
        os.rmdir(path.name, dir_fd=fd)


def publish(package, destination, old=None):
    # Stage outside the discovery directory and atomically publish on the same volume.
    staging = destination.parent.parent / (".pao-" + uuid4().hex)
    with directory(staging.parent) as source, directory(destination.parent) as target:
        os.mkdir(staging.name, 0o700, dir_fd=source)
        temp = Package(staging, identity(file_stat(source, staging.name)), "", "", {})
        try:
            for relative, (data, mode, _) in package.entries.items():
                entry = staging / relative
                with directory(entry.parent) as fd:
                    if data is None:
                        os.mkdir(entry.name, mode, dir_fd=fd)
                        ident = identity(file_stat(fd, entry.name))
                    else:
                        ident = write_new(fd, entry.name, data, mode)
                    temp.entries[relative] = (data, mode, ident)
            scan(staging, destination.name, temp.identity, package.digest)
            if old:
                scan(destination, expected=old.identity, digest=old.digest)
            else:
                require(
                    not occupied(target, destination.name), "已有同名目录，已保留原文件"
                )
            move(source, staging.name, target, destination.name, exchange=bool(old))
        except Exception:
            if staging.exists():
                remove(staging, temp)
            raise
        if old:
            remove(staging, old)
        return temp.identity
