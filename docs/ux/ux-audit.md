# PAO UX-0 全站用户体验审计与重构设计

审计基线为 2026-12-06 核对的远端 `main`，完整提交为 `4b8e692efc89a8b233f691b61dd7657b0d73b01f`。以下描述针对面向单机 Owner 的中文控制台。组织成员指 Bot，项目授权以 Owner 的项目访问、Bot 的有效成员授权和发布版权限上限为准。运行连接、原生工作区、模型和组织授权各有独立的生命周期。 [启动与产品边界](../../README.md) · [架构](../architecture.md) · [API 契约](../contracts/openapi.yaml) · [测试](../testing.md)

审计记录 **33 项问题**，包括 **P0 × 2、P1 × 14、P2 × 14、P3 × 3**。Owner 确认先修复两项 P0，再集中改善核心产品 UX。项目、Workspace、知识、记忆、任务、审批和自动化列为待后续实施，全站视觉与交互统一收尾。 [实施优先级与验收标准](#实施优先级与验收标准)

## 基线与证据

- 从远端基线创建独立工作树。Chrome 使用新的浏览器上下文、独立 PostgreSQL 和临时 Workspace。空组织、普通 Bot 合成项目、受控原生桥接目录和静态 DEMO 分开观察。实机 DSH 和 Codex 使用已有验收作为历史证据。 [仓库约定](../../AGENTS.md) · [受控服务装配](../../tests/fixtures/live_console.py) · [实机验收记录](../verification.md)
- **Chrome** 指在实际 React 界面操作。**受控** 指通过合成目录、受控 Adapter、假响应或 Unix socket 检查明确的输入和结果。**源码** 指顺着 React → HTTP → 持久化／授权／执行链检查可达分支。界面走查、操作记录、截图和测试日志当时写入审计工作树的 `test-results/ux-0/`，未纳入 Git。
- 问题按用户影响分级。P0 影响核心流程或引入写入／授权风险，P1 阻碍核心功能发现、配置或恢复，P2 涉及状态、效率和一致性，P3 涉及视觉层级和排版。下面给出的交互、路由和点击目标属于后续设计。

## 当前信息架构与路由清单

本地导航有 13 项。工作台包括组织总览、聊天、需求与任务、组织成员、项目。组织资产包括知识进化、私有记忆、成长评估。管理包括审批中心、自动化、组织动态、运行连接、设置。默认进入本地服务的总览。全局搜索随数据模式变化，本地只匹配导航标签。Bot Studio 是独立壳层，也可从成员详情和聊天打开为对话框。 [导航定义](../../apps/web/src/data.ts#L25) · [路由解析、分发和模式](../../apps/web/src/main.tsx#L43) · [Studio 对话框](../../apps/web/src/BotStudioModal.tsx#L8)

### 本地服务

下表把同页视图、URL 参数和由实际界面触发的动作列在一起。表内 API 省略 `/api/v1`。路径参数只代表对应对象，复用同一个 React 页面的子视图也纳入走查。

| URL／入口 | 同页视图和操作 | React 与主要 API |
| --- | --- | --- |
| `/`、`#/overview` | 首次设置入口、成员活动、执行中任务、阻塞与审批、最近交付、按项目的经验卡预览 | [LocalOverview](../../apps/web/src/Local.tsx#L54) · `GET /bots`、`/tasks`、`/organization/agent-activity`、`/approvals`、`/approvals/summary`、`/projects`、`/knowledge/experience-cards` |
| `#/chat`、`?member=:bot`、`?bot=:bot` | 成员与最近会话、会话搜索、新建 Bot／会话。member 打开默认或最近的会话，bot 预选创建表单 | [LocalChat](../../apps/web/src/LocalChat.tsx#L29) · `GET /bots`、`GET/POST /conversations`、`GET /projects?bot_id=…` |
| `#/chat/:conversation`、`?thread=:thread`、`?message=:message` | 主会话／定位消息／Thread，可组合定位。编辑 Bot、查看 Profile、生命周期菜单、选绑、恢复／重置、持续输入、@、附件、引用、复制、停止、对账、引用为任务、保存回复为文件、能力请求、附件／文件预览 | [LocalChat](../../apps/web/src/LocalChat.tsx#L421) · [ChatTimeline](../../apps/web/src/ChatTimeline.tsx#L741) · [ChatComposer](../../apps/web/src/ChatComposer.tsx#L899) · `/conversations/{id}/{messages,stream,agent-session,reset-agent-context,linked-tasks,context-boundaries}`、`/threads/{id}` 及其消息流／重置、`/messages/{id}` 下 Thread、停止与交接、`/attachments`、`/capability-invocations`、Workspace Artifact |
| `#/tasks`、`?status=&bot=&project=&risk=` | 任务列表／需求列表切换，任务过滤，新建任务会先登记需求 | [LocalTasks](../../apps/web/src/Local.tsx#L461) · [TaskCreator](../../apps/web/src/Capabilities.tsx#L531) · `GET/POST /requests`、`GET/POST /tasks` |
| `#/tasks/:task` | 目标、风险、来源消息、前置、验收条件、产物、运行记录、能力回执、时间线。按状态取消、补充、重试、重新交付或核验 | [LocalTasks 详情](../../apps/web/src/Local.tsx#L539) · `GET /tasks/{id}`、`/timeline`、`/stream`，`POST /tasks/{id}/{cancel,input,retry,reconcile}` |
| `#/organization`、`#/organization/:bot` | 成员列表、角色卡、成员上下文、编辑、历史／已发布版本、项目或默认会话入口。历史 Bot 的深链保留 | [LocalOrg](../../apps/web/src/Local.tsx#L305) · [ProfilePanel](../../apps/web/src/ProfilePanel.tsx#L16) · `GET /bots?include_archived=true`、`GET /bots/{id}/profile` |
| `#/projects` | 创建项目、选择项目、成员 ACL 授予／撤销、有效期、跳转 Profile 权限上限。项目选择在页内，页面路由无项目详情 | [ProjectsPage](../../apps/web/src/OrganizationSetup.tsx#L143) · `GET/POST /projects`、`GET /projects/{id}/members`、`PUT /projects/{id}/members/{bot}` |
| `#/bots/new/studio`、`?from=:bot&return=:route` | 基本信息 → 角色卡 → 核对，保存草稿／继续配置，从现有 Bot 复制时使用精简向导 | [NewBot](../../apps/web/src/BotStudio.tsx#L1723) · `POST /bots`、`POST /bots/{id}/duplicate` |
| `#/bots/:bot/studio`、`?section=&binding=&return=&view=published`，同名直接路径 `/bots/:bot/studio` | 角色卡、行为规范、Workspace、Agent 会话、运行配置、能力与 Skill、回复策略、上下文、记忆策略、知识与技能、工具、组织权限、行为、通知、外观、附加指令、版本历史。区内查看草稿／快照、校验、预览、发布、对比和回滚 | [Studio 分组](../../apps/web/src/BotStudio.tsx#L59) · [分区字段](../../apps/web/src/studio-fields.ts#L35) · [Profile 路由](../../apps/api/main.py#L612) · `/bots/{id}/profile` 下草稿、校验、试跑、润色、发布、版本、回滚、差异和头像。运行配置／版本、授权、Workspace、Agent 会话另有对应 API |
| Studio 工作区／Agent 会话 | 概览、组织／项目、文件、会话文件、产物、活动、权限。目录选择、准备／核验／修复、迁移和回滚、归档、回收恢复。Agent 会话可筛选聊天／任务，查看固定值和原生映射，按状态停止、恢复、关闭。聊天执行事件在聊天侧栏 | [WorkspacePanel](../../apps/web/src/WorkspacePanel.tsx#L64) · [WorkspaceFiles](../../apps/web/src/WorkspaceFiles.tsx#L71) · [SessionsPanel](../../apps/web/src/AgentPanels.tsx#L84) · `/bots/{id}/workspace` 下目录、构建、迁移、文件、回收站与产物，`/bots/{id}/sessions`、`/agent-sessions/{id}` 及其事件／操作 |
| `#/knowledge`、`?tab=assets` | 选择项目和作者／成员。经验、知识和 Skill 的创建、修订、差异、证据、审核、发布、采用、使用、反馈，及跨项目分享、受众、验证和决定。版本详情为页内选择 | [KnowledgeModules](../../apps/web/src/Modules.tsx#L157) · [Assets](../../apps/web/src/Assets.tsx#L1464) · `/assets/{versions,evidence,adoptions,adoption-requests}`、`/knowledge/retrieve`、`/sharing/*` |
| `#/knowledge?tab=questions&project=:project`、`?tab=documents&project=:project`、`?tab=integrations` | 动态出现项目问答和文档，查询／确认答案、创建文档版本并执行能力，另有可选集成启停。基线空目录；页面注册有两个通用能力 UI | [CapabilityUIRegistry](../../apps/web/src/CapabilityUIRegistry.tsx#L84) · `GET /capabilities`、`POST /capability-invocations`、`GET/POST /documents`、`/domain-extensions` |
| `#/memory` | 选择项目和成员，记录候选，按状态筛选，确认、拒绝、失效、纠正、检索生效记忆 | [Memories](../../apps/web/src/Assets.tsx#L229) · `/memory/candidates`、`/bots/{id}/memories`、`/memory/retrieve`、`/memories/{id}/{correct,promote,reject,expire}` |
| `#/growth` | 选择项目和成员，标注样本，按 Skill／能力运行评估，查看样本、运行和复盘候选 | [Growth](../../apps/web/src/GrowthAutomation.tsx#L654) · `/evaluation/{cases,runs}`、`GET /evaluation/runs/{id}`、`/growth/reflections` |
| `#/approvals`、`#/approvals/:approval` | 列表／单张票据。查看主体、参数、资源版本和窗口，批准、拒绝、暂缓或要求补充 | [Approvals](../../apps/web/src/Modules.tsx#L127) · `GET /approvals`、`GET /approvals/{id}`、`POST /approvals/{id}/decision` |
| `#/automations` | 项目和成员、创建手动／定时／事件规则、启停、运行与跳过记录、组织紧急停止、分级预算 | [Automations](../../apps/web/src/GrowthAutomation.tsx#L453) · `/automations`、`/automations/{id}/{enabled,runs,run}`、`/automation/{control,budgets}` |
| `#/activity` | 历史事件、聚合对象和时间 | [LocalActivity](../../apps/web/src/Local.tsx#L808) · `GET /events` |
| `#/runtime` | 检测已登记 DSH Profile（首次发现和登记在 Studio），登记 Codex 等类型，检测连接、查看能力目录与依赖、启停／移除 | [RuntimeRegistry](../../apps/web/src/RuntimeRegistry.tsx#L445) · `/agent-runtime/{providers,types,instances}`、`/agent-runtime/dsh/{profiles,connections}`、实例下的 `health`、`configuration`、`enabled`、`dependencies` |
| `#/settings` | 数据模式、演示包预览／条目／安装、升级、停用、恢复及卸载 | [ModeSettings](../../apps/web/src/DemoPages.tsx#L452) · [DemoPacks](../../apps/web/src/OrganizationSetup.tsx#L389) · `GET /demo-packs` 和包内对应操作 |

显式 `?state=empty|loading|error|denied|offline` 会覆盖当前页面内容，同一壳层包含未知顶层路由的返回总览。项目、记忆、成长、自动化和动态的页内选择多数没有独立 URL。已有 `#/knowledge/:id` 在本地仍打开模块首页。浏览器退回任务列表时，页面自己的「任务列表」会丢弃原筛选。直接路径形式由 Vite 或本地测试服务处理，哈希形式也适配静态入口。 [状态覆盖](../../apps/web/src/main.tsx#L141) · [本地分发](../../apps/web/src/main.tsx#L191) · [Modules 子分发](../../apps/web/src/Modules.tsx#L245) · [任务返回按钮](../../apps/web/src/Local.tsx#L539) · [直接路径处理](../../tests/fixtures/live_console.py#L50)

### 静态 DEMO

| URL／入口 | 页面和可操作范围 |
| --- | --- |
| `/`、`#/overview`、`#/organization`、`#/organization/:bot`、`#/organization/runtime` | 总览和协作图、成员列表与详情、运行环境展示 |
| `#/chat`、`#/chat/:bot` | 静态聊天历史和记录切换。交接示例可进入演示任务 |
| `#/tasks`、`?status=…`、`#/tasks/:task` | 列表／看板和筛选、静态任务详情 |
| `#/knowledge`、`#/knowledge/:card` | 页内知识类型切换、卡片详情、证据和关联任务 |
| `#/memory`、`#/growth`、`#/automations` | 按成员的记忆空状态、评估样本空状态、调度器未接入提示 |
| `#/approvals`、`#/approvals/p1`、`#/activity` | 同一张只读审批示例、演示事件和跳转 |
| `#/settings`、直接打开 Studio | 数据模式切换。Studio 路由提示进入本地服务。DEMO 主导航隐藏项目和运行连接，手工进入这两个 URL 会落到通用演示页 |

静态记录来自前端内置数据。安装演示包在本地 PostgreSQL 创建有出处的合成对象，成员授权和运行仍走本地流程。 [DEMO 分发](../../apps/web/src/main.tsx#L217) · [静态数据](../../apps/web/src/data.ts#L63) · [DemoPages](../../apps/web/src/DemoPages.tsx#L220) · [演示包装配](../../apps/extensions/demo_packs.py)

### 已有 API 和数据，但缺少相应页面入口

| 范围 | API／数据实际可达性 |
| --- | --- |
| 消息转需求、需求拆分、后续任务操作 | `POST /messages/{id}/quote-to-request` 已提供独立命令；消息菜单只露「引用为任务」。需求拆分、任务依赖、重新指派、重开和报告未知有 API。现有任务详情依据状态只呈现其中几项。 [聊天交接](../../apps/api/main.py#L1117) · [任务动作](../../apps/api/main.py#L1175) · [需求拆分](../../apps/api/main.py#L1459) |
| 旧能力契约、资产撤回、Skill 执行记录 | 历史 Capability manifest 有单独接口。资产后端可处理草稿撤回，Web 只枚举部分状态迁移。Skill 手工执行有记录与事件，用户无法按调用打开独立详情。 [能力契约](../../apps/api/capabilities.py#L778) · [资产状态机](../../apps/extensions/assets.py#L569) · [版本历史](../../apps/extensions/assets.py#L1018) |
| 工作区清理、项目聚合产物 | Workspace 有受保护的清理入口和项目已共享产物列表 API。现有 UI 以文件回收／恢复和单 Bot 产物为主。 [清理 API](../../apps/api/main.py#L472) · [项目共享产物](../../apps/api/main.py#L220) · [产物入口](../../apps/web/src/WorkspacePanel.tsx#L450) |
| 核验、系统诊断和组织事件 | API 可读取 Agent 调用、主动对账以及按游标取事件，部分行为在聊天／任务使用。系统健康 API 有计数与 Task Worker 心跳，设置没有诊断视图。`/docs` 是 FastAPI 自带的开发入口。 [Agent API](../../apps/api/main.py#L341) · [健康 API](../../apps/api/main.py#L181) · [组织事件](../../apps/api/main.py#L1288) |

## 核心用户旅程与点击成本

一次操作指点击按钮／链接、展开区域、一次下拉选择或一次勾选。文本输入、系统加载和后台跳转单列，计数从表中所列起点算起。保持当前选项无需点选。区间对应是否已有默认值或展开状态。页面在前台发生的有状态动作以 Chrome 验证为先，源码明确的路径按相同口径推导。API 独有动作标为无页面路径。

| 用户目标和起点 | 当前路径和操作数 | 重复／跨模块／生效 |
| --- | --- | --- |
| 从空白组织创建项目并让新 Bot 获得项目访问 | 总览点创建项目 → 提交项目 → 创建成员 → 向导下一步 ×2 → 保存草稿 → 管理 → 组织权限 → 勾选项目 → 发布 → 确认 → 返回项目 → 选成员 → 授权，**14 次** | 项目选两遍，输入发布理由和授权理由。首次发布跳到组织聊天。项目访问须等独立 ACL 授予 |
| 从成员详情改角色卡或行为规范，核验并恢复 | 编辑 Bot → 切换卡片／行为规范 → 校验 → 预览测试 → 选可用绑定并运行 → 发布并确认，常用路径约 **7–9 次**。版本历史 → 回滚 → 确认约 **3 次** | 草稿、沙盒、发布和回滚分别持久化。预览需要选定绑定，旧会话仍固定原 Profile |
| 登记 Codex／其他本机 Agent 并配置 Bot | 运行连接 → 展开登记 → 选类型 → 登记 → 成员 → 打开对象 → 编辑 → 能力 → 运行配置 → 新增绑定 → 选实例／用途／项目 → 创建 → 选并保存默认；以其他本机 Agent 样本计 **14–16 次** | 输入实例标识和绑定名，连接健康、绑定用途、默认和项目 ACL 各自独立。DSH 独有快捷配置另见专项 |
| 从 Studio 设置 DSH | 能力 → 运行配置 → Agent 选 DSH → 选模型、推理档及权限 → 保存，**4–7 次**；多个 Profile 或高权限确认多 **1–2 次** | 首次发现一个 Profile 可自动登记。普通设置只会在后续新会话选路时采用。任务默认受 P0-01 影响 |
| 从聊天页建立项目对话并完成首轮 | 新建菜单 → 新建会话 → 选择范围 → 创建 → 发送，**5 次**；更换成员加 **1 次** | 缺少适用绑定时仍可创建会话，首轮才收到执行失败。附件先看本地预览，发送后由 Worker 核验 |
| 从一条消息协作、引用或交付 | 普通发送前选择 @ 候选 **1 次／人**，发送再 **1 次**。打开消息菜单 → 开启 Thread → 发送 **3 次**。打开菜单 → 引用到输入框 → 发送 **3 次**。打开菜单 → 引用为任务 → 选择适用的运行绑定（可选）→ 创建 **3–4 次**；完成回复另有保存文件入口 | @ 为本轮路由，Thread 与主会话分别固定上下文。正式任务和附件引用各自重新核对范围 |
| 在项目登记、修改和撤销访问 | 项目页选择项目 → 选成员 → 提交 **2–3 次**；缺上限时跳权限分区 → 勾选 → 发布 → 确认 → 返回，再复查。撤销 **1 次** | 核对已发布上限、有效期和成员行；控制台有时把已登记未生效写成等待 Profile |
| 为 Bot 选择工作目录并核验结果 | Studio 工作区 → 选目录 → 系统确认 → 迁移预览／核对 → 显式应用 → 核验，约 **6–8 次**。文件上传隔离区 → 选文件 → 导入／提交；恢复再到回收站选择恢复 | 迁移、目录授权、文件提交是三个状态。任务产物和聊天保存的文件各有回执 |
| 发布 Skill 草稿并让 Bot 采用 | 知识进化 → 展开创建 → 选择 Skill → 保存 → 测试 → 评审 → 发布 **7 次**，每个审核阶段填理由。详情申请＋批准 **2 次**；Studio 路径是能力与 Skill → 选择已发布版本 → 确认采用，入口另计 | 默认项目和成员已授权时成立。安装已有 `SKILL.md` 和从聊天直接执行没有页面路径 |
| 查明采用和实际使用 | 资产详情选版本 → 选择关联任务 → 输入 JSON → 在任务中使用 → 展开历史 → 提交反馈，**3–5 次** | 记账到选定任务，已有任务可用，输出和反馈来自资产执行器。普通聊天的“固定引用”不能证明使用 |
| 创建能力授权后调用 | Studio 「能力与 Skill」选项目／能力版本 → 授予能力 → 授予工具；聊天打开「调用组织能力」 → 选能力 → 填参 → 发送 → 展开回执，**7–9 次** | 明确分开 Capability、Tool、Skill 采用。聊天显式请求和原生工具使用分别检查权限 |
| 新建知识、核验来源并共享 | 知识进化 → 建立知识／经验草稿 → 登记证据 → 验证 → 申请 → 批准 → 本项目发布，约 **8–12 次**。跨项目另选受众、填写脱敏快照、核验任务／评估、等待决定 | 在发布和共享中多次使用理由、项目和证据。分享对象必须继续符合受众／成员范围 |
| 审核私有记忆、做版本评估 | 私有记忆选范围 → 展开候选 → 保存 → 处理记忆 → 选择动作 → 保存，**4–7 次**。成长评估选范围／评估套件／标注 → 保存样本 → 运行 → 打开结果，约 **4–8 次** | 写明来源和理由。记忆纠正保留原记录；标注和运行结果各自持久化 |
| 从任务列表交付受控任务 | 点创建任务 → 提交 → 查看运行记录 → 打开交付物，含侧栏入口 **5 次**；指定项目／成员／能力再加 **1–3 次** | 同一标题和目标由表单复用到需求和任务。绑定、审批和执行回执在后台分别确认 |
| 审批与恢复一项任务 | 总览待处理入口直达单票 → 填理由 → 点击批准 → 返回任务寻找结果，约 **3–5 次**。任务详情核验原回执至少需要额外取得 SHA-256 | 审批只表示许可。执行按审批范围、固定版本和窗口重新校验。回执输入对普通 Owner 缺少可达来源 |
| 创建并查看自动化规则 | 自动化 → 选项目／成员／能力 → 选触发方式 → 保存 → 展开规则 → 运行（手动）→ 查看任务，约 **6–9 次** | 运行分发回执连到任务。规则默认停用，显式启用后才按触发、预算、授权和门槛运行 |
| 诊断服务、切换模式或试用演示包 | 设置切换数据源通常 **2 次**。运行连接 → 检测实例约 **2 次**。设置 → 预览内容 → 确认包操作 **3–5 次**；服务与 Worker 综合诊断无页面路径 | 单独检查本机 API、Worker、连接和权限。静态 DEMO 使用浏览器内的数据模式，包操作使用本地服务 |

```mermaid
flowchart LR
  A["空白组织总览"] --> B["项目：创建项目"]
  B --> C["Bot Studio：建立草稿、发布范围上限"]
  C --> D["默认组织聊天"]
  D --> E["项目：授予成员 ACL"]
  E --> F["运行连接：登记 Agent"]
  F --> G["Bot Studio：发布绑定、设为默认"]
  G --> H["聊天：重选项目、发送"]
  G --> I["需求与任务：再次选择项目／成员"]
  I --> J["任务详情：运行、审批与产物"]
```

## Skills 与能力体系专项审计

### 四种对象及各自的授权

| 对象 | 当前产品含义、接口和证据 |
| --- | --- |
| **Skill 资产** | PAO 项目资产的一种。当前可执行形态是版本化的 R0 字段投影。清单含适用条件、步骤、限制、I/O 契约和测试。发布之后按 Bot＋项目固定采用，使用有单独执行记录。由 `org_assets`、`asset_versions`、`asset_reviews`、`asset_adoptions`、`asset_invocations` 保存。 [Skill 模型](../../apps/extensions/assets.py#L323) · [资产数据模型](../../apps/api/schema/001_baseline.sql#L328) |
| **Capability** | PAO 登记的一项组织动作，例如项目问答、文档摘录、项目进度。目录发布版本化契约，Binding 限定 Bot、项目和动作，调用另按用途、授权和审批校验。Owner 直调、聊天显式表单、任务／自动化使用同一能力机制。 `capability_versions`、`capability_bindings` 和 `capability_invocations` 保留版本和证据。 [内置目录](../../apps/extensions/capability_catalog.py) · [Capability 执行](../../apps/api/capabilities.py#L496) |
| **Tool** | PAO Tool Grant 将具体工具授予已有 Capability Binding，`actor=tool` 路径再查独立授权。聊天里 Owner 显式提交的能力请求与 Agent 的工具调用是两种执行主体。Profile 的工具／文件上限和原生 Agent 权限也各自校验。DSH 的原生附件工具带会话和轮次授权。 [工具授权](../../apps/api/capabilities.py#L911) · [执行时 Tool 查验](../../apps/api/capabilities.py#L528) · [原生附件收据](../../apps/api/dsh_agent.py#L571) |
| **Plugin／集成** | DSH Desktop 的桥接插件在 DSH 安装和启用，PAO 发现 Profile 并登记连接。PAO「可选集成」展示注册代码中存在的域扩展并控制启停，基线目录为空。PAO 的通用 Plugin 安装、更新／卸载和权限清单界面缺失。 [注册和发现](../../apps/api/runtime_registry.py#L570) · [可选集成](../../apps/web/src/CapabilityUIRegistry.tsx#L150) |

### 从创建到执行的能力矩阵

| 阶段 | 现状、归属及限制 | 可定位证据 |
| --- | --- | --- |
| 创建 | **现有 Web＋API。** 知识进化 → 知识与 Skill → 先有项目和获准作者 → 创建知识或 Skill → Skill。标题、摘要和 JSON 作草稿，默认模板只允许内置只读投影。 | [编辑器](../../apps/web/src/Assets.tsx#L408) · [POST /assets/versions](../../apps/extensions/assets.py#L391) |
| 导入 `SKILL.md` | **缺失。** 当前创建和版本接口接收判别式 JSON，无 Skill 包上传、Markdown front matter 解析或导入预检。聊天上传 Markdown 与工作区保存文件各有入口，仅形成当前附件或文件。 | [资产输入](../../apps/extensions/assets.py#L341) · [附件校验](../../apps/api/chat_attachments.py) · [工作区文件入口](../../apps/api/workspace_routes.py#L218) |
| 修订／验证 | **现有 Web＋API。** 修订新建版本，带 `expected_version`，可对比上一版。用正向和应拒绝的边界样本跑 I/O Schema 和投影，比较前一个发布版。评估有独立标注样本。失败测试会写历史，HTTP 能成功接收，页面仍留在草稿阶段。 | [测试实现](../../apps/extensions/assets.py#L493) · [失败写入历史](../../apps/extensions/assets.py#L626) · [独立评估](../../apps/extensions/growth.py) |
| 发布 | **现有 Web＋API。** 草稿 → 沙盒测试通过 → 评审 → 发布固定版本。发布查独立回归规则；跨项目发布走独立的脱敏分享、受众和验证门槛。版本号与生命周期均有历史。 | [审核状态机](../../apps/extensions/assets.py#L569) · [跨项目分享](../../apps/extensions/sharing.py) |
| 授予／启用 | **两个 Web 入口。** 资产版详情申请采用再决定。Studio 的「确认采用」连续建申请、批准，使用一次输入理由。发布只让版本具备采用资格，批准才产生指定 Bot＋项目的有效版本。Runtime 无法授予组织授权。 | [资产详情](../../apps/web/src/Assets.tsx#L911) · [Studio 两次请求](../../apps/web/src/Capabilities.tsx#L262) · [批准与替换](../../apps/extensions/assets.py#L757) |
| 停用／升级／回用旧版 | **已有一部分入口。** Studio 可以撤销指定 Bot 的采用。资产审核可以废弃整个版本，后端还支持草稿撤回。发布新版后旧采用继续固定，申请并批准切到新版会结束上个采用。刚发布的旧版仍有效时可以重新采用，无独立临时暂停或自动升级。旧会话沿用快照，若固定引用失效则再次执行前拦截。 | [版本和审核入口](../../apps/web/src/Assets.tsx#L665) · [可见有效引用](../../apps/extensions/assets.py#L837) · [会话引用复核](../../apps/api/agent_sessions.py#L288) |
| 会话／任务使用 | **已接快照，缺少聊天 Skill 执行闭环。** 新项目会话与任务快照记录有效采用版本的 ID。Prompt 按 Profile 的可选段放入最多八个 ID，调用链无正文解析、选择执行和 Skill 结果回填。聊天「调用组织能力」走 Capability。资产详情的「在任务中使用」独立输入 JSON，经 `POST /assets/adoptions/{id}/use` 对关联任务记录手动投影。Chrome 中已完成的合成任务可关联一次手工投影并看到结果。 | [会话快照](../../apps/api/agent_sessions.py#L269) · [Prompt 引用](../../apps/api/chat_prompt.py#L91) · [任务输入](../../apps/api/task_agent.py#L78) · [手工执行](../../apps/extensions/assets.py#L901) |
| 证据 | **已有采用、测试与反馈。执行回查入口不足。** 手动执行时返回版本、耗时、结果和执行 ID；`asset_invocations` 持久化结果状态、关联任务和耗时，事件 `adoption.used` 可关联。资产历史列评审、证据、采用和反馈，缺少可直接重开的执行详情与输出。聊天侧只列固定引用个数。Capability 调用有自己的版本／参数／证据回执。 | [执行与事件](../../apps/extensions/assets.py#L939) · [历史契约](../../apps/extensions/assets.py#L1018) · [聊天上下文展示](../../apps/web/src/AgentPanels.tsx#L419) · [能力回执](../../apps/web/src/Capabilities.tsx#L135) |

目标设计保留现有 Skill 版本和只读投影契约。知识与 Skills 下以 **Skills** 列表为唯一主要入口，提供新建、导入预检、版本验证发布、采用对象和使用记录。Bot 详情的「可用能力」展示来源和版本，可跳回同一 Skill 详情授予。导入先把 `SKILL.md` 作为只读内容审阅，显示可转换的应用范围、步骤与测试项，明确哪些内容需要补齐或当前不受支持。选择当前支持形态的 Skill 并提交时，统一先校验项目 ACL、有效采用、作用范围及版本。执行结果出现在对话／任务旁，并能回到同一个只读回执。组织能力表单和原生连接保留自己的命名和权限。

## 模型与 Agent 配置专项审计

| 核对点 | 基线结论和证据 |
| --- | --- |
| 连接身份是否正确 | DSH 发现校验桥接协议、Unix socket 和握手。连接按 `instanceId` 登记，重启通信 ID 变化可复用登记。不同 DSH Profile 读取各自目录，选定实例、预设与原生会话前缀固定。受控双 socket 用 A、B 的不同模型验证保存到 B 后 worker 只调 B，同一会话后续原生 ID 不变。 [登记和发现](../../apps/api/runtime_registry.py#L570) · [真实协议的受控测试](https://github.com/zehon001/personal-ai-organization/blob/4b8e692efc89a8b233f691b61dd7657b0d73b01f/tests/test_dsh_connections.py#L207) |
| 选择的模型与推理强度是否提交 | DSH 表单保存模型标识、供应配置、`thinking_level` 和原生权限。预检用该 Profile 当前目录解析并校验，首次原生建立要核对 DSH 回读的模型、供应方和推理档位。发送 turn 携带固定值。Codex 通过 `model/list` 解析模型及档位，`thread/start`／恢复核对模型和 Provider，`turn/start` 带固定的 `effort`。预算和权限会导致拒绝。 [DSH 表单](../../apps/web/src/DshConnection.tsx#L196) · [DSH 原生回读](../../apps/api/dsh_agent.py#L402) · [Codex 预检](../../apps/api/codex_runtime_adapter.py#L280) · [Codex turn](../../apps/api/codex_runtime_adapter.py#L543) |
| 跟随默认何时解析 | `dsh-default` 在**新会话首次选路**取所连 Profile 当时的默认值。未固定推理档时，跟随默认模型取 Profile 的默认档；显式模型取该模型自身的默认档。后端已将原生 `followDefault` 和 `followDefaultReasoning` 设为 false 来保持后续轮次一致。DSH 默认模型换为不支持已固定档位时，新会话拒绝执行，错误收敛为「无法应用 DSH 原生配置」。 [模型解析](../../apps/api/dsh_agent.py#L423) · [错误映射](../../apps/api/dsh_runtime_adapter.py#L74) · [会话配置](../../apps/api/dsh_runtime_adapter.py#L345) |
| 保存、发布、执行固定和恢复的时序 | Profile 草稿发布、绑定版本发布／默认偏好修改和会话固定是独立步骤。会话创建先固定 Profile 与资产快照，第一次准备才固定实际实例／绑定版本和模型。普通恢复复核当前范围和原生映射后用旧选择，这是保持连续性的预期行为。重置才建立新代次。紧缩项目／当前绑定范围或文件权限时，已固定计划也要复核。待核验不能靠重置启动第二个尝试。 [执行选择](../../apps/api/agent_execution.py#L352) · [当前授权复核](../../apps/api/runtime_binding_preflight.py#L420) · [新代次逻辑](../../apps/api/chat_delivery.py#L311) · [恢复路径](../../apps/api/agent_execution.py#L436) |
| 默认和备用的有效用途 | 原有匹配聊天用途的绑定在简单表单中可复用。受控复现发现，如果原默认仅允许项目任务，保存 DSH 聊天配置会新建组织聊天绑定并替换全局默认。任务预检随后因用途／项目不符拒绝，原专业绑定仍存在。此时不会走仅对部分运行不可用或能力不支持适用的备用分支。 [简易保存写路径](../../apps/api/agent_runtime_bindings.py#L571) · [默认和备用选择](../../apps/api/runtime_binding_preflight.py#L366) |
| 屏幕上能辨别什么 | 保存表单有提示，侧栏有模型、部分推理档、权限、原生 ID 和引用数。前端不会把当前将要用的配置与已固定值并列；Codex 的 `effort` 未映射到会话视图 `reasoning`。DSH Profile 的名称／当前连接与实际选路来源未在会话、Thread、任务、预览共用同一份展示。 [保存提示](../../apps/web/src/DshConnection.tsx#L316) · [SessionView](../../apps/api/agent_sessions.py#L59) · [聊天详情](../../apps/web/src/AgentPanels.tsx#L393) · [任务运行卡](../../apps/web/src/Local.tsx#L608) |

目标页面展示三种时点。**已保存设置** 显示用户选了什么和适用范围。**下一次新执行的预检结果** 显示在指定项目、用途与现行授权下可用的连接、目录时间、模型和推理档。**本次执行** 从选路快照、原生确认和调用事件读回，显示实例、版本、模型、推理档、实际许可、用途、主备原因和回执。标明数据来源和观测时间。已有会话对比提示可发起「预览并应用到新上下文」，确认后保留历史与草稿并固定新代次。旧会话恢复只连回已知映射，原回执待核验时保持既有操作身份。

## 问题清单

### P0 核心流程或数据风险

#### P0-01 保存 DSH 聊天配置会替换既有任务默认绑定

**位置与现状**　Bot Studio → 能力 → 运行配置 → 保存运行配置。受控空闲 DSH 下，原先仅允许某项目任务的默认绑定通过预检。保存简单聊天设置后，全局默认成了新建的组织聊天绑定。同项目的新任务在后续预检收到范围拒绝，原任务绑定仍在列表里，界面却只有保存成功提示。

**成因与证据**　简易保存只查含 `chat` 的绑定，也只复制含 `chat` 的旧默认范围，再无条件更新共享默认引用。默认任务选择读同一引用，范围拒绝不进入备用选路。接口为 `PUT /bots/{id}/dsh-configuration`、`/agent-runtime-preferences` 和后续任务预检。 [保存逻辑](../../apps/api/agent_runtime_bindings.py#L571) · [选路](../../apps/api/runtime_binding_preflight.py#L366)

**修改与验收**　发布前展示按用途受影响的默认、备用和排队任务。可以先用最小兼容修复，新增聊天配置时保留不兼容的原任务默认，并明确引导 Owner 选择会话用绑定。随后将默认选择按用途收敛，迁移须预览并保留已固定历史。合成 Bot 分别用任务专用默认、混合用途和第二个 DSH Profile 保存，验证原可运行任务仍可提交与完成，任意新用途遵守 ACL、原生权限和审批；一致性失败整次回滚。风险是新任务长时间阻塞、备用选择意外变化及选路记录与用户意图不符。

#### P0-02 失效的文档项目链接可把内容写入其他项目

**位置与现状**　知识进化 → 文档。Chrome 在打开带有失效项目参数的链接后，页面自动选中首个可见项目，创建文档表单仍可提交，合成文档实际出现在该项目。Owner 从旧链接返回时可能误把项目专有内容存入另一个项目。

**成因与证据**　路由以“查找传入项目或取首个”解析，表单取解析后的项目 ID。文档 API 正确校验收到的目标项目，只能按该目标执行，收不到用户从失效链接进入的意图。 `GET /projects`、`GET/POST /documents`。 [范围解析](../../apps/web/src/Modules.tsx#L157) · [文档表单](../../apps/web/src/CapabilityUIRegistry.tsx#L84) · [文档 ACL](../../apps/extensions/documents.py)

**修改与验收**　路由区分未选择、正在加载、显式范围已失效和已核验范围。失效时锁定写操作、解释原因，并要求用户明确选择可访问项目后再写入。沿用同一规则检查知识检索、项目问答、Workspace、表单保存和跨页跳转。以两个合成项目验证旧链接、篡改或撤权、异步重载、浏览器返回，未重新确认目标时前端不发写请求，后端继续校验有效 ACL。重点保护项目隔离与审计归属。

### P1 核心能力难以使用

#### P1-01 采用 Skill 后，聊天没有可执行入口和逐轮证据

**位置与现状**　知识进化 → 版本采用、Studio → 上下文、聊天 → Agent 会话。Chrome 采用后旧会话计数仍为 0，重置后变为 1。普通聊天继续产生 Agent 回复，聊天菜单也可以单独调用 Capability；两处都没有 Skill 执行结果。资产详情可对任务另行进行真实只读投影。

**成因与证据**　会话／Run 固定授权版本 ID，Prompt 可列 ID，Skill 执行器只挂在资产使用命令上。 `GET /conversations/{id}/agent-session`、`POST /assets/adoptions/{id}/use`、`GET /assets/versions/{id}/history`。 [快照及复核](../../apps/api/agent_sessions.py#L269) · [Prompt](../../apps/api/chat_prompt.py#L104) · [手工执行](../../apps/extensions/assets.py#L901)

**修改与验收**　为现有只读投影补上聊天／任务中的显式选择、参数预览、确定的版本和可回查结果。收据区分「授权」「引用」「尝试」「已完成」和「失败」，跨聊天、任务、资产详情都能回到同一条记录。刷新后仍可从两端回查所用版本和任务／消息引用。未采用、过期、越域或撤权时不生成成功回执，复试基于原幂等键，敏感参数按原有原则遮蔽。

#### P1-02 现有 `SKILL.md` 无导入路径，创建绑在技术清单上

**位置与现状**　知识进化 → 创建知识或 Skill。已有 Markdown 说明的 Owner 只能先理解投影 JSON、I/O 契约和测试再重新录入。聊天上传可以保留文本作为附件；工作区也能上传文件。

**成因与证据**　`POST /assets/versions` 只接收判别式 PAO 资产体，前端做裸 JSON 解析，把字段错误送到通用表单提示。现有可执行范围约束到 R0 内置投影。 [JSON 编辑器](../../apps/web/src/Assets.tsx#L448) · [Skill 数据合同](../../apps/extensions/assets.py#L323)

**修改与验收**　新建 Skill 使用用途、输入、输出、步骤、限制和样本的分步表单。导入预检把 Markdown 作为资料，展示转换映射、缺项和不支持项，保存草稿前可修订。导入含外部动作、工具声明或未知依赖的合成文件时明确显示限制，生成的草稿不执行外带指令、不改变工具授权；构建声明式测试后再走正常发布。

#### P1-03 更新或撤销采用时，现有会话受到的影响不可见

**位置与现状**　资产详情／Studio 的 Skill 采用。采用新版会结束旧采用，执行侧会拒绝带有失效固定引用的旧会话。Owner 在两处都难以确认哪些聊天或 Thread 需要重新开始。Studio 还把「申请」和「批准」合为两次请求的一次点击，第二次失败时未给出待处理申请定位。

**成因与证据**　`POST /assets/versions/{id}/adoptions` 与 `/assets/adoption-requests/{id}/decide` 独立持久化。实时 `pins()` 少了旧版便触发快照复核。 `POST /assets/adoptions/{id}/revoke` 结束对应授权。 [Studio 提交](../../apps/web/src/Capabilities.tsx#L262) · [替换采用](../../apps/extensions/assets.py#L769) · [复核](../../apps/api/agent_sessions.py#L288)

**修改与验收**　更新／撤销在同一详情展示版本、范围和可见会话影响，批准失败链接到已有申请。旧会话保留历史，并能按新授权安全建立下一代上下文。验证同项目两个 Bot、多个 Thread 和失去项目访问后的快照。撤销立即阻断进一步使用，申请待定不会显示授权成功，重试不得重复建多条待定申请。

#### P1-04 DSH 默认模型变化后，固定推理档的失败缺少可恢复解释

**位置与现状**　运行配置的「跟随 DSH 默认」同时允许显式档位。受控目录换成只支持 low 的另一个默认模型后，原已保存的 high 在新执行中拒绝，提示「无法应用 DSH 原生配置」。显式模型下同样显示「跟随 DSH 默认」，实际取该模型自己的默认档。

**成因与证据**　`GET /agent-runtime/instances/{id}/configuration` 提供默认值及目录，`PUT /bots/{id}/dsh-configuration` 保存策略，预检的 `resolve_model` 依赖届时目录。Agent Adapter 丢失具体的下游原因和修复入口。 [UI 文案](../../apps/web/src/DshConnection.tsx#L239) · [解析规则](../../apps/api/dsh_agent.py#L423) · [错误映射](../../apps/api/dsh_runtime_adapter.py#L74)

**修改与验收**　分别表达「跟随 Profile 默认模型」「用此模型默认档」和「固定档位」，提供目录更新后预检和返回配置链接。测试默认模型换 Provider、档位被移除、默认短暂缺失和目录恢复，新会话按配置成功或在派发前给出原因和可选档，旧会话继续核验固定模型、权限和原生映射。禁止静默切换到一个不同模型或档位。

#### P1-05 保存的新配置、会话固定值与实际执行值不可对读

**位置与现状**　DSH 保存成功 → 打开聊天，常打开原默认会话。聊天侧栏虽列已有固定信息，缺少新旧对比和绑定适用范围。Codex 把推理档发给 turn，`SessionView` 只读取 DSH 形状的 `selection.reasoning`，Codex 档位在会话视图为空。任务卡仅列原调用 ID 等字段。

**成因与证据**　`GET /conversations/{id}/agent-session`／`GET /agent-sessions/{id}` 投影执行快照，`GET /tasks/{id}` 暴露运行摘要，`GET /bots/{id}/agent-runtime-bindings` 展示另一个配置对象，界面缺对应关系。 [DSH 成功入口](../../apps/web/src/DshConnection.tsx#L532) · [会话投影](../../apps/api/agent_sessions.py#L59) · [Codex 档位](../../apps/api/codex_runtime_adapter.py#L289) · [任务运行卡](../../apps/web/src/Local.tsx#L608)

**修改与验收**　统一使用 Adapter 可表达的模型、推理、连接名、用途和绑定版本投影，分别标已保存、即将生效、当前固定和原生已确认。Chrome 将 A 模型切为 B，核对旧聊天恢复、新代次、Thread、Task、只读预览与原生台账。未派发时标等待确认，范围紧缩后阻止继续运行，历史值和版本仍可读。

#### P1-06 首次发布后的引导把 Owner 送进尚不能工作的聊天

**位置与现状**　空组织 → 创建项目 → 成员向导 → 发布。Chrome 需 14 次操作才形成项目访问，还需登记并设置运行。首发完成会进入默认组织聊天，项目授权行尚未形成。缺绑定时仍可建项目会话，发出消息后才看到错误提示；创建会话时的提示未给出直接的修复入口。

**成因与证据**　向导保存角色草稿，发布 API 分别完成 Profile 和默认组织聊天初始化，项目上限、成员 ACL、运行配置各在不同页。 `POST /bots/{id}/profile/publish`、`PUT /projects/{id}/members/{bot}`、`GET/POST /conversations`。 [首发跳转](../../apps/web/src/BotStudio.tsx#L817) · [建会话表单](../../apps/web/src/LocalChat.tsx#L235) · [项目授权](../../apps/web/src/OrganizationSetup.tsx#L16)

**修改与验收**　从项目或总览进入时，保留选定项目和回到原流程的地址，逐项标「角色已发布」「访问未授予」「连接未就绪」。引导内完成独立授权决定和连接预检。目标为单项目新成员到可发首条项目消息不超过 12 次有目的操作，各权限写入仍有独立审计和预检；刷新或退出再进入可从已有步骤续办。

#### P1-07 成员详情显示「项目 无」，已授权项目仍可访问

**位置与现状**　组织成员 → 成员详情 → 成员上下文。Chrome 显示「项目 无」，同一已发布 Profile 有一个项目上限，项目页显示可访问，实际项目对话也已完成。

**成因与证据**　详情读取旧字段 `profile.permissions`。当前发布模型使用 `organization_permissions`，实际项目还需有效成员 ACL。 `GET /bots/{id}/profile`、`GET /projects?bot_id=…`、`GET /projects/{id}/members`。 [详情字段](../../apps/web/src/ProfilePanel.tsx#L25) · [发布模型](../../apps/api/profile_schema.py#L239) · [项目范围 API](../../apps/api/main.py#L208)

**修改与验收**　详情直接显示「可访问项目」，并展开项目上限、实际授予和到期状态。合成两个项目，分别有只有上限、有效授权、过期、已撤销，逐一比较成员详情、项目页、聊天选择器和后端判定。概览数据不新增授权，也不显示失去访问权的项目内容。

#### P1-08 目录升级后，旧 Capability 授权缺少解释和迁移入口

**位置与现状**　Studio → 能力与 Skill、聊天 → 调用组织能力、任务与自动化选择器。目录只返回现行启用条目。前端按版本精确匹配，旧绑定可能只显示能力 ID，其 Tool 入口和可调用选择消失。后端保有历史契约、调用和审批。

**成因与证据**　`GET /capabilities` 枚举现行 manifest。前端未用 `GET /capabilities/{id}/versions/{version}` 回读旧版本描述，也无重新授予步骤。 [前端筛选](../../apps/web/src/Capabilities.tsx#L40) · [绑定行](../../apps/web/src/Capabilities.tsx#L313) · [版本契约](../../apps/api/capabilities.py#L771) · [历史问答 v1/v2](../verification.md)

**修改与验收**　已有授权显示「现行／历史／已撤销／停用」及版本差异，保留历史收据与独立 Tool 状态，引导在原项目与用途下显式重新授权。用 v1 恢复样本核对可回查旧调用，撤销、授予 v2 和审批各有新记录。未确认前不改变正在使用的版本或把旧审批转给新版本。

#### P1-09 Workspace 路径和会话授予的关系难以找到

**位置与现状**　Studio → 工作区 → 概览／权限，及运行配置。用户先看到工作区目录和迁移状态，再去绑定设置才看到会话权限。权限视图只有通用说明，并引导去 Agent 会话查阅，选择目录不会显示当前哪些用途、成员项目或会话仍缺授予。文件和会话文件页有自己的范围下拉。

**成因与证据**　`/bots/{id}/workspace/{directory,build,migrations/*}` 管理物理根与代次，`/agent-runtime-bindings` 管理 Bot 授权，`/workspace/files` 按项目、会话和代次校验。 [范围选择](../../apps/web/src/WorkspacePanel.tsx#L85) · [工作区与权限视图](../../apps/web/src/WorkspacePanel.tsx#L307) · [文件访问校验](../../apps/api/workspace_gateway.py#L89)

**修改与验收**　工作区详情并列「目录已核验」「本 Bot 的项目范围」「本会话文件权限」状态，列可见影响和修复链接。新目录选择取消、迁移冲突、目录不支持、只读、旧会话代次的 Chrome 样本分别能找对下一步。保持路径验证、隔离区和回收站；跨代历史读取不能变成历史写入。

#### P1-10 任务结果待核验时，用户需要页面拿不到的原回执摘要

**位置与现状**　任务详情 → 「核验原回执」。仅可输入 64 位 SHA-256，运行卡展示原调用 ID 和交付物摘要，未标哪里有外部原回执，也无直接查询原调用的入口。已确认回复的重新交付与未知结果的对账语义不同。

**成因与证据**　`POST /tasks/{id}/reconcile` 要求原 Run 和外部保存的回执摘要，而执行账本具备查询原调用和对账动作。任务运行卡将摘要输入当作普通操作理由字段的变体。 [任务动作](../../apps/web/src/Local.tsx#L354) · [核验契约](../../apps/api/main.py#L1221) · [Agent 调用接口](../../apps/api/main.py#L341)

**修改与验收**　在任务详情以「检查原调用」先查原 Run，显示安全可披露的状态和接下来能做的事，确需导入回执时指明来源。模拟原调用晚到、无回执、撤权、校验不符和交付写入失败。所有路径保持同一 attempt，未知时禁止重新派发，已确认时只重投交付。

#### P1-11 需求管理和任务重新分派停留在列表或 API

**位置与现状**　需求与任务 → 需求标签／任务详情。列表可看到需求及关联任务，独立需求页、拆分、修改依赖、重新指派、重开缺少实际入口。首次创建任务经过两次写入，第二步失败后需求已存在，页面无已建需求的恢复定位。

**成因与证据**　`TaskCreator` 顺序调用 `POST /requests` 与 `POST /tasks`，下一位调用者可用的 `/requests/{id}/decompose`、`/tasks/{id}/{assign,reopen,dependencies}` 未形成界面旅程。 [创建顺序](../../apps/web/src/Capabilities.tsx#L559) · [任务动作 API](../../apps/api/main.py#L1170) · [拆分 API](../../apps/api/main.py#L1459)

**修改与验收**　提供可链接的需求详情和只读任务关系，按状态展示继续分派、补前置和重开。合成任务创建的第二步失败时显式保留需求回执并续办，重复提交只产生同一个对应对象。继续限制项目成员、循环依赖、审批与 R0 Agent 执行门槛。

#### P1-12 审批列表在高于分页上限时有待办却找不到

**位置与现状**　审批中心把所有票据按最近创建平铺，没有待办／历史、项目、搜索和分页。总览显示真实 pending 数，超过最新 100 张的待办无法从审批列表发现。详情缺决定历史和申请来源定位，批准后无法当场确认动作结果。

**成因与证据**　`GET /approvals` 支持项目／状态但列表上限为 100；`GET /approvals/{id}` 提供 decisions，UI 卡片仅消费当前状态。 `POST /approvals/{id}/decision` 检查摘要、权限及期限。 [审批页面](../../apps/web/src/Modules.tsx#L48) · [列表和详情](../../apps/api/approvals.py#L193)

**修改与验收**　默认待我处理，按项目、状态和游标呈现，详情显示对象名称、参数差异、决策历史和来源任务链接。创建 101 张或更多合成票，老待办依然可发现。过期、摘要修改、撤权仍拒绝，批准、执行和失败各自可追踪。

#### P1-13 「本地服务」标记和真实服务健康没有关联

**位置与现状**　全站顶栏、设置和运行连接。顶栏显示存储的数据模式，即使本地 API 返回错误或 Worker 停止也显示「本地服务」。设置只管数据来源和演示包，连接检测只检查实例，用户要从聊天、任务或日志推断卡在哪一层。

**成因与证据**　`main.tsx` 使用 `navigator.onLine` 和记忆的模式，设置不消费 `GET /health`。现有健康 API 返回 Task Worker 信号、事件积压等，Bot 活动另外包含 Worker／Runtime 信息。 [顶栏模式](../../apps/web/src/main.tsx#L343) · [健康 API](../../apps/api/main.py#L181) · [设置](../../apps/web/src/DemoPages.tsx#L452)

**修改与验收**　设置增加一处健康总览及范围明确的诊断入口，首屏显示 API、DB、Chat Worker、Task Worker、已选连接和更新时间。Chrome 局部模拟失败或停掉隔离 Worker，能区分 API 不通、Worker 迟滞、原生连接失效和拒绝授权。可复制诊断摘要须过滤凭据、用户路径和未授权资源。

#### P1-14 自动化停用与全局停止的影响不透明

**位置与现状**　自动化 → 添加规则／运行控制与预算。新规则保存为停用，需到规则卡再启用，界面没有就地提示启用后的触发条件。规则卡能启停或手动运行，缺少修订流程。全局停止直接调用接口，取消符合条件的运行中或待调度任务，按钮附近没有影响摘要。

**成因与证据**　`POST /automations` 插入记录沿用数据库 `enabled=false`，`POST /automation/control` 联动 `cancel_pending`。规则权限、预算和结果由 Worker 另行判断。 [规则表单与全局动作](../../apps/web/src/GrowthAutomation.tsx#L219) · [规则默认值](../../apps/api/schema/001_baseline.sql#L486) · [全局停止](../../apps/extensions/automation.py#L208)

**修改与验收**　保存规则后围绕新建对象显示项目、Bot、能力版本、下次触发和预算，提供核对后的显式启用。常规停用与紧急停止说明当前影响，紧急停止仍保持快捷并返回已处理／继续核验的数量。合成事件、到期定时、手动运行和权限撤销都要有原因与任务链接，编辑保留历史及原固定参数。

### P2 反馈、发现性与交互一致性

#### P2-01 全局「搜索工作区」在本地只搜索导航

**位置与现状**　任意页面顶栏或 Ctrl／⌘+K。搜索本地 Bot 名称、任务或项目时显示没有匹配结果，DEMO 反而能搜索静态记录。浏览器返回的面包屑主要只显示模块，容易丢失对象语境。

**成因与证据**　`main.tsx` 从导航枚举数据，只有 DEMO 合并对象。没有本地全局搜索请求，可复用授权后的 `/bots`、`/projects` 和 `/tasks` 等数据入口。 [搜索索引](../../apps/web/src/main.tsx#L225) · [工具栏](../../apps/web/src/main.tsx#L315)

**修改与验收**　短期将入口叫「跳转到页面」。增加对象搜索时显示结果类型、项目、状态和可回到原筛选的链接。使用普通 Bot、私有记忆、跨项目信息测试结果边界，禁止透出未授权对象名称或计数。无命中可清空，键盘可进入和退出。

#### P2-02 多处空列表和无选项缺少下一步

**位置与现状**　空组织里的组织成员、知识、记忆、成长评估、任务、自动化和审批等，出现裸列表、默认「此范围内还没有可展示的内容」，或空下拉。审批空与筛选后空、能力未授权与项目根本不存在的表现相似。

**成因与证据**　本地各页各自渲染空数组或共用默认 State，资产和评估又依赖项目与成员查询。 `GET /projects`、`/bots`、`/sharing/membership-options`、`/tasks`、`/evaluation/*` 等是不同的前置。 [通用 State](../../apps/web/src/ui.tsx#L128) · [成员列表](../../apps/web/src/Local.tsx#L325) · [资产范围](../../apps/web/src/Assets.tsx#L1617) · [成长面板](../../apps/web/src/GrowthAutomation.tsx#L689)

**修改与验收**　按下文状态矩阵补齐说明和直达动作。空库、仅项目、仅草稿 Bot、仅归档、项目已撤权、筛选无命中和已配置但无活动分别验收。权限页的动作仅提供申请、查看理由或返回，隐藏未授权目录和名称。

#### P2-03 读取失败、无权限和加载未完在不同页表现不一

**位置与现状**　知识子页可在目录加载过程中显示「此范围暂无可用能力」，可选集成和文档只映射列表，资产错误没有重新加载按钮。聊天与其他页面对断网的分流也不同，部分错误直接显示 HTTP 或 JSON 字段。

**成因与证据**　`useData` 提供读取值、异常和刷新，遇到网络异常可保留同路径旧值，各页未一致消费。 `GET /capabilities`、`/domain-extensions`、`/documents`、`/assets/*`。 [请求状态](../../apps/web/src/core-client.ts#L346) · [资产错误包装](../../apps/web/src/Assets.tsx#L131) · [模块分支](../../apps/web/src/Modules.tsx#L204)

**修改与验收**　复用明确的初次加载、真实为空、读取失败、拒绝、离线旧数据和重新加载状态。Chrome 注入延迟、403、404、503 和断网，验证页内重试保留范围和未提交草稿，权限失败去除过期敏感内容，回到页后能恢复焦点。

#### P2-04 保存、校验成功和业务生效用不同形式表达

**位置与现状**　项目授权、能力／工具、资产、文档、审批和自动化。部分操作只刷新列表；Skill 测试失败返回草稿并留在原表单，需要展开历史才看到报告。多表单各自处理请求，响应中断时用户难确认该用原请求重试或重新提交。

**成因与证据**　`useCommand` 回读同一 key、清失败和更新列表，资产的本地 API 包装每次生成新 key。 `POST /assets/versions/{id}/review` 在部分测试失败时成功持久化失败报告。 [通用提交](../../apps/web/src/Capabilities.tsx#L15) · [资产提交](../../apps/web/src/Assets.tsx#L96) · [失败报告](../../apps/extensions/assets.py#L626)

**修改与验收**　统一「已提交／已验证／已应用／待原回执／明确失败」，对关键动作显示状态和可回看链接。旧结果请求延迟不得覆盖后续输入；网络丢回执后安全续行同一个操作，版本没有推进时提示失败并定位具体测试。敏感字段只出现在有权的详情。

#### P2-05 撤销、删除、归档与关闭缺少统一影响层级

**位置与现状**　项目撤销、能力／Tool 撤销、Skill 废弃和自动化停止直接执行；角色卡删除、Agent 解除绑定与部分 Workspace 操作用浏览器确认；连接移除有依赖预览。相邻按钮无法一眼判断是暂存、保留历史的停用，还是带依赖的清理。

**成因与证据**　各领域使用自己的按钮和文案。 `PUT /projects/{id}/members/{bot}`、`POST /assets/versions/{id}/review`、`DELETE /agent-runtime/instances/{id}`、`POST /bots/{id}/workspace/trash` 的服务端保护各自存在。 [项目撤销](../../apps/web/src/OrganizationSetup.tsx#L74) · [依赖预览](../../apps/web/src/RuntimeRegistry.tsx#L97) · [角色卡删除](../../apps/web/src/ProfileCardsEditor.tsx#L598) · [回收动作](../../apps/web/src/WorkspaceFiles.tsx#L708)

**修改与验收**　即时可恢复动作提供回执和恢复入口；重置、结束授权、解除或清理提供目标、影响、历史状态与确认。保持紧急停止的可达性。核对取消、双击、并发依赖变化、确认后恢复焦点和撤权后重新读取；对不可见依赖只报阻塞存在。

#### P2-06 Studio 保存了偏好，用户难区分哪些影响运行

**位置与现状**　Bot Studio → 回复策略、上下文、记忆策略、知识与技能、工具、管理。资料与行为规范可完整编辑发布，若干配置可填但只登记偏好。模型和 Agent 在「能力」组，工具使用与在「组织权限」发布上限也在不同分区。

**成因与证据**　订阅分区按 Profile 封装，已实现的字段、只存偏好字段和运行授权共用保存／发布视觉。 `PUT /bots/{id}/profile/draft`、`POST /bots/{id}/profile/{validate,publish}` 和 Capability 授权各有独立状态。 [分区字段及尚未接入提示](../../apps/web/src/studio-fields.ts#L95) · [Profile 校验](../../apps/api/bot_studio.py#L380)

**修改与验收**　首屏给角色、权限、运行和生效摘要；按常用和高级整理。已启用的记忆／知识引用可说明当前只提供引用；尚未接入的压缩、自动采集、规则引用不提供误导性启用控件。发布预检逐项显示生效范围，老草稿字段可回读，角色卡／行为规范的完整编辑、预览与回滚仍可用。

#### P2-07 @、主聊天和 Thread 的参与范围难以预先判断

**位置与现状**　聊天输入与消息菜单。普通消息目标是会话 Bot，选择 @ 可以为当前轮指定 Bot。切换到 Thread 另有回复、上下文和恢复。文件附件还受接收者、目录与 Adapter 能力约束，用户需要逐一理解这些状态。

**成因与证据**　会话以单 Bot 为主，前端维护提及候选和持久草稿，提交后服务端逐接收者核对。 `GET /bots/mention-picker`、`POST /conversations/{id}/messages`、`GET /threads/{id}`。 [提及界面](../../apps/web/src/ChatComposer.tsx#L1248) · [消息提交与范围核对](../../apps/api/main.py#L908) · [Thread 选路](../../apps/api/chat_delivery.py#L189)

**修改与验收**　输入框在发送前展示本轮接收者、项目、是否 Thread 和附件可用性，不能发送时显式指向哪一个限制。两 Bot 公开项目、一个已撤权的 Bot、主会话与 Thread 草稿回切、附件失效、重试和结果待核验都保留可恢复文本；禁止发送到未核验对象。

#### P2-08 知识详情缺稳定链接，文档能力要求来回复制 ID

**位置与现状**　总览 → 知识进展的经验卡、知识资产搜索结果和文档。总览每张卡都去知识首页。资产详情靠页内选中，刷新通常回首条。执行文档能力需要复制版本 ID 并在另一张表单粘贴。

**成因与证据**　React 本地 state 保存选中版本，调用字段按 JSON Schema 直接渲染，源对象只以 `source_id` 传给 `POST /capability-invocations`。 `GET /knowledge/experience-cards`、`GET /assets/versions` 和 `GET /documents` 均有可关联的 ID。 [总览链接](../../apps/web/src/Local.tsx#L271) · [版本选择](../../apps/web/src/Assets.tsx#L1477) · [文档表单](../../apps/web/src/CapabilityUIRegistry.tsx#L104)

**修改与验收**　资产页增加按项目和版本的稳定链接，文档使用带版本的选择器并自动传固定 ID。两项目选择同名文档、浏览器返回、旧链接和撤权都要保留正确范围。验证文档摘要和审批仍绑定实际版本，未授权对象不入候选。

#### P2-09 成长评估的数据范围和执行范围在同屏不同步

**位置与现状**　成长评估。切换成员会改变可执行对象，样本历史和复盘仍按项目列出。Skill 下拉同时包含草稿和发布版本，没有阶段或可运行说明，空样本时也能点「运行已标注样本」。Skill 预期栏未说明需要 `output` 包装，直接填投影结果会被后端拒绝。

**成因与证据**　表单持有 Bot 和目标，历史只传 `project_id`，`Skill` 列表只按 kind 过滤。 `GET /evaluation/{cases,runs}`、`GET /growth/reflections`、`POST /evaluation/runs`。 [Growth 数据和表单](../../apps/web/src/GrowthAutomation.tsx#L654) · [评估契约](../../apps/extensions/growth.py#L64)

**修改与验收**　明确「项目样本」与「该成员／版本运行」，显示可用评估的阶段、样本数和来源，并用输出字段表单生成独立预期。用两 Bot、草稿、测试失败与发布版验证选项和空状态，独立标注的预期不取自本次运行，保留版本和基准。

#### P2-10 组织动态和任务时间线难以定位到同一件事

**位置与现状**　组织动态首页展示最近事件的机器名和聚合 ID，无项目筛选、翻页或来源跳转。任务详情的时间线有部分中文映射，事件和运行记录仍需手工比对。

**成因与证据**　`GET /events` 支持游标与会话参数，页面只取默认最近 50 条。 `GET /tasks/{id}/timeline` 与 `GET /agent-sessions/{id}/events` 已提供范围窄的历史。 [动态页](../../apps/web/src/Local.tsx#L808) · [事件查询](../../apps/api/main.py#L1288)

**修改与验收**　动态以人、动作、对象、时间、结果展示，可按可见范围筛选并打开任务／审批／会话。测试超过 50 条、历史对象归档和撤权，保留原始事件和关联 ID 供合法诊断，未获准对象的地址和内容均不可见。

#### P2-11 静态 DEMO 和演示包的入口语义容易重叠

**位置与现状**　设置 → 数据来源／可选演示包。相同哈希路由在 DEMO 和本地展示不同数据，聊天和任务详情的 ID 也不同；手工进入 DEMO 隐藏的项目或运行连接路由会得到通用说明。演示包的安装影响真实本地库。

**成因与证据**　模式保存于 `localStorage`，`main.tsx` 重用路径分发；包安装调用 `POST /demo-packs/{id}/{operation}`。 [模式与分发](../../apps/web/src/main.tsx#L53) · [静态模式页](../../apps/web/src/DemoPages.tsx#L452) · [包操作](../../apps/web/src/OrganizationSetup.tsx#L240)

**修改与验收**　把只读演示作为独立预览入口，切换前保留本地回程；包预览显示本地创建、升级和卸载会改哪些状态。Chrome 分别检查静态预览、不安装包的空组织、安装再停用／恢复和拥有本地改动的卸载，真实对象和演示预览相互隔离。

#### P2-12 成员详情的操作栏在桌面和窄屏均越出容器

**位置与现状**　组织成员 → 可用 Bot → 成员上下文操作栏。Chrome 的四个操作加载后，1440 CSS px 的页面滚动宽度为 1470，768 下为 973，375 下为 383。375 下最右「新建成员会话」贴到视窗外。多个屏宽均能复现。

**成因与证据**　`ProfilePanel` 在窄元信息栏中把四个动作放在同一行，形成不可压缩宽度。对应只读 `GET /bots/{id}/profile`。 [操作栏](../../apps/web/src/ProfilePanel.tsx#L74) · [详情网格与动作样式](../../apps/web/src/style.css#L1084)

**修改与验收**　主操作保留在面板内，次要动作可换行或收纳。用 Chrome 在 1440、1024、768、667、375 和 200% 缩放核验，页面不横向滚动，所有动作完整可见且可用键盘触发。操作顺序与 DOM 焦点顺序一致。

#### P2-13 移动导航打开后，键盘可移到被遮挡的主面板

**位置与现状**　375 px 导航抽屉。Chrome 以键盘从当前项目项向后按 Tab，焦点到了导航开关、搜索和半透明遮罩后的「创建项目」输入区。Escape 能关抽屉并回到开关。

**成因与证据**　主导航用 CSS 与按钮 scrim 控制，只有打开时初始聚焦和 Escape 恢复，无打开状态的背景焦点隔离。界面 shell 行为，涉及任意哈希页面。 [焦点和快捷键](../../apps/web/src/main.tsx#L107) · [侧栏和主区](../../apps/web/src/main.tsx#L263)

**修改与验收**　把窄屏抽屉做成可访问 modal 或用惯用方式隔离背景，暴露展开状态；获得焦点、关闭和页面切换后落点明确。375／768 下重复键盘顺序、Esc 和点击遮罩，焦点始终可见；聊天长列表和非模态工具条仍能正常导航。

#### P2-14 小高度聊天里发送入口需要滚动整个工作台

**位置与现状**　项目主聊天，667×375 横屏。Chrome 中输入框起点约在页面纵坐标 648，首屏主要占用在顶栏、成员栏和消息区。上下文与历史内容增多时，用户需在页面与消息列表两个方向切换滚动。

**成因与证据**　窄屏主区仍至少 460px，消息区还有最低高度，尺寸推导未让输入区优先出现在可用高度内。聊天室通过 `GET/POST /conversations/{id}/messages` 持续刷新。 [聊天窄屏样式](../../apps/web/src/local-chat.css#L872) · [输入框](../../apps/web/src/ChatComposer.tsx#L1282)

**修改与验收**　窄屏在会话列表与对话之间切页，当前对话用可用高度分配消息与输入，保留历史锚点。验收 667×375、375×812 加软键盘、带附件的 Thread 和缩放，输入、发送、停止、重试与回到底部均可达，原草稿保留。

### P3 视觉与细节

#### P3-01 成长和自动化的部分多行字段使用浏览器默认外观

**位置与现状**　成长评估的输入／独立预期 JSON，以及 Capability 生成的多行文本。Chrome 中相邻单行字段有统一的底色、边框和圆角，多行控件呈现浏览器灰底样式。

**成因与证据**　模块表单样式的输入选择器未覆盖多行控件。输入来自 `/evaluation/cases` 及 `/capabilities` 的字段定义。 [模块样式](../../apps/web/src/modules.css#L31) · [评估多行字段](../../apps/web/src/GrowthAutomation.tsx#L631) · [能力字段渲染](../../apps/web/src/Capabilities.tsx#L99)

**修改与验收**　统一字段密度、边界、禁用和焦点外观，长内容保持可缩放。Chrome 在桌面和 375 下核验正常、错误、只读三态边界清晰；提交内容与校验维持原契约。

#### P3-02 技术值占用了主要信息层级

**位置与现状**　审批卡的项目 ID、动作和资源、Workspace 概览的 Binding 标识、Studio 的英文副标题。实际对象名称和用途更难被扫到。技术值仍有协查价值。

**成因与证据**　审批卡使用 `GET /approvals/{id}` 的原始字段，Workspace 概览展示绑定标识与目录，Studio 标题输出固定英文与 slug。 [审批卡](../../apps/web/src/Modules.tsx#L65) · [Workspace 概览](../../apps/web/src/WorkspacePanel.tsx#L378) · [Studio 标题](../../apps/web/src/BotStudio.tsx#L973)

**修改与验收**　采用任务、成员、项目和动作的易读名称作为主信息，标识与技术状态收进可复制的诊断区。长名称在窄屏能换行，审核、回查时可看到与原记录相同的完整值，避免披露目录绝对路径。

#### P3-03 同一 Workspace 文件移动后，版本编号的范围缺少说明

**位置与现状**　工作区 → 文件，上传至隔离区后导入收件箱，再保存编辑。Chrome 回执写「文件已确认提交（版本 1）」且新正文可读，容易被理解为之前的上传版本丢失。

**成因与证据**　文件阶段的版本按工作区、代次、会话和逻辑路径计算，移动有独立事件。 `POST /workspace/files/{id}/commit` 和 `POST /workspace/move` 表示不同动作。 [提交提示](../../apps/web/src/WorkspaceFiles.tsx#L329) · [文件暂存及移动](../../apps/api/workspace_gateway.py#L382)

**修改与验收**　提示「收件箱中已提交」与当前位置的版本号，文件详情列上传／导入／编辑来源。移入回收站和恢复后，验证内容摘要与路径关系仍可回查；文本提示不改变下游按路径和代次的权限规则。

## 逐页状态与高影响操作

### 空、无权限、无选项、等待和失败

目标空状态都在页面上下文中回答「这里是什么、为何为空、可以做什么、到哪里做」。范围依赖按前置顺序处理。加载中称正在读取的对象，超时或请求失败允许重试；显式失效链接进入拒绝或找不到状态，缺前置显示相应创建或授权入口；空筛选提供清除筛选。全站错误状态使用当前请求的权限结果，网络失败时允许标记旧数据，写入和有权限要求的预览继续以服务端为准。共享输入、SSE 与幂等重试机制可以直接沿用。 [状态实现](../../apps/web/src/ui.tsx#L128) · [数据请求](../../apps/web/src/core-client.ts#L346) · [对话恢复](../../apps/web/src/ChatComposer.tsx#L904)

| 页面／位置 | 目前的状态覆盖和空白 | 目标空状态与可执行下一步 |
| --- | --- | --- |
| 全局搜索、路由、离线 | 搜索无结果、通用 404、离线和五种显式状态有渲染，网络与本机 API 错误的来源不同 | 搜索提示当前范围并可清除，无效链接可回上一级。数据模式和服务健康分开，断网／无法访问本机有明确恢复；保留聊天草稿 |
| 总览 | 空 Bot 有创建项目／成员，待处理为空有解释，最近交付和知识部分为空时只给通用提示 | 首次设置卡记录各步骤；忙碌、待决策、完成和知识各显示当下为何空，附查看任务、开始项目或添加来源的入口 |
| 成员列表／详情 | 有「新建 Bot」，空卡网格无说明。未发布 Profile 有通用说明，成员不存在缺回退，详情失败重试覆盖有限 | 无成员给创建或复制入口，有草稿点继续发布，归档历史有只读提示。无有效项目引导查看对应权限步骤，找不到详情返回列表 |
| 新建 Bot／Studio 资料、管理、版本 | 向导有必填、错误和保存；角色卡可添加小节，版本历史无发布记录有提示，沙盒测试缺绑定时可选项少 | 首次介绍角色卡与行为规范用途，空标签或无附加指令可跳过，权限缺失回项目。无历史可发布首版，无预览绑定链接到运行配置并保留草稿 |
| Studio 运行、能力、工具、知识与记忆策略 | 未登记与目录错误有分支；无项目、无能力、无已发布 Skill 候选有时只剩选择器。不可用的偏好部分显示「尚未接入」 | 无连接去建立连接，无可用模型去检测 Profile，无可执行范围去 ACL 或绑定。区分未授予 Capability、无 Tool 权限、无可采用 Skill，分别链接目录、授权或发布；可逐项回读 |
| Studio 工作区、文件、回收、产物与会话 | 迁移、文件冲突、未知回执、部分空范围已有专用反馈；会话文件可能无可选会话；产物、回收或历史列表的空文案较短 | 引导创建受管目录，说明缺目录／不支持、先选择项目或会话、筛选无匹配、无需恢复、尚无交付。根据范围提供新建文本／上传、返回聊天、任务交付和定位活动入口 |
| 聊天、Thread、附件、消息菜单 | 有无会话、未开始、归档、结果待核验、连接失败、不支持或附件失效等分支。候选不存在和未开的项目难定位 | 空聊天在没有 Bot 时建 Bot，有可用 Bot 时创建会话。Thread 无回复提供直接回复。缺附件授权说明是接收者、代次、文件已变还是适配器限制，给重新选取或移除；回执未知保留输入 |
| 项目与成员授权 | 无项目直接可创建；无成员有创建按钮。只有归档成员时，名单过滤后可留一个空下拉。无有效权限状态主要看「等待 Profile」 | 无项目就地建；无活跃成员带项目跳新建；无授权解释上限与授予各自状态。过期可重新授予，撤销和未经授权时保持项目的最小披露 |
| 需求／任务列表与详情 | 列表和筛选后用同一空状态。依赖或证据为空有短字样，详情错误能重试，待审批／待核验入口弱 | 项目缺失去建项目，能力或成员缺失去对应授权；空需求可以创建独立草稿；无任务可从聊天引用；筛选空可清除。无运行和无产物分别解释前置步骤 |
| 知识与 Skill 资产 | 项目缺与成员缺共用「暂无获准的成员」，有候选但无版本时有短提示，检索无结果有提示，未采用／无关联任务下一步偏弱 | 从项目范围启用知识页，明确新建经验、知识或 Skill；无已发布版本引导验证和发布；无采用显示目标 Bot 和有效状态；无执行记录可从允许的对话或任务使用 |
| 项目问答、文档、可选集成 | 无项目或目录未读出时可能是「此范围暂无可用能力」。文档只有空面板和表单；集成基线无条目并有短空状态 | 问答解释确认记录与知识缺口，提供登记答案或查看权限。文档空可直接创建首版。无可选集成说明当前安装形态并链接运行连接帮助，避免把 DSH 桥接当组织扩展 |
| 私有记忆 | 缺获准成员与无记忆有文字，筛选空和真为空一致，检索无命中已有说明 | 初始解释项目内 Bot 可见范围；可登记候选或前往项目授权。筛选空能清除、纠正可回读关联的原版本，无授权时不保留上一个成员的结果 |
| 成长评估 | 空项目、无成员只有下拉退化。样本、运行、复盘面板空时显示标题；失败取决于各请求错误 | 指明先选项目和可评估对象。无样本跳录入，未运行给开始评估；发布基线、待样本及失败工序带链接和修复入口 |
| 审批中心 | 无票据、加载和错误有状态；单票 404 单独走错误，列表无筛选及待办区分 | 无待办解释触发由任务或能力产生，可以查看历史。过期显示原因和申请来源；跳转到找不到或失权对象时提供返回审批，不暴露其参数 |
| 自动化 | 空规则、规则历史空和预算缺值各有不同表现。无能力时创建规则按钮灰掉 | 无规则可新建停用规则。无合适能力去申请并返回当前范围。无运行说明待触发、未启用、条件未满足或停止，带下一次触发和预算入口 |
| 组织动态 | 空事件是通用「暂无记录」，读取错误有重试 | 说明会记录哪些动作，指向开始项目、聊天或创建任务；筛选后无事件可清除。已归档对象可走授权的历史视图 |
| 运行连接 | 无连接引导去成员、其他 Agent 登记折叠；DSH 独立发现、空模型和重试在 Studio | 给出「连接本机 Agent」主入口并说明可用种类。区分未安装、发现中、握手失败、无模型、已移除、有历史连接；选择后回到原 Bot 配置 |
| 设置／演示包 | 包列表等到读取或失败，预览有具体影响；服务模式切换可见，诊断依赖其他页 | 状态显示正式数据来源和系统部件。包目录为空时解释可用的静态演示，有包操作结果可查看对象数量和回执；错误可重试且保留模式 |
| 静态 DEMO 全部页面 | 记忆、评估、自动化展示专用说明，Studio 深链要求本地，项目和连接为隐藏入口 | 提示示例数据范围和退出入口，空对象状态给可预览的相关示例或切换本地，深链可识别演示语境 |

### 提交、确认、删除和恢复

| 动作 | 当前提示／确认 | 目标行为 |
| --- | --- | --- |
| Bot 草稿／发布／回滚／角色卡删除 | 草稿、校验、发布、回滚各有提示，发布／回滚有理由对话框，删除卡片用系统确认 | 草稿保存后可继续；提交确定到一个对象和版本。删除草稿内的段落可以撤销，发布写明何时会影响已有对话，回滚保留新版本和原始证据 |
| 项目授权、Capability、Tool、Skill、跨项目共享 | 成员／工具／采用撤销按钮可直达；版本审核、共享、采用各有理由和状态 | 表单内先呈现范围，执行后显示实际授权与下一个步骤。版本停用和项目撤权预览影响；决定分开记账。原关系可查，重新授权需显式确认 |
| 聊天／Thread／附件／会话 | 本地草稿、重试原发送和附件过期提示已有；重置、原生关闭和部分生命周期用系统确认；文件保存成功后刷新卡片 | 区分已发送、已交给 Agent、已确认、待核验，引用保留原来源。重置前说明新旧代次与未确认操作；停止、归档保留消息和已验证的证据 |
| Task／审批／自动化 | 操作多为内联按钮与理由；审批卡重读状态；自动化全局停止和规则停用直接提交 | 动作确认按影响分级，显示将取消／继续／待核验的对象。审批成功展示批准窗口及任务链接；持续等待或失败提供不重复派发的恢复 |
| 运行连接／Workspace | 移除有依赖检查；解绑、归档和迁移回滚有确认；文件移入回收有恢复，换代或丢回执有原操作核验 | 复用依赖预览，向用户说明“从列表退出”“只读保留”“可恢复回收”的区别。归档保持取证，清理单独确认；选目录与生效核验分别有回执 |
| 设置与演示包 | 包有预览、确认、重放和历史状态，静态预览在数据模式中切换 | 贯彻本地演示包的显式安装，保留包影响弹窗，成功直接链接包内已创建对象或合规的回滚入口 |

## 建议的信息架构

让 Owner 从正在处理的目标进入同一个对象页面。项目、成员和执行各保留稳定地址，在同一上下文读到权限、状态和证据。以下名称为提议。

```mermaid
flowchart TB
  Portal["工作台"] --> Home["待处理与快速开始"]
  Portal --> Chat["聊天"]
  Portal --> Work["需求、任务与审批"]
  Org["项目与成员"] --> Project["项目详情与成员访问"]
  Org --> Member["Bot Studio"]
  Project --> Folder["工作区与交付物"]
  Member --> Runs["运行配置与固定会话"]
  Assets["知识与 Skills"] --> Knowledge["知识、经验与项目问答"]
  Assets --> Skill["Skills、采用与回执"]
  Assets --> Growth["记忆与评估"]
  Operations["设置"] --> Agent["运行连接与诊断"]
  Operations --> Policy["能力目录与集成"]
  Operations --> Schedules["自动化与活动记录"]
  Chat --> Work
  Chat --> Skill
  Project --> Knowledge
  Member --> Skill
  Runs --> Agent
```

| 主入口 | 核心对象与推荐地址 | 导航关系 |
| --- | --- | --- |
| 工作台 | 总览、聊天、需求／任务、待处理 | 总览保留下一件事和原摘要。审批作为待处理的视图，任务和审批间互链。待核验、失败、已完成入口保持直接可达 |
| 项目与成员 | 项目详情 `#/projects/:project`，成员资料与 Studio `#/bots/:bot/studio` | 项目页分概览、授权、工作区／产物、知识，保留上下文。Bot 详情入口收敛为角色与行为、可用能力、运行、权限和历史 |
| 知识与 Skills | 知识、经验、项目问答、文档、Skills 版本详情、跨项目分享、记忆、评估 | 资产、项目和版本都有可链接的稳定定位。Bot 的可用能力链接到 Skill 的采用处，取证从同一回执进入 |
| 设置 | 运行连接、能力目录、集成、自动化、组织活动与诊断 | 在连接页完成 DSH／Codex 的登记和检测，再从成员或项目挑选用途。可选集成保留独立启停；外部 Plugin 的管理入口使用该 Agent 已有方式。静态演示使用独立可退出的入口 |

旧哈希地址可解析到同一目标视图，保留项目、对象、过滤参数与返回链接。阶段切换时一次迁移入口和行为。外部不再依赖时撤去多余导航，历史记录继续使用原 ID、版本和审批摘要。新增地址遵循当前 ACL 判定并对失效范围给明确处理。

## 目标页面结构与主要交互

| 页面 | 页面结构、默认值及关键交互 |
| --- | --- |
| **空白总览与建项目向导** | 顶部显示可继续的上次步骤。用户可从项目或 Bot 开始，持有一份选定项目和成员上下文。角色草稿、发布上限、成员 ACL、模型设置和预检分别显示写入对象、状态、理由与指向。可先开组织对话，项目聊天引导到最短准备路径 |
| **项目详情** | 页头显示名称与项目状态。成员表列「允许的上限」「已授予」「有效至」「当前事实」，提供就地授予并保留独立审计。工作区、文件、知识和交付标签继承范围，项目变更时明确刷新、禁止自动代换。权限拒绝只提示恢复路径 |
| **Bot Studio** | 首屏左侧是角色卡与行为规范，旁边是「现在能做什么」摘要。常用表单包括身份、角色、Agent、模型和项目范围。预览、发布和回滚各集中在对应对象页。高级策略按标题折叠，仍可编辑已生效字段；阶段和修改范围在同一面板可见 |
| **聊天与 Thread** | 会话页头说明项目和 Bot，输入前显示接收者和附件是否可用。消息动作按回复、交接和证据排序，任务转交拥有一个集中表单。右侧可看当前配置、固定引用、实际执行及关联任务。移动端使用会话列表与消息的连续导航，Thread 有清晰返回、原消息锚点和独立草稿 |
| **Skills 与能力** | Skills 页可新建、导入预检、校验、评审、发布。Skill 详情列版本、采用对象、预览使用和使用历史。Bot 页的可用能力分别显示 Skill 采用、Capability Binding 和 Tool Grant。禁用、替换或版本过期时显示受影响范围和合法恢复入口 |
| **知识与评估** | 知识记录带来源、适用范围、发布时间和授权投影。记忆候选单独排队审核，默认在当前项目和 Bot；评估从资产或能力详情带确定版本进入，同时可回到全部项目样本。文档调用使用可核对的源文档版本选择器 |
| **运行连接与执行配置** | 连接页列按设备范围发现的 Profile、目录能力和健康状态；选择后返回原 Bot。用途和项目适用范围常显，默认与备用有明确选路说明。配置页呈现保存、首次选路和实际生效三列状态，展开可读取原生细节和版本；高权限需独立确认 |
| **需求、任务与审批** | 需求详情列任务与依赖，可拆分／指派；任务详情先看状态、当前动作和原因，随后是运行、审批、产物和证据。原结果未知时提供同一调用的回查；审批默认待处理，参数变化或已过期可辨别并跳到来源 |
| **自动化、组织活动与诊断** | 规则编辑页在显式启用前列出触发、范围、审批和预算，显示调度停止影响和最近运行。活动流按人、对象和状态定位。设置的健康页提供当前探测时间、各 Worker 进程与所选连接，复制脱敏摘要 |
| **通用布局与反馈** | 桌面保留上下文栏，平板变单主列与可独立展开的面板，375 px 与横屏把主要操作放入可用高度。数据状态和提交结果用文字加语义标记。支持键盘、可见焦点、长中文和 200% 缩放，数据区可以单独滚动。复杂流程使用原位页或一层审阅面板 |

## 实施优先级与验收标准

UX-0 全站审计已完成。下列四级顺序是 Owner 确认的实施安排。P0～P3 沿用审计严重度。各阶段结果见实施进度和验收记录。 [实施进度](implementation.md) · [验收记录](../verification.md)

### 第一优先级 · 消除数据归属与运行选路风险

**两项 P0 均已完成。** 运行选路、项目写入隔离、旧会话和历史记录均已通过对应验收。 [Goal 1 验收](../verification.md#goal-1-运行选路与项目隔离--2026-12-06)

- **P0-01 保存 DSH 聊天配置覆盖任务默认绑定。** 用任务专用默认绑定、混合用途绑定和两个不同的 DSH Profile 验证保存前后选路。未经 Owner 明确确认的任务默认、备用和已固定执行保持原有选择，原可执行任务仍可完成。同步核验项目 ACL、原生权限和审批边界。
- **P0-02 失效项目链接把写入导向其他项目。** 用两个合成项目验证失效链接、撤权、重试和浏览器返回。显式项目失效时阻止写入，Owner 重新选择并核对有效目标后才开放提交。校验 API 和数据库中的写入归属，确保没有误写入可见的其他项目。

两项修复共用回归门槛，覆盖幂等重试、旧会话恢复、历史产物回读和现行契约。

### 第二优先级 · 核心产品 UX

**核心产品 UX 已完成。** 导航与 Bot Studio、Skill 生命周期与能力授权、聊天与 Agent 配置对照均已通过阶段验收。

| 范围 | 实施与验收 |
| --- | --- |
| 导航和 Bot Studio | 让 Owner 从总览或成员入口直接进入角色卡、行为规范、运行配置和首条聊天。用 Chrome 验证草稿续办、发布、回滚、返回上下文、窄屏操作和键盘焦点。 |
| Skills、Capability、Tool、Plugin | 形成 Skill 的创建／导入预检、验证、发布、按 Bot 与项目采用、聊天使用和回执链路。分别显示 Capability 版本授权、Tool Grant 和 Plugin／集成状态与管理入口。核验旧版本记录、撤销后的访问拒绝，以及同一执行回执从聊天和 Skill 详情均可回读。 |
| 聊天、Agent 与模型配置 | 完成主会话、Thread、提及接收者、附件和执行恢复的核心交互。用受控 DSH 与 Codex 核对已保存配置、下次执行预检和本次实际选路。验证 Profile、模型、推理强度、原生权限及绑定版本，并覆盖默认变更、旧会话恢复与新代次重置。 |

核心路径复用现有项目 ACL、Workspace、知识资产和任务接口，只补充首聊、授权、Skill 使用与回执所需的导航、状态和链接。核心路径的状态反馈、权限拒绝、错误恢复和关键确认随本项验收。

纳入问题 `P1-01`、`P1-02`、`P1-03`、`P1-04`、`P1-05`、`P1-06`、`P1-08`、`P1-13`、`P2-01`、`P2-06`、`P2-07`、`P2-12`、`P2-13`、`P2-14`。

### 第三优先级 · 业务模块完善（待后续实施）

**待后续完善。** 项目、Workspace、知识、记忆、任务、审批、自动化的完整改造保留在本优先级。第二优先级只完成了核心流程需要的衔接。这些模块各自的页面结构和业务流程仍按模块排期。

- 项目和 Workspace 后续验收成员访问、目录授权、迁移和文件恢复，核对已发布上限、有效 ACL 与历史代次。
- 知识和记忆后续验收资产与文档定位、来源、授权检索、候选审核和评估范围，保留私有与跨项目边界。
- 任务、审批和自动化后续验收需求拆分、分派、审批回链、同一调用对账、调度启停及预算。覆盖权限撤回、历史回读和重复提交。

纳入问题 `P1-07`、`P1-09`、`P1-10`、`P1-11`、`P1-12`、`P1-14`、`P2-08`、`P2-09`、`P2-10`。

### 第四优先级 · 全站统一视觉与交互打磨

**本轮核心流程的视觉与交互统一已完成。** 已统一布局、排版、控件和反馈。Chrome 已核对现有导航、375／667／768／1024／1440 宽度、实际 200% 网页缩放及键盘操作。 [设计规范](design-system.md) · [最终回归](../verification.md#goal-6-最终回归--2026-12-06)

纳入问题 `P2-02`、`P2-03`、`P2-04`、`P2-05`、`P2-11`、`P3-01`、`P3-02`、`P3-03`。

各项实施按现行契约验证权限负例、当前与历史数据及可恢复状态。正式业务数据的迁移采用已有备份和隔离恢复策略。 [备份与离线恢复](../recovery.md) · [测试约定](../testing.md)

## UX-0 交付复核

- **路由与契约。** 以导航定义、路由分发、各模块查询参数和生成的链接交叉比对。检查 13 个本地导航、11 个 DEMO 导航、两类 Bot Studio 地址、17 个 Studio 分区、任务／审批／聊天等详情、全局状态和未知路由。OpenAPI 快照有 173 条路径、200 个操作，设计页列出当前可操作分支和相关 API 独有入口。 [路由源码](../../apps/web/src/main.tsx#L43) · [OpenAPI](../contracts/openapi.yaml)
- **Chrome 路径。** 分别走查空组织、装有合成数据的本地组织和静态 DEMO，在 1440×1000、1024×768、768×1024、667×375、375×812 获取 460 组路由／视口记录。另实际完成创建项目与成员、建立受控绑定、双 Bot 接收带文本附件的消息和 Thread、Skill 发布与采用、任务产物与手工 Skill 执行、记忆确认、成长评估、问答、审批、自动化派发及文件回收恢复。DSH 表单用受控 Profile；模型选路、原生桥接和权限另核对 PostgreSQL／Unix socket 测试。该次审计在本机生成了截图和技术诊断。
- **基线测试。** Web lint 和生产构建通过。两组后端定向合计 162 项通过、7 项跳过，另有 234 个契约子检查通过。两项额外受控探针复现 DSH 任务默认被覆盖、默认模型换档后拒绝和改回继承后恢复。现有 Chrome 定向合计 49 项通过、2 项跳过。覆盖 DSH 表单、对话和附件恢复、能力、审批、演示包。
- **基线未通过项。** 三个后端附件恢复用例直接调用现版本已无的 `agent_sessions.invocation`。Chrome 在角色卡润色预览、新建请求的标识字段、总览审批链接、Workspace 提交提示上各有一条失败。Workspace 文件编辑、读取、回收、恢复已用独立 Chrome 用例走通，显示文案为「文件已确认提交（版本 1）」。用例和产品交互的差异留作相应阶段核对。 [附件恢复用例](https://github.com/zehon001/personal-ai-organization/blob/4b8e692efc89a8b233f691b61dd7657b0d73b01f/tests/test_chat_attachment_recovery.py#L28) · [角色卡用例](https://github.com/zehon001/personal-ai-organization/blob/4b8e692efc89a8b233f691b61dd7657b0d73b01f/apps/web/tests/bot-profile-editor.spec.ts#L161) · [审批链接用例](https://github.com/zehon001/personal-ai-organization/blob/4b8e692efc89a8b233f691b61dd7657b0d73b01f/apps/web/tests/console.spec.ts#L225) · [文件用例](https://github.com/zehon001/personal-ai-organization/blob/4b8e692efc89a8b233f691b61dd7657b0d73b01f/apps/web/tests/bwc7.spec.ts#L38)
- **执行边界。** 本轮的原生对照来自受控测试和固定历史实机验收。Chrome 使用合成项目与临时目录，没有接入 Owner 正在使用的数据库、Workspace 或原生会话。 [实机验收](../verification.md)
