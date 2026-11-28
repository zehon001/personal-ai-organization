# 03 — Bot Profile Schema 设计

## 1. 根对象
BotProfile 是 JSONB 中的结构化版本快照，必须由 Pydantic + JSON Schema 双重校验。禁止任意 dict 无约束扩展作为正式配置。

根字段：
- schema_version
- identity
- role
- persona
- model
- runtime
- context
- memory_policy
- knowledge_policy
- skill_refs
- tools
- permissions
- behavior
- notifications
- appearance
- advanced

## 2. Identity
- display_name：1–40 字，必填
- slug：唯一、稳定，不允许发布后随意改变；改名另设 display_name
- description：0–160 字
- avatar_asset_id：可空
- tags：字符串数组
- language：默认 zh-CN
- timezone：可空

## 3. Role
- mission：一句话使命
- responsibilities[]：必填至少一条
- non_responsibilities[]
- goals[]
- quality_standards[]
- escalation_rules[]
- output_preferences：默认 Markdown；可选报告结构

## 4. Persona
- summary
- traits[]
- tone
- communication_rules[]
- response_structure
- good_examples[]
- bad_examples[]
- forbidden_behaviors[]
- greeting_style
- emoji_policy：off / minimal / natural

Persona 只影响表达，不授予权限。

## 5. Model
- provider_connection_id
- model_profile_id
- temperature 0–2
- top_p 0–1
- max_output_tokens
- context_window_override（不得超过模型元数据）
- vision_enabled
- fallback_model_profile_ids[]
- timeout_seconds

Provider Connection 保存 Secret Reference；Bot Profile 不存密钥。

## 6. Runtime
- runtime_adapter_id
- runtime_profile_id
- session_policy：per_conversation / per_thread
- resume_policy
- timeout_policy
- tool_gateway_profile_id

Runtime Profile 是独立资源，Bot 只引用。Runtime 可用性和模型能力必须在发布前校验。

## 7. Context
- system_instruction
- context_sections[] 有序枚举：role/persona/project_context/knowledge/skills/memory/conversation_summary/recent_messages/current_user_message
- history_strategy：last_n / token_budget / summary_plus_recent
- max_history_messages
- context_token_budget
- compression_enabled
- include_tool_results
- include_images

Context Builder 负责拼装并记录 Snapshot。UI 不能用 Prompt 文本控制权限。

## 8. Memory Policy
- enabled
- allowed_types[]：working/episodic/semantic/procedural/relationship
- read_scope_refs[]
- write_scope_refs[]
- auto_capture：off / important_events / task_end
- confirmation_required_for[]
- retrieval_top_k
- retention_policy_ref

本阶段仅配置和保存策略，不实现新的长期记忆引擎。若现有 Memory API 有可复用能力，只能按当前 ACL 真实调用。

## 9. Knowledge Policy & Skill Refs
- knowledge_scope_refs[]
- knowledge_type_allowlist[]
- excluded_tags[]
- skill_refs[]：{skill_id, version_id, enabled}
- discovery_enabled（默认 false）
- adoption_requests_enabled（默认 false）

引用对象不存在时允许保存草稿，但发布必须明确选择：移除无效引用，或标记该分区为未接入并阻止依赖该能力的测试。不得生成假 Skill。

## 10. Tools
数组项：
- tool_id
- enabled
- config_ref
- parameter_overrides
- max_calls_per_session
- timeout_seconds
- execution_mode：dry_run/live

只能选择系统已注册的 Tool。参数按 Tool Input Schema 校验。

## 11. Permissions
- project_allowlist[]
- domain_allowlist[]
- action_allowlist[]
- action_denylist[]
- tool_grants[]
- file_access_policy
- network_policy_ref
- risk_policy_ref
- approval_rules[]

默认所有写操作拒绝。Deny 优先于 Allow。每次执行时由后端 Policy 检查。

## 12. Behavior
- proactive_mode：disabled / user_requested（本阶段只允许这两种）
- clarify_when_ambiguous
- report_progress
- summarize_on_completion
- failure_escalation
- max_autonomous_steps（默认 1；本阶段不做多步自主任务）
- interruption_policy

## 13. Notifications
- in_app_enabled
- events[]
- quiet_hours（本阶段只保存偏好，不接外部渠道）
- severity_filter

## 14. Appearance
- avatar_asset_id
- accent_color（受限主题 token）
- display_label
- show_model_badge

## 15. Advanced
- custom_prompt_appendix
- debug_context_preview
- experimental_flags[]（默认空）
- notes

不能覆盖平台安全规则，不能创建未知工具，不能提升权限。

## 16. 默认与发布规则
- 新 Bot 默认无项目授权、无工具授权、无写权限、主动行为关闭。
- Model/Runtime 未配置可保存 Draft，不可发布为可聊天 Active。
- `vision_enabled=true` 但模型不支持视觉，阻止发布。
- Enabled Tool 无对应 Tool Grant，阻止发布。
- Profile JSON 必须带 schema_version，升级通过显式迁移函数。
