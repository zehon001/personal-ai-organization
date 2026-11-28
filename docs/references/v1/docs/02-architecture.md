# 02 — 总体架构与核心领域模型

## 1. 架构决策

采用**模块化单体 + 后台 Worker + 可插拔 Agent Runtime Adapter**。

V1 推荐：
- Web UI：React + TypeScript（可选 Next.js）；
- API：优先沿用新仓库现有成熟技术；若无既有约束，FastAPI 或 NestJS 均可，Codex 先做技术审计再选；
- PostgreSQL：唯一业务事实源；
- pgvector：语义检索的可选扩展，不是主数据存储；
- 对象存储/本地文件存储：报告、附件、任务产物；
- SSE/WebSocket：聊天流和状态更新；
- Worker：定时任务、事件消费、记忆整理、索引更新；
- Durable Workflow：V1 先用可恢复的数据库状态机；当任务长、重试复杂、等待审批和恢复需求增加，再评估 Temporal。
- Runtime：先接入最容易稳定调用的 DSH/本地执行适配器；接口与组织数据模型独立。

## 2. 逻辑分层

1. **Experience Layer**：聊天、总览、Bot、任务、知识进化、记忆、审批、活动。
2. **Organization Core**：身份、团队、领域、项目、请求、任务、消息、事件、调度。
3. **Intelligence Services**：记忆提取/检索、知识检索、反思、评估、路由。
4. **Governance**：权限策略、审批、预算、审计、凭据引用、风险分类。
5. **Runtime & Integration**：DSH、CLI Agent、MCP、HTTP API、GitLab、日志/报表系统。
6. **Data Layer**：PostgreSQL、文件存储、索引、事件/outbox。

不要将每一层直接拆成微服务。按代码模块和事务边界隔离即可。

## 3. 关键实体

- `User/Owner`
- `BotIdentity`
- `BotProfileVersion`
- `Team`
- `Domain`
- `Project`
- `BotMembership`（Bot 与 Team/Domain/Project 的多对多关系及作用范围）
- `Conversation`
- `Message`
- `Request`（用户目标）
- `Task`（可分派、可追踪的执行单元）
- `TaskDependency`
- `TaskRun/Session`（某次 Runtime 执行）
- `ActivityEvent`（发生了什么）
- `Artifact`（报告、日志片段、文件、代码差异等）
- `Evidence`（来源、时间、校验状态、关联结论）
- `ApprovalRequest`
- `Policy`
- `ToolCapability/Connector`
- `MemoryItem`
- `ExperienceCard`
- `KnowledgeItem`
- `Skill`
- `SkillVersion`
- `SkillAdoption`
- `EvaluationRun`
- `Schedule/Trigger`
- `AuditRecord`

## 4. 对象边界

### Request / Task / Activity / Message / Artifact
- Request：用户希望达成的业务目标，可长期存在。
- Task：可分配给 Bot 或人执行的工作单元。
- Activity：任务或系统发生的事实事件，追加写入，不覆盖历史。
- Message：对话内容；消息可以关联 Request/Task，但不等于任务。
- Artifact：实际交付物或证据文件。
- Evidence：支持或反驳某个判断的来源化材料。

### Bot / Runtime Session
Bot 是稳定身份，不等于进程、模型调用或会话。
一个 Bot 可以拥有多个 Conversation、Task 和 Runtime Session。Runtime 可重启、迁移或替换，不改变 Bot Identity。

### Team / Domain / Project
不能用单一树形层级表达所有关系。使用关联表、作用域和访问策略。SDK 客服 QA 是一个 Bot，能服务多个 SDK Project，但每次检索都必须限定项目和权限范围。

## 5. Runtime Adapter 契约

抽象至少包含：
- `capabilities()`：声明模型、工具、流式、文件、取消、恢复等能力；
- `create_session(bot_id, context)`；
- `send_message(session_id, message)`；
- `dispatch_task(session_id, task_envelope)`；
- `stream_events(session_id)`；
- `get_status(session_id)`；
- `interrupt(session_id)`；
- `close_session(session_id)`；
- `health_check()`。

还必须定义：
- 幂等键；
- 超时、重试和取消语义；
- 文件/Artifact 交付协议；
- 工具调用事件；
- 人工审批暂停/恢复；
- 凭据不得写入 Prompt 或普通日志；
- Runtime 不得绕过组织权限层直接获得全局凭据。

## 6. 事件与可靠性

使用事务 Outbox：业务数据和待发布事件在同一数据库事务写入，再由 Worker 投递。消费者必须幂等。
事件至少包含 `event_id`、`event_type`、`aggregate_id`、`occurred_at`、`actor`、`scope`、`correlation_id`。
事件日志用于审计和重建活动时间线，但不应把所有消息内容都无差别暴露给所有 Bot。

任务状态机建议：
`draft → queued → assigned → running → waiting_approval / blocked / retrying → completed / failed / cancelled`
状态变更由服务端校验，不由 LLM 直接写状态字段。

## 7. 检索策略

- 先做权限过滤，再做全文/向量检索；绝不能先全库向量召回再靠模型忽略无权内容。
- 结合精确字段过滤（项目、平台、应用、时间窗口、版本、状态）和全文/向量检索。
- 结果必须带来源、版本、更新时间、有效期和可信状态。
- 旧报告和过期事实应显式标记，不得作为当前事实呈现。
- 结论引用具体 Evidence/Artifact，而不是只给“模型认为”。

## 8. 可观测性

记录每次 Agent 执行的：
- 输入上下文摘要及来源 ID；
- 模型/Runtime/Skill 版本；
- 工具调用、耗时、结果和错误；
- Token/费用估算；
- 任务状态变更；
- 输出 Artifact；
- 人工修改和审批结果。

提供 trace/correlation ID，能从用户消息追到 Request、Task、Session、工具调用、证据和最终报告。
