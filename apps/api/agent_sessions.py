"""PAO Session identity, authorization, history boundaries and native mapping."""

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import BaseModel, model_validator

from apps.extensions.assets import pins, read_memories

from . import core, db, managed_workspaces
from . import runtime_binding_preflight as preflight
from .models import SessionConfiguration
from .profile_schema import profile_for
from .runtime_contract import (
    AdapterError,
    ExecutionTarget,
    RuntimeSession,
    WorkspaceView,
)


class SessionView(SessionConfiguration):
    id: UUID
    bot_id: UUID
    owner_id: UUID
    kind: str
    project_id: str | None
    scope_key: str
    generation: int
    context_start_sequence: int
    conversation_id: UUID | None
    task_run_id: UUID | None
    preview_id: UUID | None = None
    native_session_id: str | None
    native_workspace_id: str | None
    workspace_binding_id: UUID | None = None
    profile_version_id: UUID
    context_snapshot_id: UUID
    context_snapshot: dict[str, Any]
    resume_supported: bool = False
    interrupt_supported: bool = False
    status: str
    last_sequence: int
    created_at: datetime
    last_activity_at: datetime
    failure_summary: str | None

    @model_validator(mode="before")
    @classmethod
    def selected_fields(cls, row):
        if "selection" not in row:
            return row
        selected = row.get("selection") or {}
        configuration = selected.get("native_configuration", {})
        return {
            **row,
            "runtime_adapter": selected.get("adapter_id"),
            "runtime_binding_id": selected.get("binding_id"),
            "agent_type": selected.get("agent_type_id"),
            "provider": preflight.provider(configuration),
            "model": selected.get("model_label"),
            "reasoning": preflight.reasoning(configuration),
            "native_configuration_confirmed": bool(
                row.get("native_session_id")
                and selected.get("adapter_id") in ("dsh-desktop", "codex-app-server")
            ),
            "resume_supported": selected.get("declared_capabilities", {}).get(
                "resume", False
            ),
            "interrupt_supported": selected.get("declared_capabilities", {}).get(
                "interrupt", False
            ),
            "permission_snapshot": selected.get("permission_snapshot", {}),
        }


class EventView(BaseModel):
    sequence: int
    invocation_id: UUID | None = None
    event_type: str
    summary: dict[str, Any]
    created_at: datetime


class LinkedTask(BaseModel):
    id: UUID
    title: str
    status: str
    source_message_id: UUID | None
    artifact_names: list[str]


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


def describe(conn, rows):
    if not rows:
        return []
    details = conn.execute(
        """SELECT s.id, r.display_name AS connection, v.display_name AS binding_name,
                  v.version_number AS binding_version, p.version_number AS profile_version,
                  accepted.created_at AS native_turn_accepted_at
           FROM agent_sessions s LEFT JOIN runtime_instances r ON (r.id,r.owner_id)=(s.runtime_instance_id,s.owner_id)
           LEFT JOIN agent_runtime_binding_versions v ON (v.id,v.owner_id,v.bot_id)=(s.runtime_binding_version_id,s.owner_id,s.bot_id)
           JOIN bot_profile_versions p ON (p.id,p.bot_id)=(s.profile_version_id,s.bot_id)
           LEFT JOIN LATERAL (
               SELECT created_at FROM agent_runtime_events
               WHERE agent_session_id=s.id AND event_type='execution_accepted'
               ORDER BY sequence DESC LIMIT 1
           ) accepted ON s.native_session_id IS NOT NULL
           WHERE s.owner_id=%s AND s.id=ANY(%s)""",
        (db.OWNER, [row["id"] for row in rows]),
    ).fetchall()
    by_id = {detail["id"]: detail for detail in details}
    return [
        SessionView.model_validate({**row, **by_id.get(row["id"], {})}) for row in rows
    ]


def event(conn, ident, kind, invocation=None, *, source_key=None, **summary):
    if invocation:
        item = conn.execute(
            "SELECT attempt FROM agent_invocations WHERE id=%s AND agent_session_id=%s",
            (invocation, ident),
        ).fetchone()
        if item is None:
            raise AdapterError("permission_denied", "运行事件不属于当前会话")
        summary["attempt"] = item["attempt"]
    if source_key:
        conn.execute("SELECT id FROM agent_sessions WHERE id=%s FOR UPDATE", (ident,))
        if conn.execute(
            """SELECT 1 FROM agent_runtime_events WHERE invocation_id=%s AND source_event_key=%s""",
            (invocation, source_key),
        ).fetchone():
            return
    row = conn.execute(
        """UPDATE agent_sessions SET last_sequence=last_sequence+1,last_activity_at=now()
                           WHERE id=%s RETURNING *""",
        (ident,),
    ).fetchone()
    seq = row["last_sequence"]
    conn.execute(
        """INSERT INTO agent_runtime_events(agent_session_id,sequence,invocation_id,event_type,summary,source_event_key)
                    VALUES(%s,%s,%s,%s,%s,%s)""",
        (ident, seq, invocation, kind, Jsonb(jsonable_encoder(summary)), source_key),
    )
    if invocation:
        conn.execute(
            "UPDATE agent_invocations SET last_event_sequence=%s WHERE id=%s",
            (seq, invocation),
        )
    aggregate, resource_id = next(
        (kind, row[column])
        for kind, column in (
            ("conversation", "conversation_id"),
            ("task_run", "task_run_id"),
            ("profile_preview", "preview_id"),
        )
        if row[column] is not None
    )
    thread_scope = (
        row["scope_key"].removeprefix("thread:")
        if row["scope_key"].startswith("thread:")
        else None
    )
    db.emit(
        conn,
        "agent." + kind,
        aggregate,
        resource_id,
        project=row["project_id"],
        actor="worker",
        payload={
            **summary,
            "agent_session_id": ident,
            "invocation_id": invocation,
            "sequence": seq,
            **({"thread_id": thread_scope} if thread_scope else {}),
        },
    )


def current(conn, chat_id, bot_id, key="main"):
    return conn.execute(
        """SELECT * FROM agent_sessions WHERE conversation_id=%s AND bot_id=%s AND scope_key=%s
                        AND closed_at IS NULL""",
        (chat_id, bot_id, key),
    ).fetchone()


def latest(conn, chat_id, bot_id, key="main"):
    return conn.execute(
        """SELECT * FROM agent_sessions WHERE conversation_id=%s AND bot_id=%s AND scope_key=%s
           ORDER BY generation DESC LIMIT 1""",
        (chat_id, bot_id, key),
    ).fetchone()


def for_run(conn, run_id):
    return conn.execute(
        "SELECT * FROM agent_sessions WHERE task_run_id=%s AND owner_id=%s",
        (run_id, db.OWNER),
    ).fetchone()


def execution_request(conn, row, *, continuing=False, delivering=False):
    request = preflight.ExecutionRequest(
        bot_id=row["bot_id"],
        profile_version_id=row["profile_version_id"],
        purpose=row["kind"],
        project_id=row["project_id"],
        owner_id=row["owner_id"],
        conversation_id=row["conversation_id"],
        pao_session_id=row["id"],
    )
    authorize_execution(
        conn, row, request, continuing=continuing, delivering=delivering
    )
    return request


def authorize_execution(conn, row, request, *, continuing=False, delivering=False):
    bot, fixed, current_profile = preflight.authorize(
        conn, request, continuing=continuing
    )
    if row["task_run_id"]:
        run = conn.execute(
            """SELECT t.*, r.status AS run_status, r.attempt AS run_attempt,
                      r.input_snapshot, r.profile_version_id AS run_profile
               FROM task_runs r JOIN tasks t ON t.id=r.task_id JOIN requests q ON q.id=t.request_id
               WHERE r.id=%s AND q.owner_id=%s AND t.assignee_bot_id=%s
                 AND t.project_id=%s AND r.profile_version_id=%s""",
            (
                row["task_run_id"],
                request.owner_id,
                request.bot_id,
                request.project_id,
                request.profile_version_id,
            ),
        ).fetchone()
        if run is None or run["attempt"] != run["run_attempt"]:
            raise AdapterError("permission_denied", "任务运行与本会话的授权不匹配")
        if run["status"] in ("running", "unknown_outcome") or (
            delivering and run["status"] == "failed"
        ):
            from . import gates

            gate = gates.required_state(conn, run, snapshot=run["input_snapshot"])
            if gate.status != "running" or (
                gate.binding_version_id
                and row["selection"]
                and row["runtime_binding_version_id"] != gate.binding_version_id
            ):
                raise AdapterError("permission_denied", "任务审批或授权已变化")
        elif run["status"] != "completed":
            raise AdapterError("permission_denied", "当前任务 Run 不允许执行")
    return bot, fixed, current_profile


def read_context(conn, bot_id, project, profile):
    if project is None:
        return {"knowledge_refs": [], "skill_version_ids": [], "memory_refs": []}
    result = pins(conn, bot_id, project)
    policy = profile.memory_policy
    result["memory_refs"] = (
        [
            str(item["id"])
            for item in read_memories(
                conn, bot_id, project, "", limit=policy.retrieval_top_k
            )
            if not policy.allowed_types or item["memory_type"] in policy.allowed_types
        ]
        if policy.enabled and policy.read_scope_refs
        else []
    )
    return result


def recheck_context(conn, row):
    snap = row["context_snapshot"]
    if snap.get("knowledge_refs") or snap.get("skill_version_ids"):
        visible = pins(conn, row["bot_id"], row["project_id"])
        if any(
            not set(snap.get(key, [])) <= set(visible[key])
            for key in ("knowledge_refs", "skill_version_ids")
        ):
            raise AdapterError(
                "permission_denied", "固定知识或技能授权已变更，请重置上下文"
            )
    if snap.get("memory_refs"):
        count = conn.execute(
            """SELECT count(*) AS n FROM private_memories WHERE id=ANY(%s::uuid[]) AND bot_id=%s
               AND project_id=%s AND status='active' AND (valid_until IS NULL OR valid_until>now())""",
            (snap["memory_refs"], row["bot_id"], row["project_id"]),
        ).fetchone()["n"]
        if count != len(snap["memory_refs"]):
            raise AdapterError("permission_denied", "固定记忆授权已变更，请重置上下文")


def create(
    conn,
    request,
    *,
    title,
    key="main",
    run_id=None,
    preview_id=None,
    context=None,
    context_id=None,
    boundary=None,
    reset=False,
):
    _, fixed, _ = preflight.authorize(conn, request)
    chat_id = request.conversation_id
    if sum(ident is not None for ident in (chat_id, run_id, preview_id)) != 1:
        raise ValueError("PAO Session needs exactly one primary scope")
    if (
        chat_id
        and key != "main"
        and (
            not key.startswith("thread:")
            or not conn.execute(
                "SELECT 1 FROM chat_threads WHERE id::text=%s AND conversation_id=%s",
                (key.removeprefix("thread:"), chat_id),
            ).fetchone()
        )
    ):
        raise AdapterError("permission_denied", "分支不属于当前 PAO 会话")
    # Serialize the first generation even before a Session row exists.
    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s,25))",
        (f"{chat_id or run_id or preview_id}:{request.bot_id}:{key}",),
    )
    prior = (
        latest(conn, chat_id, request.bot_id, key)
        if chat_id
        else (for_run(conn, run_id) if run_id else None)
    )
    if prior and not reset:
        return prior
    if prior:
        close(conn, prior["id"])
    if boundary is None:
        boundary = (
            conn.execute(
                "SELECT COALESCE(max(sequence),0)+1 AS seq FROM messages WHERE conversation_id=%s",
                (chat_id,),
            ).fetchone()["seq"]
            if chat_id
            else 0
        )
    snapshot = (
        context
        if context is not None
        else read_context(
            conn, request.bot_id, request.project_id, profile_for({"profile": fixed})
        )
    )
    row = conn.execute(
        """INSERT INTO agent_sessions(id,owner_id,bot_id,project_id,kind,scope_key,conversation_id,
               task_run_id,preview_id,profile_version_id,context_snapshot_id,context_snapshot,generation,
               context_start_sequence,title,status)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'provisioning') RETURNING *""",
        (
            uuid4(),
            request.owner_id,
            request.bot_id,
            request.project_id,
            request.purpose,
            key,
            chat_id,
            run_id,
            preview_id,
            request.profile_version_id,
            context_id or uuid4(),
            Jsonb(snapshot),
            prior["generation"] + 1 if prior else 1,
            boundary,
            title,
        ),
    ).fetchone()
    event(
        conn,
        row["id"],
        "session.created",
        generation=row["generation"],
        context_start_sequence=boundary,
        profile_version_id=request.profile_version_id,
        reason="binding_switch"
        if request.explicit_binding_id
        else "reset"
        if reset
        else "initial",
        previous_session_id=prior["id"] if prior else None,
    )
    return row


def require_closable(conn, row):
    if (
        row["lease_id"]
        or row["status"] == "unknown_outcome"
        or conn.execute(
            """SELECT 1 FROM agent_invocations WHERE agent_session_id=%s
           AND status IN ('queued','running','unknown_outcome') LIMIT 1""",
            (row["id"],),
        ).fetchone()
    ):
        raise HTTPException(409, "该会话仍有未结束的调用，请先核验原请求")


def close(conn, session_id):
    row = session(conn, session_id, lock=True)
    record_close(conn, row)
    return session(conn, session_id)


def record_close(conn, row, *, archive_native=True):
    if row["closed_at"]:
        return
    require_closable(conn, row)
    session_id = row["id"]
    if archive_native and row["native_session_id"] and row["selection"]:
        conn.execute(
            "INSERT INTO agent_session_archives(agent_session_id) VALUES(%s) ON CONFLICT DO NOTHING",
            (session_id,),
        )
    conn.execute(
        "UPDATE agent_sessions SET status='closed',closed_at=now() WHERE id=%s",
        (session_id,),
    )
    event(conn, session_id, "session.closed")


def require_open(row):
    if row["status"] == "unknown_outcome":
        raise AdapterError("unknown_outcome", "请核验此会话的原调用")
    if row["closed_at"] or row["status"] in ("needs_reset", "missing", "archived"):
        raise AdapterError("configuration_error", "当前 PAO 会话需要显式重置")


def fix_selection(conn, row, selection):
    return conn.execute(
        """UPDATE agent_sessions SET selection=%s,runtime_binding_version_id=%s,runtime_instance_id=%s
           WHERE id=%s AND selection IS NULL RETURNING *""",
        (
            Jsonb(selection.model_dump(mode="json")),
            selection.binding_version_id,
            selection.runtime_instance_id,
            row["id"],
        ),
    ).fetchone()


def prepare_workspace(conn, row, selection):
    if not selection.declared_capabilities.get("working_directory"):
        return row
    if row["working_directory"] is not None:
        if row["workspace_binding_id"] != selection.workspace_binding_id:
            raise AdapterError("permission_denied", "会话工作区与执行绑定不匹配")
        return row
    binding, path = managed_workspaces.execution_directory(
        conn,
        row["bot_id"],
        row["project_id"],
        row["kind"],
        row["conversation_id"] or row["task_run_id"] or row["preview_id"],
        row["id"] if row["conversation_id"] else None,
    )
    if (binding["id"], binding["generation"]) != (
        selection.workspace_binding_id,
        selection.workspace_generation,
    ):
        raise AdapterError("configuration_error", "执行工作区代次已变化")
    return conn.execute(
        """UPDATE agent_sessions SET workspace_binding_id=%s,workspace_generation=%s,working_directory=%s
           WHERE id=%s RETURNING *""",
        (binding["id"], binding["generation"], path, row["id"]),
    ).fetchone()


def target(row):
    selection = preflight.ExecutionSelectionSnapshot.model_validate(row["selection"])
    workspace = (
        WorkspaceView(
            binding_id=row["workspace_binding_id"],
            directory=row["working_directory"],
            instructions_sha256=row["instructions_sha256"],
        )
        if row["working_directory"]
        else None
    )
    return ExecutionTarget(
        prepared=selection,
        session=RuntimeSession(
            pao_session_id=row["id"],
            native_session_id=row["native_session_id"],
            native_workspace_id=row["native_workspace_id"],
            workspace=workspace,
            title=row["title"],
        ),
    )


def validate_mapping(current, mapping, capabilities):
    workspace = mapping.workspace
    if mapping.pao_session_id != current.pao_session_id or (
        bool(current.workspace) != bool(workspace)
        or (
            workspace
            and (workspace.binding_id, workspace.directory)
            != (current.workspace.binding_id, current.workspace.directory)
        )
    ):
        raise AdapterError("permission_denied", "Adapter 返回的原生映射不属于当前会话")
    if (
        current.native_session_id
        and mapping.native_session_id != current.native_session_id
        or current.native_workspace_id
        and mapping.native_workspace_id != current.native_workspace_id
        or workspace
        and current.workspace.instructions_sha256
        and workspace.instructions_sha256 != current.workspace.instructions_sha256
    ):
        raise AdapterError("permission_denied", "Adapter 不能更改已固定的原生映射")
    if not capabilities.get("native_session") and mapping.native_session_id is not None:
        raise AdapterError("configuration_error", "Adapter 未声明原生会话能力")
    if mapping.native_workspace_id is not None and not capabilities.get(
        "native_workspace"
    ):
        raise AdapterError("configuration_error", "Adapter 未声明原生工作区能力")


def save_mapping(conn, row, mapping):
    validate_mapping(
        target(row).session, mapping, row["selection"]["declared_capabilities"]
    )
    try:
        with conn.transaction():
            return conn.execute(
                """UPDATE agent_sessions SET native_session_id=%s,native_workspace_id=%s,instructions_sha256=%s
                   WHERE id=%s RETURNING *""",
                (
                    mapping.native_session_id,
                    mapping.native_workspace_id,
                    mapping.workspace.instructions_sha256
                    if mapping.workspace
                    else None,
                    row["id"],
                ),
            ).fetchone()
    except UniqueViolation as error:
        raise AdapterError(
            "permission_denied", "原生会话已属于另一 PAO 会话"
        ) from error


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
    from . import runtime_registry

    runtime_online = any(
        runtime_registry.current_health(row).status == "ready"
        for row in c.execute(
            "SELECT * FROM runtime_instances WHERE owner_id=%s", (db.OWNER,)
        )
    )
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
