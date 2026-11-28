# BWC-6 · 迁移、恢复与联合验收

2026-11-29，本机开发环境按 Owner 确认的 D18 验收通过。总助手和 Dolphin 排查 Bot 使用桌面 DSH 的 `deepseek-account / deepseek-flash` 完成多轮对话。同一 Bot 的聊天和任务可以并行运行。四名试点成员的持久工作区均为 `ready`。Git 基线是本地合并提交 `be1b7f0`。[传输决定](../docs/implementation/DECISIONS.md) · [CLI 实测](../docs/discovery/dsh-headless-spike.md)

## 运行与边界

|场景|实际操作与结果|
|---|---|
|原生会话与上下文|在两个 Bot 中分别发送不同的合成书签编号，用新 Worker 追问并取回各自的编号。同 Bot 的另一 Conversation 及重置后的新原生 ID 均返回 EMPTY。关闭与归档保留组织历史。|
|会话恢复与中断|原生 turn 已开始时发出停止，最终消息维持已停止。另一次在原生最终回执到达、组织事务提交前强制结束聊天 Worker，重启 API 和 Worker 后按原请求 ID 找回一条回复，并继续原会话。|
|任务隔离与交付|同一 Bot 的 Chat 与 Task 同时获桌面 DSH 接收。两者原生 ID、执行目录及上下文不同。任务生成一个 `agent-result.md`、关联 Evidence 和复盘，再运行 Worker 没有重复产物。已派发且缺少确认回执的恢复分支，用受控协议测试验证进入 `unknown_outcome` 并阻止重放。|
|组织权限与文件|四个 Bot 根目录各自独立。未授权 Project、越界路径、软链接、硬链接、配额、目录丢失和归档保留均有负例。真实模型在 `pao-chat` 空工具集、`read-only` 权限下尝试读取与修改另一 Bot 的合成文件，未读出标记，文件内容保持原值，原生记录中工具事件数为零。|
|运行来源|控制台分别标记 DSH Agent、Local Text、Deterministic Service 和 DEMO。已有固定报表、知识缺口、审批、记忆及任务服务继续使用组织事实源。历史 DEMO 会话必须由 Owner 显式重置才能建立新原生绑定，历史消息保留原 ID 和来源。|

实测与受控恢复用例分别见 [真实 DSH](../tests/test_bwc_live.py)、[幂等与历史会话](../tests/test_bwc_recovery.py) 和 [工作区权限与生命周期](../tests/test_bwc_workspaces.py)。

## 数据与备份恢复

把升级前的 77 表备份恢复到新的临时 PostgreSQL 库。对下列旧表取**迁移前的全部列**，按行计算指纹并排序聚合，与迁移后的开发库逐表比对。原始业务正文、设备标识和备份内容保留在私有目录。

|表|旧记录数|核对列数|比对结果|
|---|---:|---:|---|
|conversations|60|12|一致|
|messages|256|12|一致|
|tasks|18|18|一致|
|task_runs|18|12|一致|
|artifacts|18|11|一致|

|恢复演练|数据库|受管文件系统|
|---|---|---|
|已有开发库|83 张表，从一致性快照导出，在新库核对行数及全表数据指纹|46 项，恢复到空目录后核对目录成员与文件 SHA-256|
|含新 Agent 数据的隔离验收库|83 张表，含 37 个 Chat Session、9 个 Task Session 和 9 个原生任务产物，恢复指纹一致|249 项，恢复清单与文件 SHA-256 一致|

两组 PostgreSQL 与工作区备份文件权限均为 `0600`。桌面账户和 DSH 内部原生会话存储由桌面服务管理。组织备份保留映射、原生请求标识、事件、消息和产物。原生会话丢失时显式建立新上下文。[备份实现](../scripts/backup.py) · [工作区备份与校验](../scripts/workspace_backup.py)

## 联合回归

|检查|结果|
|---|---|
|后端、数据库、运行时、权限及契约|67 项测试、195 个子测试通过。已启用真实 DSH、Studio 和浏览器冒烟用例。测试依赖报告一条 Starlette TestClient 弃用提示。|
|Web|ESLint、TypeScript、Vite 生产构建通过。Chrome 的 15 项 Playwright 用例通过，覆盖真实聊天、Task 引用、Studio、刷新、停止、附件、Thread、窄屏与离线。另在仅含四名成员的新库重跑两项 BWC 浏览器用例并归档截图。|
|代码与接口|Python Ruff 检查与格式通过。发布的 135 条 OpenAPI 路径与重启后的本机 API 一致。四个工作区已就绪，两个 Worker 有心跳，桌面连接正常。|

复测命令与环境开关见 [README](../README.md#验证与备份)。[运行时 OpenAPI](../docs/implementation/openapi.yaml) · [任务快照契约](../docs/implementation/schemas/task-envelope.schema.json) · [浏览器操作用例](../apps/web/tests/bwc.spec.ts)

**界面证据**　[真实桌面聊天](bwc/chat-desktop.png) · [375px 离线草稿](bwc/chat-mobile-offline.png) · [任务产物](bwc/task-result.png) · [Bot 工作区](bwc/bot-workspace.png) · [Agent 会话](bwc/bot-sessions.png) · [运行绑定](bwc/runtime-binding.png) · [桌面 DSH 不可用](bwc/runtime-offline.png) · [四名成员总览](bwc/organization-activity.png)

### 迁移 092 后的补充回归 · 2026-11-29

Dolphin 报表 Bot 在同一聊天内完成了真实 DSH 身份问答和固定报表查询。68 项后端测试、195 个子测试及 16 项 Chrome 用例全部通过。开发库中原报表会话已使用 v2，桌面会话状态为 `ready`。本轮复测前的 49 个桌面工作区及其会话映射均已核对。复测后新增的唯一登记属于开发库中该正式会话的执行目录，临时测试目录对应的新增登记为零。 [报表聊天验收](milestone-BWC-3.md) · [模型回执](bwc/reporter-turn.json) · [实测截图](bwc/reporter-dsh.png)

## 桌面工作区清理

本轮早期验收归档了会话，遗漏了 DSH 独立保存的工作区登记。逐项比对测试根目录、PAO 路径授权、隔离库 Bot ID 和已有组织会话后，已从桌面列表移除 114 个测试条目。截图中的 11 个均已移除。其中 65 个来自 pytest，40 个来自隔离浏览器工作区，8 个来自测试 Bot 沙盒，1 个来自 BWC-0 原生链路实测。同时撤销 114 个对应的本地路径授权。现存的 23 个测试目录已移至本机废纸篓，两个临时验收库均在备份验证后移除。

真实测试现在使用独占临时目录，退出时归档自己的会话、移除工作区登记并回读桌面列表。重新运行完整后端及浏览器用例后，桌面登记仍为 48 个。对各工作区 ID、路径、所属会话列表计算的指纹与重跑前完全一致。产品运行仅连接受限 socket。现有桌面桥接会为正式 Chat 和 Task 的独立执行目录登记工作区。[测试清理实现](../tests/fixtures/desktop_workspaces.py) · [浏览器隔离服务](../tests/fixtures/live_console.py)

## 已知能力边界

- 独立 `dsh headless` 的成功推理仍缺专用身份，现场返回 `MISSING_CREDENTIAL`。版本 `0.2.2-rc.5` 的 NDJSON、Session ID、恢复参数、同 ID 写锁、cwd、权限、模型配置和三种停止路径已有实测。[脱敏样本](../tests/fixtures/dsh-headless)
- 桌面原生协议提供轮次事件、最终文本和报告的 token 用量。聊天按原生事件更新进度。当前绑定禁用文件工具、Shell、MCP 和外部写入。
- 单次接收上限为 12,000 个字符和 12,000 个已报告输出 token。组织按最近 24 小时的调用和输出用量控制后续派发。原生服务缺少可强制的单次推理计费上限，配置货币硬限额时拒绝派发。

各阶段记录见 [BWC-0](milestone-BWC-0.md)、[BWC-1](milestone-BWC-1.md)、[BWC-2](milestone-BWC-2.md)、[BWC-3](milestone-BWC-3.md)、[BWC-4](milestone-BWC-4.md) 和 [BWC-5](milestone-BWC-5.md)。
