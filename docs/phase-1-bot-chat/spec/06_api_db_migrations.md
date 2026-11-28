# 06 — 数据库迁移与 API 实施契约

## 1. 迁移策略
先检查现有迁移和表结构，不能根据字段名猜数据库现状。所有变更通过新 migration；不得编辑已执行的旧 migration。迁移要能在已有开发数据库上安全升级，并提供回滚/备份说明。

## 2. 现有数据兼容
- 保留现有 Bot UUID、slug、membership。
- 保留现有 Profile Versions 和 Profile JSON。
- 写显式 `profile_schema_version=1` 迁移函数，将旧字段映射到新结构：
  - identity.display_name/description/avatar → identity
  - role.responsibilities/non_responsibilities/quality_bar/escalation_rules → role
  - persona.tone/style_rules → persona
  - expertise.domain_ids/project_ids → permissions/project scope 或 expertise（不可丢语义）
  - behavior.proactivity/clarify_when_ambiguous → behavior
  - memory_policy.read/write → memory_policy.read_scope_refs/write_scope_refs
  - capability_refs → tool/skill refs 的候选映射；不能猜测具体 Tool，需逐项核验
  - model_policy → model/runtime 的候选旧设置；只有确认真实引用时才映射
  - reporting → notifications/output_preferences 的候选字段，需核验
- 原始 JSON 备份到迁移审计或可恢复快照。
- 迁移后四个 Bot 仍可读、可聊天，Profile Version 历史保留。

## 3. 推荐最小数据结构
不要为了每个 Profile 分区新建一张表。结构化 Profile 可继续以版本化 JSONB 存储，Provider/Model/Runtime/Tool 等被多个 Bot 引用的资源使用独立表。

现有表优先复用。需要新增时按需增加：
- provider_connections：provider_type, display_name, base_url, secret_ref, enabled, capability_metadata
- model_profiles：provider_connection_id, model_id, capability_metadata, context_window, max_output_tokens, enabled
- runtime_adapters/runtime_profiles：adapter_type, config_ref, capabilities, health_status
- profile_drafts：bot_id, base_published_version_id, draft_json, revision, updated_at
- profile_tests：bot_id, draft_revision, model_profile_id, runtime_profile_id, result, created_at
- attachments：owner_id, conversation_id, storage_key, mime_type, byte_size, checksum, status, created_at
- threads：conversation_id, root_message_id, context_snapshot_ref, created_at
- message_mentions 或 message_invocations：message_id, bot_id, invocation_id, status, profile_version_id
若现有表已具备等价能力，优先扩展而不是重复创建。

## 4. API
必须先检查 `apps/api/main.py` 已有 endpoint。下列为能力契约，不要求盲目照抄路径：

Bot:
- GET/POST `/bots`
- GET/PATCH `/bots/{id}`
- POST `/bots/{id}/duplicate`
- POST `/bots/{id}/lifecycle`

Profile:
- GET `/bots/{id}/profile`
- GET `/bots/{id}/profile/versions`
- GET/PUT `/bots/{id}/profile/draft`
- POST `/bots/{id}/profile/validate`
- POST `/bots/{id}/profile/test`
- POST `/bots/{id}/profile/publish`
- POST `/bots/{id}/profile/rollback/{version_id}`
- GET `/bots/{id}/profile/diff`

Providers / Models / Runtime:
- GET `/providers`
- POST `/providers`（密钥仅 Secret Store）
- POST `/providers/{id}/test`
- GET `/models`
- GET `/runtime-adapters`
- POST `/runtime-adapters/{id}/health-check`

Chat:
- GET/POST `/conversations`
- GET `/conversations/{id}/messages`
- POST `/conversations/{id}/messages`
- POST `/attachments/images`（multipart）
- GET `/attachments/{id}`（授权下载）
- GET `/bots/mention-picker`
- POST `/messages/{id}/threads`
- GET `/threads/{id}`
- GET `/conversations/{id}/events`（SSE）

## 5. 错误与并发
- 使用现有 API error convention。
- Profile Draft 保存需 expected_revision/ETag，冲突返回 409。
- Publish 需幂等，不能重复产生多个相同版本。
- Model/Runtime 不可用返回可读错误，不生成假回复。
- Attachment 上传校验失败返回字段级错误。
- Mention Bot 不存在、未授权、暂停、无视觉能力时返回明确错误。
- Thread 回复必须校验 root message 和 conversation 权属。

## 6. API 契约
新增/修改路由后生成 FastAPI OpenAPI 快照，并添加 contract tests。不能只在前端 hardcode 请求字段。
