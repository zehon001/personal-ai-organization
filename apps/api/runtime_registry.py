"""Read-only discovery for registered local Agent Runtime instances."""

import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from threading import Lock
from time import monotonic
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from . import db, dsh_agent
from .dependencies import Conn
from .dsh_runtime_adapter import dsh_runtime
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
    enabled: bool
    health: RuntimeHealth
    declared_capabilities: dict[str, bool]
    effective_capabilities: dict[str, bool | None]


class InstanceConfiguration(BaseModel):
    configuration_schema: dict
    choices: dict
    high_permission_modes: tuple[str, ...]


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
TURN_PROVIDER = AgentProvider(id="pao", display_name="PAO")
TURN_TYPE = "pao.turn_based"
TURN_INSTANCE_KEY = "turn-based-controlled"
PROVIDERS = {DSH_PROVIDER.id: DSH_PROVIDER, TURN_PROVIDER.id: TURN_PROVIDER}
ADAPTERS = {
    DSH_ADAPTER: RegistryAdapter(
        "dsh.desktop.local", dsh_runtime.describe, dsh_runtime.health, dsh_runtime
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
    if turn_based_enabled():
        conn.execute(
            """INSERT INTO runtime_instances(owner_id, agent_type_id, adapter_id, instance_key,
                                             display_name, enabled, connection_ref)
               VALUES (%s, %s, %s, %s, %s, true, %s)
               ON CONFLICT (owner_id, instance_key) DO NOTHING""",
            (
                db.OWNER,
                TURN_TYPE,
                turn_based.adapter_id,
                TURN_INSTANCE_KEY,
                TYPES[TURN_TYPE].display_name,
                ADAPTERS[turn_based.adapter_id].connection_ref,
            ),
        )


def turn_based_enabled():
    return os.environ.get("PAO_ENABLE_TURN_BASED") == "1"


def instance_enabled(row):
    return row["enabled"] and (
        row["agent_type_id"] != TURN_TYPE or turn_based_enabled()
    )


def register_legacy(conn):
    conn.execute(
        """INSERT INTO runtime_instances(owner_id, agent_type_id, adapter_id, instance_key,
                                        display_name, enabled, connection_ref)
           SELECT %s, %s, %s, 'dsh-desktop', '本机 DSH Desktop', enabled, %s
           FROM chat_runtime_profiles WHERE id=%s AND adapter_id=%s
           ON CONFLICT (owner_id, instance_key) DO NOTHING""",
        (
            db.OWNER,
            DSH_TYPE,
            DSH_ADAPTER,
            ADAPTERS[DSH_ADAPTER].connection_ref,
            dsh_agent.RUNTIME,
            dsh_agent.ADAPTER,
        ),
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
        "SELECT * FROM runtime_instances WHERE owner_id=%s ORDER BY display_name, id",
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
        entry = registered_adapter(get_instance(conn, instance_id))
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
