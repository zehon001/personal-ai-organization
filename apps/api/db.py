"""Transactional persistence for the loopback, single-owner development server."""

import hashlib
import json
import os
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote
from uuid import UUID

import psycopg
from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

OWNER = UUID("00000000-0000-4000-8000-000000000001")


def dsn():
    return (
        os.environ.get("PAO_DATABASE_URL")
        or os.environ.get("DATABASE_URL")
        or f"postgresql:///pao?host={quote(str(Path(__file__).resolve().parents[2] / '.local'))}&port=55439"
    )


@contextmanager
def transaction():
    with psycopg.connect(dsn(), row_factory=dict_row, connect_timeout=5) as conn:
        yield conn


@contextmanager
def command():
    """Use the same write order as loopback API commands; native inference runs outside this scope."""
    with transaction() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(71305)")
        yield conn


def authorize_project(conn, project_id, bot_id=None):
    owner = conn.execute(
        "SELECT 1 FROM current_owner_projects WHERE owner_id=%s AND project_id=%s",
        (OWNER, project_id),
    ).fetchone()
    if not owner:
        raise HTTPException(403, "没有该项目的访问权限")
    if bot_id is not None:
        member = conn.execute(
            "SELECT 1 FROM current_bot_memberships WHERE bot_id=%s AND project_id=%s",
            (bot_id, project_id),
        ).fetchone()
        if not member:
            raise HTTPException(403, "成员未获该项目授权")


def emit(
    conn,
    kind,
    aggregate,
    resource_id,
    *,
    project=None,
    actor="owner",
    correlation=None,
    payload=None,
):
    # Identity sequences alone do not guarantee commit order. Serialize cursor allocation
    # so an SSE reader never skips a late-committing transaction on reconnect.
    conn.execute("SELECT pg_advisory_xact_lock(71304)")
    conn.execute(
        """INSERT INTO event_outbox(event_type,aggregate_type,aggregate_id,actor,project_id,scope,correlation_id,payload)
                    VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",
        (
            kind,
            aggregate,
            resource_id,
            actor,
            project,
            Jsonb({"project_id": project} if project else {"owner_id": str(OWNER)}),
            correlation or resource_id,
            Jsonb(jsonable_encoder(payload or {})),
        ),
    )


def command_signature(key, route, body):
    if not 1 <= len(key.strip()) <= 160:
        raise HTTPException(422, "无效的 Idempotency-Key")
    return hashlib.sha256(
        json.dumps(
            [route, jsonable_encoder(body)], ensure_ascii=False, sort_keys=True
        ).encode()
    ).hexdigest()


def command_receipt(conn, key, signature):
    prior = conn.execute(
        "SELECT * FROM command_receipts WHERE key=%s", (key,)
    ).fetchone()
    if prior and signature != prior["signature"]:
        raise HTTPException(409, "该 Idempotency-Key 已用于不同请求")
    return prior


def once(conn, key, route, body, operation, required=False):
    if key is None:
        if required:
            raise HTTPException(422, "此操作需要 Idempotency-Key")
        return operation()
    signature = command_signature(key, route, body)
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 17))", (key,))
    if prior := command_receipt(conn, key, signature):
        return prior["response"]
    result = jsonable_encoder(operation())
    conn.execute(
        "INSERT INTO command_receipts(key,signature,response) VALUES(%s,%s,%s)",
        (key, signature, Jsonb(result)),
    )
    return result
