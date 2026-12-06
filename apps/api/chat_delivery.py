"""Conversation messages, explicit recipients and scoped response invocations."""

import json
from uuid import UUID, uuid5

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from apps.extensions import assets

from . import (
    agent_runtime_bindings,
    agent_sessions,
    bot_studio,
    bot_workspaces,
    capabilities,
    chat_attachments,
    chat_images,
    chat_prompt,
    core,
    db,
    execution_ledger,
)
from .agent_execution import execution
from .profile_schema import profile_for
from .runtime_binding_preflight import ExecutionRequest, select, validate_pinned
from .runtime_contract import AdapterError

MESSAGE_SQL = """SELECT m.*, (to_jsonb(i)-'runtime_snapshot') || jsonb_build_object(
       'agent_session_id',s.id,'native_turn_accepted',s.native_session_id IS NOT NULL AND EXISTS
           (SELECT 1 FROM agent_runtime_events ae WHERE ae.agent_session_id=s.id AND ae.invocation_id=ai.id
            AND ae.event_type='execution_accepted'),
       'outcome_certainty',ai.outcome_certainty,'dispatched',ai.dispatched_at IS NOT NULL,
       'interrupt_supported',s.selection->'declared_capabilities'->'interrupt','usage',ai.usage_json) AS invocation,
 COALESCE((SELECT jsonb_agg(to_jsonb(a)-'content' ORDER BY a.scanned_at,a.id)
           FROM message_attachments a WHERE a.message_id=m.id),'[]'::jsonb) AS attachments,
 t.id AS root_thread_id,
 CASE WHEN t.id IS NOT NULL THEN jsonb_build_object(
   'id', t.id, 'reply_count', stats.reply_count, 'latest_reply', recent.preview,
   'last_activity_at', GREATEST(t.created_at, stats.last_activity_at)
 ) END AS thread_summary
 FROM messages m LEFT JOIN chat_invocations i ON i.reply_message_id=m.id
 LEFT JOIN agent_invocations ai ON ai.id=i.agent_invocation_id
 LEFT JOIN agent_sessions s ON s.id=ai.agent_session_id
 LEFT JOIN chat_threads t ON t.root_message_id=m.id AND t.conversation_id=m.conversation_id
 LEFT JOIN LATERAL (
   SELECT count(*) AS reply_count, max(GREATEST(r.created_at, ri.completed_at)) AS last_activity_at
   FROM messages r LEFT JOIN chat_invocations ri ON ri.reply_message_id=r.id
   WHERE t.id IS NOT NULL AND r.thread_id=t.id
 ) stats ON t.id IS NOT NULL
 LEFT JOIN LATERAL (
   SELECT jsonb_build_object(
     'sender_type', r.sender_type, 'sender_id', r.sender_id,
     'sender_name', CASE r.sender_type WHEN 'owner' THEN '你' WHEN 'system' THEN '系统'
                    ELSE COALESCE(ri.bot_name, b.display_name, 'Bot') END,
     'summary', COALESCE(NULLIF(left(trim(regexp_replace(r.content->>'text', '[[:space:]]+', ' ', 'g')), 140), ''), '图片消息'),
     'created_at', r.created_at
   ) AS preview FROM messages r
   LEFT JOIN chat_invocations ri ON ri.reply_message_id=r.id
   LEFT JOIN bots b ON b.id=r.sender_id AND r.sender_type='bot'
   WHERE t.id IS NOT NULL AND r.thread_id=t.id ORDER BY r.sequence DESC LIMIT 1
 ) recent ON true"""
DENIAL = "当前会话内没有此可提及 Bot"


def create_conversation(conn, body, key):
    bot = core.active_bot(conn, body.bot_id, body.project_id)
    version = bot_studio.current(conn, bot)
    if not version:
        raise HTTPException(409, "Bot 尚未发布 Profile")
    profile = bot_studio.profile_for(version)
    if not profile_allowed(profile, body.project_id):
        raise HTTPException(403, "此会话未获 Bot Profile 授权")
    ident = uuid5(db.OWNER, f"chat:{key}:{body.bot_id}:{body.project_id}")
    return core.new_conversation(
        conn,
        bot,
        version,
        ident=ident,
        title=body.title,
        project=body.project_id,
    )


def conversations(conn):
    return conn.execute(
        """SELECT c.*, s.status AS agent_state, CASE WHEN latest.activity_at IS NULL THEN NULL ELSE COALESCE(NULLIF(left(latest.content->>'text',120),''),latest.attachment_name,'图片消息') END AS latest_message,
                  GREATEST(c.created_at,latest.activity_at) AS last_activity_at
           FROM conversations c
           LEFT JOIN LATERAL (
               SELECT status FROM agent_sessions
               WHERE conversation_id=c.id AND bot_id=c.bot_id AND scope_key='main'
               ORDER BY generation DESC LIMIT 1
           ) s ON true
           LEFT JOIN LATERAL (
               SELECT m.content,GREATEST(m.created_at,i.completed_at) activity_at,
                   (SELECT a.name FROM message_attachments a WHERE a.message_id=m.id ORDER BY a.scanned_at,a.id LIMIT 1) attachment_name
               FROM messages m LEFT JOIN chat_invocations i ON i.reply_message_id=m.id
               WHERE m.conversation_id=c.id AND m.thread_id IS NULL AND m.delivery_status NOT IN ('queued','running')
               ORDER BY GREATEST(m.created_at,i.completed_at) DESC,m.sequence DESC LIMIT 1
           ) latest ON true
           WHERE c.owner_id=%s AND (c.project_id IS NULL OR EXISTS (
               SELECT 1 FROM current_owner_projects p JOIN current_bot_memberships m USING(project_id)
               WHERE p.owner_id=c.owner_id AND m.bot_id=c.bot_id AND p.project_id=c.project_id
           )) ORDER BY last_activity_at DESC,c.id""",
        (db.OWNER,),
    ).fetchall()


def message_view(row):
    value = row["content"]
    blocks = value.get("blocks")
    if blocks is None:
        blocks = [{"type": "text", "text": value["text"]}] if value.get("text") else []
    return {**row, "content_json": blocks, "attachments": row.get("attachments", [])}


def messages(
    conn,
    conversation_id,
    after=0,
    limit=500,
    *,
    thread_id=None,
    main=False,
    before=None,
    latest=False,
):
    filters = " WHERE m.conversation_id=%s AND m.sequence>%s"
    values = [conversation_id, after]
    if before is not None:
        filters += " AND m.sequence<%s"
        values.append(before)
    if thread_id is not None:
        filters += " AND m.thread_id=%s"
        values.append(thread_id)
    elif main:
        filters += " AND m.thread_id IS NULL"
    descending = before is not None or latest
    rows = [
        message_view(row)
        for row in conn.execute(
            MESSAGE_SQL
            + filters
            + (" ORDER BY m.sequence DESC" if descending else " ORDER BY m.sequence")
            + " LIMIT %s",
            (*values, limit),
        )
    ]
    return rows[::-1] if descending else rows


def readable_message(conn, chat, ident):
    row = conn.execute(
        MESSAGE_SQL + " WHERE m.id=%s AND m.conversation_id=%s", (ident, chat["id"])
    ).fetchone()
    if not row:
        raise HTTPException(404, "当前会话没有该消息")
    return message_view(row)


def thread(conn, chat, ident):
    row = conn.execute(
        "SELECT * FROM chat_threads WHERE id=%s AND conversation_id=%s",
        (ident, chat["id"]),
    ).fetchone()
    if not row:
        raise HTTPException(404, "当前会话没有该 Thread")
    return row


def start_thread(conn, chat, msg):
    if msg["thread_id"]:
        return thread(conn, chat, msg["thread_id"])
    existing = conn.execute(
        "SELECT * FROM chat_threads WHERE conversation_id=%s AND root_message_id=%s",
        (chat["id"], msg["id"]),
    ).fetchone()
    if existing:
        return existing
    require_open(chat)
    bot = core.row(conn, "bots", chat["bot_id"])
    if bot["lifecycle"] in ("retired", "archived"):
        raise HTTPException(409, "该会话已只读")
    latest = bot_studio.current(conn, bot)
    policy = profile_for(latest) if latest else None
    if not policy or not profile_allowed(policy, chat["project_id"]):
        raise HTTPException(403, "项目或聊天动作已被 Bot Profile 禁止")
    pinned_id = chat["profile_version_id"]
    parent = (
        policy
        if pinned_id == latest["id"]
        else profile_for(bot_studio.lookup_version(conn, bot, pinned_id))
    )
    if parent.organization_context.session_policy == "per_thread":
        pinned_id = latest["id"]
    created = conn.execute(
        """INSERT INTO chat_threads(conversation_id,root_message_id,profile_version_id)
           VALUES(%s,%s,%s) ON CONFLICT(conversation_id,root_message_id) DO NOTHING RETURNING *""",
        (chat["id"], msg["id"], pinned_id),
    ).fetchone()
    if created:
        db.emit(
            conn,
            "thread.created",
            "conversation",
            chat["id"],
            project=chat["project_id"],
            payload={
                "thread_id": created["id"],
                "root_message_id": msg["id"],
                "sequence": msg["sequence"],
            },
        )
    return (
        created
        or conn.execute(
            "SELECT * FROM chat_threads WHERE conversation_id=%s AND root_message_id=%s",
            (chat["id"], msg["id"]),
        ).fetchone()
    )


def thread_sessions(conn, chat, topic):
    return conn.execute(
        """SELECT s.* FROM agent_sessions s LEFT JOIN current_bot_memberships b USING(bot_id,project_id)
           WHERE s.conversation_id=%s AND s.owner_id=%s AND s.project_id IS NOT DISTINCT FROM %s::text AND s.scope_key=%s
           AND (s.project_id IS NULL OR b.bot_id IS NOT NULL)
           AND NOT EXISTS (SELECT 1 FROM agent_sessions newer WHERE newer.conversation_id=s.conversation_id
             AND newer.bot_id=s.bot_id AND newer.scope_key=s.scope_key AND newer.generation>s.generation)
           ORDER BY (s.closed_at IS NULL) DESC, (s.bot_id=%s) DESC, s.last_activity_at DESC""",
        (
            chat["id"],
            db.OWNER,
            chat["project_id"],
            f"thread:{topic['id']}",
            chat["bot_id"],
        ),
    ).fetchall()


def thread_state(conn, chat, topic, sessions):
    session = sessions[0] if sessions else None
    unavailable = conn.execute(
        """SELECT i.runtime_snapshot->>'runtime_unavailable'='true' AS unavailable
           FROM messages m JOIN chat_invocations i ON i.reply_message_id=m.id
           WHERE m.thread_id=%s ORDER BY m.sequence DESC LIMIT 1""",
        (topic["id"],),
    ).fetchone()
    if session and session["status"] in (
        "unknown_outcome",
        "needs_reset",
        "archived",
        "missing",
        "running",
        "interrupted",
        "runtime_unavailable",
        "provisioning",
    ):
        return session["status"], session
    if chat["status"] == "archived" or (session and session["closed_at"]):
        return "closed", session
    if unavailable and unavailable["unavailable"]:
        return "runtime_unavailable", session
    return ("available" if session else "not_started"), session


def profile_allowed(profile, project):
    return (
        project is None or project in profile.organization_permissions.project_allowlist
    ) and "chat.respond" not in profile.organization_permissions.action_denylist


def session_profile(conn, bot, project, pinned_id, use_published, denial):
    published = bot_studio.current(conn, bot)
    if not published:
        raise HTTPException(403, denial)
    policy = profile_for(published)
    if not profile_allowed(policy, project):
        raise HTTPException(403, denial)
    if published["id"] == pinned_id:
        return published, policy
    pinned = bot_studio.lookup_version(conn, bot, pinned_id)
    profile = profile_for(pinned)
    if not profile_allowed(profile, project):
        raise HTTPException(403, denial)
    return (published, policy) if use_published else (pinned, profile)


def provision_chat_session(conn, chat):
    require_open(chat)
    bot = core.active_bot(conn, chat["bot_id"], chat["project_id"])
    selected, _ = session_profile(
        conn,
        bot,
        chat["project_id"],
        chat["profile_version_id"],
        False,
        "聊天授权已变更",
    )
    row = agent_sessions.create(
        conn,
        ExecutionRequest(
            bot["id"],
            selected["id"],
            "chat",
            chat["project_id"],
            conversation_id=chat["id"],
        ),
        title=chat["title"],
    )
    agent_sessions.require_open(row)
    return row


def reset_request(conn, chat, bot, scope, body):
    previous = agent_sessions.latest(conn, chat["id"], bot["id"], scope)
    if (body.session_id or body.binding_id) and body.session_id != (
        previous["id"] if previous else None
    ):
        raise HTTPException(409, "Agent 会话已变化，请重新读取后选择目标")
    if previous and not previous["closed_at"]:
        agent_sessions.require_closable(conn, previous)
    base = (
        core.row(conn, "chat_threads", UUID(scope.removeprefix("thread:")))
        if scope.startswith("thread:")
        else chat
    )
    version, _ = session_profile(
        conn,
        bot,
        chat["project_id"],
        previous["profile_version_id"] if previous else base["profile_version_id"],
        body.binding_id is None,
        "Bot 的聊天授权已变化",
    )
    return ExecutionRequest(
        bot["id"],
        version["id"],
        "chat",
        chat["project_id"],
        explicit_binding_id=body.binding_id,
        conversation_id=chat["id"],
        pao_session_id=previous["id"] if previous else None,
    )


def reset_agent_context(key, body, *, chat_id=None, thread_id=None):
    scope = f"thread:{thread_id}" if thread_id else "main"
    route = f"reset-thread/{thread_id}" if thread_id else f"reset-agent/{chat_id}"

    def load(conn, *, lock=False):
        ident = (
            core.row(conn, "chat_threads", thread_id)["conversation_id"]
            if thread_id
            else chat_id
        )
        chat = core.conversation(conn, ident, lock=lock)
        require_open(chat)
        bot = core.active_bot(
            conn, body.bot_id if thread_id else chat["bot_id"], chat["project_id"]
        )
        return chat, bot

    selection = None
    if body.binding_id:
        with db.transaction() as conn:
            chat, bot = load(conn)
            replay = conn.execute(
                "SELECT 1 FROM command_receipts WHERE key=%s", (key,)
            ).fetchone()
            request = None if replay else reset_request(conn, chat, bot, scope, body)
        if request:
            selection = select(request)

    with db.command() as conn:
        chat, bot = load(conn, lock=True)
        return db.once(
            conn,
            key,
            route,
            body.model_dump(exclude_none=True),
            lambda: apply_reset(conn, chat, bot, scope, thread_id, body, selection),
        )


def apply_reset(conn, chat, bot, scope, thread_id, body, selection):
    request = reset_request(conn, chat, bot, scope, body)
    if selection:
        validate_pinned(conn, selection, request, new_plan=True)
    row = agent_sessions.create(
        conn, request, title=chat["title"], reset=True, key=scope
    )
    if selection:
        row = agent_sessions.fix_selection(conn, row, selection)
    version_id = request.profile_version_id
    if thread_id and bot["id"] == chat["bot_id"]:
        conn.execute(
            "UPDATE chat_threads SET profile_version_id=%s WHERE id=%s",
            (version_id, thread_id),
        )
    elif not thread_id and version_id != chat["profile_version_id"]:
        conn.execute(
            "UPDATE conversations SET profile_version_id=%s WHERE id=%s",
            (version_id, chat["id"]),
        )
        db.emit(
            conn,
            "conversation.profile.upgraded",
            "conversation",
            chat["id"],
            project=chat["project_id"],
            payload={
                "previous_profile_version_id": chat["profile_version_id"],
                "profile_version_id": version_id,
            },
        )
    return agent_sessions.describe(conn, [row])[0]


def recipient(conn, chat, bot_id, topic=None, *, mention=False, existing_version=None):
    bot = conn.execute("SELECT * FROM bots WHERE id=%s", (bot_id,)).fetchone()
    if not bot:
        raise HTTPException(403 if mention else 404, DENIAL)
    if chat["project_id"] is not None:
        db.authorize_project(conn, chat["project_id"], bot_id)
    if bot["lifecycle"] != "active":
        raise HTTPException(403 if mention else 409, "该 Bot 已暂停或不可接收新消息")
    latest = bot_studio.current(conn, bot)
    if not latest:
        raise HTTPException(409, "Bot 尚未发布 Profile")
    policy = profile_for(latest)
    if not profile_allowed(policy, chat["project_id"]):
        raise HTTPException(403, "项目或聊天动作已被 Bot Profile 禁止")
    key = f"thread:{topic['id']}" if topic else "main"
    bound = agent_sessions.latest(conn, chat["id"], bot_id, key)
    if existing_version:
        pinned = existing_version
    elif bound:
        pinned = bound["profile_version_id"]
    elif bot_id == chat["bot_id"]:
        pinned = (topic or chat)["profile_version_id"]
    else:
        previous = conn.execute(
            """SELECT i.profile_version_id FROM chat_invocations i JOIN messages m ON m.id=i.user_message_id
               WHERE i.conversation_id=%s AND i.bot_id=%s AND m.thread_id IS NOT DISTINCT FROM %s::uuid
               ORDER BY m.sequence LIMIT 1""",
            (chat["id"], bot_id, topic["id"] if topic else None),
        ).fetchone()
        pinned = previous["profile_version_id"] if previous else latest["id"]
    if pinned == latest["id"]:
        version, profile = latest, policy
    else:
        version = bot_studio.lookup_version(conn, bot, pinned)
        profile = profile_for(version)
        if not profile_allowed(profile, chat["project_id"]):
            raise HTTPException(403, "项目不在当前会话的固定版本授权范围")
    may_execute = (
        profile.organization_context.response_mode != "deterministic_service"
        or chat["project_id"] is None
    )
    preferences = agent_runtime_bindings.preferences(conn, bot_id, "chat")
    has_runtime = may_execute and bool(
        (bound and bound["selection"]) or preferences.default_binding_id
    )
    return bot, version, profile, has_runtime


def picker(conn, chat, topic=None):
    result = []
    for row in conn.execute(
        """SELECT b.id FROM bots b WHERE b.lifecycle='active' AND (%s::text IS NULL OR EXISTS(
           SELECT 1 FROM current_bot_memberships m WHERE m.bot_id=b.id AND m.project_id=%s))
           ORDER BY b.display_name,b.id""",
        (chat["project_id"], chat["project_id"]),
    ):
        try:
            bot, _, profile, routes = recipient(
                conn, chat, row["id"], topic, mention=True
            )
        except HTTPException:
            continue
        available = routes
        if available or profile.organization_context.response_mode != "model_runtime":
            result.append(
                {
                    "id": bot["id"],
                    "slug": bot["slug"],
                    "display_name": bot["display_name"],
                    "model_available": available,
                    "vision": False,
                }
            )
    return result


def insert_message(
    conn,
    chat,
    sequence,
    sender_type,
    sender_id,
    content,
    *,
    reply=None,
    topic=None,
    client_message_id=None,
    status="completed",
):
    return conn.execute(
        """INSERT INTO messages(conversation_id,sequence,sender_type,sender_id,message_type,content,
                 reply_to_message_id,thread_id,client_message_id,delivery_status)
           VALUES(%s,%s,%s,%s,'text',%s,%s,%s,%s,%s) RETURNING *""",
        (
            chat["id"],
            sequence,
            sender_type,
            sender_id,
            Jsonb(content),
            reply,
            topic,
            client_message_id,
            status,
        ),
    ).fetchone()


def event(conn, chat, message, kind="message.created", invocation=None):
    topic_id = message["thread_id"]
    root = (
        conn.execute(
            """SELECT t.root_message_id, m.sequence AS root_sequence
               FROM chat_threads t JOIN messages m ON m.id=t.root_message_id
               WHERE t.id=%s AND t.conversation_id=%s""",
            (topic_id, chat["id"]),
        ).fetchone()
        if topic_id
        else None
    )
    db.emit(
        conn,
        kind,
        "conversation",
        chat["id"],
        project=chat["project_id"],
        actor=message["sender_type"],
        payload={
            "message_id": message["id"],
            "sequence": message["sequence"],
            "thread_id": topic_id,
            **(root or {}),
            "sender_type": message["sender_type"],
            "sender_id": message["sender_id"],
            "invocation_id": invocation,
            "status": message["delivery_status"],
        },
    )


def response(conn, chat, user, target, *, attempt, previous):
    bot, version, profile, routes = target
    mode = profile.organization_context.response_mode
    text = user["content"]["text"]
    if user["content"].get("skill_outcome") == "failed":
        message = "输入未通过 Skill 版本的字段校验，请修正后重新使用。"
        return {"text": message, "source": "skill"}, {}, "failed", message
    try:
        result, invocation_id = (
            (None, None)
            if user["content"].get("skill_receipt_id")
            else capabilities.chat_dispatch(
                conn, chat, user, bot["id"], profile, attempt=attempt, previous=previous
            )
        )
    except HTTPException as error:
        message = (
            error.detail if isinstance(error.detail, str) else "请核对能力所需输入。"
        )
        return (
            {"text": message, "source": "capability", "capability_status": "blocked"},
            {},
            "failed",
            message,
        )
    if result and result.status != "not_applicable":
        status = "failed" if result.status in ("blocked", "failed") else "completed"
        return (
            {
                "text": result.text,
                "source": "capability",
                "capability_status": result.status,
                "options": result.data.get("options"),
            },
            {"capability_invocation_id": str(invocation_id)} if invocation_id else {},
            status,
            result.text if status == "failed" else None,
        )
    if not text and not user.get("attachments"):
        return (
            {
                "text": "图片已保存。当前运行实例只支持文本输入。",
                "source": "system",
            },
            {"strategy": mode},
            "completed",
            None,
        )
    if routes:
        scope_key = f"thread:{user['thread_id']}" if user["thread_id"] else "main"
        try:
            row = agent_sessions.create(
                conn,
                ExecutionRequest(
                    bot["id"],
                    version["id"],
                    "chat",
                    chat["project_id"],
                    conversation_id=chat["id"],
                ),
                key=scope_key,
                title=chat["title"],
                boundary=user["sequence"],
            )
            agent_sessions.require_open(row)
        except AdapterError as error:
            return (
                {"text": error.error.message, "source": "system"},
                {"agent_error": error.code},
                "failed",
                error.error.message,
            )
        return (
            {
                "text": "等待 Agent…",
                "source": "local_model",
                "runtime": "agent",
                "generation_state": "queued",
                "profile_version_id": str(version["id"]),
                "report_progress": profile.behavior_norms.policy.report_progress,
            },
            {"runtime_adapter_id": "pao-agent", "agent_session_id": str(row["id"])},
            "queued",
            None,
        )
    return (
        {
            "text": "消息已保存。请为此成员配置可用的 Agent 运行绑定。",
            "source": "system",
        },
        {"configuration_required": True},
        "failed",
        "缺少 Agent 运行绑定",
    )


def invoke(conn, chat, user, target, *, sequence=None, prior=None):
    from .chat_worker import enqueue

    bot, version, profile, _ = target
    result, route, status, error = response(
        conn,
        chat,
        user,
        target,
        attempt=(prior["attempt"] + 1 if prior else 1),
        previous=prior["capability_invocation_id"] if prior else None,
    )
    capability_invocation = route.get("capability_invocation_id")
    if prior:
        if prior["runtime_snapshot"].get("project_context_used"):
            route["project_context_used"] = True
        reply = conn.execute(
            "UPDATE messages SET content=%s,delivery_status=%s WHERE id=%s RETURNING *",
            (Jsonb(result), status, prior["reply_message_id"]),
        ).fetchone()
        invocation = conn.execute(
            """UPDATE chat_invocations SET status=%s,runtime_snapshot=%s,failure_reason=%s,
                completed_at=CASE WHEN %s='queued' THEN NULL ELSE now() END,attempt=attempt+1,
                capability_invocation_id=COALESCE(%s,capability_invocation_id) WHERE id=%s RETURNING *""",
            (status, Jsonb(route), error, status, capability_invocation, prior["id"]),
        ).fetchone()
    else:
        reply = insert_message(
            conn,
            chat,
            sequence,
            "bot",
            bot["id"],
            result,
            reply=user["id"],
            topic=user["thread_id"],
            status=status,
        )
        invocation = conn.execute(
            """INSERT INTO chat_invocations(conversation_id,bot_id,profile_version_id,user_message_id,reply_message_id,
               status,runtime_snapshot,bot_name,failure_reason,capability_invocation_id,completed_at)
               VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,CASE WHEN %s='queued' THEN NULL ELSE now() END) RETURNING *""",
            (
                chat["id"],
                bot["id"],
                version["id"],
                user["id"],
                reply["id"],
                status,
                Jsonb(route),
                profile.role_card.display_label or profile.identity.display_name,
                error,
                capability_invocation,
                status,
            ),
        ).fetchone()
    if status == "queued":
        row = agent_sessions.session(conn, route["agent_session_id"])
        required = ("file_input",) if user.get("attachments") else ()
        request = ExecutionRequest(
            row["bot_id"],
            row["profile_version_id"],
            "chat",
            row["project_id"],
            conversation_id=row["conversation_id"],
            pao_session_id=row["id"],
            required_capabilities=required,
        )
        item = execution.submit(
            conn, row, request, attempt=invocation["attempt"], chat=invocation
        )
        invocation["agent_invocation_id"] = item["id"]
        enqueue(conn, invocation)
    event(
        conn,
        chat,
        reply,
        "message.updated" if prior else "message.created",
        invocation["id"],
    )
    return message_view({**reply, "invocation": invocation})


def require_open(chat):
    if chat["status"] != "open":
        raise HTTPException(409, "该会话已归档，请新建会话")


def send(conn, chat, data):
    require_open(chat)
    main = core.row(conn, "bots", chat["bot_id"])
    if main["lifecycle"] in ("retired", "archived"):
        raise HTTPException(409, "已归档或退役成员的会话只读")
    if data.text and data.content_json:
        raise HTTPException(422, "发送 text 或 content_json 其中一项")
    blocks = (
        [b.model_dump(mode="json") for b in data.content_json]
        if data.content_json
        else ([{"type": "text", "text": data.text}] if data.text else [])
    )
    text = "\n".join(b["text"] for b in blocks if b["type"] == "text")
    images = [b for b in blocks if b["type"] == "image"]
    chat_attachments.validate(data.attachments, len(images))
    mentions = [b for b in blocks if b["type"] == "mention"]
    if len(text) > 12000 or len(images) > 10 or len(mentions) > 3:
        raise HTTPException(422, "每条消息支持 12000 字、10 张图片、3 个提及")
    if (
        not text
        and not images
        and not data.attachments
        and not data.attachment_refs
        and not data.capability
    ) or len({b["attachment_id"] for b in images}) != len(images):
        raise HTTPException(422, "请输入文字或添加附件，图片不能重复")
    if len({b["bot_id"] for b in mentions}) != len(mentions):
        raise HTTPException(422, "同一 Bot 只能提及一次")
    topic = thread(conn, chat, data.thread_id) if data.thread_id else None
    reply_id = data.reply_to_message_id
    if reply_id:
        readable_message(conn, chat, reply_id)
    for block in mentions:
        # A structured chip may omit offsets. When supplied, offsets describe a valid span in text.
        start, end = block["start"], block["end"]
        if (start is None) != (end is None) or (
            start is not None and not 0 <= start < end <= len(text)
        ):
            raise HTTPException(422, "提及位置超出消息文本")
    recipients = [UUID(b["bot_id"]) for b in mentions] or [chat["bot_id"]]
    targets = [
        recipient(conn, chat, b, topic, mention=bool(mentions)) for b in recipients
    ]
    if data.capability and (
        len(recipients) != 1 or images or data.attachments or data.attachment_refs
    ):
        raise HTTPException(422, "显式能力调用需要一个接收者和结构化输入")
    skill = None
    if data.skill:
        if (
            not text
            or data.capability
            or len(recipients) != 1
            or images
            or data.attachments
            or data.attachment_refs
        ):
            raise HTTPException(422, "使用 Skill 需要一位接收 Bot、文本消息和字段值")
        if len(json.dumps(data.skill.input, ensure_ascii=False)) > 4000:
            raise HTTPException(422, "聊天 Skill 的字段值超过 4000 字符")
        if not targets[0][3]:
            raise HTTPException(409, "请先给接收 Bot 配置可用的聊天 Agent")
        scope = f"thread:{data.thread_id}" if data.thread_id else "main"
        session = agent_sessions.latest(conn, chat["id"], recipients[0], scope)
        skill = assets.require_chat_skill(
            conn, data.skill.adoption_id, recipients[0], chat["project_id"], session
        )
    attachment_inputs = [
        *data.attachments,
        *chat_attachments.resolve_refs(
            conn, chat, data.thread_id, recipients, data.attachment_refs
        ),
    ]
    chat_attachments.validate(attachment_inputs, len(images))
    if attachment_inputs:
        for _, _, profile, routes in targets:
            if not routes:
                raise HTTPException(422, "当前接收 Bot 没有可读取文本附件的模型连接")
            chat_prompt.native_session_prompt(
                profile,
                text,
                project=chat["project_id"],
                include_project=True,
                attachments=[item.model_dump() for item in data.attachments],
            )
    for bot_id in sorted(
        target[0]["id"]
        for target in targets
        if target[3] and (text or data.attachments)
    ):
        bot_workspaces.lock(conn, bot_id)
    for mention, (bot, *_rest) in zip(mentions, targets):
        mention["display_name"] = bot["display_name"]
    if (
        images
        and not data.allow_unread_images
        and any(
            routes or profile.organization_context.response_mode != "model_runtime"
            for _, _, profile, routes in targets
        )
    ):
        raise HTTPException(
            422, "部分接收 Bot 无法理解图片。请更换接收者或明确选择仅保存图片"
        )
    seq = conn.execute(
        "SELECT COALESCE(max(sequence),0)+1 AS seq FROM messages WHERE conversation_id=%s",
        (chat["id"],),
    ).fetchone()["seq"]
    user = insert_message(
        conn,
        chat,
        seq,
        "owner",
        db.OWNER,
        {
            "text": text,
            "blocks": blocks,
            **(
                {"capability": data.capability.model_dump(mode="json")}
                if data.capability
                else {}
            ),
            **(
                {
                    "attachment_sources": [
                        r.model_dump(mode="json") for r in data.attachment_refs
                    ]
                }
                if data.attachment_refs
                else {}
            ),
        },
        reply=reply_id,
        topic=data.thread_id,
        client_message_id=data.client_message_id,
        status="sent",
    )
    chat_images.bind(conn, chat, user["id"], images)
    user["attachments"] = chat_attachments.insert(conn, user["id"], attachment_inputs)
    if skill is not None:
        receipt = assets.record_use(
            conn, data.skill.adoption_id, skill, data.skill.input, message_id=user["id"]
        )
        user["content"].update(
            skill_receipt_id=str(receipt["id"]), skill_outcome=receipt["outcome"]
        )
        conn.execute(
            "UPDATE messages SET content=%s WHERE id=%s",
            (Jsonb(user["content"]), user["id"]),
        )
    event(conn, chat, user)
    replies = [
        invoke(conn, chat, user, target, sequence=seq + offset)
        for offset, target in enumerate(targets, 1)
    ]
    if not topic:
        conn.execute(
            "UPDATE conversations SET updated_at=now() WHERE id=%s", (chat["id"],)
        )
    return {
        **message_view(user),
        "assistant_message_ids": [r["id"] for r in replies],
        "invocation_ids": [r["invocation"]["id"] for r in replies],
    }


def retry(conn, chat, invocation_id):
    require_open(chat)
    prior = conn.execute(
        "SELECT * FROM chat_invocations WHERE id=%s AND conversation_id=%s FOR UPDATE",
        (invocation_id, chat["id"]),
    ).fetchone()
    if not prior:
        raise HTTPException(404, "本会话没有该调用")
    if prior["status"] not in ("failed", "cancelled"):
        raise HTTPException(409, "只有失败或停止的调用可重试")
    if prior["runtime_snapshot"].get("outcome_uncertain"):
        raise HTTPException(409, "原生结果待核验，禁止重放")
    item = None
    if prior["agent_invocation_id"]:
        item = execution_ledger.get(conn, prior["agent_invocation_id"])
        if item["outcome_certainty"] == "unknown":
            raise HTTPException(409, "原生结果待核验，禁止重放")
    user = readable_message(conn, chat, prior["user_message_id"])
    topic = thread(conn, chat, user["thread_id"]) if user["thread_id"] else None
    scope = f"thread:{user['thread_id']}" if topic else "main"
    session = agent_sessions.latest(conn, chat["id"], prior["bot_id"], scope)
    if session and (
        user["sequence"] < session["context_start_sequence"]
        or (item and item["agent_session_id"] != session["id"])
    ):
        raise HTTPException(409, "本轮属于旧会话，如需继续请发送新消息")
    target = recipient(
        conn, chat, prior["bot_id"], topic, existing_version=prior["profile_version_id"]
    )
    if target[3]:
        bot_workspaces.lock(conn, prior["bot_id"])
    return invoke(conn, chat, user, target, prior=prior)
