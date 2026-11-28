# 07 — Codex 执行任务书

你是该项目的 Staff/Principal Engineer。请按本任务书实施一个全新的 Personal AI Organization 产品。不要直接修改用户的 Blueprint Studio 实验仓库。

## A. 开工前必须做的事

1. 询问/读取用户指定的新仓库路径；如果当前工作目录已经是新仓库，则先确认 Git 状态。
2. 检查本地已有项目清单和 Skill 安装位置，但不得扫描无关隐私目录。
3. 定位用户提供的 SDK 平台维护组件错误报表排查 Skill、其共享依赖和 Dolphin 相关 Skill。
4. 检查 GitLab CLI/凭据是否已由用户配置；不得输出 Token、Cookie、密钥。
5. 阅读 Dolphin README、Skill、脚本、配置、测试和历史变更；只读审计。
6. 输出 `docs/discovery/`：仓库地图、Skill 依赖图、Dolphin As-Is 流程、输入输出字段、过滤规则、可复用代码、未知项。
7. 审计 Blueprint Studio 仅作为参考；形成可复用性清单，不直接继承其数据模型。
8. 给出技术栈 ADR；如现有新仓库有成熟技术约束，优先兼容，不为偏好重写。

若无法访问 GitLab/文件，明确列出阻塞项，使用 Mock Adapter 继续 UI 和核心骨架；不猜真实接口、路径和字段。

## B. 严格执行边界

- 不直接修改旧 Blueprint Studio 仓库。
- 不修改 Dolphin 生产仓库或线上配置，除非用户明确批准具体操作。
- M0/M1/M2/M3 默认只读。
- 不因 QA 没有答案就创建修复任务。
- 不自动生成固定开发/测试/Review Bot。
- 所有演示数据加 `DEMO` 标记。
- 未实现按钮禁用或标注 Coming Later，不得伪装可用。
- 不把模型输出直接写入可信知识；先生成候选并附证据。
- 不让 Bot 自己批准自身知识、Skill 或权限变更。
- 不把凭据写入 Prompt、日志、仓库或报告。
- 先做模块化单体，不提前拆微服务。

## C. 里程碑执行顺序

严格按 `docs/05-roadmap-and-milestones.md`：
M0 审计 → M1 控制台骨架 → M2 组织核心/Runtime → M3 Dolphin 只读试点 → M4 Memory/Knowledge → M5 受控修复 → M6 成长/Skill 迭代 → M7 自动化/扩展。

每个里程碑开始前：
- 阅读对应文档；
- 列出任务拆分、风险、依赖、验收测试；
- 不跨阶段偷做高风险功能。

每个里程碑结束：
- 跑测试、类型检查、Lint、构建；
- 更新文档和 ADR；
- 生成 `reports/milestone-Mx.md`，列出已完成、未完成、测试结果、截图、已知问题和下一阶段建议；
- 提供可运行启动命令。

## D. 第一阶段业务验收

只配置：
1. Personal Assistant；
2. Dolphin Troubleshooting Bot；
3. Dolphin Error Report Bot；
4. SDK Customer QA Bot（一个 Bot 服务多个 SDK Project）。

第一阶段必须证明：
- 能通过聊天发起 Dolphin 报表或排查请求；
- Request/Task/Activity/Artifact 关联完整；
- 报表平台/应用/时间窗口过滤一致；
- 排查结论有证据来源；
- QA 按项目权限检索；
- QA 无记录时创建 Investigation/Knowledge Gap，不创建修复；
- 所有功能可查看状态和历史；
- 只读模式下无写操作副作用。

## E. 代码质量与交付

- 业务规则写在服务层，不只写在前端。
- 数据库迁移可重复部署、可回滚。
- API 有输入校验、鉴权和错误模型。
- Worker 任务幂等、可重试、可观测。
- 关键权限有自动化测试。
- 为 Runtime Adapter、Dolphin Adapter、Skill Registry 编写契约测试。
- 采用结构化日志和 correlation ID。
- 生成 `.env.example`，绝不提交真实密钥。
- README 说明架构、开发环境、启动、测试、备份恢复和安全边界。

现在先执行 M0，不要一次性实现 M1-M7。完成审计后向用户汇报证据、未知项和 M1 计划，再继续。
