"""Static capability contracts, scoped grants and durable invocations."""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from fastapi.encoders import jsonable_encoder
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, ValidationError

from . import db
from . import models as m
from .dependencies import Conn, RequiredKey

Actor = Literal["owner", "chat", "task", "tool", "automation", "evaluation"]
Status = Literal["handled", "needs_input", "not_applicable", "blocked", "failed"]
router = APIRouter(tags=["组织能力"])


class Evidence(m.Input):
    kind: m.Short
    source_ref: m.Short
    sha256: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")


class Artifact(m.Input):
    name: m.Short
    mime_type: Literal["text/markdown"] = "text/markdown"
    content: str = Field(min_length=1, max_length=24000)
    source: m.Short
    source_id: UUID
    source_digest: str = Field(pattern="^[0-9a-f]{64}$")


class Result(m.Input):
    status: Status
    text: str = ""
    data: dict = Field(default_factory=dict)
    evidence: list[Evidence] = Field(default_factory=list)
    artifact: Artifact | None = None


class VersionView(BaseModel):
    id: str
    title: str
    version: int
    extension: str | None
    actions: list[str]
    purposes: list[Actor]
    risk: str
    requires_project: bool
    owner_action: bool
    tool_id: str | None
    ui_key: str | None
    default_text_field: str | None
    source_events: list[str]
    event_input: str | None
    evidence_kinds: list[str]
    input_schema: dict
    output_schema: dict


class ToolView(BaseModel):
    id: UUID
    binding_id: UUID
    tool_id: str
    granted_at: datetime
    revoked_at: datetime | None
    reason: str


class BindingView(BaseModel):
    id: UUID
    bot_id: UUID
    project_id: str | None
    capability_id: str
    version: int
    actions: list[str]
    granted_at: datetime
    grant_reason: str
    revoked_at: datetime | None
    revoke_reason: str | None
    tool_grants: list[ToolView] = Field(default_factory=list)


class EvidenceView(BaseModel):
    id: UUID
    kind: str
    source_ref: str
    sha256: str | None


class InvocationView(BaseModel):
    id: UUID
    bot_id: UUID | None
    project_id: str | None
    actor: Actor
    action: str
    capability_id: str
    version: int
    binding_id: UUID | None
    tool_grant_id: UUID | None
    conversation_id: UUID | None
    user_message_id: UUID | None
    task_run_id: UUID | None
    approval_id: UUID | None
    parent_id: UUID | None
    attempt: int
    input_digest: str
    status: str
    result: Result | None
    created_at: datetime
    ended_at: datetime | None
    evidence: list[EvidenceView]


@dataclass(frozen=True)
class Context:
    owner_id: UUID
    bot_id: UUID | None
    project_id: str | None
    actor: Actor
    action: str
    capability_id: str
    version: int
    invocation_id: UUID
    attempt: int
    binding_id: UUID | None
    conversation_id: UUID | None = None
    user_message_id: UUID | None = None
    task_run_id: UUID | None = None
    tool_grant_id: UUID | None = None
    approval_id: UUID | None = None


@dataclass(frozen=True)
class Capability:
    id: str
    title: str
    version: int
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    execute: Callable
    purposes: tuple[Actor, ...] = ("owner", "chat", "task", "tool")
    actions: tuple[str, ...] = ("execute",)
    evidence_kinds: tuple[str, ...] = ()
    extension: str | None = None
    tool_id: str | None = None
    ui_key: str | None = None
    requires_project: bool = True
    owner_action: bool = False
    match: Callable[[str], dict | None] | None = None
    default_text_field: str | None = None
    source_events: tuple[str, ...] = ()
    event_input: str | None = None
    pin: Callable | None = None
    risk: Literal["R0", "R1", "R2", "R3"] = "R0"

    def manifest(self):
        return jsonable_encoder(
            {
                "id": self.id,
                "title": self.title,
                "version": self.version,
                "extension": self.extension,
                "actions": self.actions,
                "purposes": self.purposes,
                "risk": self.risk,
                "requires_project": self.requires_project,
                "owner_action": self.owner_action,
                "tool_id": self.tool_id,
                "ui_key": self.ui_key,
                "default_text_field": self.default_text_field,
                "source_events": self.source_events,
                "event_input": self.event_input,
                "evidence_kinds": self.evidence_kinds,
                "input_schema": self.input_model.model_json_schema(),
                "output_schema": self.output_model.model_json_schema(),
            }
        )


@dataclass(frozen=True)
class Extension:
    title: str
    schema_version: int
    install: Callable


CATALOG: dict[tuple[str, int], Capability] = {}
EXTENSIONS: dict[str, Extension] = {}


def register(spec: Capability):
    if (
        (spec.id, spec.version) in CATALOG
        or spec.extension
        and spec.extension not in EXTENSIONS
    ):
        raise ValueError(f"Invalid capability registration: {spec.id}/{spec.version}")
    CATALOG[spec.id, spec.version] = spec
    return spec


def seed_versions(conn):
    for spec in CATALOG.values():
        manifest = spec.manifest()
        conn.execute(
            "INSERT INTO capability_versions VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
            (spec.id, spec.version, Jsonb(manifest)),
        )
        row = conn.execute(
            "SELECT manifest FROM capability_versions WHERE capability_id=%s AND version=%s",
            (spec.id, spec.version),
        ).fetchone()
        if row["manifest"] != manifest:
            raise ValueError(
                f"Capability contract changed without a new version: {spec.id}/{spec.version}"
            )


def enabled(conn, extension):
    if extension is None:
        return True
    return bool(
        conn.execute(
            "SELECT 1 FROM domain_extension_states WHERE owner_id=%s AND extension_id=%s AND enabled",
            (db.OWNER, extension),
        ).fetchone()
    )


def installed_schema(conn, extension):
    return conn.execute(
        "SELECT version FROM domain_extension_schemas WHERE extension_id=%s",
        (extension,),
    ).fetchone()


def install_schema(conn, extension):
    spec = EXTENSIONS[extension]
    installed = installed_schema(conn, extension)
    if installed is None:
        spec.install(conn)
        conn.execute(
            "INSERT INTO domain_extension_schemas(extension_id,version) VALUES(%s,%s)",
            (extension, spec.schema_version),
        )
    elif installed["version"] != spec.schema_version:
        raise HTTPException(409, "扩展的数据库结构版本须先通过离线迁移更新")


def require_schema(conn, extension):
    if installed_schema(conn, extension) is None:
        raise HTTPException(404, "当前组织尚未安装此扩展资源")


def require_enabled(conn, extension):
    if not enabled(conn, extension):
        raise HTTPException(403, "此扩展当前未启用")


def definition(conn, capability_id, version):
    spec = CATALOG.get((capability_id, version))
    if spec is None:
        raise HTTPException(409, "此能力版本当前无已登记实现")
    require_enabled(conn, spec.extension)
    return spec


def authorize_subject(conn, bot_id, project, action):
    if project is not None:
        db.authorize_project(conn, project, bot_id)
    if bot_id is None:
        return
    profile = conn.execute(
        """SELECT v.profile->'organization_permissions' AS policy FROM bots b
           JOIN bot_profile_versions v ON (v.bot_id,v.id)=(b.id,b.current_profile_version_id)
           WHERE b.id=%s AND b.lifecycle='active' AND v.created_by=%s""",
        (bot_id, db.OWNER),
    ).fetchone()
    if profile is None:
        raise HTTPException(403, "此成员当前不能调用能力")
    policy = profile["policy"]
    denied = set(policy["action_denylist"])
    if (
        action in denied
        or "capability.execute" in denied
        or project is not None
        and (project not in policy["project_allowlist"] or "project.read" in denied)
    ):
        raise HTTPException(403, "当前 Profile 未授权该能力动作或项目")
    return policy


def binding(conn, ident, *, project, bot_id=None, action="execute"):
    grant = conn.execute(
        "SELECT * FROM capability_bindings WHERE id=%s AND owner_id=%s",
        (ident, db.OWNER),
    ).fetchone()
    if (
        not grant
        or grant["revoked_at"]
        or grant["project_id"] != project
        or bot_id is not None
        and grant["bot_id"] != bot_id
        or action not in grant["actions"]
    ):
        raise HTTPException(403, "能力未授权此成员、项目或动作")
    policy = authorize_subject(conn, grant["bot_id"], project, action)
    if f"capability.{grant['capability_id']}.{action}" in policy["action_denylist"]:
        raise HTTPException(403, "当前 Profile 禁止此能力动作")
    spec = definition(conn, grant["capability_id"], grant["version"])
    return grant, spec


def validate_scope(spec, project, actor, action):
    if actor not in spec.purposes or action not in spec.actions:
        raise HTTPException(403, "能力版本未声明此用途或动作")
    if spec.requires_project and project is None:
        raise HTTPException(403, "能力需要明确的项目范围")


def validate_input(spec, value):
    try:
        return spec.input_model.model_validate(value)
    except ValidationError as error:
        raise HTTPException(
            422,
            [
                {"path": ".".join(map(str, item["loc"])), "message": item["msg"]}
                for item in error.errors()
            ],
        ) from error


def task_target(conn, ident, *, project, bot_id, action):
    grant, spec = binding(conn, ident, project=project, bot_id=bot_id, action=action)
    validate_scope(spec, project, "task", action)
    if spec.risk != "R0":
        raise HTTPException(403, "任务 Worker 仅接收 R0 能力")
    return grant, spec


def task_parameters(task, grant, spec):
    return {
        "id": spec.id,
        "version": spec.version,
        "binding_id": str(grant["id"]),
        "action": task["capability_action"],
        "input": task["capability_input"],
    }


def chat_dispatch(conn, chat, user, bot_id, profile, *, attempt, previous):
    text = user["content"]["text"]
    selection = user["content"].get("capability")
    mode = profile.organization_context.response_mode
    project = chat["project_id"]
    if previous:
        row = conn.execute(
            "SELECT * FROM capability_invocations WHERE id=%s AND user_message_id=%s AND bot_id=%s",
            (previous, user["id"], bot_id),
        ).fetchone()
        if not row or row["status"] != "failed":
            raise HTTPException(409, "原能力调用不能重新执行")
        selection = {
            "binding_id": row["binding_id"],
            "action": row["action"],
            "input": row["input"],
        }
    if not selection and (
        mode == "model_runtime" or not text or user.get("attachments")
    ):
        return None, None

    pinned = profile.organization_permissions
    denied = set(pinned.action_denylist)
    if selection:
        action = selection["action"]
        grant, spec = binding(
            conn, selection["binding_id"], project=project, bot_id=bot_id, action=action
        )
        if {"capability.execute", action, f"capability.{spec.id}.{action}"} & denied:
            raise HTTPException(403, "会话固定 Profile 未授权该能力动作")
        candidates = [(grant, spec, selection["input"])]
    else:
        action = "execute"
        candidates = []
        default = []
        for row in conn.execute(
            """SELECT id,project_id FROM capability_bindings WHERE owner_id=%s AND bot_id=%s
               AND revoked_at IS NULL AND (%s::text IS NULL OR project_id IS NOT DISTINCT FROM %s)
               ORDER BY capability_id,project_id""",
            (db.OWNER, bot_id, project, project),
        ):
            scope = row["project_id"]
            if scope is not None and scope not in pinned.project_allowlist:
                continue
            try:
                grant, spec = binding(conn, row["id"], project=scope, bot_id=bot_id)
                validate_scope(spec, scope, "chat", action)
            except HTTPException:
                continue
            if {
                "capability.execute",
                action,
                f"capability.{spec.id}.{action}",
            } & denied:
                continue
            payload = spec.match(text) if spec.match else None
            if payload is not None:
                candidates.append((grant, spec, payload))
            elif mode == "deterministic_service" and spec.default_text_field:
                default.append((grant, spec, {spec.default_text_field: text}))
        candidates = candidates or default
    if not candidates:
        if mode == "deterministic_service" and project is not None:
            return Result(
                status="needs_input", text="请选择此成员已授权的能力，再提供所需输入。"
            ), None
        return None, None
    if len(candidates) > 1 or candidates[0][0]["project_id"] != project:
        return Result(
            status="needs_input",
            text="请确认已授权项目和能力后再提交。",
            data={
                "options": [
                    {
                        "binding_id": str(row["id"]),
                        "project_id": row["project_id"],
                        "capability_id": spec.id,
                        "title": spec.title,
                    }
                    for row, spec, _ in candidates
                ],
            },
        ), None
    grant, spec, values = candidates[0]
    item = execute(
        conn,
        spec,
        values,
        key=f"chat:{user['id']}:{bot_id}:{attempt}",
        actor="chat",
        project=project,
        action=action,
        grant=grant,
        attempt=attempt,
        conversation_id=chat["id"],
        user_message_id=user["id"],
        parent_id=previous,
    )
    return Result.model_validate(item["result"]), item["id"]


def invocation_view(conn, item):
    return {
        **{
            k: item[k]
            for k in (
                "id",
                "bot_id",
                "project_id",
                "actor",
                "action",
                "capability_id",
                "version",
                "binding_id",
                "attempt",
                "status",
                "result",
                "task_run_id",
                "created_at",
                "ended_at",
                "tool_grant_id",
                "conversation_id",
                "user_message_id",
                "approval_id",
                "parent_id",
                "input_digest",
            )
        },
        "evidence": conn.execute(
            "SELECT id,kind,source_ref,sha256 FROM capability_evidence WHERE invocation_id=%s ORDER BY kind,source_ref",
            (item["id"],),
        ).fetchall(),
    }


def execute(
    conn,
    spec,
    values,
    *,
    key,
    actor,
    project,
    action="execute",
    grant=None,
    attempt=1,
    conversation_id=None,
    user_message_id=None,
    task_run_id=None,
    tool_grant_id=None,
    approval_id=None,
    parent_id=None,
):
    validate_scope(spec, project, actor, action)
    bot_id = grant["bot_id"] if grant else None
    binding_id = grant["id"] if grant else None
    if grant is not None:
        current, registered = binding(
            conn, binding_id, project=project, bot_id=bot_id, action=action
        )
        if spec != registered or current["version"] != spec.version:
            raise HTTPException(409, "能力授权版本已变化")
    else:
        if actor != "owner" or not spec.owner_action:
            raise HTTPException(403, "请选用已授权的能力绑定")
        authorize_subject(conn, None, project, action)
        require_enabled(conn, spec.extension)
    if actor == "tool":
        active = conn.execute(
            """SELECT id FROM capability_tool_grants WHERE id=%s AND binding_id=%s
               AND tool_id=%s AND revoked_at IS NULL""",
            (tool_grant_id, binding_id, spec.tool_id),
        ).fetchone()
        if not active:
            raise HTTPException(403, "工具授权已撤销或不适用于此绑定")
    if (
        actor == "chat"
        and not conn.execute(
            """SELECT 1 FROM conversations c JOIN messages m ON m.conversation_id=c.id
           WHERE c.id=%s AND c.owner_id=%s AND c.project_id IS NOT DISTINCT FROM %s
             AND m.id=%s AND m.sender_id=c.owner_id AND m.sender_type='owner'""",
            (conversation_id, db.OWNER, project, user_message_id),
        ).fetchone()
    ):
        raise HTTPException(403, "会话和消息与该能力范围不符")
    if (
        actor == "task"
        and not conn.execute(
            """SELECT 1 FROM task_runs r JOIN tasks t ON t.id=r.task_id
           WHERE r.id=%s AND t.project_id=%s AND t.assignee_bot_id=%s""",
            (task_run_id, project, bot_id),
        ).fetchone()
    ):
        raise HTTPException(403, "任务执行与该能力范围不符")
    payload = validate_input(spec, values)
    payload_json = payload.model_dump(mode="json")
    command = jsonable_encoder(
        (
            spec.id,
            spec.version,
            actor,
            bot_id,
            project,
            action,
            binding_id,
            tool_grant_id,
            conversation_id,
            user_message_id,
            task_run_id,
            approval_id,
            parent_id,
            payload_json,
            attempt,
        )
    )
    digest = hashlib.sha256(
        json.dumps(command, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,69))", (key,))
    prior = conn.execute(
        "SELECT * FROM capability_invocations WHERE owner_id=%s AND command_key=%s",
        (db.OWNER, key),
    ).fetchone()
    if prior:
        if prior["input_digest"] != digest:
            raise HTTPException(409, "此命令标识已用于不同的能力调用")
        return invocation_view(conn, prior)
    approved = None
    if spec.risk != "R0":
        from .approvals import require_execution

        approved = require_execution(
            conn,
            approval_id,
            project=project,
            bot_id=bot_id,
            action=action,
            resource_type="capability",
            resource_id=spec.id,
            resource_version=str(spec.version),
            parameters=payload_json,
            risk=spec.risk,
        )
    ident = uuid4()
    context = Context(
        db.OWNER,
        bot_id,
        project,
        actor,
        action,
        spec.id,
        spec.version,
        ident,
        attempt,
        binding_id,
        conversation_id,
        user_message_id,
        task_run_id,
        tool_grant_id,
        approval_id,
    )
    conn.execute(
        """INSERT INTO capability_invocations
             (id,owner_id,bot_id,project_id,actor,action,capability_id,version,binding_id,
              tool_grant_id,conversation_id,user_message_id,task_run_id,approval_id,parent_id,
              attempt,command_key,input_digest,input,status)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'running')""",
        (
            ident,
            db.OWNER,
            bot_id,
            project,
            actor,
            action,
            spec.id,
            spec.version,
            binding_id,
            tool_grant_id,
            conversation_id,
            user_message_id,
            task_run_id,
            approval_id,
            parent_id,
            attempt,
            key,
            digest,
            Jsonb(payload_json),
        ),
    )
    try:
        with conn.transaction():
            result = Result.model_validate(spec.execute(conn, context, payload))
            if result.status == "handled":
                result.data = spec.output_model.model_validate(result.data).model_dump(
                    mode="json"
                )
                if result.artifact and not any(
                    ref.source_ref == str(result.artifact.source_id)
                    and ref.sha256 == result.artifact.source_digest
                    for ref in result.evidence
                ):
                    raise ValueError("Artifact is missing its declared source evidence")
                if approved:
                    from .approvals import audit

                    conn.execute(
                        "UPDATE approvals SET status='executed' WHERE id=%s",
                        (approval_id,),
                    )
                    audit(conn, approved, "executed", "能力执行回执已核验")
            for evidence in result.evidence:
                if evidence.kind not in spec.evidence_kinds:
                    raise ValueError("Evidence type not declared for capability")
                conn.execute(
                    "INSERT INTO capability_evidence(invocation_id,kind,source_ref,sha256) VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                    (ident, evidence.kind, evidence.source_ref, evidence.sha256),
                )
    except HTTPException as error:
        result = Result(
            status="blocked" if error.status_code in (403, 409) else "failed",
            text=error.detail
            if isinstance(error.detail, str)
            else "能力拒绝了本次请求",
        )
    except ValueError:
        result = Result(status="failed", text="能力输出未通过契约核验")
    item = conn.execute(
        """UPDATE capability_invocations SET status=%s,result=%s,ended_at=now() WHERE id=%s RETURNING *""",
        (
            "failed" if result.status in ("blocked", "failed") else "completed",
            Jsonb(result.model_dump(mode="json")),
            ident,
        ),
    ).fetchone()
    db.emit(
        conn,
        "capability." + item["status"],
        "capability_invocation",
        ident,
        actor=actor,
        project=project,
        correlation=user_message_id or task_run_id,
        payload={
            "capability_id": spec.id,
            "version": spec.version,
            "result_status": result.status,
        },
    )
    return invocation_view(conn, item)


class ExtensionState(m.Input):
    enabled: bool
    expected_revision: int = Field(ge=0)


@router.get("/domain-extensions")
def extensions(conn: Conn) -> list[dict]:
    states = {
        row["extension_id"]: row
        for row in conn.execute(
            "SELECT extension_id,enabled,revision FROM domain_extension_states WHERE owner_id=%s",
            (db.OWNER,),
        )
    }
    return [
        {
            "id": ext,
            "title": spec.title,
            "enabled": states.get(ext, {}).get("enabled", False),
            "revision": states.get(ext, {}).get("revision", 0),
        }
        for ext, spec in EXTENSIONS.items()
    ]


@router.put("/domain-extensions/{extension_id}/enabled")
def toggle(
    extension_id: str, body: ExtensionState, conn: Conn, key: RequiredKey
) -> dict:
    if extension_id not in EXTENSIONS:
        raise HTTPException(404, "未登记的扩展")

    def change():
        prior = conn.execute(
            "SELECT revision FROM domain_extension_states WHERE owner_id=%s AND extension_id=%s FOR UPDATE",
            (db.OWNER, extension_id),
        ).fetchone()
        if body.expected_revision != (prior["revision"] if prior else 0):
            raise HTTPException(409, "扩展状态已变化")
        if body.enabled:
            install_schema(conn, extension_id)
        row = conn.execute(
            """INSERT INTO domain_extension_states(owner_id,extension_id,enabled,revision)
               VALUES(%s,%s,%s,%s) ON CONFLICT(owner_id,extension_id) DO UPDATE
               SET enabled=excluded.enabled,revision=excluded.revision RETURNING *""",
            (db.OWNER, extension_id, body.enabled, body.expected_revision + 1),
        ).fetchone()
        db.emit(
            conn,
            "extension.updated",
            "organization",
            db.OWNER,
            payload={"extension_id": extension_id, "enabled": body.enabled},
        )
        return row

    return db.once(conn, key, f"extension/{extension_id}", body, change)


@router.get("/capabilities", response_model=list[VersionView])
def directory(conn: Conn):
    return [
        spec.manifest() for spec in CATALOG.values() if enabled(conn, spec.extension)
    ]


@router.get("/capabilities/{capability_id}/versions/{version}")
def version_manifest(capability_id: m.Short, version: int, conn: Conn) -> dict:
    row = conn.execute(
        "SELECT manifest FROM capability_versions WHERE capability_id=%s AND version=%s",
        (capability_id, version),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "未找到能力版本契约")
    return row["manifest"]


class Grant(m.Input):
    capability_id: m.Short
    version: int = Field(gt=0)
    project_id: m.Project | None
    actions: list[m.Short] = Field(min_length=1, max_length=20)
    reason: m.Short


@router.get("/bots/{bot_id}/capability-bindings", response_model=list[BindingView])
def grants(bot_id: UUID, conn: Conn):
    return conn.execute(
        """SELECT b.*, COALESCE((SELECT jsonb_agg(t ORDER BY t.granted_at,t.id)
               FROM capability_tool_grants t WHERE t.binding_id=b.id),'[]') AS tool_grants
           FROM capability_bindings b WHERE b.owner_id=%s AND b.bot_id=%s
             AND (b.project_id IS NULL OR EXISTS (SELECT 1 FROM current_owner_projects p
                  WHERE p.owner_id=b.owner_id AND p.project_id=b.project_id))
           ORDER BY b.granted_at DESC,b.id""",
        (db.OWNER, bot_id),
    ).fetchall()


@router.post(
    "/bots/{bot_id}/capability-bindings", status_code=201, response_model=BindingView
)
def grant_capability(bot_id: UUID, body: Grant, conn: Conn, key: RequiredKey):
    spec = definition(conn, body.capability_id, body.version)
    if (
        spec.requires_project
        and body.project_id is None
        or not set(body.actions) <= set(spec.actions)
    ):
        raise HTTPException(422, "授权范围或动作与能力声明不符")
    for action in body.actions:
        authorize_subject(conn, bot_id, body.project_id, action)

    def save():
        prior = conn.execute(
            """SELECT id FROM capability_bindings WHERE owner_id=%s AND bot_id=%s
               AND project_id IS NOT DISTINCT FROM %s AND capability_id=%s AND revoked_at IS NULL""",
            (db.OWNER, bot_id, body.project_id, spec.id),
        ).fetchone()
        if prior:
            raise HTTPException(409, "已有有效授权，请先撤销再授予")
        result = conn.execute(
            """INSERT INTO capability_bindings(owner_id,bot_id,project_id,capability_id,version,actions,grant_reason)
               VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
            (
                db.OWNER,
                bot_id,
                body.project_id,
                spec.id,
                spec.version,
                sorted(set(body.actions)),
                body.reason,
            ),
        ).fetchone()
        db.emit(
            conn,
            "capability.granted",
            "bot",
            bot_id,
            project=body.project_id,
            payload={
                "binding_id": result["id"],
                "capability_id": spec.id,
                "version": spec.version,
            },
        )
        return result

    return db.once(conn, key, f"capability.grant/{bot_id}", body, save)


@router.post(
    "/bots/{bot_id}/capability-bindings/{binding_id}/revoke", response_model=BindingView
)
def revoke(
    bot_id: UUID, binding_id: UUID, body: m.Action, conn: Conn, key: RequiredKey
):
    row = conn.execute(
        "SELECT * FROM capability_bindings WHERE (id,bot_id,owner_id)=(%s,%s,%s)",
        (binding_id, bot_id, db.OWNER),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "未找到此成员的能力授权")
    authorize_subject(conn, None, row["project_id"], "")

    def save():
        updated = conn.execute(
            """UPDATE capability_bindings SET revoked_at=now(),revoke_reason=%s
               WHERE id=%s AND revoked_at IS NULL RETURNING *""",
            (body.reason, binding_id),
        ).fetchone()
        if updated is None:
            raise HTTPException(409, "此授权已经撤销")
        conn.execute(
            "UPDATE capability_tool_grants SET revoked_at=now() WHERE binding_id=%s AND revoked_at IS NULL",
            (binding_id,),
        )
        db.emit(
            conn,
            "capability.revoked",
            "bot",
            bot_id,
            project=row["project_id"],
            payload={"binding_id": binding_id},
        )
        return updated

    return db.once(conn, key, f"capability.revoke/{binding_id}", body, save)


class ToolGrant(m.Input):
    tool_id: m.Short
    reason: m.Short


@router.post(
    "/bots/{bot_id}/capability-bindings/{binding_id}/tools",
    status_code=201,
    response_model=ToolView,
)
def grant_tool(
    bot_id: UUID, binding_id: UUID, body: ToolGrant, conn: Conn, key: RequiredKey
):
    row = conn.execute(
        "SELECT project_id FROM capability_bindings WHERE (id,bot_id,owner_id)=(%s,%s,%s)",
        (binding_id, bot_id, db.OWNER),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "未找到此成员的能力授权")
    _, spec = binding(conn, binding_id, project=row["project_id"], bot_id=bot_id)
    if spec.tool_id != body.tool_id or "tool" not in spec.purposes:
        raise HTTPException(403, "工具与能力契约不匹配")

    def save():
        result = conn.execute(
            """INSERT INTO capability_tool_grants(binding_id,tool_id,reason)
               VALUES(%s,%s,%s) ON CONFLICT DO NOTHING RETURNING *""",
            (binding_id, body.tool_id, body.reason),
        ).fetchone()
        if result is None:
            raise HTTPException(409, "此工具已有有效授权")
        db.emit(
            conn,
            "tool.granted",
            "bot",
            bot_id,
            project=row["project_id"],
            payload={"tool_grant_id": result["id"]},
        )
        return result

    return db.once(conn, key, f"tool.grant/{binding_id}", body, save)


@router.post(
    "/bots/{bot_id}/capability-bindings/{binding_id}/tools/{grant_id}/revoke",
    response_model=ToolView,
)
def revoke_tool(
    bot_id: UUID,
    binding_id: UUID,
    grant_id: UUID,
    body: m.Action,
    conn: Conn,
    key: RequiredKey,
):
    row = conn.execute(
        "SELECT project_id FROM capability_bindings WHERE (id,bot_id,owner_id)=(%s,%s,%s)",
        (binding_id, bot_id, db.OWNER),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "未找到此成员的能力授权")
    authorize_subject(conn, None, row["project_id"], "")

    def save():
        result = conn.execute(
            """UPDATE capability_tool_grants SET revoked_at=now() WHERE id=%s AND binding_id=%s
               AND revoked_at IS NULL RETURNING *""",
            (grant_id, binding_id),
        ).fetchone()
        if result is None:
            raise HTTPException(409, "此工具授权已撤销或不属于此绑定")
        db.emit(
            conn,
            "tool.revoked",
            "bot",
            bot_id,
            project=row["project_id"],
            payload={"tool_grant_id": grant_id, "reason": body.reason},
        )
        return result

    return db.once(conn, key, f"tool.revoke/{grant_id}", body, save)


class Invoke(m.Input):
    capability_id: m.Short
    version: int = Field(gt=0)
    project_id: m.Project | None
    input: dict
    binding_id: UUID | None = None
    tool_grant_id: UUID | None = None
    approval_id: UUID | None = None
    action: m.Short = "execute"


@router.post("/capability-invocations", status_code=201, response_model=InvocationView)
def invoke(body: Invoke, conn: Conn, key: RequiredKey):
    if body.binding_id:
        grant, spec = binding(
            conn, body.binding_id, project=body.project_id, action=body.action
        )
        if (spec.id, spec.version) != (body.capability_id, body.version):
            raise HTTPException(403, "请求版本与实际授权不一致")
    else:
        grant, spec = None, definition(conn, body.capability_id, body.version)
    return execute(
        conn,
        spec,
        body.input,
        key=f"direct:{key}",
        actor="tool" if body.tool_grant_id else "owner",
        project=body.project_id,
        action=body.action,
        grant=grant,
        tool_grant_id=body.tool_grant_id,
        approval_id=body.approval_id,
    )


@router.get("/capability-invocations/{invocation_id}", response_model=InvocationView)
def invocation(invocation_id: UUID, conn: Conn):
    row = conn.execute(
        "SELECT * FROM capability_invocations WHERE id=%s AND owner_id=%s",
        (invocation_id, db.OWNER),
    ).fetchone()
    if not row:
        raise HTTPException(404, "找不到原能力调用")
    authorize_subject(conn, None, row["project_id"], row["action"])
    return invocation_view(conn, row)
