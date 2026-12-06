"""Coordinate planning, fenced dispatch and reconciliation for PAO Agent calls."""

import hashlib
from dataclasses import replace
from uuid import UUID, uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from . import agent_sessions as sessions
from . import db
from . import execution_ledger as ledger
from . import runtime_binding_preflight as preflight
from .execution_ledger import ExecutionClaim
from .runtime_binding_preflight import ExecutionRequest, ExecutionSelectionSnapshot
from .runtime_contract import (
    AdapterError,
    NativeSessionInvalid,
    RuntimeInput,
    RuntimeResult,
)


def scoped_request(row, request):
    if (
        request.pao_session_id != row["id"]
        or request.owner_id != row["owner_id"]
        or request.bot_id != row["bot_id"]
        or request.project_id != row["project_id"]
        or request.purpose != row["kind"]
        or request.profile_version_id != row["profile_version_id"]
        or request.conversation_id not in (None, row["conversation_id"])
    ):
        raise AdapterError("permission_denied", "请求与已授权的 PAO 会话不匹配")
    return replace(request, conversation_id=row["conversation_id"])


def authorized_row(conn, session_id):
    try:
        return sessions.session(conn, session_id, lock=True)
    except HTTPException as error:
        raise AdapterError("permission_denied", "未找到已授权的 PAO 会话") from error


def pinned(row, request):
    if row["selection"] is None:
        raise AdapterError("configuration_error", "原调用缺少可核验的运行选择")
    snapshot = ExecutionSelectionSnapshot.model_validate(row["selection"])
    if request.explicit_binding_id not in (None, snapshot.binding_id):
        raise AdapterError("configuration_error", "请显式换代后使用另一个运行绑定")
    return snapshot


def saved_request(conn, item, row):
    if item["request"]:
        return scoped_request(row, ledger.REQUEST.validate_python(item["request"]))
    # Revision 105 imports earlier attempts with their original keys and Session scope.
    return sessions.execution_request(conn, row)


def verify_dispatch(conn, row, request, *, continuing=False):
    sessions.require_open(row)
    return verify_execution_scope(conn, row, request, continuing=continuing)


def verify_execution_scope(conn, row, request, *, continuing=False):
    scope = sessions.authorize_execution(conn, row, request, continuing=continuing)
    adapter = preflight.validate_pinned(
        conn, pinned(row, request), request, authorized=scope
    )
    sessions.recheck_context(conn, row)
    return adapter


def call_adapter(operation):
    try:
        return operation(), None
    except AdapterError as error:
        return None, error
    except Exception:  # noqa: BLE001 - persisted intent determines certainty
        return None, AdapterError("execution_failed", "运行实例未返回可校验的结果")


def settle(claim, result, error, *, reconciling=False):
    with db.command() as conn:
        item, row = ledger.load(conn, claim.invocation_id)
        ledger.require_fence(item, row, claim, reconciling=reconciling)
        try:
            request = saved_request(conn, item, row)
            if not reconciling and row["selection"]:
                verify_dispatch(conn, row, request, continuing=True)
            else:
                sessions.authorize_execution(
                    conn, row, request, continuing=not reconciling
                )
                sessions.recheck_context(conn, row)
        except AdapterError as denied:
            result, error = None, denied
        dispatched = (
            item["dispatched_at"] is not None or item["outcome_certainty"] == "unknown"
        )
        if error is None:
            if (
                dispatched
                and isinstance(result, RuntimeResult)
                and (result.invocation_id, result.attempt)
                == (item["id"], item["attempt"])
            ):
                ledger.finish(conn, item, row, result.status, result=result)
                return result
            error = AdapterError(
                "unknown_outcome", "原调用的结果身份或派发证据无法核验"
            )
        terminal = (
            dispatched
            and error.code == "execution_failed"
            and error.error.dispatch == "terminal"
        )
        if not terminal and (dispatched or error.error.dispatch != "not_dispatched"):
            stored = AdapterError("unknown_outcome", "结果待核验，请沿原调用查询")
            ledger.finish(conn, item, row, "unknown_outcome", error=stored)
            if not (reconciling and error.code == "capability_unsupported"):
                error = stored
        else:
            ledger.finish(
                conn,
                item,
                row,
                "failed",
                error=error,
                session_status=(
                    "needs_reset"
                    if isinstance(error, NativeSessionInvalid)
                    else "runtime_unavailable"
                    if error.code == "runtime_unavailable"
                    else None
                ),
            )
    raise error


class AgentExecutionService:
    def plan(self, request: ExecutionRequest) -> ExecutionSelectionSnapshot:
        if request.pao_session_id:
            with db.transaction() as conn:
                row = authorized_row(conn, request.pao_session_id)
                request = scoped_request(row, request)
                scope = sessions.authorize_execution(conn, row, request)
                preflight.reject_existing_attempt(conn, request)
                sessions.require_open(row)
                if row["selection"]:
                    selection = pinned(row, request)
                    preflight.validate_pinned(
                        conn, selection, request, authorized=scope
                    )
                    return selection.model_copy(update={"selected_by": "pinned"})
        return preflight.select(request)

    def enqueue(
        self,
        request: ExecutionRequest,
        payload: RuntimeInput,
        *,
        command_key: str,
        attempt: int = 1,
    ) -> UUID:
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
            row = authorized_row(conn, request.pao_session_id)
            request = scoped_request(row, request)
            sessions.authorize_execution(conn, row, request)
            preflight.reject_existing_attempt(conn, request)
            if saved := ledger.prior(
                conn, key, ledger.signature(request, payload, attempt, None)
            ):
                return saved["id"]
        selection = self.plan(request)
        with db.command() as conn:
            row = authorized_row(conn, request.pao_session_id)
            scope = sessions.authorize_execution(conn, row, request)
            if saved := ledger.prior(
                conn, key, ledger.signature(request, payload, attempt, None)
            ):
                return saved["id"]
            if row["selection"]:
                preflight.validate_pinned(
                    conn, pinned(row, request), request, authorized=scope
                )
            else:
                sessions.require_open(row)
                preflight.validate_pinned(
                    conn, selection, request, new_plan=True, authorized=scope
                )
                row = sessions.fix_selection(conn, row, selection)
            return ledger.enqueue(
                conn, row, request, payload, key=key, attempt=attempt
            )["id"]

    def submit(self, conn, row, request, *, attempt, chat=None):
        """Commit the authorized product request for planning by either Worker."""
        request = scoped_request(row, request)
        sessions.authorize_execution(conn, row, request)
        execution_id = chat["id"] if chat else row["task_run_id"] or row["preview_id"]
        key = f"{execution_id}:{attempt}"
        return ledger.enqueue(
            conn, row, request, None, key=key, attempt=attempt, chat=chat
        )

    def claim(self, invocation_id: UUID, attempt: int) -> ExecutionClaim | None:
        with db.command() as conn:
            item, row = ledger.load(conn, invocation_id)
            if item["status"] == "unknown_outcome":
                raise AdapterError("unknown_outcome", "请核验原调用")
            if (
                item["attempt"] != attempt
                or item["status"] != "queued"
                or row["lease_id"]
                or not ledger.head(conn, item)
            ):
                return None
            sessions.require_open(row)
            request = saved_request(conn, item, row)
            scope = sessions.authorize_execution(conn, row, request)
            if row["selection"]:
                preflight.validate_pinned(
                    conn, pinned(row, request), request, authorized=scope
                )
            return ledger.claim(conn, item, row)

    def execute(
        self, claim: ExecutionClaim, *, build=None, stage=None
    ) -> RuntimeResult:
        with db.command() as conn:
            item, row = ledger.load(conn, claim.invocation_id)
            ledger.require_fence(item, row, claim)
            if item["dispatched_at"]:
                raise AdapterError("unknown_outcome", "原调用已记录派发意图")
            # Consuming the claim also fences a duplicate caller before native setup.
            claim = ledger.set_lease(conn, item, row, uuid4())
        try:
            with db.transaction() as conn:
                item, row = ledger.load(conn, claim.invocation_id)
                request = saved_request(conn, item, row)
            adapter, invocation, profile_version, selection = self.prepare(
                claim, request, build
            )
            mapping = self.prepare_native(
                claim, adapter, invocation, profile_version, selection
            )
            with db.command() as conn:
                item, row = ledger.load(conn, claim.invocation_id)
                ledger.require_fence(item, row, claim)
                verify_dispatch(conn, row, request)
                if mapping != invocation.target.session:
                    row = sessions.save_mapping(conn, row, mapping)
                invocation = ledger.runtime_invocation(item, row)
                if stage and invocation.attachments:
                    stage(conn, item, row, invocation)
            self.release_previous_inputs(claim, adapter, invocation.target)
        except HTTPException as error:
            denied = error.status_code == 403
            return settle(
                claim,
                None,
                AdapterError(
                    "permission_denied" if denied else "configuration_error",
                    str(error.detail),
                ),
            )
        except AdapterError as error:
            return settle(claim, None, error)

        def sink(event):
            if (event.invocation_id, event.attempt) != (
                claim.invocation_id,
                claim.attempt,
            ):
                raise AdapterError("execution_failed", "运行事件的原调用身份不匹配")
            with db.command() as conn:
                item, row = ledger.load(conn, claim.invocation_id)
                if event.kind != "dispatching" and (
                    item["status"] != "running"
                    or item["claim_token"] != claim.token
                    or row["lease_id"] != claim.token
                    or item["cancel_requested_at"]
                    or not ledger.lease_live(row)
                ):
                    return
                ledger.require_fence(item, row, claim)
                verify_dispatch(
                    conn, row, request, continuing=bool(item["dispatched_at"])
                )
                if event.kind == "dispatching":
                    preflight.check_budget(conn, exclude_invocation=item["id"])
                    ledger.dispatch_intent(conn, item)
                elif not item["dispatched_at"]:
                    raise AdapterError("execution_failed", "运行回执先于派发意图")
                capability = {
                    "output_delta": "streaming",
                    "tool_started": "tool_events",
                    "tool_completed": "tool_events",
                    "waiting_approval": "approval_policy",
                }.get(event.kind)
                if capability and not selection.declared_capabilities.get(capability):
                    return
                ledger.heartbeat(conn, row)
                summary = event.model_dump(
                    include={"delta", "tool_name"}, exclude_none=True
                )
                source_key = (
                    f"{event.kind}:{event.source_id}"
                    if event.kind in ("output_delta", "tool_started", "tool_completed")
                    else event.kind
                )
                sessions.event(
                    conn,
                    row["id"],
                    event.kind,
                    item["id"],
                    source_key=source_key,
                    **summary,
                )

        def active():
            with db.command() as conn:
                item, row = ledger.load(conn, claim.invocation_id)
                if (
                    item["status"] in ("unknown_outcome", "interrupted")
                    or item["cancel_requested_at"]
                ):
                    return False
                ledger.require_fence(item, row, claim)
                verify_dispatch(
                    conn, row, request, continuing=bool(item["dispatched_at"])
                )
                ledger.heartbeat(conn, row)
                return True

        result, error = call_adapter(
            lambda: adapter.invoke(invocation, sink, active=active)
        )
        return settle(claim, result, error)

    def prepare(self, claim, request, build):
        with db.transaction() as conn:
            item, row = ledger.load(conn, claim.invocation_id)
            ledger.require_fence(item, row, claim)
            sessions.authorize_execution(conn, row, request)
            fixed = row["selection"] is not None
        selection = None if fixed else preflight.select(request)
        with db.command() as conn:
            item, row = ledger.load(conn, claim.invocation_id)
            ledger.require_fence(item, row, claim)
            scope = sessions.authorize_execution(conn, row, request)
            sessions.require_open(row)
            if fixed:
                selection = pinned(row, request)
            adapter = preflight.validate_pinned(
                conn, selection, request, new_plan=not fixed, authorized=scope
            )
            sessions.recheck_context(conn, row)
            if not fixed:
                row = sessions.fix_selection(conn, row, selection)
            row = sessions.prepare_workspace(conn, row, selection)
            version = conn.execute(
                "SELECT * FROM bot_profile_versions WHERE id=%s",
                (row["profile_version_id"],),
            ).fetchone()
            if item["runtime_input"] is None:
                if build is None:
                    raise AdapterError(
                        "configuration_error", "调用缺少已授权的轮次输入"
                    )
                payload = build(conn, item, row, selection, version)
                item = conn.execute(
                    "UPDATE agent_invocations SET runtime_input=%s WHERE id=%s RETURNING *",
                    (Jsonb(payload.model_dump(mode="json")), item["id"]),
                ).fetchone()
            ledger.heartbeat(conn, row)
            return adapter, ledger.runtime_invocation(item, row), version, selection

    def prepare_native(self, claim, adapter, invocation, version, selection):
        target = invocation.target
        mapping = adapter.prepare_session(target, version)
        sessions.validate_mapping(
            target.session, mapping, selection.declared_capabilities
        )
        if mapping.native_session_id != target.session.native_session_id:
            raise AdapterError("permission_denied", "只有原生创建可登记新会话映射")
        if not selection.declared_capabilities.get("native_session"):
            return mapping
        target = target.model_copy(update={"session": mapping})
        # Recheck after local preparation and immediately before a native operation.
        with db.command() as conn:
            item, row = ledger.load(conn, claim.invocation_id)
            ledger.require_fence(item, row, claim)
            verify_dispatch(conn, row, saved_request(conn, item, row))
            ledger.heartbeat(conn, row)
        if mapping.native_session_id is None:
            mapping = adapter.create_session(target)
            if not mapping.native_session_id:
                raise AdapterError(
                    "configuration_error", "Adapter 未返回声明的原生会话映射"
                )
        elif selection.declared_capabilities.get("resume"):
            adapter.resume_session(target)
        return mapping

    def release_previous_inputs(self, claim, adapter, target):
        if not target.session.native_session_id:
            return
        with db.transaction() as conn:
            item, row = ledger.load(conn, claim.invocation_id)
            ledger.require_fence(item, row, claim)
            earlier = conn.execute(
                """SELECT * FROM agent_invocations WHERE agent_session_id=%s AND id<>%s
                   AND status IN ('completed','interrupted','failed') AND inputs_released_at IS NULL
                   AND (runtime_input->'attachments') <> '[]'::jsonb""",
                (row["id"], item["id"]),
            ).fetchall()
        for item in earlier:
            adapter.release_inputs(ledger.runtime_invocation(item, row))
            with db.command() as conn:
                conn.execute(
                    "UPDATE agent_invocations SET inputs_released_at=now() WHERE id=%s",
                    (item["id"],),
                )

    def resume_session(self, session_id):
        with db.transaction() as conn:
            row = authorized_row(conn, session_id)
            sessions.require_open(row)
            if not (
                row["native_session_id"]
                and row["selection"]
                and row["selection"]["declared_capabilities"].get("resume")
            ):
                raise AdapterError(
                    "capability_unsupported", "原运行实例不支持恢复原生会话"
                )
            if row["lease_id"]:
                return row
            request = sessions.execution_request(conn, row)
            adapter = verify_dispatch(conn, row, request)
            target = sessions.target(row)
        try:
            adapter.resume_session(target)
        except NativeSessionInvalid:
            with db.command() as conn:
                conn.execute(
                    """UPDATE agent_sessions SET status='needs_reset',failure_summary=%s
                       WHERE id=%s AND native_session_id=%s AND last_sequence=%s
                         AND lease_id IS NULL AND closed_at IS NULL""",
                    (
                        "原生会话已失效，请显式重置",
                        session_id,
                        target.session.native_session_id,
                        row["last_sequence"],
                    ),
                )
        with db.transaction() as conn:
            return sessions.session(conn, session_id)

    def reconcile(self, invocation_id: UUID, *, verify=None) -> RuntimeResult:
        with db.command() as conn:
            item, row = ledger.load(conn, invocation_id)
            request = saved_request(conn, item, row)
            sessions.authorize_execution(conn, row, request)
            sessions.recheck_context(conn, row)
            if (
                item["status"] in ("completed", "interrupted")
                and item["result"] is not None
            ):
                return ledger.settled_result(item)
            if item["status"] not in ("running", "unknown_outcome"):
                raise AdapterError("execution_failed", "没有待核验的原调用")
            if ledger.lease_live(row):
                raise AdapterError("unknown_outcome", "原调用仍有有效执行租约")
            if item["dispatched_at"] is None:
                error = AdapterError("execution_failed", "原调用在派发前退出")
                ledger.finish(conn, item, row, "failed", error=error)
                adapter = invocation = None
            else:
                selection = pinned(row, request)
                if (
                    not selection.declared_capabilities.get("reconcile")
                    or selection.observed_capabilities.get("reconcile") is False
                ):
                    unsupported = AdapterError(
                        "capability_unsupported", "原实例不支持原调用核验"
                    )
                    ledger.finish(conn, item, row, "unknown_outcome", error=unsupported)
                    adapter = invocation = None
                    error = unsupported
                else:
                    adapter = preflight.pinned_adapter(conn, selection)
                    invocation = ledger.runtime_invocation(item, row)
                    claim = ledger.set_lease(conn, item, row, uuid4())
        if adapter is None:
            raise error
        result, error = call_adapter(lambda: adapter.reconcile(invocation))
        if result and verify and not verify(result):
            error = AdapterError("unknown_outcome", "原调用回执指纹不匹配")
        return settle(claim, result, error, reconciling=True)


execution = AgentExecutionService()
