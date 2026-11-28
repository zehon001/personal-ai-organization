# Codex 开工提示词：Bot Workspace + DSH Agent Session + Chat

你现在在 `zehon001/personal-ai-organization` 仓库工作。请从仓库根目录开始，先读取 `AGENTS.md`、`docs/implementation/STATUS.md`、`PLAN.md`、`TRACEABILITY.md`、`CONTRACTS.md`、`DECISIONS.md`，以及：

`docs/implementation/BOT_WORKSPACE_DSH_CHAT.md`

对照实际代码和 Git 状态核验，不要相信过时报告，也不要覆盖用户未提交修改。

## 本次目标

优先把现有四个 Bot 和聊天做扎实：让每个 Bot 真正拥有持久工作区，能够创建和恢复真实 DSH Agent Session；聊天成为主要交互入口。严格按 BOT_WORKSPACE_DSH_CHAT.md 的 BWC-0 至 BWC-6 顺序执行。

## 必须遵守的关键决策

1. Bot Identity、Bot Workspace、Conversation、Agent Session、Task Workspace 是不同实体。
2. 每个 Bot 一个持久 Workspace Root；每个 Conversation 一个 Chat Session；每个 Task Run 一个独立 Task Session/Workspace。
3. DSH 是首个 Runtime Adapter，不是组织中枢。PostgreSQL 是组织事实源。
4. 现有 DemoRuntime 和本机 Qwen Text Runtime 保留，必须明确标注来源；不允许将 DEMO 回执伪装成 DSH Agent 回复。
5. 当前审计只确认本机 DSH 0.2.2-rc.1 的若干 CLI 参数存在；Session Resume、NDJSON 事件 schema、Interrupt、权限和 cwd 隔离尚未被组织级验收。先做 BWC-0 Spike，严禁猜测命令行语法。
6. 如果 DSH Resume 不支持，明确采用新 Session + Context Snapshot 降级；如果权限边界无法证明，禁用工具/文件能力或停止 DSH 接入，不得降低安全要求。
7. Dolphin 和既有业务仓库只读。本阶段可开发本产品代码和开发数据库，但不允许对 Dolphin 生产资源执行写入、发布、通知或修改。
8. 不新增固定 Developer、Tester、Reviewer Bot。
9. 不允许让 FastAPI HTTP 请求直接持有长时间 DSH 进程；必须通过持久化 Invocation + 独立 Worker + Outbox/SSE。
10. 每次 Agent Session 固定 Bot Profile Version、Runtime Binding、Model、Workspace、Project Scope 和 Permission Snapshot。
11. 任何 DSH Tool Call 若无法由组织策略可靠限制/审计，必须禁用相应能力。
12. UI 必须区分 DSH Agent、Local Text、Deterministic Service、DEMO。

## 执行节奏

- 先执行 BWC-0：检查本机 DSH 版本、headless help、最小真实调用、NDJSON、连续 Session、Resume、Interrupt、模型配置、权限模式和 cwd 隔离。保存脱敏 fixtures 和实测报告。
- BWC-0 通过后，继续 BWC-1 Workspace Provisioner。
- 再依次执行 BWC-2 Adapter/Session Registry、BWC-3 Chat、BWC-4 Task Session、BWC-5 UI、BWC-6 回归。
- 不必每个小任务都询问是否继续；在前置条件满足、验证通过后自动进入下一工作单元。
- 遇到真正改变架构的阻塞才向 Owner 提问；只阻塞依赖项，不停止其他可独立推进的工作。
- 每个工作单元完成后更新 STATUS、TRACEABILITY、DECISIONS；每个 BWC 阶段输出报告。
- 不要只写计划；要实现、运行、测试、截图并提供证据。

## 首次启动动作

1. 汇报当前 Git commit、工作区修改、运行环境和当前代码事实。
2. 生成 BWC 任务拆分和依赖清单。
3. 立即执行 BWC-0 DSH Compatibility Spike。
4. 如果 Spike 失败，给出可复现证据和降级设计；不得假装成功。
5. Spike 成功后自动继续 BWC-1。

## 交付要求

最终需要做到：
- 四名 Bot 都有持久工作区；
- Bot 之间文件隔离；
- Personal Assistant 和 Dolphin 排查 Bot 使用真实 DSH Session 多轮聊天；
- 会话可恢复或有明确、经过验证的降级恢复；
- Task Session 和 Chat Session 相互隔离；
- 聊天支持流式状态、停止、刷新恢复、错误恢复和任务/产物引用；
- 所有数据有来源标签、版本快照和审计记录；
- 所有测试与截图归档；
- 未完成项明确列出，不夸大真实 DSH 集成范围。

现在开始，不要停留在方案复述。
