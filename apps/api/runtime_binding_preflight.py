"""Read-only selection for a new plan. Execution continues through the legacy path."""

import os
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, ValidationError

from . import agent_runtime_bindings as bindings
from . import agent_sessions, chat_delivery, db, dsh_agent, runtime_registry
from .agent_adapter import desktop
from .profile_schema import profile_for

ErrorCode = Literal[
    "runtime_unavailable",
    "capability_unsupported",
    "configuration_error",
    "permission_denied",
    "rate_limited",
    "execution_failed",
    "unknown_outcome",
]
Choice = Literal["default", "backup", "explicit"]


class Rejected(Exception):
    def __init__(self, code: ErrorCode, detail: str):
        self.code = code
        super().__init__(detail)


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


class SelectionSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    owner_id: UUID
    bot_id: UUID
    runtime_instance_id: UUID
    binding_id: UUID
    binding_version_id: UUID
    profile_version_id: UUID
    configuration_source: Literal["profile"] = "profile"
    workspace_binding_id: UUID | None
    purpose: bindings.Purpose
    scope: Literal["organization", "project"]
    project_id: str | None
    risk_level: Literal["R0"] = "R0"
    required_capabilities: tuple[str, ...]
    permission_snapshot: dict
    native_configuration: dict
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
        raise Rejected("execution_failed", "原调用已经失败，新的尝试需要独立授权")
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
    try:
        fixed, current = profile_for(pinned), profile_for(bot)
    except ValidationError as error:
        raise Rejected("configuration_error", "无法读取成员的 Profile 配置") from error

    action = "chat.respond" if request.purpose == "chat" else "task.execute"
    for profile in (current, fixed):
        if request.purpose == "chat" and not chat_delivery.profile_allowed(
            profile, request.project_id
        ):
            raise Rejected("permission_denied", "当前或固定 Profile 拒绝此会话范围")
        if request.project_id is not None and (
            request.project_id not in profile.permissions.project_allowlist
            or "project.read" in profile.permissions.action_denylist
        ):
            raise Rejected("permission_denied", "当前或固定 Profile 拒绝读取此项目")
        if action in profile.permissions.action_denylist or any(
            rule.action == action and rule.require_confirmation
            for rule in profile.permissions.approval_rules
        ):
            raise Rejected(
                "permission_denied", "当前或固定 Profile 拒绝此用途或要求审批"
            )
    return bot, fixed, current


def dsh_settings(conn, request, fixed, current):
    if request.purpose == "chat" and "deterministic_service" in (
        fixed.runtime.response_mode,
        current.runtime.response_mode,
    ):
        raise Rejected("configuration_error", "此 Profile 配置为固定服务聊天")
    if fixed.model.provider_connection_id not in (None, dsh_agent.PROVIDER):
        raise Rejected(
            "configuration_error", "固定 Profile 的原生模型来源与运行实例不兼容"
        )
    requested = fixed.model.dsh_permission or dsh_agent.PERMISSION
    published = current.model.dsh_permission or dsh_agent.PERMISSION
    if request.purpose == "task":
        # Match the existing R0 Task policy instead of borrowing the chat preset.
        requested = dsh_agent.PERMISSION
    levels = dsh_agent.PERMISSION_MODES
    if levels.index(requested) > levels.index(published):
        raise Rejected("permission_denied", "当前 Profile 已收窄原生权限")
    if (
        requested == dsh_agent.DANGER_PERMISSION
        and not conn.execute(
            """SELECT 1 FROM event_outbox WHERE event_type='bot.profile.updated' AND aggregate_id=%s
           AND actor='owner' AND payload @> %s LIMIT 1""",
            (
                request.bot_id,
                Jsonb(
                    {
                        "profile_version_id": str(request.profile_version_id),
                        "confirm_danger_full_access": True,
                    }
                ),
            ),
        ).fetchone()
    ):
        raise Rejected("permission_denied", "此 Profile 版本缺少原生完全访问确认")
    return fixed.model.model_copy(update={"dsh_permission": requested})


def check_budget(conn):
    # Selection only reads the current budget. The dispatcher owns leases and accounting.
    if os.environ.get("PAO_DSH_MAX_COST"):
        raise Rejected("configuration_error", "桌面 DSH 无法满足已配置的货币限额")
    spending = conn.execute(
        """SELECT count(*) AS requests, coalesce(sum((i.usage_json->>'output_tokens')::bigint),0) AS tokens
           FROM agent_invocations i JOIN agent_sessions s ON s.id=i.agent_session_id
           WHERE s.owner_id=%s AND i.started_at>=now()-interval '24 hours'""",
        (db.OWNER,),
    ).fetchone()
    if (
        spending["requests"] >= agent_sessions.MAX_DAILY_INVOCATIONS
        or spending["tokens"] >= agent_sessions.MAX_DAILY_OUTPUT_TOKENS
    ):
        raise Rejected("rate_limited", "已达到组织最近 24 小时的 DSH 调用或输出预算")


def native_configuration(model):
    try:
        status = desktop.health_check()
    except dsh_agent.DSHErr as error:
        raise native_rejection(error) from error
    if not status.enabled or not status.connected:
        raise Rejected("runtime_unavailable", "桌面 DSH 已断开")
    try:
        return dsh_agent.session_configuration(status, model)
    except dsh_agent.DSHErr as error:
        raise native_rejection(error) from error


def native_rejection(error):
    if error.code == "bridge/permission-unavailable" or error.status_code in (401, 403):
        return Rejected("permission_denied", "运行实例拒绝所需的原生权限模式")
    if error.status_code == 429:
        return Rejected("rate_limited", "运行实例达到调用限制")
    return Rejected("configuration_error", "无法校验固定 Profile 的原生配置")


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
    if (
        instance["adapter_id"] != runtime_registry.DSH_ADAPTER
        or version.configuration_source != "profile"
    ):
        raise Rejected("configuration_error", "运行绑定缺少可解析的兼容配置来源")
    model = dsh_settings(conn, request, fixed, current)
    if not instance["enabled"]:
        raise Rejected("runtime_unavailable", "运行实例已停用")
    if binding.runtime_instance_id not in observations:
        observations[binding.runtime_instance_id] = runtime_registry.refresh_health(
            instance
        )
    health = observations[binding.runtime_instance_id]
    if health.reason == "probe_failed":
        raise Rejected("configuration_error", "无法校验运行实例目录")
    if health.status != "ready":
        raise Rejected("runtime_unavailable", "运行实例当前不可用")
    if model.dsh_permission not in (health.observed_permission_modes or []):
        raise Rejected("permission_denied", "运行实例没有提供所需的原生权限模式")
    declared = adapter.describe()
    if (
        any(not declared.get(key) for key in request.required_capabilities)
        or fixed.model.vision_enabled
    ):
        raise Rejected("capability_unsupported", "运行实例未声明必需能力")
    if any(
        health.observed_capabilities.get(key) is False
        for key in request.required_capabilities
    ):
        raise Rejected("capability_unsupported", "运行实例的观测能力不足")
    config = native_configuration(model)
    return SelectionSnapshot(
        owner_id=db.OWNER,
        bot_id=request.bot_id,
        runtime_instance_id=binding.runtime_instance_id,
        binding_id=binding.id,
        binding_version_id=version.id,
        profile_version_id=request.profile_version_id,
        workspace_binding_id=bot["workspace_binding_id"],
        purpose=request.purpose,
        scope="organization" if request.project_id is None else "project",
        project_id=request.project_id,
        required_capabilities=request.required_capabilities,
        permission_snapshot=agent_sessions.permission_snapshot(config["permission"]),
        native_configuration=config,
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
