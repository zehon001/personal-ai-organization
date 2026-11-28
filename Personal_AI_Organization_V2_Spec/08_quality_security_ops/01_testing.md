# 测试策略与 Definition of Done

测试金字塔：Unit（领域规则/状态机/权限）、Integration（DB/Outbox/Worker/Runtime）、Contract（Tool/Runtime/Dolphin/Skill/API）、E2E（聊天→Request→Task→Agent→Artifact）、Security（越权/注入/路径/凭据/重放）、Evaluation（事实、证据、范围、Skill 回归）。

必测：无权 Bot 不可读项目记忆；Agent 不可改 Task 终态；未批准 R2/R3 Tool Call 被拒；Approval 参数变更失效；事件重放不重复任务；Outbox 重试不丢事件；Published Knowledge 必须有版本和 Scope；Skill Release 必须测试扫描通过；QA 无记录不创建修复；过期 Evidence 不作为当前事实；版本升级跑回归。

DoD：迁移、测试、API 文档、运行文档更新；Lint/Type Check/Unit/Integration/Build 通过；关键权限测试通过；无假按钮；Mock 明确标识；偏差和已知限制写入报告。
