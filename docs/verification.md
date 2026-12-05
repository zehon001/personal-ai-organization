# 仓库整理验收

## Dolphin 业务退役

- 首轮清理将 FastAPI 从 183 条路径、214 个操作收敛到 173 条路径、200 个操作。删除的 14 个操作覆盖报表列表和详情、调查详情及决定、日志证据、沙盒变更及其执行与回滚、发布演练。能力目录删除 `dolphin.reports.latest`、`dolphin.reports.snapshot`、`dolphin.investigations.from_report` 及对应工具。知识进化的「报表与调查」页与三条采集、导入、回放命令已经移除。
- 从既有私有快照在独立 PostgreSQL 实例复验 101、107、110 到 111，再将 111 导入 112。对照归一后的源库逐条核对 22 份报表的 ID、项目、时间窗、计数、分布和来源摘要。私有离线文件权限为 0600。正式 API 回读了原 Bot、会话消息和任务运行，普通历史行数核对相同。导入按表核对 94 张通用表和 300 个工作区条目。
- 实际快照的调查、日志和演练审批表为空。另用一份合成报表验证调查、日志证据、变更及发布票据、审批决定和能力证据的原 ID 关联。正式审批与调用凭证可回读。两组问题的旧适用版本和每组两条修订分别保留，两个旧缺口也各自保留。Owner 的数据库和 Workspace 保留在原位置。
- 定向 PostgreSQL 与契约共 25 项通过、1 项可选浏览器检查按开关跳过，234 个契约子检查通过。Chrome 从空库创建任意项目和普通 Bot，独立授予项目访问权限，经受控逐轮 Adapter、独立 Chat Worker 和 Task Worker 完成聊天、获准的 R0 任务和 Artifact 回读。另在独立空库验证演示包生命周期和空的可选集成目录。截图保存在本地 `test-results/screenshots/blank/`。

## 111 恢复、退役调度与项目问答 v2

- 从 `8272c3d` 的正式 API 生成仅含 `enabled=false` 的安装前状态，使用旧版 `scripts.backup` 和当前 `scripts.import_history` 恢复。普通 Bot 和会话消息逐项相同，旧禁用状态、修订与操作事件可回查。安装回执存在但业务表全缺，以及业务表残缺，两种 111 备份均在写入目标组织前明确报错。
- 在 111 各运行一次已启用的 Dolphin 报表定时规则和通用文档规则，使两条规则在恢复后同时到期。导入撤销报表规则的绑定和工具授权，停用该规则，并按原 ID 留存旧行。启动独立 Worker 后，退役规则仍只有原运行和原事件，通用规则增加一次已完成的任务。旧运行、调用、审批、证据及报表关联保持可回查。
- `project.qa.lookup` 和 `project.qa.confirm` 发布 v2。Chrome 用 `web` 平台确认和查询适用版本 `1.4` 与 `2.0`，分别返回各自答案。后端核对了新调用使用 `target_version`、知识缺口按范围去重、确认记录保留修订和有效期。111 来源的 v1 契约、调用、审批和摘要逐项保持原值，原绑定经 Owner 显式撤销及重新授予后可用 v2。版本契约回读使正式 API 达到 174 条路径、201 个操作。
- 隔离数据库和 Workspace 共通过 15 项 pytest，其中 4 项为 111 恢复与调度、8 项为问答及受影响执行入口、2 项为 OpenAPI、1 项为现行 112 备份回读。另通过 201 个 OpenAPI 子检查和 2 项 Chrome 表单检查。截图保存在本地 `test-results/repository-cleanup-followup/screenshots/`。 [恢复手册](recovery.md)

## 普通开发与恢复验证

- pytest 与 Playwright 使用同一现行基线直接创建合成项目和普通 Bot。二者按需配置运行绑定、项目权限和通用能力。源码中的旧迁移链和只验证该链的测试留在原 Git 提交。
- 现行 112 备份恢复专项从隔离源生成两个工作区代次的 Artifact 和三个被引用的 Profile 头像。关闭源目录后，正式 API 回读内容、文件摘要、版本和审计定位，重新发布 Profile 成功。
- 101、107、110 分别从私有快照在固定提交 `8272c3d5aa0b7b1794d76f37a21ead202d65da1a` 转成 111，每个中间库的备份复验 107 张表和 300 个工作区条目。再逐个导入 112，分别核对 94 张通用表、300 个工作区条目和五个重新定位的工作区根，并各导出 22 份报表。执行命令见 [离线恢复手册](recovery.md)。
- 受影响的后端、契约及恢复专项 238 项通过，19 项可选联调按开关跳过，另有 234 个契约子检查通过。Chrome 通过角色卡、独立运行绑定、版本回滚和只读预览实操。64 个历史迁移链文件仅由固定提交提供。

## 现行文档和产物

- 以 `8272c3d` 为清理前基准，根目录 README、AGENTS、docs、V2 规格目录和 reports 的受跟踪 Markdown 从 141 份缩到 6 份，截图从 180 张缩到 0 张。保留测试读取的 4 个契约文件，日常截图与 Playwright 记录进入 `test-results/`。 [测试入口](testing.md)
- 现行文档 42 个链接通过本机入口、相对路径和固定提交核验。正常启动读回基线 112 和独立 Chat、Task Worker 心跳。契约移动后重新生成的 OpenAPI 内容一致，恢复和契约定向复验通过。Chrome 复验了空库聊天与产物、演示包、通用能力与审批和 DEMO 导航。独立截图脚本生成 6 张截图，并检查 4 种尺寸下的 11 个页面。
- 现行 `scripts.backup` 生成并复核数据库和工作区快照，`scripts.workspace_backup` 支持独立校验工作区归档，`scripts.import_history` 恢复 112 或将 111 导入 112。Dolphin 专属表仅由恢复流程中的离线导出模块读取。较旧版本通过固定提交的转换器保留原审计语义。 [恢复命令](recovery.md)

## 固定历史证据

- A6 在真实 DSH 和 Codex 验证了同一执行核心的聊天、Thread、Task、Artifact、换绑和原轮次对账。 [双 Agent 联合验收](https://github.com/zehon001/personal-ai-organization/blob/8272c3d5aa0b7b1794d76f37a21ead202d65da1a/reports/agent-agnostic/A6-acceptance.md)
- A4 验证审批绑定文档、版本、参数和执行窗口。A5 验证工作区代次和头像可跨机器回读。 [能力与审批](https://github.com/zehon001/personal-ai-organization/blob/8272c3d5aa0b7b1794d76f37a21ead202d65da1a/reports/agent-agnostic/A4-acceptance.md) · [离线导入与恢复](https://github.com/zehon001/personal-ai-organization/blob/8272c3d5aa0b7b1794d76f37a21ead202d65da1a/reports/agent-agnostic/A5-acceptance.md)
- 已完成阶段的提示词、设计稿、计划、截图和中间报告可在固定提交查阅。 [历史实施账本](https://github.com/zehon001/personal-ai-organization/blob/8272c3d5aa0b7b1794d76f37a21ead202d65da1a/docs/implementation/STATUS.md) · [V2 规格](https://github.com/zehon001/personal-ai-organization/tree/8272c3d5aa0b7b1794d76f37a21ead202d65da1a/Personal_AI_Organization_V2_Spec) · [V1 规划](https://github.com/zehon001/personal-ai-organization/tree/8272c3d5aa0b7b1794d76f37a21ead202d65da1a/docs/references/v1) · [历史报告和截图](https://github.com/zehon001/personal-ai-organization/tree/8272c3d5aa0b7b1794d76f37a21ead202d65da1a/reports)
