"""Static Agent type discovery and explicit Owner registration of local runtime instances."""

import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from threading import Lock
from time import monotonic
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field, StringConstraints

from . import db, dsh_agent, dsh_bridge
from . import models as m
from .codex_runtime_adapter import codex_runtime
from .dependencies import Conn, RequiredKey
from .dsh_runtime_adapter import DshRuntimeAdapter, dsh_runtime
from .runtime_contract import AdapterError, AgentRuntimeAdapter, RuntimeHealth
from .turn_based_adapter import turn_based


class AgentProvider(BaseModel):
    id: str
    display_name: str


class AgentType(BaseModel):
    id: str
    provider_id: str
    display_name: str
    adapter_id: str
    contract_version: int
    declared_capabilities: dict[str, bool]


class RuntimeInstance(BaseModel):
    id: UUID
    agent_type_id: str
    adapter_id: str
    instance_key: str
    display_name: str
    revision: int = 1
    enabled: bool
    dsh_profile_id: str | None = None
    removed_at: datetime | None = None
    health: RuntimeHealth
    declared_capabilities: dict[str, bool]
    effective_capabilities: dict[str, bool | None]


class InstanceConfiguration(BaseModel):
    configuration_schema: dict
    choices: dict
    high_permission_modes: tuple[str, ...]


class DshProfile(BaseModel):
    id: str
    name: str
    directory: str
    plugin_version: str
    runtime_instance_id: UUID | None = None


class DshProfiles(BaseModel):
    profiles: list[DshProfile]
    issues: list[dsh_bridge.Issue]
    marketplace: str = dsh_bridge.MARKETPLACE


class DshConnection(m.Input):
    profile_id: Annotated[str, StringConstraints(pattern=dsh_bridge.PROFILE_ID)]
    legacy_instance_id: UUID | None = None


class BindingReference(BaseModel):
    bot_id: UUID
    bot_name: str
    binding_id: UUID
    editable: bool


class TaskReference(BaseModel):
    id: UUID
    title: str


class ConnectionUse(BaseModel):
    bots: list[BindingReference]
    tasks: list[TaskReference]
    unsettled_sessions: int
    has_history: bool


class RemovedConnection(BaseModel):
    preserved: bool


@dataclass(frozen=True)
class RegistryAdapter:
    connection_ref: str
    describe: Callable[[], dict[str, bool]]
    health: Callable[[], RuntimeHealth]
    runtime: AgentRuntimeAdapter | None = None
    probe_slot: Lock = field(default_factory=Lock, compare=False, repr=False)


DSH_PROVIDER = AgentProvider(id="dsh", display_name="DeepSeek Harness")
DSH_TYPE = "dsh.desktop"
DSH_ADAPTER = dsh_runtime.adapter_id
CODEX_PROVIDER = AgentProvider(id="codex", display_name="OpenAI Codex")
CODEX_TYPE = "codex.app_server"
TURN_PROVIDER = AgentProvider(id="pao", display_name="PAO")
TURN_TYPE = "pao.turn_based"
TURN_INSTANCE_KEY = "turn-based-controlled"
PROVIDERS = {
    provider.id: provider for provider in (DSH_PROVIDER, CODEX_PROVIDER, TURN_PROVIDER)
}
ADAPTERS = {
    DSH_ADAPTER: RegistryAdapter(
        "dsh.desktop.local", dsh_runtime.describe, dsh_runtime.health, dsh_runtime
    ),
    codex_runtime.adapter_id: RegistryAdapter(
        "codex.app_server.local",
        codex_runtime.describe,
        codex_runtime.health,
        codex_runtime,
    ),
    turn_based.adapter_id: RegistryAdapter(
        "pao.turn_based.local",
        turn_based.describe,
        turn_based.health,
        turn_based,
    ),
}
TYPES = {
    DSH_TYPE: AgentType(
        id=DSH_TYPE,
        provider_id=DSH_PROVIDER.id,
        display_name="DSH Desktop",
        adapter_id=DSH_ADAPTER,
        contract_version=1,
        declared_capabilities=ADAPTERS[DSH_ADAPTER].describe(),
    ),
    CODEX_TYPE: AgentType(
        id=CODEX_TYPE,
        provider_id=CODEX_PROVIDER.id,
        display_name="Codex App Server",
        adapter_id=codex_runtime.adapter_id,
        contract_version=1,
        declared_capabilities=codex_runtime.describe(),
    ),
    TURN_TYPE: AgentType(
        id=TURN_TYPE,
        provider_id=TURN_PROVIDER.id,
        display_name="受控逐轮 Adapter",
        adapter_id=turn_based.adapter_id,
        contract_version=1,
        declared_capabilities=turn_based.describe(),
    ),
}
OBSERVATION_SECONDS = 30
PROBE_TIMEOUT_SECONDS = 2
observations: dict[UUID, tuple[RuntimeHealth, float]] = {}
dsh_probe_slots: dict[UUID, Lock] = {}
probe_executor = ThreadPoolExecutor(
    max_workers=4, thread_name_prefix="pao-runtime-probe"
)
router = APIRouter(prefix="/agent-runtime", tags=["运行目录"])


def register_adapters(conn):
    for kind in agent_types():
        conn.execute(
            """INSERT INTO runtime_adapter_registrations (agent_type_id, adapter_id, connection_ref)
               VALUES (%s, %s, %s) ON CONFLICT DO NOTHING""",
            (kind.id, kind.adapter_id, ADAPTERS[kind.adapter_id].connection_ref),
        )


def turn_based_enabled():
    return os.environ.get("PAO_ENABLE_TURN_BASED") == "1"


def instance_enabled(row):
    return (
        row["enabled"]
        and not row.get("removed_at")
        and (row["agent_type_id"] != TURN_TYPE or turn_based_enabled())
    )


def registered_adapter(row):
    kind = TYPES.get(row["agent_type_id"])
    adapter = ADAPTERS.get(row["adapter_id"])
    if (
        not adapter
        or not kind
        or row["adapter_id"] != kind.adapter_id
        or row["connection_ref"] != adapter.connection_ref
    ):
        raise HTTPException(409, "运行实例配置未注册")
    if kind.id == DSH_TYPE:
        runtime = DshRuntimeAdapter(row.get("dsh_profile_id") or "")
        return replace(
            adapter,
            health=runtime.health,
            runtime=runtime,
            probe_slot=dsh_probe_slots.setdefault(row["id"], Lock()),
        )
    return adapter


def get_instance(conn, instance_id):
    row = conn.execute(
        "SELECT * FROM runtime_instances WHERE owner_id=%s AND id=%s",
        (db.OWNER, instance_id),
    ).fetchone()
    if not row:
        raise HTTPException(404, "未找到运行实例")
    return row


def current_health(row):
    identity = row["id"]
    if not instance_enabled(row):
        observations.pop(identity, None)
        return RuntimeHealth(enabled=False, status="unknown", reason="disabled")
    cached = observations.get(identity)
    if cached is None:
        return RuntimeHealth(enabled=True, status="unknown", reason="not_checked")
    health, deadline = cached
    if monotonic() < deadline:
        return health
    return health.model_copy(
        update={
            "status": "unknown",
            "reason": "expired",
            "observed_capabilities": {},
            "observed_permission_modes": None,
            "error": None,
        }
    )


def instance_view(row):
    adapter = registered_adapter(row)
    health = current_health(row)
    declared = adapter.describe()
    return RuntimeInstance(
        **{**row, "enabled": instance_enabled(row)},
        health=health,
        declared_capabilities=declared,
        effective_capabilities={
            key: health.observed_capabilities.get(key) if supported else False
            for key, supported in declared.items()
        },
    )


def refresh_health(row):
    adapter = registered_adapter(row)
    slot = adapter.probe_slot
    if not instance_enabled(row) or not slot.acquire(blocking=False):
        return current_health(row)
    future = None
    try:
        future = probe_executor.submit(adapter.health)
        try:
            result = future.result(timeout=PROBE_TIMEOUT_SECONDS)
        except TimeoutError:
            result = RuntimeHealth(
                enabled=True,
                status="unavailable",
                reason="timeout",
                error=AdapterError("runtime_unavailable", "运行实例健康探测超时").error,
            )
        except AdapterError as error:
            result = RuntimeHealth(
                enabled=True,
                status="unavailable",
                reason="probe_failed",
                error=error.error,
            )
        except (
            HTTPException,
            OSError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
        ):
            result = RuntimeHealth(
                enabled=True,
                status="unavailable",
                reason="probe_failed",
                error=AdapterError("configuration_error", "无法校验运行实例目录").error,
            )
        observed_at = datetime.now(UTC)
        health = result.model_copy(
            update={
                "observed_at": observed_at,
                "expires_at": observed_at + timedelta(seconds=OBSERVATION_SECONDS),
            }
        )
        observations[row["id"]] = health, monotonic() + OBSERVATION_SECONDS
        return health
    finally:
        if future is None:
            slot.release()
        else:
            # A stalled transport only holds its own adapter's probe slot.
            future.add_done_callback(lambda _: slot.release())


@router.get("/providers", response_model=list[AgentProvider])
def providers():
    return [
        provider
        for provider in PROVIDERS.values()
        if provider.id != TURN_PROVIDER.id or turn_based_enabled()
    ]


@router.get("/types", response_model=list[AgentType])
def agent_types():
    return [
        kind for kind in TYPES.values() if kind.id != TURN_TYPE or turn_based_enabled()
    ]


@router.get("/instances", response_model=list[RuntimeInstance])
def instances(conn: Conn, response: Response):
    response.headers["Cache-Control"] = "no-store"
    rows = conn.execute(
        "SELECT * FROM runtime_instances WHERE owner_id=%s AND removed_at IS NULL ORDER BY display_name, id",
        (db.OWNER,),
    ).fetchall()
    return [instance_view(row) for row in rows]


@router.get("/instances/{instance_id}", response_model=RuntimeInstance)
def instance(instance_id: UUID, conn: Conn, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return instance_view(get_instance(conn, instance_id))


@router.get("/instances/{instance_id}/health", response_model=RuntimeHealth)
def health(instance_id: UUID, response: Response):
    with db.transaction() as conn:
        row = get_instance(conn, instance_id)
    response.headers["Cache-Control"] = "no-store"
    return refresh_health(row)


@router.get(
    "/instances/{instance_id}/configuration", response_model=InstanceConfiguration
)
def configuration(instance_id: UUID):
    with db.transaction() as conn:
        row = get_instance(conn, instance_id)
        entry = registered_adapter(row)
    if not instance_enabled(row):
        raise HTTPException(409, "此运行连接已停用或移除")
    if entry.runtime is None:
        raise HTTPException(409, "此运行实例没有已登记的配置契约")
    try:
        return InstanceConfiguration(
            configuration_schema=entry.runtime.configuration_schema(),
            choices=entry.runtime.configuration_choices(),
            high_permission_modes=entry.runtime.high_permission_modes,
        )
    except AdapterError as error:
        raise HTTPException(409, error.error.message) from error


class RegisterInstance(m.Input):
    agent_type_id: m.Short
    instance_key: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{1,63}$")]
    display_name: m.Short
    enabled: bool = True


class InstanceState(m.Input):
    enabled: bool
    expected_revision: int = Field(ge=1)
    reason: m.Short


def create_instance(conn, body):
    kind = next((item for item in agent_types() if item.id == body.agent_type_id), None)
    if not kind:
        raise HTTPException(422, "未登记或不可配置的 Agent 类型")
    register_adapters(conn)
    adapter = ADAPTERS[kind.adapter_id]
    row = conn.execute(
        """INSERT INTO runtime_instances(owner_id,agent_type_id,adapter_id,instance_key,display_name,enabled,connection_ref)
           VALUES(%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(owner_id,instance_key) DO NOTHING RETURNING *""",
        (
            db.OWNER,
            kind.id,
            kind.adapter_id,
            body.instance_key,
            body.display_name,
            body.enabled,
            adapter.connection_ref,
        ),
    ).fetchone()
    if row is None:
        raise HTTPException(409, "此运行实例标识已存在")
    db.emit(
        conn,
        "runtime.instance.registered",
        "runtime_instance",
        row["id"],
        payload={"agent_type_id": kind.id, "enabled": row["enabled"]},
    )
    return instance_view(row)


@router.post("/instances", status_code=201, response_model=RuntimeInstance)
def register_instance(body: RegisterInstance, conn: Conn, key: RequiredKey):
    return db.once(
        conn,
        key,
        "runtime.instance.register",
        body,
        lambda: create_instance(conn, body),
    )


@router.put("/instances/{instance_id}/enabled", response_model=RuntimeInstance)
def set_instance_state(
    instance_id: UUID, body: InstanceState, conn: Conn, key: RequiredKey
):
    instance = get_instance(conn, instance_id)

    def save():
        if instance["removed_at"]:
            raise HTTPException(409, "此运行连接已移除")
        if instance["revision"] != body.expected_revision:
            raise HTTPException(409, "运行实例状态已变化")
        if body.enabled and not instance_enabled({**instance, "enabled": True}):
            raise HTTPException(403, "当前环境未授权此运行类型")
        updated = conn.execute(
            """UPDATE runtime_instances SET enabled=%s,revision=revision+1
               WHERE id=%s RETURNING *""",
            (body.enabled, instance_id),
        ).fetchone()
        observations.pop(instance_id, None)
        db.emit(
            conn,
            "runtime.instance.state_changed",
            "runtime_instance",
            instance_id,
            payload={
                "enabled": body.enabled,
                "revision": updated["revision"],
                "reason": body.reason,
            },
        )
        return instance_view(updated)

    return db.once(conn, key, f"runtime.instance.state/{instance_id}", body, save)


def dsh_registrations(conn):
    return conn.execute(
        """SELECT * FROM runtime_instances WHERE owner_id=%s AND agent_type_id=%s
           AND removed_at IS NULL ORDER BY display_name,id""",
        (db.OWNER, DSH_TYPE),
    ).fetchall()


def native_history(conn, row):
    return conn.execute(
        """SELECT id,native_session_id,working_directory,closed_at,
                  selection->'permission_snapshot'->>'preset' AS preset
           FROM agent_sessions WHERE runtime_instance_id=%s AND native_session_id IS NOT NULL
           ORDER BY closed_at NULLS FIRST,last_activity_at DESC""",
        (row["id"],),
    ).fetchall()


def history_fits(bridge, history):
    return all(
        session["native_session_id"] == f"{bridge.session_prefix}{session['id']}"
        and session["preset"] == bridge.agent_preset
        for session in history
    )


def proves_history(bridge, history):
    if not history or not history_fits(bridge, history):
        return False
    session = history[0]
    with dsh_agent.use_bridge(bridge):
        try:
            return bool(
                dsh_agent.verify_scope(
                    session["native_session_id"], session["working_directory"]
                )
            )
        except dsh_agent.DSHErr:
            return False


def attach_profile(conn, row, bridge, *, automatic):
    result = conn.execute(
        """UPDATE runtime_instances SET dsh_profile_id=%s,revision=revision+1
           WHERE id=%s AND dsh_profile_id IS NULL RETURNING *""",
        (bridge.instance_id, row["id"]),
    ).fetchone()
    observations.pop(row["id"], None)
    db.emit(
        conn,
        "runtime.instance.profile_linked",
        "runtime_instance",
        row["id"],
        payload={"automatic": automatic},
    )
    return result


def adopt_legacy_connections(conn, bridges):
    rows = dsh_registrations(conn)
    claimed = {row["dsh_profile_id"] for row in rows if row["dsh_profile_id"]}
    legacy = [row for row in rows if row["dsh_profile_id"] is None]
    if not legacy:
        return
    removed = {
        row["profile"]
        for row in conn.execute(
            """SELECT payload->>'dsh_profile_id' AS profile FROM event_outbox
           WHERE event_type='runtime.instance.removed' AND payload ? 'dsh_profile_id'"""
        )
    }
    available = [
        bridge for bridge in bridges if bridge.instance_id not in claimed | removed
    ]
    matches = []
    for row in legacy:
        history = native_history(conn, row)
        if not history and len(rows) == len(bridges) == 1 and available:
            matches.append((row, available[0]))
        elif history:
            verified = [
                bridge for bridge in available if proves_history(bridge, history)
            ]
            if len(verified) == 1:
                matches.append((row, verified[0]))
    for row, bridge in matches:
        if sum(other.instance_id == bridge.instance_id for _, other in matches) == 1:
            attach_profile(conn, row, bridge, automatic=True)


def recover_legacy_connections():
    with db.transaction() as conn:
        if not any(row["dsh_profile_id"] is None for row in dsh_registrations(conn)):
            return
    discovery = dsh_bridge.discover()
    if discovery.bridges:
        with db.command() as conn:
            adopt_legacy_connections(conn, discovery.bridges)


@router.get("/dsh/profiles", response_model=DshProfiles)
def dsh_profiles(conn: Conn, response: Response):
    response.headers["Cache-Control"] = "no-store"
    discovery = dsh_bridge.discover()
    registered = {row["dsh_profile_id"]: row["id"] for row in dsh_registrations(conn)}
    return DshProfiles(
        profiles=[
            DshProfile(
                id=bridge.instance_id,
                name=bridge.profile,
                directory=bridge.profile_directory,
                plugin_version=bridge.plugin_version,
                runtime_instance_id=registered.get(bridge.instance_id),
            )
            for bridge in discovery.bridges
        ],
        issues=discovery.issues,
    )


def connect_profile(conn, body):
    discovery = dsh_bridge.discover()
    bridge = next(
        (item for item in discovery.bridges if item.instance_id == body.profile_id),
        None,
    )
    if bridge is None:
        issue = next(
            (
                item
                for item in discovery.issues
                if item.profile_id in (None, body.profile_id)
            ),
            None,
        )
        raise HTTPException(
            503,
            f"{issue.message}。{issue.action}"
            if issue
            else "此 DSH Profile 已离线，请重新检测",
        )
    if body.legacy_instance_id is None:
        adopt_legacy_connections(conn, discovery.bridges)
    rows = dsh_registrations(conn)
    existing = next(
        (row for row in rows if row["dsh_profile_id"] == bridge.instance_id), None
    )
    if existing:
        if body.legacy_instance_id not in (None, existing["id"]):
            raise HTTPException(
                409, "此 Profile 已有连接。可将 Bot 改绑到该连接，再移除旧登记。"
            )
        return instance_view(existing)
    if body.legacy_instance_id:
        old = next((row for row in rows if row["id"] == body.legacy_instance_id), None)
        if old is None or old["dsh_profile_id"]:
            raise HTTPException(409, "此旧登记已关联或移除，请重新读取连接")
        if not history_fits(bridge, native_history(conn, old)):
            raise HTTPException(
                409, "此 Profile 与旧会话范围不符。请为 Bot 改绑，原历史仍可回查。"
            )
        return instance_view(attach_profile(conn, old, bridge, automatic=False))
    ident = create_instance(
        conn,
        RegisterInstance(
            agent_type_id=DSH_TYPE,
            instance_key=f"dsh-{uuid4().hex}",
            display_name=f"DSH Desktop · {bridge.profile}",
        ),
    ).id
    return instance_view(
        attach_profile(conn, get_instance(conn, ident), bridge, automatic=False)
    )


@router.post("/dsh/connections", response_model=RuntimeInstance)
def connect_dsh(body: DshConnection, conn: Conn, key: RequiredKey):
    return db.once(
        conn, key, "runtime.dsh.connect", body, lambda: connect_profile(conn, body)
    )


def unsettled_sessions(conn, sessions):
    return conn.execute(
        """SELECT count(*) AS count FROM agent_sessions s WHERE s.id=ANY(%s) AND (
           s.lease_id IS NOT NULL OR s.status='unknown_outcome'
           OR EXISTS (SELECT 1 FROM agent_invocations a WHERE a.agent_session_id=s.id
                      AND a.status IN ('queued','running','unknown_outcome'))
           OR EXISTS (SELECT 1 FROM chat_invocations c WHERE c.runtime_snapshot->>'agent_session_id'=s.id::text
                      AND c.status IN ('queued','running')))""",
        (sessions,),
    ).fetchone()["count"]


def unfinished_tasks(conn, bindings, sessions):
    return conn.execute(
        """SELECT id,title FROM tasks t WHERE status NOT IN ('completed','failed','cancelled')
           AND (binding_id=ANY(%s) OR EXISTS (
                SELECT 1 FROM task_runs r JOIN agent_sessions s ON s.task_run_id=r.id
                WHERE r.task_id=t.id AND s.id=ANY(%s))) ORDER BY t.title,t.id""",
        (bindings, sessions),
    ).fetchall()


def connection_use(conn, instance_id):
    bindings = conn.execute(
        """SELECT a.id AS binding_id,a.enabled,b.id AS bot_id,b.display_name AS bot_name,b.lifecycle
           FROM agent_runtime_bindings a JOIN bots b ON b.id=a.bot_id
           WHERE a.owner_id=%s AND a.runtime_instance_id=%s ORDER BY b.display_name,a.id""",
        (db.OWNER, instance_id),
    ).fetchall()
    sessions = [
        row["id"]
        for row in conn.execute(
            "SELECT id FROM agent_sessions WHERE runtime_instance_id=%s", (instance_id,)
        )
    ]
    return ConnectionUse(
        bots=[
            BindingReference(
                **row, editable=row["lifecycle"] not in ("retired", "archived")
            )
            for row in bindings
            if row["enabled"] and row["lifecycle"] not in ("retired", "archived")
        ],
        tasks=unfinished_tasks(conn, [row["binding_id"] for row in bindings], sessions),
        unsettled_sessions=unsettled_sessions(conn, sessions),
        has_history=bool(bindings or sessions),
    )


@router.get("/instances/{instance_id}/dependencies", response_model=ConnectionUse)
def instance_dependencies(instance_id: UUID, conn: Conn):
    get_instance(conn, instance_id)
    return connection_use(conn, instance_id)


@router.delete("/instances/{instance_id}", response_model=RemovedConnection)
def remove_instance(instance_id: UUID, conn: Conn, key: RequiredKey):
    def remove():
        row = get_instance(conn, instance_id)
        if row["removed_at"]:
            return RemovedConnection(preserved=True)
        usage = connection_use(conn, instance_id)
        if usage.bots:
            names = "、".join(dict.fromkeys(bot.bot_name for bot in usage.bots))
            raise HTTPException(409, f"请先为以下 Bot 换绑或解绑：{names}")
        if usage.tasks or usage.unsettled_sessions:
            raise HTTPException(409, "请先结束或核验使用此连接的任务和会话")
        if usage.has_history:
            conn.execute(
                "UPDATE runtime_instances SET enabled=false,removed_at=now(),revision=revision+1 WHERE id=%s",
                (instance_id,),
            )
        else:
            conn.execute("DELETE FROM runtime_instances WHERE id=%s", (instance_id,))
        observations.pop(instance_id, None)
        dsh_probe_slots.pop(instance_id, None)
        db.emit(
            conn,
            "runtime.instance.removed",
            "runtime_instance",
            instance_id,
            payload={
                "preserved": usage.has_history,
                "dsh_profile_id": row["dsh_profile_id"],
            },
        )
        return RemovedConnection(preserved=usage.has_history)

    return db.once(conn, key, f"runtime.instance.remove/{instance_id}", {}, remove)
