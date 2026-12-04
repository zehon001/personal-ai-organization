"""Plan, dispatch and reconcile PAO attempts through the registered adapter."""

import hashlib
from dataclasses import replace
from uuid import UUID, uuid4

from fastapi import HTTPException

from . import agent_sessions as sessions
from . import db
from . import execution_ledger as ledger
from . import runtime_binding_preflight as preflight
from .execution_ledger import ExecutionClaim
from .runtime_binding_preflight import ExecutionRequest, ExecutionSelectionSnapshot
from .runtime_contract import AdapterError, RuntimeInput, RuntimeResult


def for_session(request, scope):
    if (
        request.owner_id != scope.owner_id
        or request.bot_id != scope.bot_id
        or request.project_id != scope.project_id
        or request.purpose != scope.purpose
        or request.profile_version_id != scope.profile_version_id
        or request.conversation_id not in (None, scope.conversation_id)
    ):
        raise AdapterError("permission_denied", "请求与已授权的 PAO 会话不匹配")
    return replace(request, conversation_id=scope.conversation_id)


def require_open(conn, session):
    if (
        session["status"] == "unknown_outcome"
        or conn.execute(
            """SELECT 1 FROM agent_invocations
           WHERE agent_session_id=%s AND status='unknown_outcome' LIMIT 1""",
            (session["id"],),
        ).fetchone()
    ):
        raise AdapterError("unknown_outcome", "请核验此会话的原调用")
    if session["closed_at"] or session["status"] == "needs_reset":
        raise AdapterError("configuration_error", "当前 PAO 会话不能接收新调用")


def pinned_selection(conn, request, snapshot):
    if request.explicit_binding_id not in (None, snapshot.binding_id):
        raise AdapterError("configuration_error", "会话已固定运行绑定")
    snapshot = snapshot.model_copy(
        update={
            "selected_by": "pinned",
            "required_capabilities": request.required_capabilities,
            "deadline": request.deadline,
        }
    )
    preflight.validate_pinned(conn, snapshot, request)
    if any(
        not snapshot.declared_capabilities.get(key)
        or snapshot.observed_capabilities.get(key) is False
        for key in snapshot.required_capabilities
    ):
        raise AdapterError("capability_unsupported", "固定实例不具备本轮所需能力")
    return snapshot


def enqueue_receipt(conn, key, body, operation):
    try:
        return db.once(conn, key, ledger.COMMAND_VERSION, body, operation)
    except HTTPException as error:
        raise AdapterError("configuration_error", str(error.detail)) from error


def publish_receipt(conn, row, request, selection, payload, key, attempt):
    require_open(conn, row)
    prior = ledger.session_selection(conn, row["id"])
    if prior and selection.selected_by != "pinned":
        selection = pinned_selection(conn, request, prior)
    preflight.validate_pinned(
        conn, selection, request, new_plan=selection.selected_by != "pinned"
    )
    if row["task_run_id"] and (
        not conn.execute(
            "SELECT 1 FROM task_runs WHERE id=%s AND attempt=%s",
            (row["task_run_id"], attempt),
        ).fetchone()
        or conn.execute(
            "SELECT 1 FROM agent_invocations WHERE agent_session_id=%s LIMIT 1",
            (row["id"],),
        ).fetchone()
    ):
        raise AdapterError("configuration_error", "任务 Run 已有调用或尝试编号不匹配")
    session = ledger.runtime_session(row, selection)
    item = sessions.new_invocation(
        conn,
        row,
        payload.model_dump_json(),
        attempt=attempt,
        request_key=key,
        command_version=ledger.COMMAND_VERSION,
    )
    return ledger.QueuedExecution(
        invocation_id=item["id"], selection=selection, session=session, payload=payload
    )


class AgentExecutionService:
    def plan(self, request: ExecutionRequest) -> ExecutionSelectionSnapshot:
        if request.pao_session_id:
            with db.transaction() as conn:
                session, scope = ledger.authorized_session(conn, request.pao_session_id)
                request = for_session(request, scope)
                preflight.reject_existing_attempt(conn, request)
                require_open(conn, session)
                previous = ledger.session_selection(conn, session["id"])
                if previous:
                    return pinned_selection(conn, request, previous)
        return preflight.select(None, request)

    def enqueue(
        self,
        request: ExecutionRequest,
        payload: RuntimeInput,
        *,
        command_key: str,
        attempt: int = 1,
    ) -> UUID:
        """Reuse the original attempt before probing or choosing any new binding."""
        if (
            not request.pao_session_id
            or attempt < 1
            or not 1 <= len(command_key.strip()) <= 160
        ):
            raise AdapterError(
                "configuration_error", "排队需要 PAO 会话、有效尝试编号和命令键"
            )
        digest = hashlib.sha256(
            f"{request.pao_session_id}:{command_key}".encode()
        ).hexdigest()
        key = f"agent-execution:{digest}"
        with db.command() as conn:
            _, scope = ledger.authorized_session(conn, request.pao_session_id)
            request = for_session(request, scope)
            preflight.reject_existing_attempt(conn, request)
            preflight.authorize(conn, request)
            body = {"request": request, "payload": payload, "attempt": attempt}
            if prior := ledger.receipt(conn, key):
                replay = enqueue_receipt(conn, key, body, lambda: prior)
                return UUID(replay["invocation_id"])

        selection = self.plan(request)
        with db.command() as conn:
            row, scope = ledger.authorized_session(conn, request.pao_session_id)
            for_session(request, scope)
            preflight.authorize(conn, request)
            saved = enqueue_receipt(
                conn,
                key,
                body,
                lambda: publish_receipt(
                    conn, row, request, selection, payload, key, attempt
                ),
            )
            return UUID(saved["invocation_id"])

    def claim(self, invocation_id: UUID, attempt: int) -> ExecutionClaim | None:
        with db.command() as conn:
            item, row, request, queued = ledger.load(conn, invocation_id)
            if item["status"] == "unknown_outcome":
                raise AdapterError("unknown_outcome", "请核验原调用")
            if (
                item["attempt"] != attempt
                or item["status"] != "queued"
                or row["lease_id"]
            ):
                return None
            require_open(conn, row)
            preflight.validate_pinned(conn, queued.selection, request)
            claim = ExecutionClaim(invocation_id, attempt, uuid4())
            try:
                return (
                    claim
                    if sessions.acquire(conn, item, claim_token=claim.token)
                    else None
                )
            except HTTPException as error:
                category = (
                    "rate_limited" if error.status_code == 429 else "permission_denied"
                )
                raise AdapterError(category, "未能领取执行预算或会话授权") from error

    def execute(self, claim: ExecutionClaim) -> RuntimeResult:
        with db.command() as conn:
            item, row, request, queued = ledger.load(conn, claim.invocation_id)
            ledger.require_fence(item, row, claim)
            if item["dispatched_at"]:
                raise AdapterError("unknown_outcome", "原调用已记录派发意图")
            require_open(conn, row)
            adapter = preflight.validate_pinned(conn, queued.selection, request)
            # Consume the claim once, including when the same claim reaches two workers.
            claim = replace(claim, token=uuid4())
            ledger.assign_lease(conn, row, claim.token)
            invocation = queued.invocation(item)

        def sink(event):
            if (event.invocation_id, event.attempt) != (
                claim.invocation_id,
                claim.attempt,
            ):
                raise AdapterError("execution_failed", "运行事件的原调用身份不匹配")
            with db.command() as conn:
                item, row, request, queued = ledger.load(conn, claim.invocation_id)
                ledger.require_fence(item, row, claim)
                if event.kind == "dispatching":
                    require_open(conn, row)
                    if ledger.runtime_session(row, queued.selection) != queued.session:
                        raise AdapterError(
                            "configuration_error", "派发前会话映射已变化"
                        )
                    preflight.validate_pinned(conn, queued.selection, request)
                    preflight.check_budget(conn, exclude_invocation=item["id"])
                    if not conn.execute(
                        """UPDATE agent_invocations SET dispatched_at=clock_timestamp()
                           WHERE id=%s AND attempt=%s AND status='running'
                             AND dispatched_at IS NULL RETURNING id""",
                        (item["id"], claim.attempt),
                    ).fetchone():
                        raise AdapterError("unknown_outcome", "此调用已记录派发意图")
                elif item["dispatched_at"] is None:
                    raise AdapterError("execution_failed", "运行回执先于派发意图")
                if not sessions.heartbeat(conn, item, claim_token=claim.token):
                    raise AdapterError("execution_failed", "派发前租约已失效")
                sessions.event(conn, row["id"], event.kind, item["id"])

        def active():
            with db.command() as conn:
                item = ledger.lock_invocation(conn, claim.invocation_id)
                row = ledger.lock_scope(conn, item["agent_session_id"])
                ledger.require_fence(item, row, claim)
                ledger.authorize_scope(conn, row)
                return sessions.heartbeat(conn, item, claim_token=claim.token)

        result, error = call_adapter(
            lambda: adapter.invoke(invocation, sink, active=active)
        )
        return settle(claim, result, error)

    def reconcile(self, invocation_id: UUID) -> RuntimeResult:
        with db.command() as conn:
            item, row, _, queued = ledger.load(conn, invocation_id)
            if item["status"] == "completed":
                return ledger.settled_result(conn, item)
            if item["status"] not in ("running", "unknown_outcome"):
                raise AdapterError("execution_failed", "没有待核验的已派发调用")
            if ledger.lease_live(row):
                raise AdapterError("unknown_outcome", "原调用仍有有效执行租约")
            claim = ExecutionClaim(invocation_id, item["attempt"], uuid4())
            ledger.assign_lease(conn, row, claim.token)
            invocation = queued.invocation(item)
            not_dispatched = (
                item["status"] == "running" and item["dispatched_at"] is None
            )

        if not_dispatched:
            return settle(
                claim, None, AdapterError("execution_failed", "原调用在派发前退出")
            )

        def original_receipt():
            with db.command() as conn:
                item, row, _, queued = ledger.load(conn, invocation_id)
                ledger.require_fence(item, row, claim, status="reconciling")
                if (
                    not queued.selection.declared_capabilities.get("reconcile")
                    or queued.selection.observed_capabilities.get("reconcile") is False
                ):
                    raise AdapterError(
                        "capability_unsupported",
                        "原运行实例不提供回执核验",
                        dispatch="possibly_dispatched",
                    )
                adapter = preflight.pinned_adapter(conn, queued.selection)
            return adapter.reconcile(invocation)

        result, error = call_adapter(original_receipt)
        return settle(claim, result, error, reconciling=True)


def call_adapter(operation):
    try:
        return operation(), None
    except AdapterError as error:
        return None, error
    except Exception:  # noqa: BLE001 - the persisted intent determines certainty
        return None, AdapterError("execution_failed", "运行实例未返回可校验的结果")


def settle(claim, result, error, *, reconciling=False):
    """Persist normalized execution evidence. Delivery is a separate domain operation."""
    with db.command() as conn:
        item = ledger.lock_invocation(conn, claim.invocation_id)
        row = ledger.lock_scope(conn, item["agent_session_id"])
        ledger.require_fence(
            item, row, claim, status="reconciling" if reconciling else "running"
        )
        try:
            ledger.authorize_scope(conn, row)
        except AdapterError as denied:
            result, error = None, denied
        dispatched = (
            item["dispatched_at"] is not None or item["status"] == "unknown_outcome"
        )
        if error is None:
            if (
                not dispatched
                or not isinstance(result, RuntimeResult)
                or result.status != "completed"
                or (result.invocation_id, result.attempt)
                != (item["id"], item["attempt"])
            ):
                error = AdapterError(
                    "unknown_outcome", "原调用的结果身份或派发证据无法核验"
                )
            else:
                ledger.finish(conn, item, claim, "completed", result=result)
                return result

        terminal_failure = (
            dispatched
            and error.code == "execution_failed"
            and error.error.dispatch == "terminal"
        )
        if not terminal_failure and (
            dispatched or error.error.dispatch != "not_dispatched"
        ):
            if not (reconciling and error.code == "capability_unsupported"):
                error = AdapterError("unknown_outcome", "结果待核验，请沿原调用查询")
            ledger.finish(conn, item, claim, "unknown_outcome", error=error)
        else:
            ledger.finish(conn, item, claim, "failed", error=error)
    raise error
