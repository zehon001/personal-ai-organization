# A0 · Agent-Agnostic Architecture Audit

审计及设计收敛日期为 2026-12-04，Asia/Shanghai。源码审计基线为 `codex/bot-chat-foundation-cleanup` 的 `f87269dc3b470d4089b965499a62f265273161d8`。PAO 当前是中文、本机单 Owner 的组织控制台，PostgreSQL 持有组织事实，独立 Worker 执行对话和任务。审计按单 Owner 使用、多个 Bot 或 Session 并发，以及应用和运行器可独立重启的现有工作负载判断。设计决策与 A1～A6 路线已冻结，等待 Owner 审阅。 [现有启动方式](../../README.md#运行) · [当前阶段验收](../../reports/foundation-cleanup/acceptance.md)

## A1 实施基线

2026-12-04 读取远端公布的分支并核对本地 Git 提交图。`main`、本地 `origin/main` 与远端 `main` 都指向 `708e0742739fa465f3f6ee3a25e0249fe1e178ac`。本地 `HEAD`、`origin/codex/bot-chat-foundation-cleanup` 与该远端分支都指向 `f87269dc3b470d4089b965499a62f265273161d8`。两者的共同祖先是 `708e074`，Foundation 分支领先 9 个提交。

|提交或变更|内容与 A0 覆盖|
|---|---|
|`708e0742739fa465f3f6ee3a25e0249fe1e178ac`|当前 `main` 与 Foundation Cleanup 的起点。此祖先的实现在 A0 终点树中一并审计。|
|`f64dfbf`、`3636f25`、`2beb291`、`27067c7`、`d481fce`、`eb8ffe3`、`e7138fb`|对应 C0 审计、Profile、Chat、Workspace/Session、后端、前端和历史引导/指令保真。实现结果均包含在 A0 审计树中。|
|`9b27e7541168cb3f741160079474d5fcea7dc5b5`|Foundation Cleanup C6 验收记录和报告在当时的远端交付点。报告的 Git 段落保留当时读回结果。|
|`f87269dc3b470d4089b965499a62f265273161d8`|在 `9b27e75` 后提交的 Context Builder 修正，也是 A0 原审计基线。核对差异确认角色卡、行为规范与当前用户消息为必需来源，`context_sections` 仅控制可选来源，允许全关，旧回执签名及指令快照仍可兼容读取。|
|`f87269d` 之后|在当前本地及远端公布的分支上未发现后续已提交代码。工作区中的 A0 决策和本轮 A1 方案属于文档增量。未纳入审计的应用变更暂无。|

**A1 代码实施起点固定为 `f87269dc3b470d4089b965499a62f265273161d8`。** Owner 确认开工后从该 SHA 建立实施分支，或在包含该 SHA 且已审计新增差异的更新代码上实施。开工时重新读回 `main` 和 Foundation 分支并检查 ancestry。若出现新增提交，先记录差异及兼容风险，再更新实施基线。当前 `main@708e074` 缺少 Foundation Cleanup 和 Context Builder 修正。 [Foundation Cleanup 验收](../../reports/foundation-cleanup/acceptance.md#git-交付) · [Context Builder 最终复核](../../reports/foundation-cleanup/acceptance.md#最终复核--必需上下文) · [A1 详细方案](../implementation/A1_RUNTIME_REGISTRY.md)

## 结论

PAO 已具备可复用的组织骨架。稳定 Bot Identity、角色卡和行为规范、Profile 不可变版本、项目 ACL、持久消息、Task/Run、Outbox、原请求对账、Workspace 代次与 Artifact/Evidence 应继续作为组织事实与验收边界。DSH Desktop 可以作为第一个真实 Runtime Adapter。当前公共路径同时依赖 DSH 的配置、会话协议、工作区投影和任务枚举，业务服务还依赖固定的试点 Bot 或项目。添加另一个 Agent 或业务 Bot，目前要跨 Profile、Chat、Task、Worker、前端及数据契约改动。 [V2 总体架构](../../Personal_AI_Organization_V2_Spec/02_architecture/01_system_architecture.md) · [完整耦合清单](COUPLING_INVENTORY.md)

## 正式架构决策

|决策|冻结的边界|
|---|---|
|[ADR-A0-01](../implementation/DECISIONS.md#adr-a0-01--bot-与-agent-分离)|Bot 可有多条 Runtime Binding，并指定默认和可选备用。同一 Runtime Instance 可以服务多个 Bot。Task 可选已授权 Binding。预配置规则决定自动选择。`unknown_outcome` 只用原实例和原调用核验。切换沿用 Bot Identity、Profile、Memory、Knowledge 和 Artifact。|
|[ADR-A0-02](../implementation/DECISIONS.md#adr-a0-02--profile-与-adapter-原生配置分离)|角色卡、行为规范、组织上下文及记忆策略由 Profile 管理。Adapter 原生设置由版本化 Binding 管理。Session 固定 Profile Version、Binding Version 和有效权限快照。新 Profile 拒绝厂商专属字段。|
|[ADR-A0-03](../implementation/DECISIONS.md#adr-a0-03--静态注册-domain-capability)|Domain Extension 静态登记稳定的 Capability ID 和 Version。Bot 必须持显式授权的 Capability Binding。Dolphin、SDK QA、文档摘录各归其扩展。Chat、Task 和 Approval 通过通用契约执行。|
|[ADR-A0-04](../implementation/DECISIONS.md#adr-a0-04--空白引导与可选-demo-pack)|默认只初始化 Owner 和组织核心。四个示例 Bot 及 Dolphin、SDK 项目随可选 Demo Pack 安装。已有数据和历史迁移按照原始身份、版本与兼容语义保留。|
|[ADR-A0-05](../implementation/DECISIONS.md#adr-a0-05--冻结-a1a6-与第二个真实-agent) · [ADR-A0-06](../implementation/DECISIONS.md#adr-a0-06--以逐轮-adapter-和空白安装验收边界)|实施顺序为 A1～A6。DSH 保留为第一个真实 Adapter，Codex 在 A6 成为第二个。逐轮 Adapter 集成验收落在 A2，空白 PostgreSQL 验收落在 A5。|

开工前细化五项决策。A1 只建立 Binding 容器和版本机制，A3 才迁移原生配置所有权。Adapter 错误归七类，备用仅适用符合条件的派发前预检，未知结果保持原请求。Domain Extension 接收 PAO 注入的可信调用上下文。Demo Pack 生命周期保留历史数据及 Owner 修改。 [补充架构决策](../implementation/DECISIONS.md#开工前补充决策)

## 重点发现

1. **新增 Agent 的配置在保存时会被归一到 DSH。** `BotProfile.Model.dsh_permission` 直接引用 DSH 类型。`with_dsh_model` 供创建、草稿和发布/回滚使用，其他选择会变为 DSH 默认。目录只解析 DSH 或内置服务。`bot_runtime_bindings` 以 Bot 为单位只允许一条启用记录，即使引入新目录也无法并存。优先按实例建立多个版本化绑定，并保留旧 API 的 DSH 兼容读写。清单 P01、P03–P04、S01、M02。 [配置归一](../../apps/api/profile_schema.py#L334) · [绑定唯一索引](../../apps/api/087_agent_sessions.sql#L8)
2. **Conversation 与 Task 的执行账本把 DSH 的就绪条件当成组织会话条件。** 创建 Session 时生成 `session-pao-*`、准备本机 cwd 和 `AGENTS.md`，以 `native_workspace_id` 判断原生资源是否存在。Conversation 另有 `dsh_*` 投影。没有原生 ID、由服务端分配 ID 或无本地目录的 Agent 无法复用这套类型和约束。保留 PAO 代次及租约，把原生映射移到实例范围，将原生继续、重新构造上下文、结果对账分别声明。清单 P05、R01、S02–S05、W01–W03、M04。 [会话分配](../../apps/api/agent_sessions.py#L222) · [创建和继续](../../apps/api/agent_sessions.py#L520) · [聊天投影](../../apps/api/agent_sessions.py#L1014)
3. **执行和权限分支绕过了已有的 Adapter 接口。** Chat 的 `text_jobs` 按 `dsh` 走单例，直接处理附件准备、停止和回执。Task 从请求枚举、SQL 和 Worker 到输出来源都固定 `dsh_agent`。发布权限的 SQL 读取 DSH JSON 枚举，UI 也按 DSH 状态启用操作。新 Runner 要求不同的中断/文件/计费能力时，必须重写跨层分支。让 Adapter 回报有效权限、限制及支持动作，继续由 PAO 管理当前授权、预算、派发记录、原 attempt 和输出证据。清单 R03–R04、S02、C02–C05、T01–T04、F01–F06、M05。 [Chat 执行分支](../../apps/extensions/text_runtime.py#L722) · [Task 分支](../../apps/api/worker.py#L71) · [权限对账](../../apps/api/agent_sessions.py#L419)
4. **新领域 Bot 即使获项目授权，仍无法通过固定服务校验。** Studio 以种子 UUID 判断能否发布固定业务服务，Chat 用 slug 选择分支并查询 `pilot_reports`。领域 API 的 `pilot.check` 也从预置 slug 推导执行主体。复制一个排查 Bot 或创建另一个已授权 SDK QA Bot，无法仅靠配置获得同样的确定性能力。以实际 Bot/项目/Capability Version 绑定取代种子识别。清单 P02、C01、X01–X03。 [发布校验](../../apps/api/bot_studio.py#L468) · [Chat 路由](../../apps/api/core.py#L95) · [业务鉴权](../../apps/extensions/pilot.py#L23)
5. **业务示例已进入安装、Automation、Growth、Sharing 和正式本地页面。** 核心迁移创建指定项目、Bot 和 ACL，扩展默认挂载。报表/文档目标和 SDK QA 评估在 SQL、Worker 和 UI 各有固定表述。正式总览以 Dolphin 为审批及知识查询范围。应把领域逻辑及表单归入扩展，示例种子改为按需安装。现有四名成员和已保存业务证据均按原 ID 可读。清单 X04–X08、M01、M03、M06–M08、F07–F10。 [核心引导](../../apps/api/db.py#L142) · [扩展装配](../../apps/extensions/router.py) · [组织总览](../../apps/web/src/Local.tsx#L49)
6. **现有通用验证无法单独证明无试点、非 DSH 的运行。** 核心集成测试以试点项目或 SDK QA 为默认输入，Studio 和 Chat 的浏览器 fixtures 模拟 DSH。原生回执、历史迁移与 BWC 专项能保护已验收行为。补充中立空库与两类受控 Adapter 的回归，令现有路径和新边界都有可复现证据。清单 E01–E07、D01–D04。 [核心测试入口](../../apps/api/tests/test_core.py#L15) · [隔离库 fixtures](../../tests/conftest.py#L16)

## 四类归属核对

|类型|沿用或拆出的职责|
|---|---|
|A 通用组织能力|Bot Identity 和 Profile 内容、Role/Norms、Project/ACL、Chat/Thread、Request/Task/Run、执行账本、Policy/Approval、版本化 Workspace、记忆/知识/Skill、Artifact/Evidence、Outbox 与审计。|
|B Agent Adapter|DSH 私有 socket、bridge RPC、原生模型/权限、原生 Workspace 或 Session 映射、实际 cwd/`AGENTS.md`、局部文件句柄、原生回执与状态解释。其他 Adapter 按实例声明自己的能力。|
|C Domain Capability|Dolphin 的报表分类和调查流程、SDK 问答/缺口、试点变更与发布试演、文档摘录。把领域数据和语义留在对应扩展，按授权复用通用能力。|
|D 示例数据|首批四个 Bot、Dolphin/SDK 项目和示例 Profile 走可选 Demo Pack。浏览器 DEMO 继续作为独立的合成样例。既有库的试点数据按原身份和授权保留。|

## 建议模块结构

沿用 FastAPI、同一 PostgreSQL、现有 Worker 和 Web。先从已有模块中提取实际重复或反向依赖，目录名为建议，按相应阶段落地。

```text
apps/api/
  core.py, bot_studio.py, chat_delivery.py, worker.py, gates.py
  agent_sessions.py, workspace_domain.py, managed_workspaces.py, workspace_gateway.py
  agent_runtime/       执行契约、实例目录、绑定选择、执行计划
  adapters/dsh/       Desktop 传输、设置、原生目录与会话、附件及指令投影
  adapters/           按需接入历史 Local Text 的兼容与 DEMO 测试执行器
apps/extensions/
  router.py          显式启用扩展与兼容路由
  dolphin/           报表、调查、证据与试点研发治理
  sdk_support/       QA、确认记录和知识缺口
  document_excerpt/  第二领域的已实现能力
  assets.py, automation.py, growth.py, sharing.py
apps/web/src/
  现有 Chat、Studio、Task 与 Workspace 页面
  adapters/dsh/      实例设置、原生权限、原生诊断与 bundle 管理
  extensions/        对应领域表单、能力页和历史兼容入口
scripts/             开发引导、显式示例安装，保留业务采集及回放入口
tests/               组织契约、Adapter 专项、领域与示例集成
```

Core 通过执行契约依赖运行目录。组合入口装配 DSH Adapter 与各领域模块。扩展通过授权的业务接口依赖组织服务。已有 `agent_sessions`、Workspace、Task 输出、ACL 和 SSE 路径优先复用。 [实体和关系](AGENT_DOMAIN_MODEL.md) · [Adapter 契约](AGENT_ADAPTER_CONTRACT.md) · [扩展模型](DOMAIN_EXTENSION_MODEL.md)

## 冻结的实施路线

|阶段|实施边界|
|---|---|
|[A1](../implementation/A1_RUNTIME_REGISTRY.md)|A1.1 Provider、Agent Type、Runtime Instance 与 Registry，A1.2 Binding 容器及版本，A1.3 Adapter 契约与最小集成验收|
|[A2](../implementation/PLAN.md#a2-sessionchat-与-task-执行解耦)|Session、Chat、Task 执行解耦|
|[A3](../implementation/PLAN.md#a3-profile-与-adapter-原生配置分离)|Profile 与 Adapter 原生配置分离|
|[A4](../implementation/PLAN.md#a4-domain-capability-插件化)|Domain Capability 插件化|
|[A5](../implementation/PLAN.md#a5-空白安装可选-demo-pack-与通用-ui)|空白安装、可选 Demo Pack、通用 UI|
|[A6](../implementation/PLAN.md#a6-codex-作为第二种真实-agent)|接入 Codex 作为第二种真实 Agent|

实施期先扩展兼容读取和历史映射，再切换新工作流写入。回退恢复兼容读取及新工作默认选择。已提交的运行事实、待核验请求和历史回执沿原路径保留和核验。阶段前置、定向验证和风险处理见详细路线。 [A1～A6 路线](../implementation/PLAN.md#a1a6-正式实施路线) · [需求追踪](../implementation/TRACEABILITY.md#a0-架构决策与验收追踪) · [既有恢复证据](../../reports/bot-chat-stability/acceptance.md)

## 核验范围与证据

- **代码、数据库结构、前端、测试与文档。** 基线 504 个已跟踪文件，扫描了其中 373 个文本文件，包括 69 个测试目录文本和 45 个 SQL 文件。对重点模块逐段读源码并沿入口、SQL、Worker、浏览器 DTO、测试断言和迁移定位，逐组核对 V2、V1、实施契约、发现记录和验收文档。扫描统计表示覆盖面，具体结论以清单所列的连接路径和符号为准。131 张二进制截图按对应历史报告索引。
- **DEMO。** 源码核对独立、本地只读的 Demo Chat 历史及模拟数据入口。历史演示截图可从既有验收访问。 [DEMO 聊天实现](../../apps/web/src/DemoChatHistory.tsx) · [既有验收](../../reports/foundation-cleanup/acceptance.md#c2--chat)
- **真实本地资产。** 发现私有 PostgreSQL 17 集群标记。默认 socket `pg_isready` 无响应，本轮数据库的最新迁移、现有 Bot 数据和文件指纹采用此前验收记录作对照，当前内容待服务启动后复核。此前验收记录迁移 101、68 份发布版本和 24 份草稿。 [C6 与最终复核证据](../../reports/foundation-cleanup/acceptance.md#最终复核--必需上下文)
- **实时服务。** 审计时 Web `5173`、API `8875` 均无监听且 HTTP 无响应，默认 DSH bridge socket 未出现。设计收敛时复核，Web/API 仍无监听，私有 PostgreSQL 无响应，默认 DSH socket 未发现。A0 保留静态审计范围，测试和实机验收按正式路线执行。 [桌面与 CLI 实证](../../reports/milestone-BWC-0.md) · [BWC-6 联合验收](../../reports/milestone-BWC-6.md)
- **设计验收。** 本轮核对决策、路线、需求追踪和 68 项耦合之间的引用。逐轮 Adapter 测试与空白数据库验收已定义，代码和执行证据等待对应实施阶段。 [逐轮 Adapter 验收](../implementation/PLAN.md#逐轮-adapter-验收) · [空白数据库验收](../implementation/PLAN.md#空白数据库验收)
- **A1 开工审查。** 已核对本地及远端分支、`9b27e75..f87269d` 差异和现有迁移与接口。实际服务探测仍显示 Web/API 未监听、私有 PostgreSQL 无响应、默认 DSH socket 未出现。本轮为文档核验。定向测试、开发库迁移及 DSH 实机检查属于后续 A1。 [A1 定向验收](../implementation/A1_RUNTIME_REGISTRY.md#定向验证清单)

本阶段交付 [领域模型](AGENT_DOMAIN_MODEL.md)、[Adapter 契约](AGENT_ADAPTER_CONTRACT.md)、[业务扩展模型](DOMAIN_EXTENSION_MODEL.md) 与 [逐项耦合清单](COUPLING_INVENTORY.md)。后续实施以 Owner 的阶段指示为准。
