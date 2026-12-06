"""Choose one authorized runtime for a new plan and recheck pinned selections."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError

from . import agent_runtime_bindings as bindings
from . import core, db, runtime_budget, runtime_registry
from .profile_schema import FILE_ACCESS_ORDER, FileAccess
from .runtime_contract import AdapterError as Rejected
from .runtime_contract import (
    PreparedRuntime,
    PrepareRequest,
    RuntimeErrorView,
    RuntimePolicy,
    RuntimeScope,
)

Choice = Literal["default", "backup", "explicit", "pinned"]


class ApprovalRule(BaseModel):
    action: str
    require_confirmation: bool = True


class ProfileAuthorization(BaseModel):
    project_allowlist: list[str] = Field(default_factory=list)
    action_denylist: list[str] = Field(default_factory=list)
    approval_rules: list[ApprovalRule] = Field(default_factory=list)
    file_access_policy: FileAccess = "none"


@dataclass(frozen=True)
class ExecutionRequest:
    """Trusted request assembled from PAO objects. Existing attempts are reconciled."""

    bot_id: UUID
    profile_version_id: UUID
    purpose: Literal["chat", "task", "preview"]
    project_id: str | None = None
    explicit_binding_id: UUID | None = None
    required_capabilities: tuple[str, ...] = ()
    risk_level: str = "R0"
    invocation_id: UUID | None = None
    owner_id: UUID = db.OWNER
    conversation_id: UUID | None = None
    pao_session_id: UUID | None = None
    deadline: datetime | None = None
    explicit_binding_version_id: UUID | None = None


PreflightRequest = ExecutionRequest


class ExecutionSelectionSnapshot(PreparedRuntime):
    schema_version: Literal[1] = 1
    scope: Literal["organization", "project"]
    risk_level: Literal["R0"] = "R0"
    selected_by: Choice
    policy_profile_version_id: UUID
    agent_type_id: str
    adapter_contract_version: int
    workspace_generation: int | None
    declared_capabilities: dict[str, bool]
    observed_capabilities: dict[str, bool]
    observed_at: datetime | None
    preferences_revision: int | None = None
    default_error: RuntimeErrorView | None = None
    deadline: datetime | None = None


class RuntimePreview(BaseModel):
    bot_id: UUID
    project_id: str | None
    purpose: bindings.Purpose
    observed_at: datetime
    binding_id: UUID | None = None
    binding_version_id: UUID | None = None
    binding_name: str | None = None
    binding_version: int | None = None
    profile_version_id: UUID | None = None
    runtime_instance_id: UUID | None = None
    connection: str | None = None
    agent_type: str | None = None
    provider: str | None = None
    model: str | None = None
    reasoning: str | None = None
    permission: str | None = None
    selected_by: Choice | None = None
    error: RuntimeErrorView | None = None
    default_error: RuntimeErrorView | None = None


def provider(configuration):
    if "selection" in configuration:
        return configuration["selection"].get("provider")
    if "account" in configuration and "effort" in configuration:
        from .codex_protocol import PROVIDER

        return PROVIDER
    return None


def reasoning(configuration):
    return configuration.get("selection", {}).get("reasoning") or configuration.get(
        "effort"
    )


def preview(bot_id: UUID, purpose: bindings.Purpose, project_id: str | None):
    with db.transaction() as conn:
        if project_id is not None:
            db.authorize_project(conn, project_id)
        bot = bindings.owned_bot(conn, bot_id)
    result = RuntimePreview(
        bot_id=bot_id,
        project_id=project_id,
        purpose=purpose,
        observed_at=datetime.now(UTC),
    )
    if bot["current_profile_version_id"] is None:
        result.error = Rejected("configuration_error", "请先发布角色与行为配置").error
        return result
    request = ExecutionRequest(
        bot_id, bot["current_profile_version_id"], purpose, project_id
    )
    try:
        selected = select(request)
        with db.transaction() as conn:
            validate_pinned(conn, selected, request, new_plan=True)
            instance = runtime_registry.get_instance(conn, selected.runtime_instance_id)
            version = bindings.require_version(
                conn, bot_id, selected.binding_id, selected.binding_version_id
            )
    except Rejected as error:
        result.error = error.error
        return result
    return result.model_copy(
        update={
            "observed_at": datetime.now(UTC),
            "binding_id": selected.binding_id,
            "binding_version_id": selected.binding_version_id,
            "binding_name": version.display_name,
            "binding_version": version.version_number,
            "profile_version_id": selected.profile_version_id,
            "runtime_instance_id": selected.runtime_instance_id,
            "connection": instance["display_name"],
            "agent_type": selected.agent_type_id,
            "provider": provider(selected.native_configuration),
            "model": selected.model_label,
            "reasoning": reasoning(selected.native_configuration),
            "permission": selected.permission_snapshot.get("permission"),
            "selected_by": selected.selected_by,
            "default_error": selected.default_error,
        }
    )


def check_deadline(deadline):
    if deadline is not None and (
        deadline.utcoffset() is None or deadline <= datetime.now(UTC)
    ):
        raise Rejected("configuration_error", "执行计划的期限无效或已过期")


def reject_existing_attempt(conn, request):
    if request.invocation_id is None:
        return
    prior = conn.execute(
        """SELECT i.status, i.outcome_certainty, i.dispatched_at, s.status AS session_status
           FROM agent_invocations i JOIN agent_sessions s ON s.id=i.agent_session_id
           WHERE i.id=%s AND s.owner_id=%s AND s.bot_id=%s AND s.kind=%s
             AND s.project_id IS NOT DISTINCT FROM %s AND s.profile_version_id=%s
             AND (%s::uuid IS NULL OR s.id=%s)""",
        (
            request.invocation_id,
            db.OWNER,
            request.bot_id,
            request.purpose,
            request.project_id,
            request.profile_version_id,
            request.pao_session_id,
            request.pao_session_id,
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


def authorize(conn, request, *, continuing=False):
    if (
        request.owner_id != db.OWNER
        or request.purpose not in ("chat", "task", "preview")
        or request.risk_level != "R0"
    ):
        raise Rejected("permission_denied", "此计划需要当前预检范围以外的授权")
    if request.purpose == "task" and request.project_id is None:
        raise Rejected("permission_denied", "任务需要获授权的项目范围")
    if (
        request.purpose == "chat"
        and request.explicit_binding_id is not None
        and request.conversation_id is None
    ):
        raise Rejected("permission_denied", "显式聊天绑定需要已授权的会话")

    try:
        if request.project_id is not None:
            db.authorize_project(conn, request.project_id, request.bot_id)
        if request.conversation_id is not None:
            chat = core.conversation(conn, request.conversation_id)
            if request.purpose != "chat" or chat["project_id"] != request.project_id:
                raise HTTPException(403, "调用与已授权会话不匹配")
            if (
                request.explicit_binding_id
                and chat["bot_id"] != request.bot_id
                and not conn.execute(
                    """SELECT 1 FROM agent_sessions WHERE id=%s AND owner_id=%s
                       AND conversation_id=%s AND bot_id=%s AND kind='chat'""",
                    (
                        request.pao_session_id,
                        request.owner_id,
                        chat["id"],
                        request.bot_id,
                    ),
                ).fetchone()
            ):
                raise HTTPException(403, "提及成员的显式绑定需要原 PAO 会话")
        bot = bindings.owned_bot(conn, request.bot_id)
    except HTTPException as error:
        raise Rejected("permission_denied", "成员或项目未授权") from error
    pinned = conn.execute(
        "SELECT profile FROM bot_profile_versions WHERE id=%s AND bot_id=%s AND is_preview=%s",
        (request.profile_version_id, request.bot_id, request.purpose == "preview"),
    ).fetchone()
    if pinned is None:
        raise Rejected("permission_denied", "未找到此成员的固定 Profile 版本")
    fixed, current = pinned["profile"], bot["profile"]
    if request.purpose == "preview" and bot["lifecycle"] == "draft" and current is None:
        if request.project_id is not None:
            raise Rejected("permission_denied", "未发布成员的预览仅限组织范围")
        current = fixed
    if not isinstance(fixed, dict) or not isinstance(current, dict):
        raise Rejected("configuration_error", "无法读取成员的 Profile 配置")
    if (
        bot["lifecycle"] != "active"
        and not (request.purpose == "preview" and bindings.editable(bot))
        and not (
            continuing
            and bot["lifecycle"] == "paused"
            and fixed["behavior_norms"]["policy"]["interruption_policy"]
            == "finish_running"
        )
    ):
        raise Rejected("permission_denied", "成员目前不接收新工作")
    action = "task.execute" if request.purpose == "task" else "chat.respond"
    for profile in (current, fixed):
        try:
            access = ProfileAuthorization.model_validate(
                profile["organization_permissions"]
            )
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
        if (
            request.purpose == "chat"
            and request.project_id is not None
            and profile["organization_context"]["response_mode"]
            == "deterministic_service"
        ):
            raise Rejected(
                "permission_denied", "当前或固定 Profile 仅允许已配置的组织服务"
            )
    return bot, fixed, current


def effective_policy(fixed, current, request):
    limits = [
        profile["organization_permissions"]["file_access_policy"]
        for profile in (fixed, current)
    ]
    if request.purpose in ("task", "preview"):
        limits.append("workspace_readonly")
    return RuntimePolicy(file_access=min(limits, key=FILE_ACCESS_ORDER.index))


def check_budget(conn, *, exclude_invocation=None):
    # Selection only reads the current budget. The dispatcher owns leases and accounting.
    if runtime_budget.daily_limit_reached(
        conn, db.OWNER, exclude_invocation=exclude_invocation
    ):
        raise Rejected("rate_limited", "已达到组织最近 24 小时的运行调用或输出预算")


def binding_resources(conn, bot_id, binding_id):
    try:
        binding = bindings.require_binding(conn, bot_id, binding_id)
        instance = runtime_registry.get_instance(conn, binding.runtime_instance_id)
    except HTTPException as error:
        category = (
            "permission_denied"
            if error.status_code in (403, 404)
            else "configuration_error"
        )
        raise Rejected(category, "绑定或运行实例未在本次范围内登记") from error
    return binding, instance


def require_scope(version, request):
    permitted = (
        version.allow_organization
        if request.project_id is None
        else request.project_id in version.project_ids
    )
    purpose = "chat" if request.purpose == "preview" else request.purpose
    if not permitted or purpose not in version.purposes:
        raise Rejected("permission_denied", "运行绑定未获本次用途或范围授权")


def authorized_binding(conn, request, binding_id):
    binding, instance = binding_resources(conn, request.bot_id, binding_id)
    if not binding.enabled:
        raise Rejected("permission_denied", "运行绑定已停用")
    require_scope(binding.version, request)
    return binding, instance


def adapter_for(instance):
    try:
        adapter = runtime_registry.registered_adapter(instance)
    except HTTPException as error:
        raise Rejected("configuration_error", "运行实例的执行契约未登记") from error
    if adapter.runtime is None:
        raise Rejected("configuration_error", "运行实例没有已登记的执行契约")
    return adapter


def candidate(request, binding_id, choice: Choice, observations):
    with db.transaction() as conn:
        bot, fixed, current = authorize(conn, request)
        check_budget(conn)
        binding, instance = authorized_binding(conn, request, binding_id)
        version = (
            bindings.require_version(
                conn, request.bot_id, binding_id, request.explicit_binding_version_id
            )
            if request.explicit_binding_version_id
            else binding.version
        )
        require_scope(version, request)
        if (
            version.native_configuration is None
            or binding.version.native_configuration is None
        ):
            raise Rejected("configuration_error", "请先确认运行绑定的原生配置")
    adapter = adapter_for(instance)
    if binding.runtime_instance_id not in observations:
        observations[binding.runtime_instance_id] = runtime_registry.refresh_health(
            instance
        )
    health = observations[binding.runtime_instance_id]
    declared = adapter.describe()
    workspace = declared.get("working_directory")
    scope = RuntimeScope(
        owner_id=db.OWNER,
        bot_id=request.bot_id,
        adapter_id=instance["adapter_id"],
        runtime_instance_id=binding.runtime_instance_id,
        binding_id=binding.id,
        binding_version_id=version.id,
        profile_version_id=request.profile_version_id,
        workspace_binding_id=bot["workspace_binding_id"] if workspace else None,
        purpose=request.purpose,
        project_id=request.project_id,
        required_capabilities=request.required_capabilities,
    )
    prepared = adapter.runtime.prepare(
        PrepareRequest(
            scope=scope,
            configuration=version.native_configuration,
            policy=effective_policy(fixed, current, request),
            high_permission_confirmed=version.confirmed_high_permission,
        ),
        health,
    )
    if (
        not runtime_registry.instance_enabled(instance)
        or not health.enabled
        or health.status != "ready"
    ):
        if health.error:
            raise Rejected(
                health.error.code, health.error.message, dispatch=health.error.dispatch
            )
        raise Rejected("runtime_unavailable", "运行实例当前不可用")
    if any(not declared.get(key) for key in request.required_capabilities):
        raise Rejected("capability_unsupported", "运行实例未声明必需能力")
    if any(
        health.observed_capabilities.get(key) is False
        for key in request.required_capabilities
    ):
        raise Rejected("capability_unsupported", "运行实例的观测能力不足")
    return ExecutionSelectionSnapshot(
        **scope.model_dump(),
        **prepared.model_dump(),
        scope="organization" if request.project_id is None else "project",
        selected_by=choice,
        policy_profile_version_id=bot["current_profile_version_id"]
        or request.profile_version_id,
        agent_type_id=instance["agent_type_id"],
        adapter_contract_version=runtime_registry.TYPES[
            instance["agent_type_id"]
        ].contract_version,
        workspace_generation=bot["workspace_generation"] if workspace else None,
        declared_capabilities=declared,
        observed_capabilities=health.observed_capabilities,
        observed_at=health.observed_at,
        deadline=request.deadline,
    )


def select(request: ExecutionRequest):
    """Close database transactions before probing or preparing an Adapter."""
    with db.transaction() as conn:
        authorize(conn, request)
        reject_existing_attempt(conn, request)
        check_deadline(request.deadline)
        check_budget(conn)
        preferences = (
            None
            if request.explicit_binding_id
            else bindings.preferences(
                conn, request.bot_id, "task" if request.purpose == "task" else "chat"
            )
        )
    observations = {}
    if request.explicit_binding_id:
        return candidate(request, request.explicit_binding_id, "explicit", observations)
    if preferences.default_binding_id is None:
        raise Rejected("configuration_error", "请先配置默认运行绑定")
    try:
        selected = candidate(
            request, preferences.default_binding_id, "default", observations
        )
    except Rejected as error:
        if (
            error.code not in ("runtime_unavailable", "capability_unsupported")
            or error.error.dispatch != "not_dispatched"
            or preferences.backup_binding_id is None
        ):
            raise
        selected = candidate(
            request, preferences.backup_binding_id, "backup", observations
        )
        selected = selected.model_copy(update={"default_error": error.error})
    return selected.model_copy(update={"preferences_revision": preferences.revision})


def pinned_adapter(conn, snapshot):
    """Resolve the exact instance and contract stored when the plan was fixed."""
    try:
        instance = runtime_registry.get_instance(conn, snapshot.runtime_instance_id)
    except HTTPException as error:
        raise Rejected("runtime_unavailable", "原运行实例无可用登记") from error
    adapter = adapter_for(instance)
    if (
        instance["adapter_id"] != snapshot.adapter_id
        or instance["agent_type_id"] != snapshot.agent_type_id
        or runtime_registry.TYPES[instance["agent_type_id"]].contract_version
        != snapshot.adapter_contract_version
    ):
        raise Rejected("configuration_error", "原运行实例或执行契约已变化")
    if not runtime_registry.instance_enabled(instance):
        raise Rejected("runtime_unavailable", "原运行实例当前停用")
    return adapter.runtime


def validate_pinned(conn, snapshot, request, *, new_plan=False, authorized=None):
    bot, fixed, current = authorized or authorize(conn, request)
    if (
        snapshot.owner_id != request.owner_id
        or snapshot.bot_id != request.bot_id
        or snapshot.project_id != request.project_id
        or snapshot.purpose != request.purpose
        or snapshot.profile_version_id != request.profile_version_id
        or request.explicit_binding_version_id
        not in (None, snapshot.binding_version_id)
    ):
        raise Rejected("permission_denied", "固定选择不属于本次授权范围")
    if (
        new_plan
        and (bot["current_profile_version_id"] or request.profile_version_id)
        != snapshot.policy_profile_version_id
    ) or (
        snapshot.declared_capabilities.get("working_directory")
        and (bot["workspace_binding_id"], bot["workspace_generation"])
        != (snapshot.workspace_binding_id, snapshot.workspace_generation)
    ):
        raise Rejected("configuration_error", "固定计划的授权版本或工作区已变化")
    check_deadline(request.deadline)
    if any(
        not snapshot.declared_capabilities.get(key)
        or snapshot.observed_capabilities.get(key) is False
        for key in request.required_capabilities
    ):
        raise Rejected("capability_unsupported", "固定实例缺少本轮所需能力")
    binding, _ = binding_resources(conn, snapshot.bot_id, snapshot.binding_id)
    if not binding.enabled:
        raise Rejected("permission_denied", "固定运行绑定已停用")
    require_scope(binding.version, request)
    try:
        version = bindings.require_version(
            conn, snapshot.bot_id, snapshot.binding_id, snapshot.binding_version_id
        )
    except HTTPException as error:
        raise Rejected("configuration_error", "固定运行版本无法核验") from error
    require_scope(version, request)
    if (
        binding.runtime_instance_id != snapshot.runtime_instance_id
        or (
            new_plan
            and request.purpose != "preview"
            and binding.version.id != version.id
        )
        or (
            new_plan
            and snapshot.preferences_revision is not None
            and bindings.preferences(
                conn, snapshot.bot_id, "task" if request.purpose == "task" else "chat"
            ).revision
            != snapshot.preferences_revision
        )
    ):
        raise Rejected("configuration_error", "所选运行绑定已变化")
    if binding.version.native_configuration is None:
        raise Rejected("permission_denied", "当前运行绑定等待配置确认")
    adapter = pinned_adapter(conn, snapshot)
    adapter.authorize_prepared(
        snapshot,
        binding.version.native_configuration,
        effective_policy(fixed, current, request),
    )
    return adapter
