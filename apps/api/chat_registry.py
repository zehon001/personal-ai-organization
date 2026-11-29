"""Independent model, provider and chat runtime resources."""

from contextlib import contextmanager
from datetime import datetime
from typing import Literal
from urllib.parse import urlsplit

import httpx
from cryptography.fernet import InvalidToken
from fastapi import HTTPException
from pydantic import BaseModel, Field, SecretStr

from . import db, dsh_agent, provider_secrets
from . import models as m
from .profile_schema import LOCAL_ADAPTER, SERVICE_RUNTIME


class ProviderView(BaseModel):
    id: str
    provider_type: str
    display_name: str
    base_url: str | None
    enabled: bool
    available: bool
    has_secret: bool
    checked_at: datetime | None


class ModelView(BaseModel):
    id: str
    provider_connection_id: str
    model_id: str
    display_name: str
    context_window: int | None
    max_output_tokens: int | None
    vision: bool
    enabled: bool


class RuntimeView(BaseModel):
    id: str
    adapter_id: str
    display_name: str
    provider_type: str | None
    enabled: bool
    health: Literal["ready", "unavailable", "requires_provider"]


def dsh_provider(conn):
    status = dsh_agent.status(conn)
    return {
        "id": dsh_agent.PROVIDER,
        "provider_type": dsh_agent.ADAPTER,
        "display_name": "DSHAgent",
        "base_url": None,
        "enabled": status.enabled,
        "available": status.enabled and status.connected and bool(status.models),
        "has_secret": False,
        "checked_at": None,
    }


def providers(conn):
    return [dsh_provider(conn)]


def models(conn):
    state = dsh_agent.status(conn)
    if not state.enabled or not state.connected:
        return []
    native = {
        "provider_connection_id": dsh_agent.PROVIDER,
        "context_window": None,
        "max_output_tokens": None,
        "vision": False,
    }
    entries = [
        {
            **native,
            "id": item.profile_id,
            "model_id": item.model,
            "display_name": item.label,
            "enabled": True,
        }
        for item in state.models
    ]
    if state.effective_selection:
        entries.insert(
            0,
            {
                **native,
                "id": dsh_agent.DEFAULT_MODEL,
                "model_id": state.effective_selection.model,
                "display_name": "跟随 DSH 默认",
                "enabled": True,
            },
        )
    return entries


def runtimes(conn):
    dsh_ready = dsh_provider(conn)["available"]
    return [
        {
            **runtime,
            "health": "ready"
            if runtime["id"] == SERVICE_RUNTIME or dsh_ready
            else "unavailable",
        }
        for runtime in conn.execute(
            "SELECT * FROM chat_runtime_profiles WHERE enabled AND id IN (%s,%s) ORDER BY display_name,id",
            (dsh_agent.RUNTIME, SERVICE_RUNTIME),
        )
    ]


def inspect_route(conn, profile, *, defer_unavailable=False):
    """Resolve the Bot's selected model for responses and trials."""
    model = profile.model
    mode = profile.runtime.response_mode
    if model.vision_enabled:
        return [], [("model.vision_enabled", "当前 Bot 模型配置支持文字推理")]
    if mode == "deterministic_service":
        return [], []
    model_ref = model.model_profile_id or dsh_agent.DEFAULT_MODEL
    try:
        model_config = dsh_agent.session_configuration(dsh_agent.status(conn), model)
    except dsh_agent.DSHErr as error:
        if defer_unavailable and error.status_code == 503:
            return [], []
        field = {
            "reasoning-unavailable": "reasoning_effort",
            "bridge/permission-unavailable": "dsh_permission",
        }.get(error.code, "model_profile_id")
        if (
            mode == "hybrid"
            and model_ref == dsh_agent.DEFAULT_MODEL
            and field == "model_profile_id"
        ):
            return [], []
        return [], [(f"model.{field}", error.detail)]
    return [
        {
            "provider_connection_id": dsh_agent.PROVIDER,
            "model_profile_id": model_ref,
            "runtime_adapter_id": dsh_agent.ADAPTER,
            "runtime_profile_id": dsh_agent.RUNTIME,
            **model_config,
            "model": model_config["selection"]["model"],
            "vision": False,
        }
    ], []


class ProviderCreate(m.Input):
    display_name: m.Short
    base_url: str = Field(max_length=300)
    api_key: SecretStr | None = Field(default=None, min_length=1, max_length=4096)
    model_id: m.Short
    model_display_name: m.Short
    context_window: int = Field(default=8192, ge=256, le=131072)
    max_output_tokens: int = Field(default=512, ge=1, le=32768)
    vision: bool = False


def loopback_url(value):
    try:
        url = urlsplit(value)
        if (
            url.scheme in ("http", "https")
            and url.hostname in ("127.0.0.1", "::1")
            and not any((url.username, url.password, url.query, url.fragment))
            and url.port
            and url.netloc in (f"127.0.0.1:{url.port}", f"[::1]:{url.port}")
            and url.path.rstrip("/") == "/v1"
        ):
            return f"{url.scheme}://{url.netloc}/v1/"
    except ValueError:
        pass
    raise HTTPException(422, "Provider URL 使用 127.0.0.1 或 [::1]、端口和 /v1 路径")


def create_provider(conn, data):
    raise HTTPException(410, "Bot 模型由 DSH 管理，请在 DSH 中配置模型")


def compatible_client(conn, provider_id):
    row = conn.execute(
        "SELECT * FROM provider_connections WHERE id=%s AND provider_type='openai_compatible' AND enabled",
        (provider_id,),
    ).fetchone()
    if not row:
        raise HTTPException(409, "模型连接不可用")
    try:
        secret = provider_secrets.read(conn, row["secret_ref"])
        headers = {"Authorization": "Bearer " + secret} if secret else {}
        return httpx.Client(
            base_url=loopback_url(row["base_url"]), headers=headers, trust_env=False
        )
    except (OSError, ValueError, InvalidToken):
        raise HTTPException(503, "本机 Provider 密钥无法读取") from None


@contextmanager
def model_client(builtin, config):
    if config["runtime_adapter_id"] == LOCAL_ADAPTER:
        if builtin is None:
            raise HTTPException(409, "本机 llama.cpp Worker 不可用")
        yield builtin
    else:
        with db.transaction() as conn:
            client = compatible_client(conn, config["provider_connection_id"])
        with client:
            yield client


def probe(conn, ident):
    if ident != dsh_agent.PROVIDER:
        raise HTTPException(404, "Provider 不存在")
    return dsh_provider(conn)
