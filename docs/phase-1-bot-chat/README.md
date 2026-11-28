# Personal AI Organization — 仓库定制 Phase 1：Bot Studio & Chat Workspace

**唯一实施范围：Bot 的创建、完整配置、版本管理、生命周期，以及与 Bot 的聊天交互。**

本规格根据仓库 `zehon001/personal-ai-organization` 当前可读取的源码和文档制定。它不是新项目架构提案，也不是要求重写现有系统。

## 本阶段目标
将当前“成员资料简易编辑 + 两种聊天模式”升级为可靠、可配置、可测试的 Bot Studio 与 Chat Workspace。先把未来所有 Bot 的基础管理界面做好。

## 明确不做
- 不重做组织总览、任务中心、知识进化、Memory Engine、Growth、审批和自动化。
- 不增加固定开发、测试、Review Bot。
- 不实现多 Bot 自由群聊、自动分派、Dispatcher 或自主协作。
- 不把 Memory/Knowledge/Skill 后台系统提前重做；只做 Bot Profile 对这些能力的结构化引用/策略配置，并清晰标注能力是否已接入。
- 不做外部通知渠道、定时主动行为或桌宠/情绪功能。
- 不重构 Dolphin 业务适配器。
- 不更换 React/Vite/FastAPI/PostgreSQL 技术栈，除非审计证明存在无法解决的硬性问题并形成 ADR。

## 当前仓库基线
见 `spec/01_repo_baseline.md`。关键已知事实：
- 前端 `apps/web`：React + TypeScript + Vite。
- 后端 `apps/api`：FastAPI。
- 数据库 PostgreSQL，迁移在 `apps/api/`。
- 当前成员资料编辑主要在 `apps/web/src/ProfilePanel.tsx`，只编辑名称、简介、沟通风格、职责；Profile 类型只覆盖现有字段。
- 当前 Demo 聊天在 `apps/web/src/Chat.tsx`，用 localStorage 保存纯文本演示消息，不能发送图片。
- 本地服务聊天在 `apps/web/src/Local.tsx` 的 `LocalChat`，已有会话持久化、SSE、文本附件等能力；当前附件是 64 KiB UTF-8 `.txt/.md`，不是图片。
- 当前 Profile 后端模型在 `apps/api/models.py`，包含 Identity/Role/Persona/Expertise/Behavior/MemoryPolicy/CapabilityRefs/ModelPolicy/Reporting。
- 当前 Profile 更新为 `PATCH /api/v1/bots/{id}/profile`，使用 expected_version 和 change_reason，版本历史与回滚已有基础实现。
- Provider/Model/Runtime 配置与完整结构化配置并未从已读取的 ProfilePanel/models.py 证实已完成。必须以进一步源码审计为准。
- 当前 Chat.tsx Demo 和 LocalChat 不是同一套数据路径。Phase 1 应以 Local 服务模式作为真实产品主路径，Demo 模式仅保留演示用途，明确标识并避免两种数据混淆。

## 文件地图
- `spec/01_repo_baseline.md`：当前源码事实、复用判断。
- `spec/02_product_scope_and_ux.md`：产品决策、聊天与 Bot Studio 交互。
- `spec/03_bot_profile_schema.md`：结构化 Profile 字段契约。
- `spec/04_profile_lifecycle_and_runtime.md`：草稿、校验、发布、版本、Runtime Snapshot。
- `spec/05_chat_messages_images_mentions_threads.md`：消息、图片、@Bot、引用/Thread。
- `spec/06_api_db_migrations.md`：数据库与 API 设计、向后兼容迁移。
- `spec/07_security_and_acceptance.md`：安全、测试和验收。
- `codex/EXECUTE_PHASE1.md`：Codex 主执行提示词。
- `codex/REVIEW_PHASE1.md`：独立审查提示词。
- `schemas/bot-profile.schema.json`：Profile Schema。
- `schemas/bot-profile.example.json`：完整示例。

## 重要执行约束
原有 M0–M7 已有大量实现和验收记录。不要把这些阶段重新打开。Phase 1 是聚焦的产品基础模块升级，实施结束后只验收 Bot 和 Chat，不得宣称整个 AI Organization 已完成。
