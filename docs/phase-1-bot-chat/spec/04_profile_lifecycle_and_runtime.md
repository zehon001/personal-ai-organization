# 04 — Profile 生命周期与 Runtime 接入

## 1. Draft / Published 分离
不要把当前 Profile Version 直接当草稿修改。
- Bot 保存 current_published_version_id。
- Bot 可有一个 active_draft_version_id。
- Draft 可多次局部保存，带 revision/updated_at。
- Publish 将 Draft 冻结为不可变 Published Version，并更新 Bot 当前发布引用。
- 已运行 Session 固定 profile_version_id 和 runtime/model refs。
- 回滚不是把历史行改回去，而是从旧版本复制内容，创建新的 Draft/Published Version，并写 change_reason。

## 2. 状态
Profile Version：draft / published / superseded / rejected。
Bot Lifecycle：draft / configured / active / paused / retired / archived。
不能将 Profile 状态和 Bot Lifecycle 混为一个枚举。

## 3. 校验
Validate API 返回结构化 errors/warnings：
- JSON Schema / Pydantic 字段校验；
- Provider、Model、Runtime 引用存在且 enabled；
- Runtime health；
- Model Capability；
- Tool Registry 与 Tool Grant；
- Project Membership；
- Permission 冲突；
- Skill/Knowledge 引用有效性；
- Prompt 模板长度和变量；
- 未接入分区说明。

Warnings 不等于通过。阻止发布的 errors 必须显示到具体分区和字段。

## 4. Sandbox Test
测试对话使用 Draft Profile Snapshot。
- 默认不允许外部写工具。
- 允许模型普通回复和视觉输入测试（若模型支持）。
- 测试结果不进入正式会话，不自动形成 Memory/Knowledge。
- 保存测试时间、Profile Draft Revision、Model/Runtime 版本和结果摘要。
- 不得将“配置表单保存成功”称为“模型配置已真实联调”。

## 5. Runtime 现状适配
当前 `apps/api/core.py::chat_reply` 按 Bot slug 分支：
- personal-assistant → assistant_reply
- sdk-qa → pilot.lookup
- dolphin-reporter → 查询最新报表
- dolphin-investigator → investigation_reply

不要删除这些确定性业务路径。建议引入 Chat Response Strategy：
- `deterministic_service`：保留 QA/Report/Investigation 已有业务服务；
- `model_runtime`：对可自由对话的 Bot 走可配置 Model/Runtime Adapter；
- `hybrid`：先走确定性检索/工具，再将有权限的结果交给模型组织语言（后续可逐步启用）。

每个 Bot 的 `response_mode` 必须是结构化字段，并在 Bot Studio 的 Runtime/Advanced 显示。Phase 1 首先保证已有四个 Bot 行为不回退；新增 Bot 若没有可用 Runtime/Model，只能 Draft。

## 6. Profile Snapshot
创建 Conversation 时保存 Bot 当前 Published Profile Version；每次新 Session/Thread 可固定版本。消息响应不能在同一运行过程中突然切换 Profile。
如产品决定对持续 Conversation 应用新版本，必须提供明确的“新会话采用最新版本”行为，不静默替换正在运行的 Session。

## 7. API 推荐
- GET `/bots/{id}/profile`
- GET `/bots/{id}/profile/versions`
- GET `/bots/{id}/profile/draft`
- PUT `/bots/{id}/profile/draft`（带 expected_revision）
- POST `/bots/{id}/profile/validate`
- POST `/bots/{id}/profile/test`
- POST `/bots/{id}/profile/publish`
- POST `/bots/{id}/profile/rollback/{version_id}`
- GET `/bots/{id}/profile/diff?from=&to=`

Codex 必须先检查现有路由，尽量扩展兼容，不要创建重复端点或破坏现有 PATCH 客户端。
