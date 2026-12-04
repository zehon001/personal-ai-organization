"""Read-only selection for a new plan. Execution continues through the legacy path."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError

from . import agent_runtime_bindings as bindings
from . import db, runtime_budget, runtime_registry
from .runtime_contract import AdapterError as Rejected
from .runtime_contract import PreparedRuntime, PrepareRequest, RuntimeScope

Choice = Literal["default", "backup", "explicit"]


class ApprovalRule(BaseModel):
    action: str
    require_confirmation: bool = True


class ProfileAuthorization(BaseModel):
    project_allowlist: list[str] = Field(default_factory=list)
    action_denylist: list[str] = Field(default_factory=list)
    approval_rules: list[ApprovalRule] = Field(default_factory=list)


@dataclass(frozen=True)
class PreflightRequest:
    """Inputs resolved by PAO. An invocation ID refers to an existing attempt."""

    bot_id: UUID
    profile_version_id: UUID
    purpose: bindings.Purpose
    project_id: str | None = None
    explicit_binding_id: UUID | None = None
    required_capabilities: tuple[str, ...] = ()
    risk_level: str = "R0"
    invocation_id: UUID | None = None


class SelectionSnapshot(PreparedRuntime):
    scope: Literal["organization", "project"]
    risk_level: Literal["R0"] = "R0"
    selected_by: Choice


def reject_existing_attempt(conn, request):
    if request.invocation_id is None:
        return
    prior = conn.execute(
        """SELECT i.status, i.outcome_certainty, i.dispatched_at, s.status AS session_status
           FROM agent_invocations i JOIN agent_sessions s ON s.id=i.agent_session_id
           WHERE i.id=%s AND s.owner_id=%s AND s.bot_id=%s AND s.kind=%s
             AND s.project_id IS NOT DISTINCT FROM %s AND s.profile_version_id=%s""",
        (
            request.invocation_id,
            db.OWNER,
            request.bot_id,
            request.purpose,
            request.project_id,
            request.profile_version_id,
        ),
    ).fetchone()
    if prior is None:
        raise Rejected("permission_denied", "原调用不属于本次授权范围")
    if prior["outcome_certainty"] == "unknown" or "unknown_outcome" in (
        prior["status"],
        prior["session_status"],
    ):
        raise Rejected("unknown_outcome", "请沿原实例和调用标识核验结果")
    if prior["dispatched_at"] and prior["outcome_certainty"] == "pending":
        raise Rejected("unknown_outcome", "已派发的原调用需要确认结果")
    if prior["outcome_certainty"] == "failed" or prior["status"] == "failed":
        raise Rejected(
            "execution_failed",
            "原调用已经失败，新的尝试需要独立授权",
            dispatch="terminal",
        )
    raise Rejected("configuration_error", "已有调用沿用已固定的会话与绑定")


def authorize(conn, request):
    if request.purpose not in ("chat", "task") or request.risk_level != "R0":
        raise Rejected("permission_denied", "此计划需要当前预检范围以外的授权")
    if request.purpose == "task" and request.project_id is None:
        raise Rejected("permission_denied", "任务需要获授权的项目范围")
    if request.purpose != "task" and request.explicit_binding_id is not None:
        raise Rejected("permission_denied", "显式绑定选择用于新任务")

    try:
        bot = bindings.owned_bot(conn, request.bot_id)
        if request.project_id is not None:
            db.authorize_project(conn, request.project_id, request.bot_id)
    except HTTPException as error:
        raise Rejected("permission_denied", "成员或项目未授权") from error
    if bot["lifecycle"] != "active":
        raise Rejected("permission_denied", "成员目前不接收新工作")
    pinned = conn.execute(
        "SELECT profile FROM effective_profile_versions WHERE id=%s AND bot_id=%s",
        (request.profile_version_id, request.bot_id),
    ).fetchone()
    if pinned is None:
        raise Rejected("permission_denied", "未找到此成员的固定 Profile 版本")
    fixed, current = pinned["profile"], bot["profile"]
    if not isinstance(fixed, dict) or not isinstance(current, dict):
        raise Rejected("configuration_error", "无法读取成员的 Profile 配置")
    action = "chat.respond" if request.purpose == "chat" else "task.execute"
    for profile in (current, fixed):
        try:
            access = ProfileAuthorization.model_validate(profile.get("permissions", {}))
        except ValidationError as error:
            raise Rejected(
                "configuration_error", "无法读取成员的组织授权配置"
            ) from error
        if request.project_id is not None and (
            request.project_id not in access.project_allowlist
            or "project.read" in access.action_denylist
        ):
            raise Rejected("permission_denied", "当前或固定 Profile 拒绝读取此项目")
        if action in access.action_denylist or any(
            rule.action == action and rule.require_confirmation
            for rule in access.approval_rules
        ):
            raise Rejected(
                "permission_denied", "当前或固定 Profile 拒绝此用途或要求审批"
            )
    return bot, fixed, current


def publication_evidence(conn, request):
    event = conn.execute(
        """SELECT payload FROM event_outbox WHERE event_type='bot.profile.updated'
           AND aggregate_id=%s AND actor='owner' AND payload->>'profile_version_id'=%s
           ORDER BY cursor DESC LIMIT 1""",
        (request.bot_id, str(request.profile_version_id)),
    ).fetchone()
    return event["payload"] if event else {}


def check_budget(conn):
    # Selection only reads the current budget. The dispatcher owns leases and accounting.
    spending = runtime_budget.daily_usage(conn, db.OWNER)
    if (
        spending["requests"] >= runtime_budget.MAX_DAILY_INVOCATIONS
        or spending["tokens"] >= runtime_budget.MAX_DAILY_OUTPUT_TOKENS
    ):
        raise Rejected("rate_limited", "已达到组织最近 24 小时的运行调用或输出预算")


def candidate(
    conn, request, bot, fixed, current, binding_id, choice: Choice, observations
):
    try:
        binding = bindings.require_binding(conn, request.bot_id, binding_id)
        instance = runtime_registry.get_instance(conn, binding.runtime_instance_id)
        adapter = runtime_registry.registered_adapter(instance)
    except HTTPException as error:
        category = (
            "permission_denied"
            if error.status_code in (403, 404)
            else "configuration_error"
        )
        raise Rejected(category, "绑定或运行实例未在本次范围内登记") from error
    version = binding.version
    allowed_scope = (
        version.allow_organization
        if request.project_id is None
        else request.project_id in version.project_ids
    )
    if (
        not binding.enabled
        or not allowed_scope
        or request.purpose not in version.purposes
    ):
        raise Rejected("permission_denied", "运行绑定未获本次用途或范围授权")
    if adapter.runtime is None:
        raise Rejected("configuration_error", "运行实例没有已登记的执行契约")
    if binding.runtime_instance_id not in observations:
        observations[binding.runtime_instance_id] = runtime_registry.refresh_health(
            instance
        )
    health = observations[binding.runtime_instance_id]
    scope = RuntimeScope(
        owner_id=db.OWNER,
        bot_id=request.bot_id,
        adapter_id=instance["adapter_id"],
        runtime_instance_id=binding.runtime_instance_id,
        binding_id=binding.id,
        binding_version_id=version.id,
        profile_version_id=request.profile_version_id,
        workspace_binding_id=bot["workspace_binding_id"],
        purpose=request.purpose,
        project_id=request.project_id,
        required_capabilities=request.required_capabilities,
    )
    prepared = adapter.runtime.prepare(
        PrepareRequest(
            scope=scope,
            configuration_source=version.configuration_source,
            fixed_profile=fixed,
            current_profile=current,
            publication_evidence=publication_evidence(conn, request),
        ),
        health,
    )
    if not instance["enabled"] or not health.enabled or health.status != "ready":
        if health.error:
            raise Rejected(
                health.error.code, health.error.message, dispatch=health.error.dispatch
            )
        raise Rejected("runtime_unavailable", "运行实例当前不可用")
    declared = adapter.describe()
    if any(not declared.get(key) for key in request.required_capabilities):
        raise Rejected("capability_unsupported", "运行实例未声明必需能力")
    if any(
        health.observed_capabilities.get(key) is False
        for key in request.required_capabilities
    ):
        raise Rejected("capability_unsupported", "运行实例的观测能力不足")
    return SelectionSnapshot(
        **scope.model_dump(),
        **prepared.model_dump(),
        configuration_source=version.configuration_source,
        scope="organization" if request.project_id is None else "project",
        selected_by=choice,
    )


def select(conn, request: PreflightRequest):
    reject_existing_attempt(conn, request)
    bot, fixed, current = authorize(conn, request)
    check_budget(conn)
    observations = {}
    if request.explicit_binding_id:
        return candidate(
            conn,
            request,
            bot,
            fixed,
            current,
            request.explicit_binding_id,
            "explicit",
            observations,
        )
    preferences = bindings.preferences(conn, request.bot_id)
    if preferences.default_binding_id is None:
        raise Rejected("configuration_error", "请先配置默认运行绑定")
    try:
        return candidate(
            conn,
            request,
            bot,
            fixed,
            current,
            preferences.default_binding_id,
            "default",
            observations,
        )
    except Rejected as error:
        if (
            error.code not in ("runtime_unavailable", "capability_unsupported")
            or error.error.dispatch != "not_dispatched"
            or preferences.backup_binding_id is None
        ):
            raise
    return candidate(
        conn,
        request,
        bot,
        fixed,
        current,
        preferences.backup_binding_id,
        "backup",
        observations,
    )
