"""The durable PAO Invocation queue, attempt fence and execution receipts."""

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from psycopg.types.json import Jsonb
from pydantic import BaseModel, TypeAdapter

from . import agent_sessions as sessions
from . import db, runtime_budget
from .runtime_binding_preflight import ExecutionRequest
from .runtime_contract import (
    AdapterError,
    RuntimeInput,
    RuntimeInvocation,
    RuntimeResult,
)

LEASE_SECONDS = 45
MAX_BOT_RUNNING = 4
MAX_OWNER_RUNNING = 12
REQUEST = TypeAdapter(ExecutionRequest)


@dataclass(frozen=True)
class ExecutionClaim:
    invocation_id: UUID
    attempt: int
    token: UUID


class InvocationView(BaseModel):
    id: UUID
    agent_session_id: UUID
    assistant_message_id: UUID | None
    status: str
    attempt: int
    outcome_certainty: str
    failure_code: str | None
    usage_json: dict
    last_event_sequence: int


def get(conn, invocation_id):
    item = conn.execute(
        "SELECT * FROM agent_invocations WHERE id=%s", (invocation_id,)
    ).fetchone()
    if not item:
        raise HTTPException(404, "未找到 Agent 调用")
    sessions.session(conn, item["agent_session_id"])
    return item


def load(conn, invocation_id):
    item = conn.execute(
        """SELECT i.* FROM agent_invocations i JOIN agent_sessions s ON s.id=i.agent_session_id
           WHERE i.id=%s AND s.owner_id=%s FOR UPDATE OF i""",
        (invocation_id, db.OWNER),
    ).fetchone()
    if not item:
        raise AdapterError("permission_denied", "未找到属于当前所有者的调用")
    row = conn.execute(
        "SELECT * FROM agent_sessions WHERE id=%s FOR UPDATE",
        (item["agent_session_id"],),
    ).fetchone()
    return item, row


def prior(conn, key, digest):
    item = conn.execute(
        "SELECT * FROM agent_invocations WHERE idempotency_key=%s", (key,)
    ).fetchone()
    if item and item["input_digest"] != digest:
        raise AdapterError("configuration_error", "同一命令键已用于不同输入")
    return item


def signature(request, payload, attempt, chat):
    body = jsonable_encoder((request, payload, attempt, chat["id"] if chat else None))
    return hashlib.sha256(
        json.dumps(body, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def enqueue(conn, row, request, payload, *, key, attempt, chat=None):
    digest = signature(request, payload, attempt, chat)
    if saved := prior(conn, key, digest):
        return saved
    sessions.require_open(row)
    if (
        row["task_run_id"]
        and conn.execute(
            "SELECT 1 FROM agent_invocations WHERE agent_session_id=%s", (row["id"],)
        ).fetchone()
    ):
        raise AdapterError("configuration_error", "一个任务 Run 只接受一次调用")
    item = conn.execute(
        """INSERT INTO agent_invocations(agent_session_id,chat_invocation_id,user_message_id,
                  assistant_message_id,idempotency_key,attempt,input_digest,request,runtime_input,created_at)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,clock_timestamp()) RETURNING *""",
        (
            row["id"],
            chat["id"] if chat else None,
            chat["user_message_id"] if chat else None,
            chat["reply_message_id"] if chat else None,
            key,
            attempt,
            digest,
            Jsonb(REQUEST.dump_python(request, mode="json")),
            Jsonb(payload.model_dump(mode="json")) if payload is not None else None,
        ),
    ).fetchone()
    if chat:
        conn.execute(
            "UPDATE chat_invocations SET agent_invocation_id=%s WHERE id=%s",
            (item["id"], chat["id"]),
        )
    sessions.event(conn, row["id"], "invocation.queued", item["id"])
    return item


def runtime_invocation(item, row):
    value = (
        RuntimeInput.model_validate(item["runtime_input"])
        if item["runtime_input"]
        else RuntimeInput(text="")
    )
    return RuntimeInvocation(
        **value.model_dump(),
        target=sessions.target(row),
        id=item["id"],
        attempt=item["attempt"],
        idempotency_key=item["idempotency_key"],
    )


def lease_live(row):
    return row["lease_id"] is not None and row["lease_expires_at"] > datetime.now(UTC)


def require_fence(item, row, claim, *, reconciling=False):
    allowed = ("running", "unknown_outcome") if reconciling else ("running",)
    if (
        (item["id"], item["attempt"], item["claim_token"], row["lease_id"])
        != (claim.invocation_id, claim.attempt, claim.token, claim.token)
        or item["status"] not in allowed
        or row["closed_at"] is not None
        or not lease_live(row)
    ):
        raise AdapterError("execution_failed", "原调用的执行租约已失效")


def set_lease(conn, item, row, token):
    conn.execute(
        "UPDATE agent_invocations SET claim_token=%s WHERE id=%s", (token, item["id"])
    )
    conn.execute(
        """UPDATE agent_sessions SET lease_id=%s,
               lease_expires_at=clock_timestamp()+make_interval(secs=>%s) WHERE id=%s""",
        (token, LEASE_SECONDS, row["id"]),
    )
    return ExecutionClaim(item["id"], item["attempt"], token)


def heartbeat(conn, row):
    conn.execute(
        "UPDATE agent_sessions SET lease_expires_at=clock_timestamp()+make_interval(secs=>%s) WHERE id=%s",
        (LEASE_SECONDS, row["id"]),
    )


def head(conn, item):
    return not conn.execute(
        """SELECT 1 FROM agent_invocations WHERE agent_session_id=%s
           AND ((status='queued' AND (created_at,id)<(%s,%s))
                OR (status IN ('running','unknown_outcome') AND id<>%s)) LIMIT 1""",
        (item["agent_session_id"], item["created_at"], item["id"], item["id"]),
    ).fetchone()


def claim(conn, item, row):
    if row["lease_id"] or not head(conn, item):
        return None
    concurrency = conn.execute(
        """SELECT count(*) FILTER(WHERE bot_id=%s) AS bot, count(*) AS owner
           FROM agent_sessions WHERE owner_id=%s AND lease_expires_at>clock_timestamp()""",
        (row["bot_id"], row["owner_id"]),
    ).fetchone()
    if (
        concurrency["bot"] >= MAX_BOT_RUNNING
        or concurrency["owner"] >= MAX_OWNER_RUNNING
    ):
        return None
    if runtime_budget.daily_limit_reached(conn, row["owner_id"]):
        raise AdapterError("rate_limited", "已达到组织最近 24 小时的执行预算")
    claim = set_lease(conn, item, row, uuid4())
    conn.execute(
        "UPDATE agent_invocations SET status='running',started_at=clock_timestamp() WHERE id=%s",
        (item["id"],),
    )
    conn.execute("UPDATE agent_sessions SET status='running' WHERE id=%s", (row["id"],))
    sessions.event(
        conn,
        row["id"],
        "invocation_started",
        item["id"],
        source_key="invocation_started",
    )
    return claim


def dispatch_intent(conn, item):
    if (
        item["dispatched_at"]
        or not conn.execute(
            """UPDATE agent_invocations SET dispatched_at=clock_timestamp()
           WHERE id=%s AND dispatched_at IS NULL RETURNING id""",
            (item["id"],),
        ).fetchone()
    ):
        raise AdapterError("unknown_outcome", "原调用已记录派发意图")


def finish(conn, item, row, status, *, result=None, error=None, session_status=None):
    certainty = (
        "unknown"
        if status == "unknown_outcome"
        else "confirmed"
        if result
        else "failed"
    )
    tokens = (
        result.output_tokens if result else error.error.output_tokens if error else None
    )
    usage = {} if tokens is None else {"output_tokens": tokens}
    if result and result.cached_input_tokens is not None:
        usage["cached_input_tokens"] = result.cached_input_tokens
    code = error.code if error else None
    conn.execute(
        """UPDATE agent_invocations SET status=%s,outcome_certainty=%s,ended_at=clock_timestamp(),
               failure_code=%s,usage_json=%s,result=%s,error=%s,claim_token=NULL
           WHERE id=%s""",
        (
            status,
            certainty,
            code,
            Jsonb(usage),
            Jsonb(result.model_dump(mode="json")) if result else None,
            Jsonb(error.error.model_dump(mode="json")) if error else None,
            item["id"],
        ),
    )
    if (row["lease_id"] and row["lease_id"] == item["claim_token"]) or (
        not row["lease_id"] and item["status"] in ("running", "unknown_outcome")
    ):
        conn.execute(
            """UPDATE agent_sessions SET status=%s,lease_id=NULL,lease_expires_at=NULL,
                   failure_code=%s,failure_summary=%s WHERE id=%s AND closed_at IS NULL""",
            (
                session_status
                or ("unknown_outcome" if status == "unknown_outcome" else "ready"),
                code,
                error.error.message if error else None,
                row["id"],
            ),
        )
    event_type = (
        "execution_unknown" if status == "unknown_outcome" else "execution_" + status
    )
    sessions.event(
        conn,
        row["id"],
        event_type,
        item["id"],
        source_key=event_type,
        failure_code=code,
    )


def cancel(conn, invocation_id):
    item, row = load(conn, invocation_id)
    if item["status"] not in ("queued", "running"):
        return item["status"]
    if item["dispatched_at"]:
        if row["selection"] and not row["selection"]["declared_capabilities"].get(
            "interrupt"
        ):
            raise AdapterError(
                "capability_unsupported", "当前 Agent 已开始执行，其运行实例不支持中断"
            )
        if item["claim_token"] == row["lease_id"] and lease_live(row):
            conn.execute(
                "UPDATE agent_invocations SET cancel_requested_at=coalesce(cancel_requested_at,now()) WHERE id=%s",
                (invocation_id,),
            )
            return "unknown_outcome"
        error = AdapterError("unknown_outcome", "取消后需核验原调用")
        finish(conn, item, row, "unknown_outcome", error=error)
        return "unknown_outcome"
    finish(conn, item, row, "interrupted")
    return "interrupted"


def settled_result(item):
    if item["result"] is None:
        raise AdapterError("configuration_error", "原调用缺少可核验的结果回执")
    return RuntimeResult.model_validate(item["result"])
