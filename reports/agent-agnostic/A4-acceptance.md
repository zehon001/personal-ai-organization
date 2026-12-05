# A4 通用成员能力验收

2026-12-05。基线为已推送的 A3 提交 `22c9d7badffdfd1343f3c7cef2d4a1fd63df170f`。验收使用隔离 PostgreSQL、独立 Task 与 Chat Worker、临时 Workspace 根和本机 Chrome。开发源库保留在迁移 101。

## Owner 澄清后修正的设计

|原规划|实施结果|
|---|---|
|按 Dolphin 报表 Bot、Dolphin 调查 Bot、SDK QA Bot 划分领域模块|三者继续使用原成员 ID、职责、Profile、Conversation、Memory、Knowledge、Workspace 与 Agent Binding。新增资料成员经相同 Studio 流程创建和发布。|
|把 Bot 的专业方法和可执行能力一并迁入扩展|Skill 沿用组织不可变版本和独立采用记录。Tool 保存具体授予及撤权，Capability 保存固定契约和项目授权。成员可共享版本，各自保留采用、授权和 Invocation。|
|分别给试点成员实现专属派发、Task、审批及页面|共享的项目问答、文档摘录和任务进度登记为组织能力。Dolphin 数据接入是可选集成，向获准的成员提供报表、调查和本机取证服务。Chat、Task、评估、自动化、审批与证据查看使用同一组织契约。|

## 工程交付

迁移 109 增加静态 Capability 版本、扩展启用状态、授权、工具授予、原调用、证据与通用审批。调查变更和独立发布演练分别绑定审批票据，保留各自业务回执。迁移 110 固定 Task 和规则的能力目标、输入和来源版本，保留旧任务、投递事实和自动化配置的审计材料。Chat Worker 从领域模块迁回通用执行模块，继续复用 A2 Agent Session、租约、原调用与结果投影。

请求先核验真实成员、当前 ACL、授予、固定能力版本及 Profile 的权限限制。显式 Chat 调用固定实际接收成员。Task Worker 在领取和恢复时复核授权。文档来源在任务入队时固定 ID 与 SHA-256，Worker 经工作区网关交付产物并记录 Evidence。项目问答按项目、规范化问题、平台和版本去重，评估保持只读。停用集成后保留可授权回读的既有报告、调查及调用证据。

## 验收结果

|检查|结果|
|---|---|
|API、数据库与 Worker 定向回归|47 项通过。覆盖普通成员、共享 Skill 和能力、私有记忆、撤销工具与授权、扩展停用及移除登记、跨项目、主体伪造、冻结版本、幂等、日志脱敏、R2 回滚与独立 R3 演练。文档任务由两个进程先后领取和交付，验证 Worker 重启和固定摘要。A2 的已派发未知结果与能力不足回归一并通过。|
|真实本机 DSH|2 项通过。验证固定指令、权限收窄、真实用量，以及按原生轮次停止和回读。受控逐轮只用于相应回归。|
|真实 Chrome|创建成员、发布 Profile、采用同一 Skill、授予能力与工具，完成正式 Chat 和证据回读，然后逐项撤销。另通过真实 Chrome 核验报表窗口、通用审批和文档事件触发的 Task Artifact。 [Studio](a4-studio-authorizations.png) · [Chat](a4-chat-capability-evidence.png) · [报表窗口](a4-report-window.png) · [审批](a4-organization-approval.png) · [Task 与证据](a4-document-task-evidence.png)|
|历史迁移|从真实开发库备份恢复副本，迁移至 108 后取指纹，再迁移至 110 并重复启动。90 张同名表的逐行 JSON 指纹一致。保留 27 个 Bot、90 个 Profile 版本、65 个会话、286 条消息、129 条 Chat Invocation、19 个 Task／Run、19 个 Artifact 和对应 Evidence、15 个 Agent Invocation、22 个报表及 957 个事件。重命名的两张投递历史表指纹一致，18 条旧执行目标归档。 真实副本没有审批票据及 Skill 采用，另用合成历史行验证变更、发布、原审批决定和摘要的迁移。|
|切换和依赖|OpenAPI 使用授予、Invocation 与通用审批入口。Core、Task Gate、Chat Worker 和通用界面删除固定试点派发。试点种子及 090、092 只在显式离线迁移入口运行。旧 DEMO 收据和本机文本派发已退出正式运行。|

## 启用和授权清单

历史迁移仅根据现有发布 Profile 和有效项目成员授予转换。Dolphin 数据集成随副本已有可核验授权启用。历史清单包含总助手的项目进度、文档摘录、项目问答和报表。报表及调查成员保留各自范围内的报表或调查能力，SDK QA 保留项目问答。隔离副本登记了 12 条授权。原库和原 Workspace 未改写。

## 检查命令及记录

- 定向 PostgreSQL 测试使用 `tests/test_a4_capabilities.py`、`tests/test_pilot_changes.py`、`tests/test_growth_automation.py`、`tests/test_a3_configuration.py` 和 `tests/test_a2_agent_execution.py`。
- 真实 DSH 验收使用 `PAO_A2_DESKTOP_LIVE=1` 和 `tests/test_a2_dsh_live.py`。Chrome 能力验收使用 `PAO_E2E_A4=1 PAO_E2E_A2_MODE=turn` 和 `apps/web/tests/a4-capabilities.spec.ts`。
- 初次回归发现发布票据响应字段约束与通用审批的拒绝日志未对齐，已修复并复验。Chrome 的首轮失败包括 Skill 合成样例契约和页面定位器，修订后通过。真实 DSH 停止测试的旧 Worker 函数签名已更新，复验通过。Vite 构建仍报告单个分块超过 500 kB 的提示。
- Dolphin 报表采用受控脱敏档案。本机固定版本日志解析器实际运行。阶段验收未请求上游实时采集或外部发布。

## 合并前任务审批与普通成员复验

从 `db3198f` 继续。使用独立 PostgreSQL、隔离工作区、正式 FastAPI 和 Worker，以及合成的两个文档版本。审批契约与本轮实现共用同一份票据摘要。 [任务与恢复契约](../../docs/implementation/CONTRACTS.md#任务与恢复)

|检查|结果|
|---|---|
|任务审批与运行参数|同一请求、同一成员，文档 A 的票据只允许执行 A。使用该票据提交 B 得到 403。执行前数据库没有额外 Task 或 Run，处理器未被调用。另行制造入队后参数漂移，Worker 在创建 Run 前阻塞。证据覆盖错误受批主体、请求、风险、动作、绑定、能力版本与来源摘要。|
|等待、领取、恢复和撤权|审批通过但窗口未开始时持续等待。窗口开启后恢复同一 Task，以固定来源生成 Artifact。已领取的 Run 在窗口失效或实际参数变化后阻塞。Agent 任务验证错误补充输入、固定 Binding 版本、授权撤销及 R1 已获批仍阻塞。|
|普通 hybrid 成员|为任意命名的“石榴记录员”发布 Profile 并授予项目问答。“帮我写一页 SDK 升级计划”由受控 Agent 经正式 Chat Worker 完成，无问答检索和知识缺口。显式选择同一能力后实际执行检索，登记该项目的缺口及 Evidence。|
|真实 Chrome 158.0.8127.108|总览显示票据的真实项目及 `task.execute`，从总览进入同一票据，在 Owner 决策前核对成员、绑定、文档 ID 和 SHA-256。浏览器提交批准，独立 Task Worker 交付一份摘录。另复跑成员创建、共享、撤权与既有沙盒审批。 [总览实拍](a4-premerge-overview.png) · [决策前审批实拍](a4-premerge-task-approval.png)|
|Chat Worker 定向回归|三个指定文件保留 34 项收集结果，执行关联的 16 项。以执行账本核验租约、原请求、数据库中断、草稿预览、分支重置、附件授权和暂停。从已移除的原生权限自动同步用例转为核验现行固定权限的拒绝与同会话续接。|

合并前修正了三个旧设计假设。任务审批以可执行参数约束实际 Run，普通 hybrid 文本由成员配置路由，总览按票据显示项目和动作。根 `AGENTS.md` 将 Dolphin 报表、问题调查与 SDK QA 明确为可选示例成员。Chrome 和 API 均使用已登记的真实资源标识。

首轮发现旧测试使用已移除的路由、Profile 字段和 Worker 方法，以及真实 Chrome 的成员名称定位器与文本节点不匹配。更换为现行入口后确认并修复了两个运行回归。固定策略允许继续的已派发轮次按当前 ACL 投递，已达成员并发上限的候选让出领取机会。首次文档测试在已结束的 Request 下安排后续夹具，调整夹具顺序后通过。Python 仍提示既有 Starlette／HTTPX 弃用，Vite 仍提示已有的单个分块大小。

### 定向命令

```sh
.venv/bin/python -m pytest -q tests/test_a4_capabilities.py tests/test_pilot_changes.py tests/test_growth_automation.py tests/test_a2_agent_execution.py apps/api/tests/test_core.py::test_approval_input_resume_rechecks_grant_and_parameters
.venv/bin/python -m pytest --collect-only -q tests/test_dsh_agent.py tests/test_chat_stability_edges.py tests/test_chat_workspace_stability.py
.venv/bin/python -m pytest -q tests/test_dsh_agent.py tests/test_chat_stability_edges.py tests/test_chat_workspace_stability.py -k 'native_chat_checks_acl or catalog_keeps_the_selected or failed_future_recovers or future_failure_before_dispatch or old_future_cannot_generate or permission_drift or abandoned_sandbox or thread_reset_is_scoped or paused_native_work or history_and_workspace_references or bounded_worker_overlaps or recent_activity_and_bidirectional or sandbox_chat_fairness'
PAO_E2E_A4=1 PAO_E2E_A2_MODE=turn npm --prefix apps/web test -- a4-capabilities.spec.ts --workers=1 --reporter=list
PAO_CODEX_LIVE=1 .venv/bin/python -m pytest -q tests/test_a6_codex.py
PAO_A2_DESKTOP_LIVE=1 .venv/bin/python -m pytest -q tests/test_a2_dsh_live.py
```

后端 43 项、Worker 关联 16 项、Chrome 3 项通过。共享 Worker 的最终代码再通过 Codex 套件 15 项与真实本机 DSH 2 项。Codex 套件包含正常首轮、续聊与真实 App Server 故障注入。控制台构建和变更文件 ESLint、Python Ruff 通过。上游实时业务采集与发布在本轮范围之外。
