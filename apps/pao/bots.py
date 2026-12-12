import json
import re
import time
from pathlib import Path
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from . import resources, store
from .store import db, digest, encode, identifier, require, settings

router = APIRouter()
TERMINAL = "('done','failed','undelivered','stopped')"


class Section(BaseModel):
    id: str
    title: str
    text: str


class Document(BaseModel):
    lead: str
    sections: list[Section]


class Card(Document):
    id: str
    name: str
    tags: list[str]


class Identity(BaseModel):
    name: str = Field(max_length=100)
    group: str = ""
    specialty: str = Field(default="", max_length=200)
    avatar: str = Field(default="", max_length=600000)


class Profile(Identity):
    cards: list[Card]
    active_card: str
    norms: Document | None
    workspace: str = ""


class Creation(Identity):
    key: str = Field(min_length=1, max_length=128)
    slug: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")


class Revision(BaseModel):
    revision: int


class Change(Revision):
    section: Literal["all", "cards", "norms"]
    profile: Profile


class Group(BaseModel):
    id: str
    name: str


class Settings(Revision):
    data_root: str
    workspace_root: str
    owner: str
    groups: list[Group]
    disabled: list[str]
    restore_last: bool
    show_intro: bool
    default_agent: str
    default_identity: str = ""
    default_model: str = ""
    default_effort: str = ""
    default_permission: str = "read"


def one(c, sql, args=()):
    row = c.execute(sql, args).fetchone()
    require(row is not None, "记录不存在或已被删除", 404)
    return row


def row_bot(c, bid):
    return one(c, "SELECT * FROM bots WHERE id=?", (bid,))


def bot(c, row):
    return {
        "id": row["id"],
        "slug": row["slug"],
        "name": row["name"],
        "draft": json.loads(row["draft"]),
        "published": json.loads(row["published"] or "null"),
        "validated": bool(row["validation"]),
        "version": row["version"],
        "revision": row["revision"],
        "enabled": bool(row["enabled"]),
        "order": row["position"],
        "current": row["current"],
        "bindings": resources.bindings(c, row["id"]),
    }


def checked_identity(c, profile):
    for k in ("name", "specialty", "workspace"):
        profile[k] = profile[k].strip()
    require(profile["name"], "请填写 Bot 名称", 422)
    require(
        not profile["group"]
        or any(g["id"] == profile["group"] for g in settings(c)["groups"]),
        "请重新选择分组",
    )
    require(
        not profile["avatar"]
        or re.fullmatch(
            "data:image/(png|webp|jpeg);base64,[a-zA-Z0-9+/=]+", profile["avatar"]
        ),
        "请选择有效头像",
    )


def receipt(c, key, data):
    require(0 < len(key) <= 128, "请求标识无效", 422)
    row = c.execute("SELECT * FROM receipts WHERE key=?", (key,)).fetchone()
    if row:
        require(row["digest"] == digest(data), "同一请求标识对应的内容发生改变")
        return json.loads(row["result"])


def remember(c, key, data, bid, cid, result):
    c.execute(
        "INSERT INTO receipts VALUES(?,?,?,?,?)",
        (key, digest(data), bid, cid, encode(result)),
    )
    return result


@router.post("/init")
def init(body: dict):
    store.initialize(str(body.get("data_root", "")))
    return store.defaults(store.root())


@router.post("/settings")
def update_settings(body: Settings):
    from .adapters import discover

    target = (
        next(
            (a for a in discover() if a["id"] == body.default_agent and a["available"]),
            None,
        )
        if body.default_agent
        else None
    )
    values = body.model_dump()
    with db(True) as c:
        old = settings(c)
        # Initial activation can change the previously displayed default path.
        require(old["revision"] == body.revision, "设置已变化，请重新打开")
        values["data_root"] = old["data_root"]
        path = Path(body.workspace_root.strip()).expanduser()
        require(
            path.is_absolute()
            and path.resolve() == path
            and ".." not in path.parts
            and (not path.exists() or path.is_dir()),
            "请输入有效的工作区根目录",
        )
        require(
            not store.root().is_relative_to(path)
            and (
                not path.is_relative_to(store.root())
                or path == store.root() / "workspaces"
            ),
            "工作区不能包含私有资料",
        )
        values["workspace_root"] = str(resources.workspace_root(str(path)))
        previous = (
            old.get("default_identity", "")
            if body.default_agent == old["default_agent"]
            else ""
        )
        if body.default_identity and body.default_identity != previous:
            require(
                target and body.default_identity == target["identity"],
                "默认身份已变化，请重新选择连接",
            )
        values["default_identity"] = (
            body.default_identity or previous or (target["identity"] if target else "")
        )
        require(
            not body.default_agent or values["default_identity"],
            "默认连接不可用，请重新检测",
        )
        names = set()
        ids = {""}
        for g in values["groups"]:
            g["name"] = g["name"].strip()
            require(
                g["name"] and g["name"].casefold() not in names and g["id"] not in ids,
                "分组名不能为空或重复",
            )
            ids.add(g["id"])
            names.add(g["name"].casefold())
        for row in c.execute("SELECT draft,published FROM bots"):
            require(
                all(json.loads(v)["group"] in ids for v in row if v),
                "分组仍被草稿或发布版使用",
            )
        require(body.owner.strip(), "请填写本机用户名称")
        values["revision"] += 1
        c.execute("UPDATE installation SET settings=?", (encode(values),))
        if str(path) != old["workspace_root"]:
            c.execute("UPDATE bots SET validation=NULL")
        return values


@router.post("/bots")
def create(data: Creation):
    with db(True) as c:
        prev = receipt(c, data.key, data.model_dump())
        if prev:
            return bot(c, row_bot(c, prev["id"]))
        require(
            not c.execute("SELECT 1 FROM bots WHERE slug=?", (data.slug,)).fetchone(),
            "稳定标识已被使用",
        )
        bid = identifier()
        card = identifier()
        profile = Profile(
            **data.model_dump(),
            cards=[Card(id=card, name="默认角色", tags=[], lead="", sections=[])],
            norms=Document(lead="", sections=[]),
            active_card=card,
        ).model_dump()
        checked_identity(c, profile)
        c.execute(
            "INSERT INTO bots(id,slug,name,draft,position) VALUES(?,?,?,?,(SELECT coalesce(max(position),0)+1 FROM bots))",
            (bid, data.slug, profile["name"], encode(profile)),
        )
        resources.workspace(c, bid, True)
        c.execute("UPDATE installation SET last=?", (bid,))
        remember(c, data.key, data.model_dump(), bid, None, {"id": bid})
        return bot(c, row_bot(c, bid))


def check_revision(row, rev):
    require(
        row["revision"] == rev, f"草稿已更新至 r{row['revision']}，请对照修改后重新载入"
    )


@router.post("/bots/{bid}/draft")
def save(bid: str, data: Change):
    with db(True) as c:
        row = row_bot(c, bid)
        check_revision(row, data.revision)
        old = json.loads(row["draft"])
        new = data.profile.model_dump()
        if data.section != "all":
            keys = ["cards", "active_card"] if data.section == "cards" else ["norms"]
            new = old | {k: new[k] for k in keys}
        checked_identity(c, new)
        if new != old:
            c.execute(
                "UPDATE bots SET draft=?,revision=revision+1,validation=NULL WHERE id=?",
                (encode(new), bid),
            )
        return bot(c, row_bot(c, bid))


def validation(c, row):
    p = json.loads(row["draft"])
    checked_identity(c, p)
    cards = {card["id"]: card for card in p["cards"]}
    require(len(cards) == len(p["cards"]) and all(cards), "人设 · 角色卡标识重复")
    require(p["active_card"] in cards, "人设 · 请选择一张使用中的角色卡")
    require(cards[p["active_card"]]["lead"].strip(), "人设 · 请填写角色卡开场")
    require(p["norms"] and p["norms"]["lead"].strip(), "人设 · 请填写行为规范前言")
    for doc in [*p["cards"], p["norms"]]:
        require(doc.get("name", "行为规范").strip(), "人设 · 请填写角色卡名字")
        for section in doc["sections"]:
            title = section["title"]
            require(
                title.strip()
                and len(title) <= 200
                and not re.search(r"[\r\n【】]|^## ", title),
                "人设 · 分节标题无效",
            )
    path = Path(resources.check_workspace(c, row["id"], p["workspace"]))
    return digest(
        [
            row["revision"],
            p,
            str(path),
            [path.stat().st_dev, path.stat().st_ino] if path.exists() else None,
        ]
    )


@router.post("/bots/{bid}/validate")
def validate(bid: str, data: Revision):
    with db(True) as c:
        row = row_bot(c, bid)
        check_revision(row, data.revision)
        value = validation(c, row)
        c.execute("UPDATE bots SET validation=? WHERE id=?", (value, bid))
        return bot(c, row_bot(c, bid))


@router.post("/bots/{bid}/publish")
def publish(bid: str, data: Revision):
    with db(True) as c:
        row = row_bot(c, bid)
        check_revision(row, data.revision)
        if c.execute(
            "SELECT 1 FROM versions WHERE bot_id=? AND revision=?", (bid, data.revision)
        ).fetchone():
            return bot(c, row)
        require(row["draft"] != row["published"], "此草稿与已发布版本相同")
        require(
            row["validation"] and row["validation"] == validation(c, row),
            "请重新校验当前草稿和工作区",
        )
        p = json.loads(row["draft"])
        resources.check_workspace(c, bid, p["workspace"], True)
        c.execute(
            "INSERT INTO versions VALUES(?,?,?,?,?)",
            (bid, row["version"] + 1, data.revision, row["draft"], time.time()),
        )
        c.execute(
            "UPDATE bots SET name=?,published=draft,version=version+1 WHERE id=?",
            (p["name"], bid),
        )
        return bot(c, row_bot(c, bid))


@router.post("/bots/{bid}/enable")
def enable(bid: str, body: dict):
    with db(True) as c:
        row = row_bot(c, bid)
        require(type(body.get("enabled")) is bool, "缺少启用状态")
        if body["enabled"]:
            resources.workspace(c, bid, False)
        else:
            require(
                not c.execute(
                    f"SELECT 1 FROM runs WHERE bot_id=? AND state NOT IN {TERMINAL}",
                    (bid,),
                ).fetchone(),
                "仍有活动执行，请先停止或核验",
            )
        c.execute("UPDATE bots SET enabled=? WHERE id=?", (body["enabled"], row["id"]))
        return bot(c, row_bot(c, bid))


@router.post("/bots/{bid}/move")
def move(bid: str, body: dict):
    with db(True) as c:
        a, b = row_bot(c, bid), row_bot(c, body["other"])
        require(
            json.loads(a["published"] or a["draft"])["group"]
            == json.loads(b["published"] or b["draft"])["group"],
            "请选择同组 Bot",
        )
        c.executemany(
            "UPDATE bots SET position=? WHERE id=?",
            [(a["position"], b["id"]), (b["position"], a["id"])],
        )


@router.get("/bots/{bid}/versions/{version}")
def version(bid: str, version: int):
    with db() as c:
        return json.loads(
            one(
                c,
                "SELECT profile FROM versions WHERE bot_id=? AND number=?",
                (bid, version),
            )[0]
        )
