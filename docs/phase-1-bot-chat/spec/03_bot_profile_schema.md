# 03 — Bot Profile Schema 设计

## 1. 根对象
BotProfile 是 JSONB 中的结构化版本快照，必须由 Pydantic + JSON Schema 双重校验。禁止任意 dict 无约束扩展作为正式配置。

根字段：
- schema_version
- role_card
- behavior_norms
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

## 2. 角色卡 `role_card`

- `identity` 保存显示名（1–40 字）、稳定 slug、头像资产引用、语言（默认 zh-CN）和可空时区。Bot 简介与标签分别取当前角色卡完整开场和标签。稳定标识在创建或复制 Bot 时指定，随后固定。
- `cards` 保存多张卡。每张卡有稳定 `id`、名字 `name`、标签 `tags`、开场 `lead` 和自由文本小节 `sections`。
- `active_card_id` 选中唯一生效的角色卡。没有角色卡时取空值。
- 小节以 `id`、`title`、`text` 保存。数组顺序为显示和提示顺序。身份、背景、角色定位、职责与非职责、专业领域、性格与人设和表达方式作为编辑器建议标题，支持改名、删除与新增。
- 历史领域和项目 ID 留在 `expertise_references`，作为兼容元数据。

## 3. 行为规范 `behavior_norms`

行为规范保存前言 `lead` 和自由文本小节 `sections`。工作原则、沟通规则、工作质量标准、工作方法指导、禁止行为和异常处理与升级规则作为编辑器建议标题。

当前角色卡与行为规范共同进入新 Profile 的 Agent 提示。组织授权继续由现有权限契约决定。

## 4. 历史 Profile

旧版 `identity`、`role` 和 `persona` 在读取时映射到默认角色卡与行为规范的小节。草稿保存使用新结构，发布或回滚追加新版本。历史 Profile JSON 和已固定的会话上下文继续保留。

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
- `system_instruction` 追加指令，支持 `{{bot_name}}`、`{{project_id}}` 和 `{{language}}`。
- `context_sections[]` 选择可选来源，默认 `recent_messages`，允许空列表。取值为 `project_context`、`knowledge`、`skills`、`memory`、`conversation_summary`、`recent_messages`。
- history_strategy：last_n / token_budget / summary_plus_recent
- max_history_messages
- context_token_budget
- compression_enabled
- include_tool_results
- include_images

生效角色卡和共享行为规范是必需上下文，始终随固定 Profile 加载。当前用户消息随每轮发送。旧 Profile 中的 `role_card`、`behavior_norms` 和 `current_user_message` 分区标记在读取时归一化。

`project_context` 控制可选项目上下文，执行所需的已授权范围标识仍可随请求提供。`recent_messages` 控制 Local Text 的历史消息和 DSH 主线的原生历史复用。DSH 分支继续使用独立原生会话。`knowledge`、`skills` 和 `memory` 控制 DSH 是否带上对应的授权版本引用。`conversation_summary` 仅保存偏好。项目、知识和其他资产仍须通过服务端授权。

Local Text 系统消息和 DSH 的 `AGENTS.md` 共用固定 Profile 的渲染。`system_instruction` 和 `custom_prompt_appendix` 按变量展开、去除首尾空白后的完整正文去重，和必需上下文重复时保留角色卡或行为规范中的正文。历史 DSH 指令文件按原快照恢复。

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
