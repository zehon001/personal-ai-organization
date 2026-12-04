"""Transactional persistence for the loopback, single-owner development server."""

import hashlib
import json
import os
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote
from uuid import UUID, uuid5

import psycopg
from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

OWNER = UUID("00000000-0000-4000-8000-000000000001")
SEED = [
    (
        "personal-assistant",
        "Personal Assistant",
        "梳理目标，协调工作与交付",
        ["dolphin", "sdk-sandbox"],
    ),
    (
        "dolphin-investigator",
        "Dolphin 问题排查 Bot",
        "按证据排查 Dolphin 问题",
        ["dolphin"],
    ),
    (
        "dolphin-reporter",
        "Dolphin 错误报表 Bot",
        "汇总 Dolphin 错误统计，标注数据窗口",
        ["dolphin"],
    ),
    (
        "sdk-qa",
        "SDK 客服 QA Bot",
        "检索授权项目的记录，指出证据和知识缺口",
        ["dolphin", "sdk-sandbox"],
    ),
]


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


def once(conn, key, route, body, operation, required=False):
    if key is None:
        if required:
            raise HTTPException(422, "此操作需要 Idempotency-Key")
        return operation()
    if not 1 <= len(key.strip()) <= 160:
        raise HTTPException(422, "无效的 Idempotency-Key")
    signature = hashlib.sha256(
        json.dumps(
            [route, jsonable_encoder(body)], ensure_ascii=False, sort_keys=True
        ).encode()
    ).hexdigest()
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 17))", (key,))
    prior = conn.execute(
        "SELECT * FROM effective_command_receipts WHERE key=%s", (key,)
    ).fetchone()
    if prior:
        if signature != prior["signature"]:
            raise HTTPException(409, "该 Idempotency-Key 已用于不同请求")
        return prior["response"]
    result = jsonable_encoder(operation())
    conn.execute(
        "INSERT INTO command_receipts(key,signature,response) VALUES(%s,%s,%s)",
        (key, signature, Jsonb(result)),
    )
    return result


def migrate(conn):
    conn.execute("SELECT pg_advisory_xact_lock(71303)")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS pao_migrations(version integer PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
    )
    if not conn.execute("SELECT 1 FROM pao_migrations WHERE version=1").fetchone():
        seed_core(conn)
    if not conn.execute("SELECT 1 FROM pao_migrations WHERE version=2").fetchone():
        conn.execute(Path(__file__).with_name("002_access.sql").read_text())
        conn.execute("INSERT INTO pao_migrations(version) VALUES(2)")

    conn.execute("""CREATE TABLE IF NOT EXISTS worker_liveness(
                 name text PRIMARY KEY,last_seen timestamptz NOT NULL)""")


def seed_core(conn):
    conn.execute(Path(__file__).with_name("001_core.sql").read_text())
    conn.execute("INSERT INTO owners VALUES(%s,'本机所有者')", (OWNER,))
    for project, title in (("dolphin", "Dolphin"), ("sdk-sandbox", "SDK 沙盒")):
        conn.execute("INSERT INTO projects VALUES(%s,%s)", (project, title))
        conn.execute("INSERT INTO owner_projects VALUES(%s,%s)", (OWNER, project))
    for slug, name, description, projects in SEED:
        bot_id = uuid5(OWNER, slug)
        conn.execute(
            "INSERT INTO bots(id,slug,display_name,description,lifecycle) VALUES(%s,%s,%s,%s,'active')",
            (bot_id, slug, name, description),
        )
        profile = {
            "identity": {"display_name": name, "description": description},
            "persona": {"tone": "准确、简洁", "style_rules": ["标记不确定的判断"]},
            "role": {
                "responsibilities": [description],
                "non_responsibilities": ["代表所有者决定修复或发布"],
                "quality_bar": ["引用授权证据"],
                "escalation_rules": ["证据不足时说明未知"],
            },
            "expertise": {"domain_ids": ["engineering"], "project_ids": projects},
            "behavior": {"proactivity": "on_request", "clarify_when_ambiguous": True},
            "memory_policy": {"read": ["private_bot"], "write": ["private_bot"]},
            "capability_refs": [],
            "model_policy": {"runtime": "demo-local"},
            "reporting": {"language": "zh-CN"},
        }
        version = conn.execute(
            """INSERT INTO bot_profile_versions(bot_id,version_number,profile,change_reason,created_by)
                                  VALUES(%s,1,%s,'初始配置',%s) RETURNING id""",
            (bot_id, Jsonb(profile), OWNER),
        ).fetchone()
        conn.execute(
            "UPDATE bots SET current_profile_version_id=%s WHERE id=%s",
            (version["id"], bot_id),
        )
        for project in projects:
            conn.execute("INSERT INTO bot_memberships VALUES(%s,%s)", (bot_id, project))
    conn.execute("INSERT INTO pao_migrations(version) VALUES(1)")
