"""Freeze a bounded, inspectable set of sources at admission, before native I/O."""

import json
import re
import time
from pathlib import Path

from fastapi import APIRouter
from pydantic import Field

from . import adapters, resources
from .bots import one, receipt, remember
from .chat import (
    BUSY,
    COMPOSER,
    SCOPE,
    Scope,
    Selection,
    create,
    current,
    draft,
    locate,
    pending,
    quoted,
)
from .resources import instructions
from .resources.io import sha
from .store import db, digest, encode, identifier, require, settings

router = APIRouter()


class Proposal(Scope):
    selection: Selection
    revision: int
    excluded: list[str] = Field(default_factory=list)
    rebuild: bool = False
    retry: str = ""


class Submit(Proposal):
    key: str = Field(min_length=1, max_length=128)
    digest: str
    expires: int
    authorized: bool = False


def connection(c, agents, sel):
    agent = next((a for a in agents if a["id"] == sel["agent"]), None)
    require(
        agent and agent["available"] and agent["id"] not in settings(c)["disabled"],
        "目标连接不可用，请检查 Agent 连接",
    )
    require(sel["identity"] == agent["identity"], "连接身份已变化，请重新选择")
    model = next((m for m in agent["models"] if m["id"] == sel["model"]), None)
    require(
        model and sel["effort"] in (model["efforts"] or [""]),
        "模型或思考强度不可用，请重新选择",
    )
    require(sel["permission"] in agent["permissions"], "连接无法兑现所选权限")
    return agent


def document(doc, role):
    def escape(text):
        return "\n".join(
            ("\\" if re.match(r"^(?:【|##(?:\s|$)|\\)", line) else "") + line
            for line in text.split("\n")
        )

    return "\n\n".join(
        [escape(doc["lead"])]
        + [
            ("【" + part["title"] + "】" if role else "## " + part["title"])
            + "\n"
            + escape(part["text"])
            for part in doc["sections"]
        ]
    )


def role_instructions(profile, version, agent, path, managed, skills):
    """Only the active card of the pinned release is authorized for this host."""
    card = next(x for x in profile["cards"] if x["id"] == profile["active_card"])
    blocks = [
        f"# {profile['name']} · v{version}",
        f"## 身份\n你是「{profile['name']}」。",
    ]
    if profile["specialty"]:
        blocks.append("专业方向：" + profile["specialty"])
    blocks.append("## 角色卡 · " + card["name"])
    if card["tags"]:
        blocks.append("标签：" + "、".join(card["tags"]))
    blocks.extend(
        [document(card, True), "## 行为规范", document(profile["norms"], False)]
    )
    cwd = Path(path)
    channel = "developerInstructions" if agent["id"] == "codex" else "AGENTS.md"
    if channel == "AGENTS.md" and managed:
        folder = f"dsh-v{version}"
        # Only an explicitly verified reader without discovery needs a path guide.
        if skills and agent.get("skill_discovery") == "guide":
            paths = "\n".join(
                f"- `.agents/skills/{item['name']}/SKILL.md`" for item in skills
            )
            blocks.append("## 技能目录\n按需读取以下说明。\n" + paths)
            folder += "-" + sha(paths.encode())[:12]
        cwd /= folder
    text = "\n\n".join(blocks) + "\n"
    require(len(text.encode()) <= instructions.LIMIT, "发布版角色指令超出宿主限制")
    return {
        "channel": channel,
        "cwd": str(cwd),
        "text": text,
        "sha256": sha(text.encode()),
    }


def history(c, s, excluded):
    # Never replay a previous prompt, an unaccepted question or a sibling thread.
    where = """m.conversation_id=? AND m.root_id=? AND r.accepted=1 AND
        (m.role='user' OR r.state='done') AND m.content!=''"""
    query = " FROM messages m JOIN runs r ON m.run_id=r.id WHERE " + where
    count = c.execute("SELECT count(*)" + query, s.scope_key[1:]).fetchone()[0]
    rows = c.execute(
        "SELECT m.id, m.role, m.seq, m.content"
        + query
        + " ORDER BY m.seq DESC LIMIT 40",
        s.scope_key[1:],
    )
    budget = 12000
    result = []
    for row in rows:
        if len(row["content"]) > budget:
            continue
        budget -= len(row["content"])
        label = ("用户" if row["role"] == "user" else "助手") + f" · #{row['seq']}"
        result.append({"id": row["id"], "label": label, "text": row["content"]})
    require(set(excluded) <= {x["id"] for x in result}, "可交接记录已变化，请重新核对")
    return result[::-1], count - len(result) + len(set(excluded))


def check_files(files, agent, *, managed):
    if not files:
        return
    if agent["id"] == "desktop":
        try:
            adapters.desktop.checked_attachments(files, managed)
        except adapters.Refused as error:
            require(False, str(error))
        except (ValueError, OSError):
            require(False, "Desktop 附件需为可核验的 UTF-8 文本文件")
    for f in files:
        suffix = Path(f["name"]).suffix.lower()
        kind = (
            "image"
            if f["mime"].startswith("image/")
            else "text"
            if f["mime"].startswith("text/") and suffix in (".txt", ".md")
            else "file"
        )
        require(
            kind in agent["attachments"],
            f"{agent['name']} 不支持此附件 · {f['name']}，请移除或更换连接",
        )
        if agent["id"] in ("acp", "codex") and kind == "image":
            require(
                f["mime"] in {"image/jpeg", "image/png", "image/webp"}
                or agent["id"] == "acp"
                and f["mime"] == "image/gif",
                f"{agent['name']} 未确认支持此图片格式",
            )
            require(
                f["size"] <= 8 * 1024 * 1024
                and sum(row["size"] for row in files) <= 10 * 1024 * 1024,
                "内联图片单件最多 8 MiB，合计最多 10 MiB",
            )


def plan(c, s, agents):
    b, chat = locate(c, s)
    require(b["enabled"] and b["published"], "请先启用并发布 Bot")
    d = draft(c, s)
    require(d["revision"] == s.revision, "草稿已变更，请重新预览")
    require(not pending(c, s), "还有正在执行或待核验的请求")
    sel = s.selection.model_dump()
    agent = connection(c, agents, sel)
    require(not d["selection"] or sel == d["selection"], "目标已变化，请重新核对")
    if s.retry:
        last = one(
            c,
            f"SELECT * FROM runs WHERE {SCOPE} ORDER BY started DESC LIMIT 1",
            s.scope_key[1:],
        )
        require(
            last["id"] == s.retry
            and last["state"] == "undelivered"
            and not last["accepted"]
            and not c.execute(
                "SELECT 1 FROM events WHERE run_id=? AND kind='attachment'", (s.retry,)
            ).fetchone(),
            "无法安全重试，请先核验原请求",
        )
        original = json.loads(last["preview"])
        require(
            not d["text"] and not d["files"] and not d["quote"],
            "请先保留并清空下一条输入",
        )
        msg = quoted(c, s, last["user_id"])
        d.update(
            text=msg["content"],
            quote=msg["quote"],
            files=original["files"],
            mentions=original["mentions"],
        )
    require(d["text"].strip() or d["files"], "请输入内容或添加附件")
    files = resources.files(c, s.bot_id, [f["id"] for f in d["files"]])
    if chat:
        version, path, parent = (
            chat["version"],
            chat["workspace"],
            chat["workspace_root"],
        )
    else:
        version = b["version"]
        path = resources.workspace(c, s.bot_id, False)
        parent = (
            ""
            if json.loads(b["published"])["workspace"]
            else settings(c)["workspace_root"]
        )
    check_files(files, agent, managed=bool(parent))
    require(
        not c.execute(
            f"SELECT 1 FROM runs WHERE workspace=? AND {BUSY} AND (state IN ('unknown','verifying','checking') OR json_extract(request,'$.permission')!='read' OR ?!='read')",
            (path, sel["permission"]),
        ).fetchone(),
        "目录有写入或待核验请求，请等待释放",
    )
    profile = json.loads(
        one(
            c,
            "SELECT profile FROM versions WHERE bot_id=? AND number=?",
            (s.bot_id, version),
        )[0]
    )
    skills = resources.prepare(c, s.bot_id, path)
    role = role_instructions(profile, version, agent, path, bool(parent), skills)
    fingerprints = {x["name"]: x["sha256"] for x in skills}
    active = current(c, s)
    prev = json.loads(active["preview"]) if active else None
    same = (
        prev
        and sel == prev["selection"]
        and fingerprints == prev["fingerprints"]
        and prev.get("instructions") == role
    )
    resume = bool(
        same
        and active["native"]
        and agent["resume"]
        and not s.rebuild
        and active["state"] == "done"
    )
    sources = []

    def add(label, text):
        sources.append({"label": label, "text": text})

    choices, omitted = [], 0
    if not resume:
        if s.root_id:
            add("讨论串根消息 · 引用资料", quoted(c, s, s.root_id)["content"])
        choices, omitted = history(c, s, s.excluded)
        for item in choices:
            if item["id"] not in s.excluded:
                add("历史摘录 · " + item["label"], item["text"])
    if d["quote"]:
        add("本次引用", quoted(c, s, d["quote"])["content"])
    for bid in d["mentions"]:
        other = one(c, "SELECT name,slug FROM bots WHERE id=?", (bid,))
        add("仅提及，不转发", other["name"] + " @" + other["slug"])
    if d["text"].strip():
        add("当前问题", d["text"])
    prompt = "\n\n".join("[" + x["label"] + "]\n" + x["text"] for x in sources)
    if len(sources) == 1 and d["text"].strip():
        prompt = d["text"]
    require(len(prompt) <= 100000, "本次输入过长，请精简正文或历史摘录")
    preview = {
        "selection": sel,
        "version": version,
        "workspace": path,
        "prompt": prompt,
        "instructions": role,
        "sources": sources,
        "history": choices,
        "excluded": s.excluded,
        "omitted": omitted,
        "files": d["files"],
        "skills": skills,
        "mentions": d["mentions"],
        "fingerprints": fingerprints,
        "switching": bool(active and not resume),
        "resume": resume,
        "previous": prev["selection"] if prev else None,
        "previous_run": active["id"] if active else "",
        "capabilities": agent,
        "root": parent,
    }
    instructions.prepare(c, s.bot_id, preview, phase="preview")
    if s.retry:
        require(
            all(
                preview[k] == original.get(k)
                for k in (
                    "selection",
                    "workspace",
                    "prompt",
                    "instructions",
                    "files",
                    "fingerprints",
                    "previous_run",
                    "capabilities",
                )
            ),
            "原请求条件已变化，请恢复到输入区重新核对",
        )
    preview["expires"] = s.expires if isinstance(s, Submit) else int(time.time()) + 300
    preview["digest"] = digest([s.scope_key, s.revision, s.retry, preview])
    return preview, files, b, d, active


@router.post("/preview")
def preview(s: Proposal):
    agents = adapters.discover()
    with db() as c:
        return plan(c, s, agents)[0]


@router.post("/send/status")
def submission_status(s: Submit):
    """Look up an admission with the exact same key and digest. Never dispatch from this route."""
    with db() as c:
        return receipt(c, s.key, s.model_dump())


@router.post("/send")
def send(s: Submit):
    data = s.model_dump()
    with db() as c:
        prev = receipt(c, s.key, data)
        if prev:
            return prev
    agents = adapters.discover()
    with db(True) as c:
        prev = receipt(c, s.key, data)
        if prev:
            return prev
        p, files, b, d, active = plan(c, s, agents)
        require(
            time.time() < s.expires <= time.time() + 301 and p["digest"] == s.digest,
            "预览已过期或资料有变化，请重新核对",
        )
        require(s.selection.permission == "read" or s.authorized, "请单独确认本次权限")
        title = d["text"].strip().split("\n")[0][:28] or d["files"][0]["name"][:28]
        cid = s.conversation_id or create(c, b, title)
        root_id = s.root_id
        at = time.time()
        c.execute("INSERT OR IGNORE INTO scopes VALUES(?,?,NULL)", (cid, root_id))
        # Verify and synchronise the exact generation before a worker can claim it.
        skills = resources.prepare(c, s.bot_id, p["workspace"], True)
        require(
            {x["name"]: x["sha256"] for x in skills} == p["fingerprints"], "技能已变化"
        )
        rid = identifier()
        native = active["native"] if p["resume"] else ""
        request = p["selection"] | {
            "bot_workspace": p["workspace"],
            "workspace": p["instructions"]["cwd"],
            "instructions": p["instructions"],
            "root": p["root"],
            "prompt": p["prompt"],
            "files": files,
            "key": rid,
            "native": native,
            "previous_key": active["id"] if p["resume"] else "",
        }
        uid, aid, attempt = identifier(), identifier(), 1
        if s.retry:
            old = one(c, "SELECT * FROM runs WHERE id=?", (s.retry,))
            uid, aid, attempt = old["user_id"], old["reply_id"], old["attempt"] + 1
        c.execute(
            """INSERT INTO runs(id,bot_id,conversation_id,root_id,workspace,state,user_id,reply_id,started,attempt,
          request,preview,agent,identity,native) VALUES(?,?,?,?,?,'queued',?,?,?,?,?,?,?,?,?)""",
            (
                rid,
                s.bot_id,
                cid,
                root_id,
                p["workspace"],
                uid,
                aid,
                at,
                attempt,
                encode(request),
                encode(p),
                s.selection.agent,
                s.selection.identity,
                native,
            ),
        )
        if s.retry:
            c.execute("UPDATE messages SET run_id=? WHERE run_id=?", (rid, s.retry))
        else:
            c.executemany(
                """INSERT INTO messages(id,conversation_id,root_id,role,content,created,quote,files,run_id)
              VALUES(?,?,?,?,?,?,?,?,?)""",
                [
                    (
                        uid,
                        cid,
                        root_id,
                        "user",
                        d["text"],
                        at,
                        d["quote"],
                        encode([x["id"] for x in files]),
                        rid,
                    ),
                    (aid, cid, root_id, "assistant", "", at, "", "[]", rid),
                ],
            )
        c.execute(
            f"""UPDATE inputs SET text='',quote='',files='[]',mentions='[]',cursor=0,revision=revision+1,
         selection=? WHERE {COMPOSER} AND revision=?""",
            (encode(p["selection"]), s.bot_id, cid, root_id, s.revision),
        )
        c.execute(
            """UPDATE conversations SET updated=?,title=CASE WHEN title='新会话' AND
         (SELECT count(*) FROM messages WHERE conversation_id=?)=2 THEN ? ELSE title END WHERE id=?""",
            (at, cid, title, cid),
        )
        c.execute(
            "INSERT INTO events(run_id,kind,text,created) VALUES(?,'queued','本机已接单',?)",
            (rid, at),
        )
        result = remember(
            c, s.key, data, s.bot_id, cid, {"id": rid, "conversation_id": cid}
        )
        instructions.prepare(c, s.bot_id, p, phase="admit")
        return result


@router.post("/runs/{rid}/{action}")
def control(rid: str, action: str):
    with db(True) as c:
        r = one(c, "SELECT * FROM runs WHERE id=?", (rid,))
        if action == "stop":
            if r["state"] in ("queued", "running"):
                c.execute("UPDATE runs SET stop=1 WHERE id=?", (rid,))
                c.execute(
                    "INSERT INTO events(run_id,kind,text,created) VALUES(?,'stopping','已请求停止',?)",
                    (rid, time.time()),
                )
        elif action == "verify":
            require(r["state"] == "unknown", "请求当前无需核验")
            c.execute("UPDATE runs SET state='verifying' WHERE id=?", (rid,))
            c.execute(
                "INSERT INTO events(run_id,kind,text,created) VALUES(?,'verifying','已请求核验',?)",
                (rid, time.time()),
            )
        else:
            require(False, "无效操作", 404)
