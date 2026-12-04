"""PostgreSQL ledger of native sessions, immutable launch snapshots and fenced invocations."""

import hashlib
import os
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4, uuid5

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from psycopg.types.json import Jsonb
from pydantic import AliasChoices, AliasPath, BaseModel, Field

from apps.extensions.assets import pins, read_memories

from . import bot_studio, core, db, dsh_agent, profile_instructions
from . import managed_workspaces as work
from . import workspace_domain as domain
from .agent_adapter import desktop
from .runtime_budget import daily_limit_reached

MAX_BOT_RUNNING = 4
MAX_OWNER_RUNNING = 12
LEASE_SECONDS = 45


class SessionView(BaseModel):
    id: UUID
    bot_id: UUID
    project_id: str | None
    kind: str
    scope_key: str = "main"
    conversation_id: UUID | None
    task_run_id: UUID | None
    runtime_adapter: str
    runtime_session_ref: str
    owner_id: UUID
    workspace_binding_id: UUID
    profile_version_id: UUID
    runtime_binding_version_id: UUID
    model_profile_id: str
    context_snapshot_id: UUID
    context_snapshot: dict[str, Any]
    permission_snapshot: dict[str, Any]
    effective_permission: dsh_agent.PermissionMode | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "effective_permission",
            AliasPath("runtime_config", "effective_permission"),
            AliasPath("permission_snapshot", "permission"),
        ),
    )
    pending_permission: dsh_agent.PermissionMode | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "pending_permission", AliasPath("runtime_config", "permission_target")
        ),
    )
    permission_sync_error: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "permission_sync_error",
            AliasPath("runtime_config", "permission_sync_error"),
        ),
    )
    status: str = Field(
        description="原生会话状态包含 ready、running、archived、missing、interrupted、"
        "runtime_unavailable、unknown_outcome 和 provisioning。历史状态兼容读取。"
    )
    last_sequence: int
    created_at: datetime
    last_activity_at: datetime
    resume_supported: bool
    last_resume_verified_at: datetime | None
    failure_summary: str | None


class InvocationView(BaseModel):
    id: UUID
    agent_session_id: UUID
    assistant_message_id: UUID | None
    status: str
    attempt: int
    outcome_certainty: str
    failure_code: str | None
    usage_json: dict[str, Any]
    last_event_sequence: int


class EventView(BaseModel):
    sequence: int
    event_type: str
    summary: dict[str, Any]
    created_at: datetime


def session(conn, ident, *, lock=False):
    row = conn.execute(
        "SELECT * FROM agent_sessions WHERE id=%s AND owner_id=%s"
        + (" FOR UPDATE" if lock else ""),
        (ident, db.OWNER),
    ).fetchone()
    if not row:
        raise HTTPException(404, "未找到 Agent 会话")
    if row["project_id"] is not None:
        db.authorize_project(conn, row["project_id"], row["bot_id"])
    if row["conversation_id"]:
        core.conversation(conn, row["conversation_id"])
    return row


def list_sessions(conn, bot_id, kind=None, status=None):
    core.row(conn, "bots", bot_id)
    return conn.execute(
        """SELECT s.* FROM agent_sessions s LEFT JOIN current_owner_projects o USING (owner_id,project_id)
        LEFT JOIN current_bot_memberships b USING(bot_id,project_id) WHERE s.owner_id=%s AND s.bot_id=%s
        AND (s.project_id IS NULL OR (o.owner_id IS NOT NULL AND b.bot_id IS NOT NULL))
        AND (%s::text IS NULL OR s.kind=%s) AND (%s::text IS NULL OR s.status=%s)
        AND (s.conversation_id IS NULL OR EXISTS(SELECT 1 FROM conversations c LEFT JOIN current_bot_memberships m
             ON m.bot_id=c.bot_id AND m.project_id=c.project_id WHERE c.id=s.conversation_id
             AND (c.project_id IS NULL OR m.bot_id IS NOT NULL)))
        ORDER BY s.last_activity_at DESC LIMIT 200""",
        (db.OWNER, bot_id, kind, kind, status, status),
    ).fetchall()


def event(conn, ident, kind, invocation=None, **summary):
    row = conn.execute(
        """UPDATE agent_sessions SET last_sequence=last_sequence+1,last_activity_at=now()
                           WHERE id=%s RETURNING *""",
        (ident,),
    ).fetchone()
    seq = row["last_sequence"]
    conn.execute(
        """INSERT INTO agent_runtime_events(agent_session_id,sequence,invocation_id,event_type,summary)
                    VALUES(%s,%s,%s,%s,%s)""",
        (ident, seq, invocation, kind, Jsonb(jsonable_encoder(summary))),
    )
    if invocation:
        conn.execute(
            "UPDATE agent_invocations SET last_event_sequence=%s WHERE id=%s",
            (seq, invocation),
        )
    aggregate = "conversation" if row["conversation_id"] else "task_run"
    thread_scope = (
        row["scope_key"].removeprefix("thread:")
        if row["scope_key"].startswith("thread:")
        else None
    )
    db.emit(
        conn,
        "agent." + kind,
        aggregate,
        row["conversation_id"] or row["task_run_id"],
        project=row["project_id"],
        actor="worker",
        payload={
            "agent_session_id": ident,
            "invocation_id": invocation,
            "sequence": seq,
            **({"thread_id": thread_scope} if thread_scope else {}),
            **summary,
        },
    )


def permission_snapshot(permission):
    return {"preset": dsh_agent.PRESET, "permission": permission, "allowed_tools": []}


def bind(conn, workspace, selection, permission):
    bot = workspace["bot_id"]
    snapshot = permission_snapshot(permission)
    previous = conn.execute(
        "SELECT * FROM bot_runtime_bindings WHERE bot_id=%s AND enabled FOR UPDATE",
        (bot,),
    ).fetchone()
    if (
        previous
        and previous["selection"] == selection
        and previous["permission_snapshot"].get("permission") == permission
        and previous["workspace_binding_id"] == workspace["id"]
    ):
        return previous["id"]
    if previous:
        conn.execute(
            "UPDATE bot_runtime_bindings SET enabled=false WHERE id=%s",
            (previous["id"],),
        )
    return conn.execute(
        """INSERT INTO bot_runtime_bindings(bot_id,version_number,workspace_binding_id,runtime_adapter,
                selection,permission_snapshot,created_by,change_reason) VALUES(%s,%s,%s,'dsh-desktop',%s,%s,%s,'创建固定模型与权限绑定') RETURNING id""",
        (
            bot,
            previous["version_number"] + 1 if previous else 1,
            workspace["id"],
            Jsonb(selection),
            Jsonb(snapshot),
            db.OWNER,
        ),
    ).fetchone()["id"]


def current(conn, chat_id, bot_id, key="main"):
    return conn.execute(
        """SELECT * FROM agent_sessions WHERE conversation_id=%s AND bot_id=%s AND scope_key=%s
                        AND closed_at IS NULL""",
        (chat_id, bot_id, key),
    ).fetchone()


def latest_external(conn, chat_id, bot_id, key="main"):
    row = conn.execute(
        """SELECT * FROM agent_sessions WHERE conversation_id=%s AND bot_id=%s AND scope_key=%s
           ORDER BY created_at DESC,id DESC LIMIT 1""",
        (chat_id, bot_id, key),
    ).fetchone()
    return row if row and row["status"] in dsh_agent.SESSION_UNAVAILABLE else None


def allocate(
    conn,
    *,
    bot,
    project,
    version,
    config,
    title,
    chat_id=None,
    run_id=None,
    key="main",
    context=None,
    context_id=None,
    runtime_binding_id=None,
    workspace_binding=None,
    archive=False,
    context_start_sequence=None,
):
    kind, parent = ("chat", chat_id) if chat_id else ("task", run_id)
    if bool(chat_id) == bool(run_id):
        raise ValueError("Session requires one primary binding")
    domain.lock(conn, bot["id"])
    if bot["lifecycle"] != "active":
        raise HTTPException(409, "成员未启用")
    prior = current(conn, chat_id, bot["id"], key) if chat_id else None
    if prior:
        return prior
    selection = config["selection"]
    permission = config.get("permission", dsh_agent.PERMISSION)
    dsh_agent.require_permission_mode(permission)
    if run_id:
        ident = run_id
    else:
        epoch = conn.execute(
            "SELECT count(*) AS count FROM agent_sessions WHERE conversation_id=%s AND bot_id=%s AND scope_key=%s",
            (chat_id, bot["id"], key),
        ).fetchone()["count"]
        ident = uuid5(chat_id, f"{bot['id']}:{key}:{epoch}")
    workspace, path = work.execution_directory(
        conn,
        bot["id"],
        project,
        kind,
        parent,
        ident if chat_id else None,
        binding=workspace_binding,
    )
    instructions = profile_instructions.write_file(
        path, profile_instructions.published(bot, version)
    )
    bound = runtime_binding_id or bind(conn, workspace, selection, permission)
    config = {
        **config,
        "model": selection["model"],
        "session_id": f"session-pao-{ident}",
        "workspace_path": path,
        "workspace_id": None,
        "title": title,
        "project_id": project,
        "permission": permission,
        "follow_default": False,
        "follow_default_reasoning": False,
        "archive_after_run": archive,
        "managed": True,
        profile_instructions.SNAPSHOT_KEY: instructions,
        "binding_generation": workspace["generation"],
        "timeout": min(int(config.get("timeout", 120)), 120),
    }
    snapshot = context
    if snapshot is None and project is None:
        snapshot = {
            key: [] for key in ("knowledge_refs", "skill_version_ids", "memory_refs")
        }
    if snapshot is None:
        snapshot = pins(conn, bot["id"], project)
        policy = bot_studio.profile_for(version).memory_policy
        snapshot["memory_refs"] = (
            [
                str(m["id"])
                for m in read_memories(
                    conn, bot["id"], project, "", limit=policy.retrieval_top_k
                )
                if not policy.allowed_types or m["memory_type"] in policy.allowed_types
            ]
            if policy.enabled and policy.read_scope_refs
            else []
        )
    result = conn.execute(
        """INSERT INTO agent_sessions(id,owner_id,bot_id,project_id,kind,scope_key,conversation_id,task_run_id,
           runtime_adapter,runtime_session_ref,workspace_binding_id,working_directory,profile_version_id,runtime_binding_version_id,
           model_profile_id,permission_snapshot,context_snapshot,context_snapshot_id,runtime_config,status)
           VALUES(%s,%s,%s,%s,%s,%s,%s,%s,'dsh-desktop',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'provisioning') RETURNING *""",
        (
            ident,
            db.OWNER,
            bot["id"],
            project,
            kind,
            key,
            chat_id,
            run_id,
            config["session_id"],
            workspace["id"],
            path,
            version["id"],
            bound,
            selection["model"],
            Jsonb(permission_snapshot(permission)),
            Jsonb(snapshot),
            context_id or uuid4(),
            Jsonb(config),
        ),
    ).fetchone()
    previous = (
        conn.execute(
            """SELECT id,status,failure_code FROM agent_sessions WHERE conversation_id=%s
        AND bot_id=%s AND scope_key=%s AND id<>%s ORDER BY created_at DESC LIMIT 1""",
            (chat_id, bot["id"], key, ident),
        ).fetchone()
        if chat_id
        else None
    )
    if chat_id and context_start_sequence is None:
        context_start_sequence = conn.execute(
            "SELECT coalesce(max(sequence),0)+1 n FROM messages WHERE conversation_id=%s",
            (chat_id,),
        ).fetchone()["n"]
    event(
        conn,
        ident,
        "session.created",
        context_start_sequence=context_start_sequence,
        profile_version_id=version["id"],
        profile_version_number=version["version_number"],
        previous_session_id=previous["id"] if previous else None,
        reason=(previous["failure_code"] or previous["status"])
        if previous
        else "initial",
    )
    return result


def launch_config(row):
    config = row["runtime_config"]
    permission = row["permission_snapshot"].get("permission")
    if (
        permission not in dsh_agent.PERMISSION_MODES
        or row["permission_snapshot"].get("preset") != dsh_agent.PRESET
        or config.get("permission") != permission
        or config.get("workspace_path") != row["working_directory"]
        or config.get("session_id") != row["runtime_session_ref"]
        or config.get("workspace_id") != row["native_workspace_id"]
    ):
        raise dsh_agent.DSHErr(
            "会话的目录或权限快照不匹配，请显式重置上下文",
            code="scope-changed",
            status=409,
        )
    effective = config.get("effective_permission", permission)
    dsh_agent.require_permission_mode(effective)
    return {**config, "permission": effective}


def published_chat_permission(conn, row, version=None):
    if version is None:
        bot = core.row(conn, "bots", row["bot_id"])
        version = bot_studio.current(conn, bot)
    permission = (version["profile"].get("model") or {}).get(
        "dsh_permission"
    ) or dsh_agent.PERMISSION
    if permission == dsh_agent.DANGER_PERMISSION:
        approved = conn.execute(
            """SELECT 1 FROM event_outbox WHERE event_type='bot.profile.updated'
               AND aggregate_id=%s AND actor='owner' AND payload @> %s LIMIT 1""",
            (
                row["bot_id"],
                Jsonb(
                    {
                        "profile_version_id": str(version["id"]),
                        "confirm_danger_full_access": True,
                    }
                ),
            ),
        ).fetchone()
        if not approved:
            return launch_config(row)["permission"]
    dsh_agent.require_permission_mode(permission)
    return permission


def chat_permission_pending(conn, row):
    return row["kind"] == "chat" and (
        row["runtime_config"].get("permission_target") is not None
        or launch_config(row)["permission"] != published_chat_permission(conn, row)
    )


def sync_chat_permission(conn):
    row = conn.execute(
        """SELECT s.*, v.id AS current_version_id, v.profile AS current_profile
           FROM agent_sessions s JOIN conversations c ON c.id=s.conversation_id
           JOIN bots b ON b.id=s.bot_id
           JOIN effective_profile_versions v ON v.id=b.current_profile_version_id
           LEFT JOIN current_owner_projects o ON o.owner_id=s.owner_id AND o.project_id=s.project_id
           LEFT JOIN current_bot_memberships m ON m.bot_id=s.bot_id AND m.project_id=s.project_id
           LEFT JOIN current_bot_memberships cm ON cm.bot_id=c.bot_id AND cm.project_id=s.project_id
           WHERE s.owner_id=%s AND s.kind='chat' AND s.closed_at IS NULL AND c.status='open'
           AND b.lifecycle='active' AND s.native_workspace_id IS NOT NULL AND s.lease_id IS NULL
           AND s.status IN ('ready','failed','interrupted')
           AND (s.project_id IS NULL OR (o.owner_id IS NOT NULL AND m.bot_id IS NOT NULL AND cm.bot_id IS NOT NULL
             AND (v.profile#>'{permissions,project_allowlist}') ? s.project_id))
           AND NOT coalesce((v.profile#>'{permissions,action_denylist}') ? 'chat.respond', false)
           AND coalesce((s.runtime_config->>'permission_retry_at')::double precision, 0) <= extract(epoch FROM now())
           AND (s.runtime_config ? 'permission_target' OR (
               coalesce(s.runtime_config->>'effective_permission', s.runtime_config->>'permission')
                   <> coalesce(v.profile#>>'{model,dsh_permission}', 'read-only')
               AND (v.profile#>>'{model,dsh_permission}' IS DISTINCT FROM 'danger-full-access'
                    OR EXISTS (SELECT 1 FROM event_outbox e WHERE e.event_type='bot.profile.updated'
                      AND e.aggregate_id=b.id AND e.actor='owner'
                      AND e.payload @> jsonb_build_object('profile_version_id',v.id,'confirm_danger_full_access',true)))
           )) ORDER BY (SELECT min(j.created_at) FROM agent_invocations a
                 JOIN text_jobs j ON j.message_id=a.assistant_message_id
                 WHERE a.agent_session_id=s.id AND a.status='queued' AND j.status='queued') NULLS LAST,
               s.last_activity_at,s.id LIMIT 1 FOR UPDATE OF s SKIP LOCKED""",
        (db.OWNER,),
    ).fetchone()
    if not row:
        return False
    config = row["runtime_config"]
    pending = config.get("permission_target")
    try:
        launch = launch_config(row)
        desired = published_chat_permission(
            conn,
            row,
            {"id": row["current_version_id"], "profile": row["current_profile"]},
        )
        if pending != desired:
            if pending:
                observed = dsh_agent.verify_scope(
                    launch["session_id"], launch["workspace_path"]
                )
                if observed not in (launch["permission"], pending):
                    raise dsh_agent.DSHErr(
                        "原 Agent 会话权限已变化，请重置上下文", code="scope-changed"
                    )
                config["effective_permission"] = observed
            # Commit intent before touching DSH so a retry can identify an applied target.
            config["permission_target"] = desired
        else:
            verified = desktop.set_permission(launch, desired)
            config["effective_permission"] = verified
            config.pop("permission_target")
            conn.execute(
                """UPDATE chat_invocations i SET runtime_snapshot=jsonb_set(
                       i.runtime_snapshot,'{permission}',to_jsonb(%s::text))
                   FROM agent_invocations a WHERE a.id=i.agent_invocation_id
                   AND a.agent_session_id=%s AND a.status='queued' AND i.status='queued'""",
                (verified, row["id"]),
            )
            event(
                conn,
                row["id"],
                "session.permission_changed",
                permission=verified,
                profile_version_id=str(row["current_version_id"]),
            )
        config.pop("permission_sync_error", None)
        config.pop("permission_retry_at", None)
    except dsh_agent.DSHErr as error:
        config["permission_sync_error"] = error.detail
        config["permission_retry_at"] = datetime.now().timestamp() + 10
    conn.execute(
        "UPDATE agent_sessions SET runtime_config=%s WHERE id=%s",
        (Jsonb(config), row["id"]),
    )
    return True


def ensure_instructions(conn, row):
    config = row["runtime_config"]
    key = profile_instructions.SNAPSHOT_KEY
    path = row["working_directory"]
    if key in config:
        profile_instructions.verify_file(path, config[key])
        return
    bot = core.row(conn, "bots", row["bot_id"])
    version = bot_studio.lookup_version(conn, bot, row["profile_version_id"])
    digest = profile_instructions.write_file(
        path, profile_instructions.published(bot, version)
    )
    row["runtime_config"] = conn.execute(
        """UPDATE agent_sessions SET runtime_config=runtime_config||%s
           WHERE id=%s RETURNING runtime_config""",
        (Jsonb({key: digest}), row["id"]),
    ).fetchone()["runtime_config"]


def provision(conn, row):
    try:
        launch_config(row)
        ensure_instructions(conn, row)
        config = launch_config(row)
        if row["native_workspace_id"]:
            desktop.resume(config)
            conn.execute(
                "UPDATE agent_sessions SET last_resume_verified_at=now() WHERE id=%s",
                (row["id"],),
            )
        else:
            workspace = desktop.create_session(config)
            config = {**config, "workspace_id": workspace}
            conn.execute(
                "UPDATE agent_sessions SET native_workspace_id=%s,runtime_config=%s WHERE id=%s",
                (workspace, Jsonb(config), row["id"]),
            )
    except dsh_agent.DSHErr as error:
        conn.execute(
            "UPDATE agent_sessions SET status=%s,failure_code=%s,failure_summary=%s WHERE id=%s",
            (
                "needs_reset"
                if error.code in ("scope-changed", "bridge/session-scope")
                else "runtime_unavailable"
                if row["kind"] == "chat"
                else "failed",
                error.code or "runtime_unavailable",
                error.detail,
                row["id"],
            ),
        )
        event(conn, row["id"], "session.unavailable")
    else:
        conn.execute(
            "UPDATE agent_sessions SET status='ready',failure_code=NULL,failure_summary=NULL WHERE id=%s",
            (row["id"],),
        )
    return session(conn, row["id"])


def reconcile(conn, row):
    if (
        not row
        or row["closed_at"]
        or row["kind"] != "chat"
        or not row["native_workspace_id"]
    ):
        return row
    # GET reconciliation uses the same write order as sends, claims, and checkpoints.
    conn.execute("SELECT pg_advisory_xact_lock(71305)")
    row = session(conn, row["id"], lock=True)
    if row["closed_at"] or row["status"] == "needs_reset":
        return row
    if row["status"] == "unknown_outcome":
        from apps.extensions import text_runtime

        row = text_runtime.reconcile_session_turn(conn, row)
        if row["closed_at"]:
            return row
    try:
        desktop.resume(launch_config(row))
    except dsh_agent.DSHErr as error:
        if error.code in dsh_agent.SESSION_UNAVAILABLE:
            if row["lease_id"]:
                from apps.extensions import text_runtime

                row = text_runtime.reconcile_session_turn(conn, row, lost=error.code)
                if row["closed_at"]:
                    return row
            if row["status"] == "unknown_outcome":
                return remember_external(conn, row, error.code)
            return retire_external(conn, row, error.code)
        if row["lease_id"] or row["status"] == "unknown_outcome":
            return row
        state = (
            "needs_reset"
            if error.code in ("scope-changed", "bridge/session-scope")
            else "runtime_unavailable"
        )
        if row["status"] != state:
            row = conn.execute(
                """UPDATE agent_sessions SET status=%s,failure_code=%s,failure_summary=%s
                   WHERE id=%s RETURNING *""",
                (state, error.code or state, error.detail, row["id"]),
            ).fetchone()
            event(conn, row["id"], "session.unavailable", status=state)
    else:
        if row["status"] in ("runtime_unavailable", "failed", "provisioning"):
            row = conn.execute(
                """UPDATE agent_sessions SET status='ready',failure_code=NULL,failure_summary=NULL,
                   last_resume_verified_at=now() WHERE id=%s RETURNING *""",
                (row["id"],),
            ).fetchone()
            event(conn, row["id"], "session.reconciled", status="ready")
    set_chat_state(conn, row)
    return row


def set_chat_state(conn, row):
    if row["conversation_id"] and row["scope_key"] == "main":
        conn.execute(
            """UPDATE conversations SET agent_state=%s WHERE id=%s AND dsh_session_id=%s
               AND agent_state IS DISTINCT FROM %s""",
            (
                row["status"],
                row["conversation_id"],
                row["runtime_session_ref"],
                row["status"],
            ),
        )


def retire_external(conn, row, state):
    row = remember_external(conn, row, state)
    row = conn.execute(
        """UPDATE agent_sessions SET status=%s,closed_at=now(),lease_id=NULL,lease_expires_at=NULL,
           failure_summary=%s WHERE id=%s AND closed_at IS NULL RETURNING *""",
        (state, dsh_agent.SESSION_UNAVAILABLE[state], row["id"]),
    ).fetchone()
    set_chat_state(conn, row)
    return row


def remember_external(conn, row, state):
    if (
        row["failure_code"] == state
        and conn.execute(
            "SELECT 1 FROM agent_runtime_events WHERE agent_session_id=%s AND event_type=%s LIMIT 1",
            (row["id"], "session." + state),
        ).fetchone()
    ):
        return row
    row = conn.execute(
        "UPDATE agent_sessions SET failure_code=%s WHERE id=%s RETURNING *",
        (state, row["id"]),
    ).fetchone()
    if state == "archived":
        conn.execute(
            """INSERT INTO agent_session_archives(agent_session_id,acknowledged_at) VALUES(%s,now())
               ON CONFLICT(agent_session_id) DO UPDATE SET acknowledged_at=now()""",
            (row["id"],),
        )
    event(conn, row["id"], "session." + state, status=state, external=True)
    return row


def new_invocation(
    conn,
    row,
    text,
    *,
    chat=None,
    attempt=1,
    request_key=None,
    command_version="dsh-desktop-pao/1",
):
    key = request_key or (
        f"{chat['id']}:{attempt}" if chat else f"{row['task_run_id']}:{attempt}"
    )
    item = conn.execute(
        """INSERT INTO agent_invocations(agent_session_id,chat_invocation_id,user_message_id,assistant_message_id,
              idempotency_key,attempt,input_digest,runtime_command_version)
              VALUES(%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (
            row["id"],
            chat["id"] if chat else None,
            chat["user_message_id"] if chat else None,
            chat["reply_message_id"] if chat else None,
            key,
            attempt,
            hashlib.sha256(text.encode()).hexdigest(),
            command_version,
        ),
    ).fetchone()
    if chat:
        conn.execute(
            "UPDATE chat_invocations SET agent_invocation_id=%s WHERE id=%s",
            (item["id"], chat["id"]),
        )
    event(conn, row["id"], "invocation.queued", item["id"])
    return item


def invocation(conn, ident):
    row = conn.execute(
        "SELECT * FROM agent_invocations WHERE id=%s", (ident,)
    ).fetchone()
    if not row:
        raise HTTPException(404, "未找到 Agent 调用")
    session(conn, row["agent_session_id"])
    return row


def acquire(conn, item, *, claim_token=None):
    conn.execute("SELECT pg_advisory_xact_lock(71387)")
    if claim_token is None and os.environ.get("PAO_DSH_MAX_COST"):
        raise HTTPException(409, "桌面 DSH 不提供货币限额控制，已阻止有费用上限的派发")
    if daily_limit_reached(conn, db.OWNER):
        raise HTTPException(429, "已达到组织最近 24 小时的 DSH 调用或输出预算")
    row = session(conn, item["agent_session_id"], lock=True)
    if (
        row["lease_id"]
        or row["closed_at"]
        or row["status"] in ("closed", "unknown_outcome")
    ):
        return False
    active = conn.execute(
        "SELECT count(*) AS total,count(*) FILTER(WHERE bot_id=%s) AS bot FROM agent_sessions WHERE owner_id=%s AND lease_id IS NOT NULL",
        (row["bot_id"], db.OWNER),
    ).fetchone()
    previews = conn.execute(
        """SELECT count(*) total,count(*) FILTER(WHERE p.bot_id=%s) bot
          FROM profile_sandbox_tests p WHERE p.status='running'""",
        (row["bot_id"],),
    ).fetchone()
    if (
        active["bot"] + previews["bot"] >= MAX_BOT_RUNNING
        or active["total"] + previews["total"] >= MAX_OWNER_RUNNING
    ):
        return False
    if not conn.execute(
        """UPDATE agent_invocations SET status='running',started_at=now()
           WHERE id=%s AND attempt=%s AND status='queued' AND dispatched_at IS NULL RETURNING id""",
        (item["id"], item["attempt"]),
    ).fetchone():
        return False
    conn.execute(
        """UPDATE agent_sessions SET lease_id=%s,lease_expires_at=now()+make_interval(secs=>%s),status='running' WHERE id=%s""",
        (claim_token or item["id"], LEASE_SECONDS, row["id"]),
    )
    if claim_token is None:
        set_chat_state(conn, {**row, "status": "running"})
    event(conn, row["id"], "invocation.started", item["id"])
    return True


def heartbeat(conn, item, *, claim_token=None):
    return bool(
        conn.execute(
            """UPDATE agent_sessions SET lease_expires_at=now()+make_interval(secs=>%s) WHERE id=%s
                   AND lease_id=%s AND status='running'
                   AND (NOT %s OR lease_expires_at>clock_timestamp()) RETURNING id""",
            (
                LEASE_SECONDS,
                item["agent_session_id"],
                claim_token or item["id"],
                claim_token is not None,
            ),
        ).fetchone()
    )


def finish(
    conn, item, status, *, tokens=0, code=None, reconciled=False, claim_token=None
):
    row = conn.execute(
        "SELECT * FROM agent_sessions WHERE id=%s FOR UPDATE",
        (item["agent_session_id"],),
    ).fetchone()
    if claim_token is not None and row["lease_id"] != claim_token:
        return False
    terminal = conn.execute(
        """UPDATE agent_invocations SET status=%s,ended_at=now(),outcome_certainty=%s,usage_json=%s,failure_code=%s
            WHERE id=%s AND attempt=%s
              AND (status IN ('running','queued') OR (status='unknown_outcome' AND %s)) RETURNING id""",
        (
            status,
            {
                "completed": "confirmed",
                "interrupted": "confirmed",
                "failed": "failed",
                "unknown_outcome": "unknown",
            }[status],
            Jsonb({"output_tokens": tokens}),
            code,
            item["id"],
            item["attempt"],
            reconciled,
        ),
    ).fetchone()
    if not terminal:
        return False
    if row["lease_id"] == (claim_token or item["id"]) or (
        row["lease_id"] is None
        and (row["status"] not in ("unknown_outcome", "needs_reset") or reconciled)
    ):
        thread = row["scope_key"].startswith("thread:")
        state = "ready" if status == "completed" else status
        summary = None
        if status == "unknown_outcome":
            summary = (
                "运行结果待核验，禁止重放"
                if thread
                else "运行结果待核验，禁止重放，请核验原请求"
            )
        elif status == "failed" and code == "scope-changed":
            state, summary = "needs_reset", "原 Agent 会话需要恢复工作区或权限"
        elif status == "failed" and code == "runtime_unavailable":
            state = "runtime_unavailable"
            summary = "桌面 DSH 暂不可用" if claim_token is None else "运行实例暂不可用"
        conn.execute(
            """UPDATE agent_sessions SET status=%s,lease_id=NULL,lease_expires_at=NULL,failure_code=%s,
                   failure_summary=%s WHERE id=%s AND closed_at IS NULL""",
            (
                state,
                code,
                summary,
                row["id"],
            ),
        )
        if not row["closed_at"] and claim_token is None:
            set_chat_state(conn, {**row, "status": state})
    event(conn, row["id"], "invocation." + status, item["id"], output_tokens=tokens)
    if (
        claim_token is None
        and status == "completed"
        and code not in dsh_agent.SESSION_UNAVAILABLE
        and row["runtime_config"].get("archive_after_run")
        and not row["scope_key"].startswith("thread:")
    ):
        close(conn, session(conn, row["id"], lock=True))
    return True


def close(conn, row):
    if row["closed_at"]:
        return row
    if (
        row["lease_id"]
        or row["status"] == "unknown_outcome"
        or conn.execute(
            "SELECT 1 FROM agent_invocations WHERE agent_session_id=%s AND status IN ('queued','running','unknown_outcome') LIMIT 1",
            (row["id"],),
        ).fetchone()
    ):
        raise HTTPException(
            409, "该会话仍有排队、运行或结果待核验的调用，请先核验原请求"
        )
    if row["failure_code"] in dsh_agent.SESSION_UNAVAILABLE:
        return retire_external(conn, row, row["failure_code"])
    if row["native_workspace_id"]:
        conn.execute(
            "INSERT INTO agent_session_archives(agent_session_id) VALUES(%s) ON CONFLICT DO NOTHING",
            (row["id"],),
        )
    conn.execute(
        "UPDATE agent_sessions SET status='closed',closed_at=now() WHERE id=%s",
        (row["id"],),
    )
    if row["conversation_id"] and row["scope_key"] == "main":
        conn.execute(
            "UPDATE conversations SET agent_state='closed' WHERE id=%s AND dsh_session_id=%s",
            (row["conversation_id"], row["runtime_session_ref"]),
        )
    event(conn, row["id"], "session.closed")
    return session(conn, row["id"])


def runnable(conn, row, *, invocation=None):
    if row["status"] == "needs_reset":
        raise HTTPException(409, "原会话目录或权限已变化，请显式重置上下文")
    bot = core.authorized_bot(conn, row["bot_id"], row["project_id"])
    pinned = bot_studio.profile_for(
        bot_studio.lookup_version(conn, bot, row["profile_version_id"])
    )
    continuing = (
        invocation
        and invocation["agent_session_id"] == row["id"]
        and invocation["status"] == "running"
        and row["lease_id"] == invocation["id"]
    )
    finishing_paused = (
        bot["lifecycle"] == "paused"
        and continuing
        and pinned.behavior.interruption_policy == "finish_running"
    )
    if bot["lifecycle"] != "active" and not (finishing_paused):
        raise HTTPException(409, "成员目前不接收新工作或已要求中断")
    profile = bot_studio.profile_for(bot_studio.current(conn, bot))
    if (
        row["project_id"] is not None
        and row["project_id"] not in profile.permissions.project_allowlist
    ):
        raise HTTPException(403, "项目授权已变更")
    binding = domain.resolve_binding(conn, row["bot_id"])
    if not binding or not (
        binding["status"] == "ready"
        or (finishing_paused and binding["status"] == "suspended")
    ):
        raise HTTPException(409, "工作区不可用")
    launch_config(row)
    snap = row["context_snapshot"]
    if snap.get("knowledge_refs") or snap.get("skill_version_ids"):
        visible = pins(conn, row["bot_id"], row["project_id"])
        if any(
            not set(snap.get(k, [])) <= set(visible[k])
            for k in ("knowledge_refs", "skill_version_ids")
        ):
            raise HTTPException(403, "固定知识或技能授权已变更，请重置上下文")
    if snap.get("memory_refs"):
        count = conn.execute(
            """SELECT count(*) AS n FROM private_memories WHERE id=ANY(%s::uuid[]) AND bot_id=%s
               AND project_id=%s AND status='active' AND (valid_until IS NULL OR valid_until>now())""",
            (snap["memory_refs"], row["bot_id"], row["project_id"]),
        ).fetchone()["n"]
        if count != len(snap["memory_refs"]):
            raise HTTPException(403, "固定记忆授权已变更，请重置上下文")
    ensure_instructions(conn, row)
    return profile


def observe(conn, item, kind):
    if not heartbeat(conn, item):
        raise dsh_agent.DSHErr("调用已经停止", code="lease-lost")
    if (
        kind == "dispatching"
        and not conn.execute(
            """UPDATE agent_invocations SET dispatched_at=now()
               WHERE id=%s AND dispatched_at IS NULL RETURNING id""",
            (item["id"],),
        ).fetchone()
    ):
        raise dsh_agent.DSHErr("已派发的调用需要核验", code="already-dispatched")
    event(conn, item["agent_session_id"], kind, item["id"])


def recover(row, item):
    if not item["dispatched_at"]:
        return "failed", "Worker 在派发前退出，可以重试。", 0
    try:
        final = desktop.result(row["runtime_config"], item["idempotency_key"])
        if final:
            text, tokens = final
            return (
                "completed",
                text.replace(row["working_directory"], "[Bot 工作区]").replace(
                    str(dsh_agent.ROOT), "[PAO 私有目录]"
                ),
                tokens,
            )
    except dsh_agent.DSHErr as error:
        if error.code == "turn-failed":
            return "failed", error.detail, error.output_tokens
    except (ValueError, KeyError, TypeError):
        pass
    detail = "原生请求的最终结果待核验，禁止重放。"
    return "unknown_outcome", detail, 0


def chat_anchor(conn, chat, bot, version, profile, *, reset=False, key="main"):
    from . import bot_workspaces

    previous = current(conn, chat["id"], bot["id"], key)
    if previous:
        if not reset:
            previous = reconcile(conn, previous)
            if not previous["closed_at"]:
                if previous["native_workspace_id"]:
                    return previous
                provisioned = provision(conn, previous)
                return (
                    sync_chat(conn, chat, provisioned) if key == "main" else provisioned
                )
        else:
            close(conn, session(conn, previous["id"], lock=True))
    elif key == "main" and chat["agent_state"] is None and not reset:
        raise HTTPException(409, "历史会话保留在原工作区，请显式重置 Agent 上下文")
    published = (
        profile
        if version["id"] == bot["current_profile_version_id"]
        else bot_studio.profile_for(bot_studio.current(conn, bot))
    )
    config = dsh_agent.session_configuration(
        desktop.health_check(),
        profile.model.model_copy(
            update={"dsh_permission": published.model.dsh_permission}
        ),
    )
    config.update(
        {
            "runtime_adapter_id": "dsh",
            "runtime_profile_id": dsh_agent.RUNTIME,
            "vision": False,
        }
    )
    policy = bot_workspaces.stored(conn, bot["id"])
    config["workspace_generation"] = policy["generation"]
    row = allocate(
        conn,
        bot=bot,
        project=chat["project_id"],
        version=version,
        config=config,
        title=policy["session_title"]
        or dsh_agent.session_title(profile, chat["title"]),
        chat_id=chat["id"],
        key=key,
        archive=key == "main" and policy["archive_after_run"],
    )
    row = provision(conn, row)
    if reset and (not row["native_workspace_id"] or row["status"] != "ready"):
        raise HTTPException(
            503, row["failure_summary"] or "新上下文未建立，原会话映射已保留"
        )
    return sync_chat(conn, chat, row) if key == "main" else row


def observe_chat(conn, chat):
    conn.execute("SELECT pg_advisory_xact_lock(71305)")
    row = current(conn, chat["id"], chat["bot_id"])
    return (
        reconcile(conn, row)
        if row
        else latest_external(conn, chat["id"], chat["bot_id"])
    )


def sync_chat(conn, chat, row):
    config = row["runtime_config"]
    if row["native_workspace_id"]:
        conn.execute(
            """UPDATE conversations SET dsh_workspace_id=%s,dsh_session_id=%s,dsh_selection=%s,agent_state=%s
                        WHERE id=%s""",
            (
                row["native_workspace_id"],
                row["runtime_session_ref"],
                Jsonb(config["selection"]),
                row["status"],
                chat["id"],
            ),
        )
    else:
        conn.execute(
            "UPDATE conversations SET agent_state='runtime_unavailable' WHERE id=%s",
            (chat["id"],),
        )
    return row


def for_message(conn, chat, user, bot, version, profile, route, attempt):
    from . import bot_workspaces

    policy = bot_workspaces.stored(conn, bot["id"])
    topic = user["thread_id"]
    if topic:
        key = f"thread:{topic}"
    else:
        private = any(
            b["type"] == "mention" for b in user["content"].get("blocks", [])
        ) or (
            "recent_messages" not in profile.context.context_sections
            or not profile.context.max_history_messages
        )
        key = f"message:{user['id']}:{attempt}" if private else "main"
    row = reconcile(conn, current(conn, chat["id"], bot["id"], key))
    if row and row["closed_at"]:
        row = None
    if row and not topic and row["status"] in ("unknown_outcome", "needs_reset"):
        raise HTTPException(409, "原生结果待核验，请先核验原请求，禁止重放")
    if row and row["status"] == "unknown_outcome":
        raise HTTPException(409, "原生结果待核验，禁止重放")
    if row and row["status"] == "needs_reset":
        raise HTTPException(
            409, row["failure_summary"] or "原 Agent 会话需要恢复工作区或权限"
        )
    if row and row["native_workspace_id"] and row["status"] == "runtime_unavailable":
        raise HTTPException(503, row["failure_summary"] or "桌面 DSH 暂不可用")
    if not row and not topic and chat["agent_state"] is None:
        raise HTTPException(409, "旧会话须先重置 Agent 上下文")
    if (
        row
        and not topic
        and (
            not policy["reuse_session"]
            or policy["archive_after_run"]
            or row["runtime_config"].get("workspace_generation") != policy["generation"]
        )
    ):
        used = conn.execute(
            "SELECT 1 FROM agent_invocations WHERE agent_session_id=%s LIMIT 1",
            (row["id"],),
        ).fetchone()
        if used:
            if (
                row["lease_id"]
                or conn.execute(
                    "SELECT 1 FROM agent_invocations WHERE agent_session_id=%s AND status='queued'",
                    (row["id"],),
                ).fetchone()
            ):
                key = f"message:{user['id']}:{attempt}"
            else:
                close(conn, row)
            row = None
    if not row:
        if route.get("managed"):
            raise HTTPException(409, "当前模型或权限不可用，无法建立新的 Agent 会话")
        row = allocate(
            conn,
            bot=bot,
            project=chat["project_id"],
            version=version,
            config={**route, "workspace_generation": policy["generation"]},
            title=policy["session_title"]
            or dsh_agent.session_title(profile, chat["title"]),
            chat_id=chat["id"],
            key=key,
            archive=not topic and policy["archive_after_run"],
            context_start_sequence=user["sequence"],
        )
    if not row["native_workspace_id"]:
        row = provision(conn, row)
    if (
        key == "main"
        and bot["id"] == chat["bot_id"]
        and chat["dsh_session_id"] != row["runtime_session_ref"]
    ):
        sync_chat(conn, chat, row)
    if not row["native_workspace_id"]:
        raise HTTPException(409, row["failure_summary"] or "桌面 DSH 暂不可用")
    return row


class RuntimeBindingView(BaseModel):
    id: UUID
    version_number: int
    runtime_adapter: str
    enabled: bool
    selection: dict[str, Any]
    permission_snapshot: dict[str, Any]
    created_at: datetime


class ActivityView(BaseModel):
    bot_id: UUID
    chats: int
    tasks: int
    waiting: int
    uncertain: int
    interrupted: int
    worker_online: bool
    runtime_online: bool


def activity(c):
    runtime_online = desktop.health_check().connected
    return c.execute(
        """WITH visible AS (SELECT m.bot_id,o.project_id FROM current_bot_memberships m
        JOIN current_owner_projects o USING(project_id) WHERE owner_id=%s),
      s AS (SELECT s.bot_id,count(*) FILTER(WHERE s.kind='chat' AND s.lease_id IS NOT NULL) AS chats,
        count(*) FILTER(WHERE s.status IN ('failed','unknown_outcome')) AS uncertain,
        count(*) FILTER(WHERE s.status='interrupted') AS interrupted
        FROM agent_sessions s LEFT JOIN visible v USING(bot_id,project_id) WHERE s.closed_at IS NULL AND s.owner_id=%s
        AND (s.project_id IS NULL OR v.bot_id IS NOT NULL)
        AND (s.conversation_id IS NULL OR EXISTS(SELECT 1 FROM conversations x LEFT JOIN visible m USING(bot_id,project_id)
        WHERE x.id=s.conversation_id AND (x.project_id IS NULL OR m.bot_id IS NOT NULL))) GROUP BY s.bot_id),
      t AS (SELECT assignee_bot_id AS bot_id,count(*) FILTER(WHERE status IN ('running','assigned','queued','retrying')) AS tasks,
        count(*) FILTER(WHERE status IN ('waiting_for_input','waiting_approval')) AS waiting FROM tasks t JOIN visible v
        ON t.assignee_bot_id=v.bot_id AND t.project_id=v.project_id GROUP BY assignee_bot_id)
      SELECT b.id AS bot_id,coalesce(chats,0) AS chats,coalesce(tasks,0) AS tasks,coalesce(waiting,0) AS waiting,
          coalesce(uncertain,0) AS uncertain,coalesce(interrupted,0) AS interrupted,
          (SELECT count(*)=2 FROM worker_liveness WHERE name IN ('chat-worker','task-worker') AND last_seen>now()-interval '150 seconds') AS worker_online,
          %s::boolean AS runtime_online FROM bots b LEFT JOIN s ON s.bot_id=b.id LEFT JOIN t ON t.bot_id=b.id""",
        (db.OWNER, db.OWNER, runtime_online),
    ).fetchall()


class LinkedTask(BaseModel):
    id: UUID
    title: str
    status: str
    source_message_id: UUID | None
    artifact_names: list[str]


def deliver_archive(conn):
    pending = conn.execute("""SELECT s.id,s.runtime_config FROM agent_session_archives a JOIN agent_sessions s ON s.id=a.agent_session_id
             WHERE s.closed_at IS NOT NULL AND a.acknowledged_at IS NULL AND a.next_attempt_at<=now()
             ORDER BY a.requested_at LIMIT 1 FOR UPDATE OF a SKIP LOCKED""").fetchone()
    if not pending:
        return False
    try:
        desktop.close_session(pending["runtime_config"])
    except dsh_agent.DSHErr:
        conn.execute(
            """UPDATE agent_session_archives SET attempts=attempts+1,next_attempt_at=now()+interval '30 seconds'
                        WHERE agent_session_id=%s""",
            (pending["id"],),
        )
    else:
        conn.execute(
            "UPDATE agent_session_archives SET acknowledged_at=now(),attempts=attempts+1 WHERE agent_session_id=%s",
            (pending["id"],),
        )
        event(conn, pending["id"], "archive.confirmed")
    return True
