# Codex 主实施提示词 — 只实施 Bot 和 Chat

你正在维护 `zehon001/personal-ai-organization`。本阶段唯一目标是把 Bot 管理与聊天打磨到可长期作为所有未来 Bot 的基础。不要扩展其他业务模块。

## 必须先读
- 根目录 `AGENTS.md`
- `docs/implementation/STATUS.md`
- `docs/implementation/PLAN.md`
- `docs/implementation/TRACEABILITY.md`
- `docs/implementation/DECISIONS.md`
- 本规格目录全部 spec 文件
- 当前 ProfilePanel、Chat、LocalChat、MessageAttachments、core-client、API routes、models、migrations 和相关测试

## 第一件事：本地源码审计
本规格根据 GitHub 远端已读取的文件制定；你在本机拥有完整 checkout。必须验证远端基线与本地分支是否一致，记录 commit SHA 和工作区修改。

建立：
`docs/phase-1-bot-chat/BASELINE_AUDIT.md`

逐项审计：
- Bot CRUD/seed/lifecycle/profile versions
- Profile endpoint 和数据库表
- Provider/Model/Runtime 现有实现
- Demo Chat 与 LocalChat 分流
- Conversation/Message/SSE
- Attachments 当前文本能力
- Message 引用/Thread 当前实现
- Runtime 的 chat_reply slug 分支
- API tests / Playwright coverage

对每个功能标注：真实持久化、静态 Demo、部分实现、未实现。不要凭文件名判断。

## 第二件事：冻结改造方案
创建：
- `docs/phase-1-bot-chat/PLAN.md`
- `docs/phase-1-bot-chat/STATUS.md`
- `docs/phase-1-bot-chat/TRACEABILITY.md`
- `docs/phase-1-bot-chat/DECISIONS.md`

将需求映射到真实代码文件、迁移、API、测试和截图。不得只复制本规格目录文本。

## 第三件事：严格限定范围
只做：
1. Bot Registry
2. Bot Studio
3. Profile Draft/Validate/Test/Publish/Version/Diff/Rollback
4. Provider/Model/Runtime 配置引用与真实对话路径
5. Chat Workspace
6. 图片消息
7. @Bot
8. Reply/Thread
9. Bot lifecycle 与安全
10. 对应测试、文档和视觉验收

不做：
- 任务系统/知识中心/总览/审批/自动化重写；
- Memory Engine、Skill Engine、Knowledge Engine 重写；
- 固定开发/测试/Review Bot；
- 自动 Dispatcher 或 Bot 群聊；
- 外部主动通知、定时行为。

## 关键实施原则
- 不推倒重写现有项目。
- 保留现有 UUID、slug、membership、Conversation、Message、Profile History、SSE、Outbox、幂等和项目 ACL。
- 新 DB migration，不修改已执行 migration。
- 旧 Profile 通过显式 schema migration 兼容；不得丢字段。
- Profile 结构化保存，不能变成单一 Prompt 大文本。
- Profile 分区编辑属于同一 Draft；发布才生成不可变版本。
- 当前 Session 固定 Profile Snapshot。
- Bot 默认无权限。
- Provider Secret 不进 Profile JSON。
- Tool/Permission 必须后端执行时校验。
- LocalChat 是正式服务聊天路径；Demo Chat 保留但必须清楚标注 DEMO，不能让两套数据混淆。
- 保留 QA/Report/Investigation 的确定性业务 Service；新增通用自由对话通过配置化 Runtime Adapter，不可把已有业务逻辑粗暴改成 LLM。
- 图片不能 Base64 塞进现有小文本附件 API。
- Mention 必须结构化、按 ACL 路由。
- Thread 必须持久化并保留 root/reply 关系。
- 不可用静态前端 Bot 数组冒充真实 Registry。

## 实施顺序
A. Profile Schema 与旧数据迁移；
B. Bot Registry CRUD 和生命周期；
C. Profile Draft、Validation、Sandbox Test、Publish、Version/Diff/Rollback；
D. Bot Studio UI；
E. Provider/Model/Runtime 配置引用和可用性；
F. Chat 数据结构与 LocalChat 体验；
G. 图片附件；
H. Mention Picker 与单 Bot 定向 Invocation；
I. Reply/Thread；
J. 全面回归和视觉验收。

每个单元先定义验收测试，再实现。验证通过后更新 STATUS/TRACEABILITY。每个单元完成后可继续下一个，不需要逐项询问。

## 阶段边界
如果需要新增 Provider Secret Store，但当前仓库没有可用安全存储，先设计适合单 Owner 本地环境的实现和威胁边界；不要把密钥明文存数据库或写 `.env` 回传给前端。
如果需要真正的多 Bot 同消息路由，先实现一个 Mention 的可靠闭环；只有状态持久化、ACL 和失败隔离通过后再支持多个 Mention。不得因此拖入 Dispatcher。
若图片存储需要对象存储，而项目当前只有本地环境，允许使用权限受限的本地私有文件存储 Adapter，接口保持可迁移；必须校验路径、MIME、大小、哈希。
任何未接入的分区可保存结构化策略并显示“能力尚未接入”，但不能显示为已启用。

## 验收
严格按 `spec/07_security_and_acceptance.md`。运行 API tests、Web lint/typecheck/build、Playwright、数据库迁移和真实浏览器操作。桌面/平板/手机截图留在 `reports/phase-1-bot-chat/`。

## 最终汇报
给出：
- 已完成需求 ID；
- 实际改动文件；
- 新增迁移与 API；
- 真实 Model/Runtime 联调结果；
- Bot Studio 每个分区的真实支持情况；
- 图片/@Bot/Thread 测试结果；
- 未完成和阻塞；
- 视觉截图；
- 下一步建议。

现在先做基线审计，然后直接实施本阶段，不要只回复计划。
