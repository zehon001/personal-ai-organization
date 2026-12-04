"""Read-only discovery for registered local Agent Runtime instances."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Lock
from time import monotonic
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from . import db, dsh_agent
from .agent_adapter import desktop
from .dependencies import Conn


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


HealthStatus = Literal["ready", "unavailable", "unknown"]
HealthReason = Literal[
    "not_checked",
    "disabled",
    "expired",
    "disconnected",
    "no_models",
    "timeout",
    "probe_failed",
]


class RuntimeHealth(BaseModel):
    enabled: bool
    status: HealthStatus
    reason: HealthReason | None = None
    observed_at: datetime | None = None
    expires_at: datetime | None = None
    observed_capabilities: dict[str, bool] = Field(
        default_factory=dict,
        description="permission_mode 表示支持配置原生权限模式。具体模式见 observed_permission_modes。",
    )
    observed_permission_modes: list[str] | None = Field(
        default=None,
        description="当前观测到的可选原生权限模式。null 表示无有效观测，空数组表示观测到没有可选模式。",
    )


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


@dataclass(frozen=True)
class RegistryAdapter:
    connection_ref: str
    describe: Callable[[], dict[str, bool]]
    health: Callable[[], RuntimeHealth]


def describe_dsh():
    capabilities = desktop.capabilities()
    return {
        "streaming": capabilities.supports_streaming,
        "resume": capabilities.supports_resume,
        "interrupt": capabilities.supports_interrupt,
        "working_directory": capabilities.supports_working_directory,
        "model_override": capabilities.supports_model_override,
        "permission_mode": capabilities.supports_permission_mode,
        "file_tools": capabilities.agent_file_tools != "unsupported",
        "tool_events": capabilities.supports_tool_events,
        "structured_output": capabilities.supports_structured_output,
        "approval_policy": capabilities.supports_approval_policy,
    }


def probe_dsh():
    result = desktop.health_check()
    if not result.enabled or not result.connected:
        return RuntimeHealth(enabled=True, status="unavailable", reason="disconnected")
    has_models = bool(result.models)
    return RuntimeHealth(
        enabled=True,
        status="ready" if has_models else "unavailable",
        reason=None if has_models else "no_models",
        observed_capabilities={
            "model_override": has_models,
            "permission_mode": True,
        },
        observed_permission_modes=result.permissions,
    )


DSH_PROVIDER = AgentProvider(id="dsh", display_name="DeepSeek Harness")
DSH_TYPE = "dsh.desktop"
DSH_ADAPTER = "dsh-desktop"
PROVIDERS = {DSH_PROVIDER.id: DSH_PROVIDER}
ADAPTERS = {DSH_ADAPTER: RegistryAdapter("dsh.desktop.local", describe_dsh, probe_dsh)}
TYPES = {
    DSH_TYPE: AgentType(
        id=DSH_TYPE,
        provider_id=DSH_PROVIDER.id,
        display_name="DSH Desktop",
        adapter_id=DSH_ADAPTER,
        contract_version=1,
        declared_capabilities=ADAPTERS[DSH_ADAPTER].describe(),
    )
}
OBSERVATION_SECONDS = 30
PROBE_TIMEOUT_SECONDS = 2
observations: dict[UUID, tuple[RuntimeHealth, float]] = {}
probe_slot = Lock()
probe_executor = ThreadPoolExecutor(
    max_workers=1, thread_name_prefix="pao-runtime-probe"
)
router = APIRouter(prefix="/agent-runtime", tags=["运行目录"])


def register_adapters(conn):
    for kind in TYPES.values():
        conn.execute(
            """INSERT INTO runtime_adapter_registrations (agent_type_id, adapter_id, connection_ref)
               VALUES (%s, %s, %s) ON CONFLICT DO NOTHING""",
            (kind.id, kind.adapter_id, ADAPTERS[kind.adapter_id].connection_ref),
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
    if not row["enabled"]:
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
        }
    )


def instance_view(row):
    adapter = registered_adapter(row)
    health = current_health(row)
    declared = adapter.describe()
    return RuntimeInstance(
        **row,
        health=health,
        declared_capabilities=declared,
        effective_capabilities={
            key: health.observed_capabilities.get(key) if supported else False
            for key, supported in declared.items()
        },
    )


def refresh_health(row):
    adapter = registered_adapter(row)
    if not row["enabled"] or not probe_slot.acquire(blocking=False):
        return current_health(row)
    future = None
    try:
        future = probe_executor.submit(adapter.health)
        try:
            result = future.result(timeout=PROBE_TIMEOUT_SECONDS)
        except TimeoutError:
            result = RuntimeHealth(enabled=True, status="unavailable", reason="timeout")
        except (
            HTTPException,
            OSError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
        ):
            result = RuntimeHealth(
                enabled=True, status="unavailable", reason="probe_failed"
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
            probe_slot.release()
        else:
            # Keep at most one read on the native socket, even after an HTTP probe times out.
            future.add_done_callback(lambda _: probe_slot.release())


@router.get("/providers", response_model=list[AgentProvider])
def providers():
    return list(PROVIDERS.values())


@router.get("/types", response_model=list[AgentType])
def agent_types():
    return list(TYPES.values())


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
def health(instance_id: UUID, conn: Conn, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return refresh_health(get_instance(conn, instance_id))
