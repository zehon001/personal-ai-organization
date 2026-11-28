# 01 — 仓库基线审计与改造边界

## 1. 已核实的仓库信息

仓库：`zehon001/personal-ai-organization`，默认分支 `main`。

已读取：
- `README.md`
- `AGENTS.md`
- `docs/implementation/PLAN.md`
- `docs/implementation/STATUS.md`
- `docs/implementation/TRACEABILITY.md`
- `docs/implementation/DECISIONS.md`
- `docs/implementation/CONTRACTS.md`
- `apps/web/package.json`
- `apps/web/src/Chat.tsx`
- `apps/web/src/Local.tsx`
- `apps/web/src/ProfilePanel.tsx`
- `apps/web/src/MessageAttachments.tsx`
- `apps/web/src/data.ts`
- `apps/api/models.py`
- `apps/api/core.py`
- `apps/api/db.py`
- `apps/api/main.py`
- `reports/milestone-M1.md`
- `reports/milestone-M2.md`
- `reports/acceptance.md`

注意：以上只是本次已直接读取的文件清单。Codex 开工时仍需本地检查完整目录、未读取的路由、迁移和测试，不能把本文件当成完整代码审计。

## 2. 已知当前实现

### Frontend
- `apps/web/src/Chat.tsx` 是 Demo 聊天：硬编码 `first` 消息；用 `localStorage` 存 `org-demo-chat-*`；仅文本；输入框显示“演示会话仅支持文本”；没有图片上传、结构化 Mention、Thread；聊天顶栏目前是上下文面板开关，没有 Bot 的更多菜单。
- `apps/web/src/Local.tsx` 提供本地服务模式，`LocalChat` 使用 API 会话和消息；有 SSE/事件、消息引用/创建任务等既有流程，需进一步检查具体消息组件和 API；不能用 Demo Chat 替代 LocalChat。
- `apps/web/src/ProfilePanel.tsx` 只编辑名称、简介、沟通风格和职责，更新调用 `PATCH bots/{id}/profile`，传 `expected_version`、`change_reason`、profile；有版本历史和基于旧版本恢复。当前版本选择 `versions.data?.[0]`，需要审计排序契约，避免依赖不稳定顺序。
- `apps/web/src/MessageAttachments.tsx` 当前仅接受 1 byte–64 KiB UTF-8 `.txt/.md`，内容通过 API 保存/读取；不是二进制图片能力。
- `apps/web/src/data.ts` 有静态 Bot UI 数据映射；实际成员从本地 API 读取。需检查静态映射 fallback，不能让未知 Bot 被错误显示为第一个 Bot 的身份。
- `apps/web/src/core-client.ts` 是 API client；改造前先确认错误处理、SSE、上传接口的实际实现。
- `apps/web` 已有 lint/build/test Playwright scripts。

### Backend
- `apps/api/models.py` 的当前 Profile 类型包含：
  - Identity: display_name, description, avatar
  - Role: responsibilities, non_responsibilities, quality_bar, escalation_rules
  - Persona: tone, style_rules
  - Expertise: domain_ids, project_ids
  - Behavior: proactivity, clarify_when_ambiguous
  - MemoryPolicy: read, write
  - capability_refs
  - model_policy: dict[str, Short]
  - reporting: dict[str, Short]
- `ProfileEdit` 使用 expected_version、change_reason、profile。
- `apps/api/db.py` 初始化四个 Bot：personal-assistant、dolphin-investigator、dolphin-reporter、sdk-qa；每个初始 Profile 为 v1。
- `apps/api/core.py` 的 `active_bot` 检查 lifecycle 和项目成员关系；`message_pair` 按当前会话 Bot 调用固定 `chat_reply` 分支；SDK QA、Dolphin 报表和排查是按 slug 路由，不是通用可配置 Runtime 对话。
- `apps/api/main.py` 有 API 路由与本地 Owner/loopback 限制；必须检查 Profile 更新、版本、回滚、Conversation/Message 路由的完整实现。
- `apps/api/db.py` 的事务、Outbox、幂等和项目授权逻辑已有实现；本阶段不重写这些基础设施。

## 3. 改造结论

### 保留
- React/TypeScript/Vite、FastAPI、PostgreSQL。
- 现有 Bot IDs、slugs、项目 membership、生命周期、Profile version 基础。
- Conversation/Message 持久化、SSE、Outbox、幂等、项目 ACL。
- 现有 Runtime/模型可用能力，但必须通过 Adapter/Provider Registry 明确暴露能力。
- 现有 Dolphin、Knowledge、Task 等业务模块和验收报告。

### 重构/扩展
- Profile 从简化模型升级为结构化、可版本化的 BotProfile。
- ProfilePanel 从少数字段编辑改成全屏 Bot Studio。
- Chat 顶栏增加更多菜单，进入 Bot Studio。
- LocalChat 成为真实服务模式唯一正式聊天主路径。
- Chat 消息体扩展为文本 + 图片 + mention + reply/thread 结构。
- Runtime 不再只依赖 `chat_reply` 的 slug 分支；至少为自由对话建立可配置 Model/Runtime Adapter 路径。已有确定性业务回答（QA/报表）继续保留专用 Service，不要硬改成 LLM 自由回答。

### 不要做
- 不替换已有四个 Bot。
- 不重新建一个全新的 Bot 表或 Chat 表。
- 不重做整个 API、数据库、权限和任务系统。
- 不把所有现有业务回复全部改成通用 LLM。
- 不在本阶段接入真实 Dolphin 生产写入。
