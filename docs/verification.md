# PAO 验收记录

## Goal 5 视觉与交互统一 · 2026-12-06

- **共享样式和状态。** 表单、按钮、焦点、状态、骨架、通知及高影响确认共用控制台规范。Chrome 注入读取延迟、403、404、503 和网络中断。验证权限拒绝后的内容清除、当前页面重试、离线草稿以及原请求身份重放。审批展示业务名称和执行窗口，原始记录折叠后仍可查看和复制。 [设计规范](ux/design-system.md)
- **操作与数据模式。** 实测项目、Capability、Tool 和 Skill 撤权或停用的独立确认与回执，角色草稿小节可撤销移除。键盘取消会返回原按钮。静态演示从独立入口打开并恢复原本地详情。隔离本地库完成演示包安装、重放、升级、停用、恢复及卸载，回读包内成员的独立修改。
- **视口与测试。** Chrome 验证 375、667、768、1024、1440 CSS px 下的成员与审批详情，另以 720 CSS px 和 2× 设备像素验证 1440 像素下的等效重排。54 项不同 Chrome 用例通过，其中 7 项使用隔离 API，1 项实机专用用例在模拟套件按开关跳过。40 项 pytest 和 240 项契约子检查通过，1 项可选 `PAO_UI_SMOKE` 按开关跳过。Web 类型检查、lint 和生产构建通过。截图和日志保存在本地 `test-results/ux-5/`。 [实施进度](ux/implementation.md)

## Goal 4 聊天与 Agent · 2026-12-06

- **DSH 实机。** Chrome 显式保存 `deepseek-flash`／`low` 后建立会话，再保存 `deepseek-v4-pro`／`high`。新会话使用后者，旧会话恢复后沿用原生会话 ID、模型、推理档和绑定版本，能复述原轮次的合成编号。对照区分别回读已保存值、下次预检和已确认的原生值。真实 DSH 工具调用读取了本轮 TXT 与 Markdown，回复中的验收编号仅存在于附件。另通过原轮次中断、Worker 重启和高权限独立确认。
- **Codex 实机。** Chrome 显式选择 `gpt-6.1-sol`／`low`，主会话、Thread、任务及产物均回查同一运行版本和只读权限。原生协议校验模型、供应方、沙盒与权限，轮次验收核对提交的推理档和原轮次标识。换回 DSH 后仍可读 Codex 的旧消息、固定版本和产物。只读工具拒绝越界文件路径。
- **切换与恢复。** 受控 DSH 模型目录换供应方、移除档位、缺少默认和恢复都已测试。配置冲突在派发前给出可用档位，旧会话仍核验原绑定。附件撤权后释放原生授权，未知结果保留私有副本待核验。Chrome 核对多 Bot、主会话与 Thread 参与范围、历史锚点、离线草稿、375 px、667×375 和缩短后的 420 px 视口。
- **测试。** 定向后端与契约合计 89 项 pytest、240 项契约子检查通过，1 项可选 `PAO_UI_SMOKE` 按开关跳过。Chrome 47 项通过，其中 8 项包含隔离本机 API 或实机 Agent，1 项实机浏览器用例在模拟套件中跳过后单独通过。Web lint、类型检查、构建和定向 Ruff 通过。实机运行、受控 Worker 与模拟接口的日志和截图分别保存在本地 `test-results/ux-4/`。 [实施进度](ux/implementation.md)

## Goal 3 Skills 与能力中心 · 2026-12-06

- **导入与发布。** Chrome 导入本机 `ponytail-help/SKILL.md`，核对识别内容、映射、需补齐项和不支持项，确认后保存草稿。独立录入正向和拒绝用例，通过预检后送审并发布，从 Bot Studio 授权并采用。测试同时覆盖越界项目访问、危险 YAML 输入、草稿控制和撤权。Markdown 原文仅用于预检，运行执行内置字段投影，按摘要保留来源。
- **真实执行回执。** 使用原生 Codex App Server 在独立 Workspace 聊天。真实响应逐字返回仅存在于该次 Skill 投影中的合成验收值。聊天和 Skill 历史回查同一凭证，包含 v1、输出、调用账本和运行时间。随后检查撤权阻止再次使用、历史凭证仍可回读、v2 独立测试和发布、旧会话固定 v1，以及 v2 停用后阻止新执行。
- **管理入口。** 能力中心分别展示组织能力、具体工具、DSH 原生插件的管理入口和已有集成。Chrome 验证通用能力授权、工具单独撤销、批准前拒绝及批准后交付文档。其他能力场景使用受控逐轮 Worker，Skill 原生回执使用真实 Codex。
- **测试。** 62 项 pytest、240 项契约子检查、6 项 Chrome 通过，1 项可选 `PAO_UI_SMOKE` 按开关跳过。Web lint、类型检查、构建和定向 Ruff 通过。截图与日志保存在本地 `test-results/ux-3/`。 [实施进度](ux/implementation.md)

## Goal 2 全局导航与 Bot Studio · 2026-12-06

- **创建与首聊。** Chrome 从空白组织创建项目并进入 Bot 草稿。离开再打开同一项目可以继续设置，刷新后草稿仍可编辑。发布角色时数据库中尚无成员项目访问，点击单独的授权动作后才形成 ACL。随后登记受控逐轮连接，选定聊天和任务各自的运行绑定，配置预检就绪后发送首条项目聊天并回读任务产物。已登记连接时，从项目发起创建到发送首条消息为 11 次有目的操作。
- **草稿与版本。** Chrome 保存行为规范分区并刷新回读，发布 v2，随后从 v1 回滚生成 v3。数据库回查三份版本、回滚来源、原项目访问和首个聊天的固定版本。独立角色卡浏览器检查覆盖切换、润色预览、历史快照和 390 px 界面。
- **入口与状态。** 375 px 的抽屉可以用键盘循环、退出与进入目标页面。设置页核对 API 可达、Worker 迟滞和 API 离线的不同反馈。成员详情读取 ACL 计算后的可访问项目。
- **测试。** 48 项 pytest、236 项契约子检查和 15 项定向 Chrome 用例通过。Web lint、类型检查和构建通过。Chrome 的首聊、任务和 Agent 预检使用隔离 API、独立 PostgreSQL 和受控逐轮 Worker。截图与日志保存在本地 `test-results/ux-2/`。 [实施进度](ux/implementation.md)

## Goal 1 运行选路与项目隔离 · 2026-12-06

- **P0-01 运行选路。** 两个受控 DSH Unix socket 分别验证任务专用默认和混合用途默认。连续保存两个 Profile 的聊天配置后，保存前排队和保存后提交的任务都由原任务绑定版本交付，任务备用 ID 保留。新对话使用选中的 Profile 和推理档，旧对话续接原生会话和固定版本。过期预览、原生权限越界、写入中途冲突、幂等重试以及历史产物回读均覆盖。Chrome 核对了保存前的用途、默认、备用、排队任务和高权限确认提示。 [恢复与升级](recovery.md)
- **P0-02 项目隔离。** Chrome 使用两个合成项目走查文档、项目问答、知识检索、Workspace 和任务表单。延迟读取、失效深链、路由切换、目录撤权模拟、重试及浏览器返回均阻断未核验范围的提交。明确选择项目乙后，真实 API 回读一条文档，项目甲为空。独立 PostgreSQL 后端测试直接撤销 ACL，校验原提交重试、越权请求和审计归属。
- **测试。** 138 项 pytest 和 235 项契约子检查通过。Chrome 17 项通过，包含空库首轮聊天与任务交付、文件草稿、消息回执丢失与恢复、作用域拒绝。实机 DSH 高权限用例按测试开关跳过。DSH 浏览器表单使用合成目录，运行证据来自受控协议和隔离 Worker。截图及日志保存在本地 `test-results/ux-1/`。 [实施进度](ux/implementation.md) · [测试入口](testing.md)

## UX-0 全站审计 · 2026-12-06

- 以 `4b8e692` 为基线，逐条核对 Web 路由、授权与实际执行。Chrome 使用独立合成组织覆盖桌面、窄屏和静态 DEMO。审计记录 33 项问题，包含两个已复现的 P0。 [UX-0 全站审计](ux/ux-audit.md)
- Owner 确认的实施顺序为两项 P0、核心产品 UX、业务模块完善、全站视觉与交互打磨。项目、Workspace、知识、记忆、任务、审批和自动化标记为待后续实施。本次更新记录实施顺序与未来验收条件。 [实施优先级与验收标准](ux/ux-audit.md#实施优先级与验收标准)

## DSH Desktop 本机接入 · 2026-12-06

- **实机连接。** 从 Chrome 所用的 Vite 代理追到同一 checkout 的 API、Chat Worker 和 Task Worker。在实际 API 与 Chat Worker 的启动环境运行正式桥接示例，0.2.2 的发现记录与协议 v1 握手一致。原检测请求仍连接 checkout 下缺失的旧 socket，底层返回 `ENOENT`。基线从 112 升至 113 后，原 PAO 登记沿用同一个 ID 并通过网页检测。该运行库在验收前没有 Bot 运行绑定。
- **实机对话。** 用临时 Bot 在运行配置保存 `deepseek-flash`、`low`、只读，并刷新回读。Chrome 连续发送两条消息，先请模型记住合成短语，再请它复述。两条均收到完整回复，第二条原样返回短语。DSH 会话投影与 PAO 调用账本对上模型、推理档位、权限、工作区和同一个原生会话 ID。DSH 原生事件中的两轮均完成，第二轮输入未携带短语。
- **实机移除。** 网页删除了无引用的临时登记。有引用的连接显示具体 Bot 并链接到运行配置。临时 Bot 解绑并归档后，旧聊天与 DSH 原生会话仍可回读，原连接仍通过检测。截图和原生核对记录保存在本地 `test-results/dsh-desktop/`。
- **隔离验证。** 118 项 pytest 和 234 个契约子检查通过，7 项可选联调按开关跳过。两个受控 Unix socket 覆盖握手校验、Profile 分流、连接重启身份复用、并发去重、运行中解绑拦截、历史登记隐藏和移除后复查。另验证带绑定的旧登记原地关联、Chrome 表单、空组织的受控 R0 交付和当前备份恢复。旧恢复专项的十项失败和总览审批链接断言在原 `main` 复现。 [定向测试](testing.md)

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
- 112 备份恢复专项从隔离源生成两个工作区代次的 Artifact 和三个被引用的 Profile 头像。关闭源目录后，正式 API 回读内容、文件摘要、版本和审计定位，重新发布 Profile 成功。
- 101、107、110 分别从私有快照在固定提交 `8272c3d5aa0b7b1794d76f37a21ead202d65da1a` 转成 111，每个中间库的备份复验 107 张表和 300 个工作区条目。再逐个导入 112，分别核对 94 张通用表、300 个工作区条目和五个重新定位的工作区根，并各导出 22 份报表。执行命令见 [离线恢复手册](recovery.md)。
- 受影响的后端、契约及恢复专项 238 项通过，19 项可选联调按开关跳过，另有 234 个契约子检查通过。Chrome 通过角色卡、独立运行绑定、版本回滚和只读预览实操。64 个历史迁移链文件仅由固定提交提供。

## 现行文档和产物

- 以 `8272c3d` 为清理前基准，根目录 README、AGENTS、docs、V2 规格目录和 reports 的受跟踪 Markdown 从 141 份缩到 6 份，截图从 180 张缩到 0 张。保留测试读取的 4 个契约文件，日常截图与 Playwright 记录进入 `test-results/`。 [测试入口](testing.md)
- 现行文档 42 个链接通过本机入口、相对路径和固定提交核验。正常启动读回基线 112 和独立 Chat、Task Worker 心跳。契约移动后重新生成的 OpenAPI 内容一致，恢复和契约定向复验通过。Chrome 复验了空库聊天与产物、演示包、通用能力与审批和 DEMO 导航。独立截图脚本生成 6 张截图，并检查 4 种尺寸下的 11 个页面。
- 仓库整理阶段验证了 `scripts.backup` 的数据库和工作区快照、`scripts.workspace_backup` 的独立校验及 `scripts.import_history` 导入 111 到 112。Dolphin 专属表由恢复流程中的离线导出模块读取。较旧版本通过固定提交的转换器保留原审计语义。 [恢复命令](recovery.md)

## 固定历史证据

- A6 在真实 DSH 和 Codex 验证了同一执行核心的聊天、Thread、Task、Artifact、换绑和原轮次对账。 [双 Agent 联合验收](https://github.com/zehon001/personal-ai-organization/blob/8272c3d5aa0b7b1794d76f37a21ead202d65da1a/reports/agent-agnostic/A6-acceptance.md)
- A4 验证审批绑定文档、版本、参数和执行窗口。A5 验证工作区代次和头像可跨机器回读。 [能力与审批](https://github.com/zehon001/personal-ai-organization/blob/8272c3d5aa0b7b1794d76f37a21ead202d65da1a/reports/agent-agnostic/A4-acceptance.md) · [离线导入与恢复](https://github.com/zehon001/personal-ai-organization/blob/8272c3d5aa0b7b1794d76f37a21ead202d65da1a/reports/agent-agnostic/A5-acceptance.md)
- 已完成阶段的提示词、设计稿、计划、截图和中间报告可在固定提交查阅。 [历史实施账本](https://github.com/zehon001/personal-ai-organization/blob/8272c3d5aa0b7b1794d76f37a21ead202d65da1a/docs/implementation/STATUS.md) · [V2 规格](https://github.com/zehon001/personal-ai-organization/tree/8272c3d5aa0b7b1794d76f37a21ead202d65da1a/Personal_AI_Organization_V2_Spec) · [V1 规划](https://github.com/zehon001/personal-ai-organization/tree/8272c3d5aa0b7b1794d76f37a21ead202d65da1a/docs/references/v1) · [历史报告和截图](https://github.com/zehon001/personal-ai-organization/tree/8272c3d5aa0b7b1794d76f37a21ead202d65da1a/reports)
