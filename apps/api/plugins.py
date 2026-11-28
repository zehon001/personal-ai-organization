"""Persist public GitHub sources and manage their bundles on PAO's isolated DSH host."""

import json
import re
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from fastapi import HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, StringConstraints

from . import core, db, dsh_agent
from . import models as m

NAME = re.compile(r"^(?:@[a-z0-9][a-z0-9_.-]*/)?[a-z0-9][a-z0-9_.-]*$")
VERSION = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")
SEGMENT = re.compile(r"^[A-Za-z0-9_.-]+$")
SHA = re.compile(r"^[a-f0-9]{40}$")


class SourceInput(m.Input):
    url: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)
    ]


class Entry(BaseModel):
    name: str
    title: str
    description: str
    version: str
    spec: str


class Source(BaseModel):
    id: UUID
    url: str
    title: str
    entries: list[Entry]
    checked_at: datetime


class Bundle(BaseModel):
    name: str
    version: str
    source_url: str
    enabled: bool | None
    installed: bool | None


class Install(m.Input):
    source_id: UUID
    name: m.Short
    version: m.Short


class BundleAction(m.Input):
    name: m.Short
    action: Literal["enable", "disable", "remove"]
    confirm: bool = False


class Removal(BaseModel):
    status: Literal["removed"]


class Change(BaseModel):
    name: str
    application: Literal["applied", "restart-required"]


def segments(path):
    if not isinstance(path, str):
        raise HTTPException(422, "GitHub 路径无效")
    items = path.strip("/").split("/")
    if not all(SEGMENT.fullmatch(part) and part not in (".", "..") for part in items):
        raise HTTPException(422, "GitHub 路径包含不支持的字符")
    return items


def source_address(url):
    try:
        loc = urlsplit(url)
    except ValueError:
        raise HTTPException(422, "请输入有效的 GitHub 来源地址") from None
    if (
        loc.scheme != "https"
        or loc.netloc not in ("github.com", "raw.githubusercontent.com")
        or loc.query
        or loc.fragment
    ):
        raise HTTPException(422, "来源须为公开的 GitHub 仓库或 GitHub JSON 文件")
    parts = segments(loc.path)
    if len(parts) < 2:
        raise HTTPException(422, "GitHub 来源需要仓库所有者和仓库名")
    owner, name, *tail = parts
    if loc.netloc == "github.com":
        if not tail:
            return (
                f"https://github.com/{owner}/{name.removesuffix('.git')}",
                owner,
                name.removesuffix(".git"),
                None,
            )
        if len(tail) < 3 or tail[0] != "blob":
            raise HTTPException(422, "选择仓库或其 JSON 文件的 GitHub blob 地址")
        tail = tail[1:]
    if len(tail) < 2 or not tail[-1].endswith(".json"):
        raise HTTPException(422, "自定义来源须指向 JSON 文件")
    raw = "https://raw.githubusercontent.com/" + "/".join([owner, name, *tail])
    return raw, owner, name, raw


def download(url, *, missing=False):
    try:
        with (
            httpx.Client(trust_env=False, follow_redirects=False, timeout=8) as client,
            client.stream(
                "GET",
                url,
                headers={
                    "Accept": "application/json",
                    "User-Agent": "Personal-AI-Organization",
                },
            ) as response,
        ):
            if missing and response.status_code == 404:
                return None
            response.raise_for_status()
            data = bytearray()
            for chunk in response.iter_bytes():
                data.extend(chunk)
                if len(data) > 1024 * 1024:
                    raise HTTPException(422, "插件来源超过 1 MiB")
        return json.loads(data)
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "无法读取公开 GitHub 来源") from None


def localized(value, default=""):
    if isinstance(value, dict):
        value = value.get("zh-CN") or value.get("zh") or value.get("en")
    if not isinstance(value, str) or not value.strip():
        return default
    return value if len(value) <= 240 else value[:239].rstrip() + "…"


def git_spec(url, commit, path=None):
    canonical, owner, name, raw = source_address(url)
    if raw or not SHA.fullmatch(str(commit)):
        raise HTTPException(422, "插件 Git 安装来源须固定到 GitHub 提交")
    suffix = "" if not path else "&path:/" + "/".join(segments(path))
    if canonical != f"https://github.com/{owner}/{name}":
        raise HTTPException(422, "GitHub 安装来源无法规范化")
    return f"git+https://github.com/{owner}/{name}.git#{commit}{suffix}"


def manifest_entries(document):
    if (
        not isinstance(document, dict)
        or document.get("format") != 1
        or not isinstance(document.get("plugins"), list)
    ):
        raise HTTPException(422, "需要 DSH format 1 插件索引")
    entries = []
    for item in document["plugins"][:200]:
        if (
            not isinstance(item, dict)
            or not NAME.fullmatch(str(item.get("name", "")))
            or not isinstance(item.get("versions"), list)
        ):
            continue
        for v in item["versions"][:20]:
            if (
                not isinstance(v, dict)
                or not VERSION.fullmatch(str(v.get("version", "")))
                or not isinstance(v.get("source"), dict)
            ):
                continue
            source = v["source"]
            try:
                if source.get("type") == "git":
                    spec = git_spec(source["url"], source["commit"], source.get("path"))
                elif source.get("type") == "npm" and source.get("registry") in (
                    None,
                    "https://registry.npmjs.org",
                    "https://registry.npmjs.org/",
                ):
                    spec = f"{item['name']}@{v['version']}"
                else:
                    continue
            except (HTTPException, KeyError, TypeError, AttributeError):
                continue
            entries.append(
                Entry(
                    name=item["name"],
                    title=localized(item.get("title"), item["name"]),
                    description=localized(item.get("description")),
                    version=v["version"],
                    spec=spec,
                )
            )
    return entries


def discover(address):
    url, owner, repository, raw = source_address(address)
    if raw:
        doc = download(raw)
        return (
            url,
            localized(doc.get("title") if isinstance(doc, dict) else None, repository),
            manifest_entries(doc),
        )
    resolved = download(
        f"https://api.github.com/repos/{owner}/{repository}/commits/HEAD"
    )
    sha = resolved.get("sha") if isinstance(resolved, dict) else None
    if not isinstance(sha, str) or not SHA.fullmatch(sha):
        raise HTTPException(502, "GitHub 未返回可固定的提交")
    base = f"https://raw.githubusercontent.com/{owner}/{repository}/{sha}/"
    index = download(base + "plugin-index.json", missing=True)
    if index is not None:
        return (
            url,
            localized(
                index.get("title") if isinstance(index, dict) else None, repository
            ),
            manifest_entries(index),
        )
    manifest = download(base + "package.json")
    if not isinstance(manifest, dict):
        raise HTTPException(422, "该仓库没有 DSH 插件清单")
    name, v = manifest.get("name"), manifest.get("version")
    dsh = manifest.get("dsh")
    if (
        not NAME.fullmatch(str(name))
        or not VERSION.fullmatch(str(v))
        or not isinstance(dsh, dict)
        or not dsh.get("bundle")
    ):
        raise HTTPException(422, "该仓库没有可安装的 DSH bundle 或插件索引")
    return (
        url,
        repository,
        [
            Entry(
                name=name,
                title=repository,
                description=localized(manifest.get("description")),
                version=v,
                spec=git_spec(url, sha),
            )
        ],
    )


def save_source(conn, url, title, entries):
    return conn.execute(
        """INSERT INTO plugin_sources(url,title,entries) VALUES(%s,%s,%s)
           ON CONFLICT(url) DO UPDATE SET title=excluded.title,entries=excluded.entries,checked_at=now()
           RETURNING *""",
        (url, title, Jsonb([entry.model_dump() for entry in entries])),
    ).fetchone()


def refresh_source(conn, ident, title, entries):
    updated = conn.execute(
        """UPDATE plugin_sources SET title=%s,entries=%s,checked_at=now() WHERE id=%s RETURNING *""",
        (title, Jsonb([entry.model_dump() for entry in entries]), ident),
    ).fetchone()
    if not updated:
        raise HTTPException(404, "插件来源已移除")
    return updated


def bundles(c):
    recorded = c.execute("SELECT * FROM managed_dsh_plugins ORDER BY name").fetchall()
    if not recorded:
        return []
    try:
        native = {
            item["name"]: item for item in dsh_agent.rpc("pluginManager/listBundles")
        }
    except dsh_agent.DSHErr:
        native = None
    return [
        {
            **row,
            "enabled": bool(native.get(row["name"], {}).get("enabled"))
            if native is not None
            else None,
            "installed": bool(native.get(row["name"], {}).get("installed"))
            if native is not None
            else None,
        }
        for row in recorded
    ]


def change_result(name, result):
    if result.get("application") not in ("applied", "restart-required"):
        raise HTTPException(
            409, "DSH 未完成插件操作，请在本机 DSH 检查兼容性与安装状态"
        )
    return Change(name=name, application=result["application"])


def install(body):
    with db.transaction() as c:
        c.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 82))", (body.name,)
        )
        source = core.row(c, "plugin_sources", body.source_id)
        if c.execute(
            "SELECT 1 FROM managed_dsh_plugins WHERE name=%s", (body.name,)
        ).fetchone():
            raise HTTPException(409, "已有此插件，请先在已安装页管理")
        entry = next(
            (
                v
                for v in source["entries"]
                if v["name"] == body.name and v["version"] == body.version
            ),
            None,
        )
        if not entry:
            raise HTTPException(404, "插件版本不存在于已刷新来源")
        options = {
            "enabled": False,
            "saveExact": True,
            "expected": {"name": body.name, "version": body.version},
        }
        if not entry["spec"].startswith("git+https://"):
            options["registry"] = "https://registry.npmjs.org/"
        result = dsh_agent.rpc(
            "pluginManager/installBundle",
            {"spec": entry["spec"], "options": options},
            timeout=125,
        )
        change = change_result(body.name, result)
        c.execute(
            "INSERT INTO managed_dsh_plugins(name,version,source_url) VALUES(%s,%s,%s)",
            (body.name, body.version, source["url"]),
        )
        return change


def manage(data):
    name = data.name
    if data.action in ("enable", "remove") and not data.confirm:
        raise HTTPException(422, "请显式确认该插件操作")
    with db.transaction() as c:
        c.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 82))", (name,))
        if not c.execute(
            "SELECT 1 FROM managed_dsh_plugins WHERE name=%s", (name,)
        ).fetchone():
            raise HTTPException(404, "插件不在本工作区的管理记录中")
        if data.action == "remove":
            result = change_result(
                name,
                dsh_agent.rpc(
                    "pluginManager/removeBundle", {"name": name}, timeout=125
                ),
            )
            c.execute("DELETE FROM managed_dsh_plugins WHERE name=%s", (name,))
            return result
        return change_result(
            name,
            dsh_agent.rpc(
                "pluginManager/setBundleEnabled",
                {"name": name, "enabled": data.action == "enable"},
                timeout=30,
            ),
        )
