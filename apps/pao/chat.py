"""Conversation and per-root views. Opening a composer never creates a scope."""

import json
import time

from fastapi import APIRouter
from pydantic import BaseModel, Field

from . import resources
from .bots import TERMINAL, one, receipt, remember, row_bot
from .store import db, digest, encode, identifier, require, settings

router = APIRouter()
SCOPE = "conversation_id=? AND root_id=?"
COMPOSER = "bot_id=? AND " + SCOPE
BUSY = "state NOT IN " + TERMINAL


class Scope(BaseModel):
    bot_id: str
    conversation_id: str = ""
    root_id: str = ""

    @property
    def scope_key(self):
        return self.bot_id, self.conversation_id, self.root_id


class Selection(BaseModel):
    agent: str
    identity: str
    model: str
    effort: str = ""
    permission: str


class Input(Scope):
    revision: int
    text: str = Field(max_length=200000)
    files: list[str] = Field(default_factory=list)
    quote: str = ""
    selection: Selection | None = None
    cursor: int = 0
    mentions: list[str] = Field(default_factory=list)


def locate(c, s):
    b = row_bot(c, s.bot_id)
    chat = (
        one(
            c,
            "SELECT * FROM conversations WHERE id=? AND bot_id=?",
            (s.conversation_id, s.bot_id),
        )
        if s.conversation_id
        else None
    )
    if s.root_id:
        one(
            c,
            "SELECT id FROM messages WHERE conversation_id=? AND root_id='' AND id=?",
            (s.conversation_id, s.root_id),
        )
    return b, chat


def current(c, s):
    return c.execute(
        "SELECT r.* FROM scopes s JOIN runs r ON s.active_run=r.id WHERE s.conversation_id=? AND s.root_id=?",
        s.scope_key[1:],
    ).fetchone()


def pending(c, s):
    return c.execute(
        f"SELECT * FROM runs WHERE {SCOPE} AND {BUSY}", s.scope_key[1:]
    ).fetchone()


def draft(c, s):
    row = c.execute(f"SELECT * FROM inputs WHERE {COMPOSER}", s.scope_key).fetchone()
    if not row:
        return {
            "text": "",
            "quote": "",
            "files": [],
            "selection": None,
            "revision": 0,
            "cursor": 0,
            "mentions": [],
        }
    return {
        "text": row["text"],
        "quote": row["quote"],
        "files": resources.meta(c, s.bot_id, json.loads(row["files"])),
        "selection": json.loads(row["selection"]),
        "revision": row["revision"],
        "cursor": row["cursor"],
        "mentions": json.loads(row["mentions"]),
    }


def quoted(c, s, mid):
    return one(
        c,
        "SELECT * FROM messages WHERE conversation_id=? AND id=? AND (root_id=? OR (id=? AND root_id=''))",
        (s.conversation_id, mid, s.root_id, s.root_id),
    )


@router.post("/draft")
def write_draft(data: Input):
    with db(True) as c:
        locate(c, data)
        if data.quote:
            quoted(c, data, data.quote)
        require(len(set(data.files)) == len(data.files), "附件重复")
        resources.meta(c, data.bot_id, data.files)
        require(
            data.revision == draft(c, data)["revision"],
            "另一窗口已修改输入，请复制本地内容后重新载入",
        )
        c.execute(
            """INSERT OR REPLACE INTO inputs VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (
                *data.scope_key,
                data.revision + 1,
                data.text,
                data.quote,
                encode(data.files),
                encode(data.selection.model_dump() if data.selection else None),
                data.cursor,
                encode(data.mentions),
            ),
        )
        return draft(c, data)


def create(c, b, title):
    require(b["enabled"] and b["published"], "请先启用并发布 Bot")
    path = resources.workspace(c, b["id"], True)
    parent = (
        "" if json.loads(b["published"])["workspace"] else settings(c)["workspace_root"]
    )
    cid = identifier()
    label = "新对话"
    size = 6
    while c.execute(
        "SELECT 1 FROM conversations WHERE bot_id=? AND directory=?",
        (b["id"], label + "-" + cid[:size]),
    ).fetchone():
        size += 1
    c.execute(
        "INSERT INTO conversations(id,bot_id,title,directory,version,workspace,workspace_root,updated) VALUES(?,?,?,?,?,?,?,?)",
        (
            cid,
            b["id"],
            title,
            label + "-" + cid[:size],
            b["version"],
            path,
            parent,
            time.time(),
        ),
    )
    c.execute("INSERT INTO scopes VALUES(?,'',NULL)", (cid,))
    c.execute(
        "UPDATE inputs SET conversation_id=? WHERE bot_id=? AND conversation_id=''",
        (cid, b["id"]),
    )
    c.execute("UPDATE bots SET current=? WHERE id=?", (cid, b["id"]))
    return cid


@router.post("/conversations")
def new(body: dict):
    with db(True) as c:
        prev = receipt(c, body["key"], body)
        if prev:
            return prev
        b = row_bot(c, body["bot_id"])
        cid = create(c, b, "新会话")
        return remember(c, body["key"], body, b["id"], cid, {"id": cid})


@router.post("/view")
def view(body: dict):
    s = Scope(**body)
    with db(True) as c:
        b, chat = locate(c, s)
        cid = s.conversation_id
        op = body["action"]
        if op == "select":
            c.execute("UPDATE installation SET last=?", (s.bot_id,))
            if cid:
                c.execute("UPDATE conversations SET visible=1 WHERE id=?", (cid,))
        elif op == "close" and chat:
            c.execute("UPDATE conversations SET visible=0 WHERE id=?", (cid,))
            other = c.execute(
                "SELECT id FROM conversations WHERE bot_id=? AND visible ORDER BY updated DESC LIMIT 1",
                (s.bot_id,),
            ).fetchone()
            cid = b["current"] if cid != b["current"] else (other[0] if other else "")
        elif op == "rename" and chat:
            title = str(body.get("title", "")).strip()
            require(0 < len(title) <= 100, "会话标题需为 1–100 字")
            c.execute("UPDATE conversations SET title=? WHERE id=?", (title, cid))
            return
        elif op == "thread" and chat:
            c.execute("UPDATE conversations SET thread=? WHERE id=?", (s.root_id, cid))
            return
        else:
            require(False, "会话操作无效")
        c.execute("UPDATE bots SET current=? WHERE id=?", (cid, b["id"]))


def conversations(c):
    return [
        dict(row) | {"visible": bool(row["visible"])}
        for row in c.execute(f"""
        SELECT x.id,x.rowid AS tab_order,x.bot_id,x.title,x.version,x.directory,x.workspace,x.updated,x.visible,x.thread,
        coalesce((SELECT state FROM runs WHERE conversation_id=x.id AND {BUSY} ORDER BY started DESC LIMIT 1),'') AS status,
        coalesce((SELECT substr(content,1,120) FROM messages WHERE conversation_id=x.id AND content!='' ORDER BY seq DESC LIMIT 1),'') AS snippet
        FROM conversations x ORDER BY x.updated DESC""")
    ]


@router.get("/search")
def search(bot_id: str, q: str):
    with db() as c:
        return [
            dict(r)
            for r in c.execute(
                """
        SELECT m.id,m.seq,m.conversation_id,m.root_id,substr(m.content,max(1,instr(lower(m.content),lower(?))-16),92) AS snippet
        FROM messages m JOIN conversations x ON x.id=m.conversation_id WHERE x.bot_id=? AND instr(lower(m.content),lower(?))>0
        ORDER BY m.seq DESC LIMIT 100""",
                (q, bot_id, q),
            )
        ]


MESSAGE_SQL = """SELECT m.*,r.state,r.agent,r.activity,r.accepted,
 json_extract(r.preview,'$.switching') AS switched,
 (SELECT count(*) FROM messages z WHERE z.conversation_id=m.conversation_id AND z.root_id=m.id) replies
 FROM messages m JOIN runs r ON r.id=m.run_id """


def project(c, bid, row):
    return dict(row) | {
        "files": resources.meta(c, bid, json.loads(row["files"])),
        "accepted": bool(row["accepted"]),
        "switched": bool(row["switched"] and row["accepted"]),
    }


@router.get("/timeline")
def timeline(
    bot_id: str,
    conversation_id: str = "",
    root_id: str = "",
    before: int = 0,
    limit: int = 60,
    anchor: str = "",
):
    s = Scope(bot_id=bot_id, conversation_id=conversation_id, root_id=root_id)
    with db() as c:
        _, chat = locate(c, s)
        identity = None
        if chat:
            identity = dict(
                one(
                    c,
                    """SELECT json_extract(profile,'$.name') AS name,
                json_extract(profile,'$.avatar') AS avatar FROM versions WHERE bot_id=? AND number=?""",
                    (bot_id, chat["version"]),
                )
            )
        if anchor:
            before = quoted(c, s, anchor)["seq"] + 30
        limit = min(max(limit, 1), 500)
        rows = c.execute(
            MESSAGE_SQL
            + " WHERE m.conversation_id=? AND m.root_id=? AND m.seq<? ORDER BY m.seq DESC LIMIT ?",
            (conversation_id, root_id, before or 2**62, limit + 1),
        ).fetchall()
        root = (
            project(c, bot_id, one(c, MESSAGE_SQL + " WHERE m.id=?", (root_id,)))
            if root_id
            else None
        )
        a = current(c, s)
        run = pending(c, s)
        prior = (
            current(c, Scope(bot_id=bot_id, conversation_id=conversation_id))
            if root_id
            else c.execute(
                "SELECT preview FROM runs WHERE bot_id=? AND root_id='' AND accepted=1 ORDER BY started DESC LIMIT 1",
                (bot_id,),
            ).fetchone()
        )
        return {
            "identity": identity,
            "recent": json.loads(prior["preview"])["selection"] if prior else None,
            "messages": [project(c, bot_id, r) for r in reversed(rows[:limit])],
            "root": root,
            "more": len(rows) > limit,
            "draft": draft(c, s),
            "active": json.loads(a["preview"])["selection"] if a else None,
            "usage": json.loads(a["usage"]) if a and a["usage"] else None,
            "run": {
                k: run[k]
                for k in [
                    "id",
                    "state",
                    "activity",
                    "started",
                    "accepted",
                    "stop",
                    "agent",
                ]
            }
            if run
            else None,
            "cursor": c.execute("SELECT coalesce(max(seq),0) FROM events").fetchone()[
                0
            ],
        }


@router.get("/runs/{rid}")
def detail(rid: str):
    with db() as c:
        row = one(c, "SELECT * FROM runs WHERE id=?", (rid,))
        events = [
            dict(r)
            for r in c.execute(
                "SELECT kind,text FROM events WHERE run_id=? AND kind!='delta' ORDER BY seq",
                (rid,),
            )
        ]
        return (
            json.loads(row["preview"])
            | {
                k: row[k]
                for k in [
                    "state",
                    "activity",
                    "accepted",
                    "written",
                    "attempt",
                    "root_id",
                    "reply_id",
                    "native",
                    "turn",
                    "started",
                ]
            }
            | {
                "events": events,
                "attempts": [
                    r[0]
                    for r in c.execute(
                        "SELECT id FROM runs WHERE user_id=? ORDER BY attempt",
                        (row["user_id"],),
                    )
                ],
            }
        )


def impact(c, s):
    b, chat = locate(c, s)
    require(not s.root_id, "请按会话或 Bot 删除")
    args = (s.bot_id, s.conversation_id, s.conversation_id)
    where = "bot_id=? AND (?='' OR conversation_id=?)"
    chats = [
        r["id"]
        for r in c.execute(
            "SELECT * FROM conversations WHERE bot_id=? AND (?='' OR id=?)", args
        )
    ]

    def count(sql):
        return c.execute(sql, args).fetchone()[0]

    sub = "conversation_id IN (SELECT id FROM conversations WHERE bot_id=? AND (?='' OR id=?))"
    busy = [
        dict(r)
        for r in c.execute(
            f"SELECT id,state,agent FROM runs WHERE {where} AND {BUSY}", args
        )
    ]
    require(
        not c.execute(
            "SELECT 1 FROM operations WHERE bot_id=? AND state IN ('running','unknown')",
            (s.bot_id,),
        ).fetchone(),
        "有待核验的平台调用",
    )
    info = {
        "name": chat["title"] if chat else b["name"],
        "chats": len(chats),
        "busy": busy,
        "threads": count(f"SELECT count(*) FROM scopes WHERE root_id!='' AND {sub}"),
        "messages": count(f"SELECT count(*) FROM messages WHERE {sub}"),
        "drafts": count(
            f"SELECT count(*) FROM inputs WHERE {where} AND (text!='' OR files!='[]' OR quote!='')"
        ),
        "native": count(f"SELECT count(*) FROM native_sessions WHERE {sub}"),
        "files": resources.cleanup(c, s.bot_id, s.conversation_id, False)
        if not busy
        else None,
    }
    revisions = [
        tuple(r)
        for r in c.execute(
            f"SELECT conversation_id,root_id,revision FROM inputs WHERE {where}", args
        )
    ]
    return info | {
        "digest": digest([s.scope_key, chats, b["revision"], info, revisions])
    }


@router.post("/removal")
def removal(body: dict):
    s = Scope(**body)
    with db(True) as c:
        plan = impact(c, s)
        if "confirm" not in body:
            return plan
        require(
            not plan["busy"] and plan["digest"] == body["confirm"],
            "执行尚未结束或清单已变化，请重新核对",
        )
        confirmed = resources.cleanup(c, s.bot_id, s.conversation_id, True)
        require(confirmed == plan["files"], "文件清单已变化，请重新核对")
        if s.conversation_id:
            c.execute(
                "DELETE FROM inputs WHERE conversation_id=?", (s.conversation_id,)
            )
            c.execute("DELETE FROM conversations WHERE id=?", (s.conversation_id,))
            c.execute(
                """UPDATE bots SET current=coalesce((SELECT id FROM conversations WHERE bot_id=? AND visible
                ORDER BY updated DESC LIMIT 1),'') WHERE id=? AND current=?""",
                (s.bot_id, s.bot_id, s.conversation_id),
            )
        else:
            c.execute("DELETE FROM bots WHERE id=?", (s.bot_id,))
            c.execute("UPDATE installation SET last='' WHERE last=?", (s.bot_id,))
    return {"issues": resources.collect()}
