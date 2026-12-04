"""Transport for the existing local text queue."""

from contextlib import contextmanager
from urllib.parse import urlsplit

import httpx
from cryptography.fernet import InvalidToken
from fastapi import HTTPException

from . import db, provider_secrets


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
    if config["runtime_adapter_id"] == "llama.cpp":
        if builtin is None:
            raise HTTPException(409, "本机 llama.cpp Worker 不可用")
        yield builtin
    else:
        with db.transaction() as conn:
            client = compatible_client(conn, config["provider_connection_id"])
        with client:
            yield client
