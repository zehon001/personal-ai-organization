# PAO A3～A6 最终实施路线图

2026-12-05，Asia/Shanghai。Owner 已授权实施，并澄清 A4 的成员、组织资产和可选扩展边界。A3～A6 的实施和验收状态以阶段报告为准。

## 审计基线

通过 `git ls-remote --exit-code origin refs/heads/main` 核对远端，远端 `main`、本地 `main` 和 `origin/main` 均为 `1653f106f117f8b89bacd014b3cb799b45146c82`。A2.6 联合验收提交 `b1bc9bc` 及 Task 风险收尾均已进入 `main`。`STATUS` 中的待合并描述记录的是当时的验收出口。审计以 V2 只读规格为产品基线，以此 SHA 的源码和迁移为实现基线。 [实施状态](STATUS.md) · [实施契约](CONTRACTS.md) · [V2 规格](../../Personal_AI_Organization_V2_Spec/README.md)

|已交付的基础|本轮核对结果|
|---|---|
|A1 Runtime Registry、Binding、Adapter Contract|迁移 103 以静态登记约束实例，104 提供不可变 Binding Version 和默认／备用选择。Binding Version 仍声明配置来源并引用源 Profile。这是 A3 要切换的所有权。 [Registry 验收](../../reports/agent-agnostic/A1.1-acceptance.md) · [Binding 验收](../../reports/agent-agnostic/A1.2-acceptance.md) · [Adapter 验收](../../reports/agent-agnostic/A1.3-acceptance.md)|
|A2 正式 Agent 执行|Chat、Thread 和 Agent Task 经 `AgentExecutionService`、Session Registry、Invocation Ledger 和 Worker 派发。105 已移除 `bot_runtime_bindings`、`chat_recipient_sessions` 和 Conversation 的旧 DSH 列。106 固定 Task 的显式 Binding。107 约束事件归属和去重。 [105 收尾 SQL](../../apps/api/105_pao_execution_finalize.sql) · [106](../../apps/api/106_task_runtime_binding.sql) · [107](../../apps/api/107_runtime_event_identity.sql) · [执行服务](../../apps/api/agent_execution.py#L138)|
|A2 验收边界|13 项联合验收覆盖真实 DSH、受控逐轮、权限和原请求恢复。正式 Task Worker 只执行 R0。已绑定审批的 R0 要求有效审批和执行窗口，R1 及以上在创建 Run 前阻塞。报告记录隔离副本从 101 到 107，原开发库当时仍为 101。 [A2.6 联合验收](../../reports/agent-agnostic/A2.6-acceptance.md)|

本轮检查了默认 API 和 Web 端口，均无监听。运行证据取自已合入的验收报告，本轮完成 Git、源码、迁移、契约及文档核对。应用代码、开发数据库和外部服务未改动，未运行测试。

## PAO 最终产品目标

PAO 是 Owner 治理的长期数字组织。Owner 通过中文控制台以聊天表达目标，在项目授权范围内将工作交给具备稳定身份、职责、记忆、知识采用和成长档案的 Bot。组织管理 Request、Task、Workspace、审批、交付及可追溯证据。更换运行器时，同一 Bot 继续使用获授权的组织资产。Dolphin 报表、问题调查、跨项目 SDK 客服及文档摘录验证这套边界。总助手通过通用的项目进度及获授权的扩展能力协作。 [V2 产品愿景](../../Personal_AI_Organization_V2_Spec/01_product/01_vision_scope.md)

开发阶段优先确定唯一的目标模型。用受控迁移保留组织事实，切换时同时下线旧写入、旧读取投影和旧派发入口。已验收的组织状态机、权限和证据语义继续作为回归约束。外部发送、写入、发布和推送须有独立授权。历史材料仅存入受控本机库和备份。

## 最终架构

```mermaid
flowchart TB
    Owner[Owner 和中文控制台] --> API[FastAPI 通用组织 API]
    API --> Core[PAO Core<br/>Bot、Project ACL、Chat、Task、Approval]
    Core --> Context[Context Builder<br/>角色卡、行为规范、获准的 Memory 和 Knowledge]
    Core --> Worker[独立 Worker 和任务状态机]
    Worker --> Gate[可信主体、范围、风险、预算与审批]
    Gate --> Agent[AgentExecutionService<br/>Session Registry、Invocation Ledger、Runtime Events]
    Gate --> Caps[Capability 服务<br/>Binding、Invocation、Evidence]
    Agent --> Registry[A1 Runtime Registry]
    Registry --> DSH[DSH Adapter]
    Registry --> Codex[Codex Adapter]
    Caps --> Catalog[静态 Capability Registry]
    Catalog --> Services[通用业务服务和可选外部集成]
    Core --> Assets[普通 Bot 采用共享 Skill，获得 Tool 和 Capability 授权]
    Assets --> Caps
    Owner --> Pack[显式安装 Demo Pack]
    Pack --> API
    Context --> Profile[PAO Profile Version]
    Registry --> Binding[Agent Binding Version]
    Agent -->|固定两版| Profile
    Agent -->|固定两版| Binding
    Agent --> Files[Workspace Gateway、Artifact、Evidence]
    Caps --> Files
    Core --> Store[(PostgreSQL 和 Outbox)]
    Profile --> Store
    Binding --> Store
    Agent --> Store
    Caps --> Store
    Files --> Store
```

API、Worker 和 Web 在各自的装配入口登记 Adapter、Capability 和本地 UI 组件。Core 的依赖止于中立契约。扩展依赖 PAO 的授权、交付和证据服务。PostgreSQL 保存组织、版本、调用和审计事实。Adapter 验证并应用原生限制，通过已授权的 Workspace 视图执行，只报告运行事实。项目、工具和数据权限由 PAO 决定。 [V2 架构](../../Personal_AI_Organization_V2_Spec/02_architecture/01_system_architecture.md)

阶段顺序为 A2 已合并 → A3 配置切换 → A4 能力接管 → A5 空白安装与数据导入 → A6 双真实 Agent。一个阶段完成定向回归、真实或受控证据与数据核对后交付下一阶段。各阶段更新 `STATUS`、`TRACEABILITY` 和阶段报告。HTTP 路径统一以 `/api/v1` 开头，接口切换同步更新 OpenAPI 和客户端。界面交付在实际浏览器操作并截图，分别标注纯前端 DEMO、受控执行、真实本地资产和实时服务。 [验证命令](../../README.md#验证与备份) · [决策](DECISIONS.md#a3a6-最终实施决策)

## A3 分离 Profile 与 Agent Binding

### 源码核对

|入口|实际实现与处理方向|
|---|---|
|Profile 创建、草稿、发布、回滚|`BotProfile` 含 `model`、`runtime`、`tools`。`with_dsh_model` 在写入时补 DSH 模型或固定服务配置，发布同时确认原生完全访问、校验路由、处理项目授权并生成 DSH 指令文件。保留组织发布、草稿修订、版本历史、差异及回滚，重写配置校验和副作用归属。 [Schema](../../apps/api/profile_schema.py#L127) · [草稿保存](../../apps/api/bot_studio.py#L377) · [发布与回滚](../../apps/api/bot_studio.py#L669)|
|Binding 和预检|104 的版本只有 `configuration_source`、`source_profile_version_id` 等配置来源字段。`candidate` 将固定及当前 Profile 传给 `prepare`。DSH 从中取模型、思考强度和权限，并用当前 Profile 解释权限收窄。重写为只从 Binding Version 取得原生配置。 [104](../../apps/api/104_agent_runtime_bindings.sql) · [预检](../../apps/api/runtime_binding_preflight.py#L257) · [DSH Adapter](../../apps/api/dsh_runtime_adapter.py#L146)|
|显式换绑选版|A2 的换绑和上下文重置共用一条 API，`reset_request` 对两者均选择当前发布 Profile。A3 按已有请求的 `binding_id` 区分选版语义，先验收通用行为，A6 直接复用。 [选版实现](../../apps/api/chat_delivery.py#L269) · [重置请求](../../apps/api/chat_delivery.py#L311) · [A2.2 验收](../../reports/agent-agnostic/A2.2-acceptance.md)|
|角色卡、行为规范、指令|保留卡片列表、生效卡、自由分节、整段文本编辑、共享规范、头像、显示名及稳定 Bot 标识，保留必需上下文。100/101 的 `effective_profile_versions`、`effective_command_receipts` 等历史投影仍有在线调用。指令归档依赖 DSH 根。把 PAO 指令快照与 Adapter 的原生注入拆开。 [Studio 编辑器](../../apps/web/src/ProfileCardsEditor.tsx) · [指令实现](../../apps/api/profile_instructions.py#L23) · [必要上下文复核](../../reports/foundation-cleanup/acceptance.md#最终复核--必需上下文)|
|沙盒和润色|沙盒从 Profile 推算原生路由，固定服务走回滚事务，原生分支由 `sandbox.py` 领取。润色直接创建 DSH Session 并调用 Desktop。保留预览、历史及用户采纳候选的交互，重写成选定版本的隔离预览。 [沙盒入队](../../apps/api/bot_studio.py#L748) · [沙盒 Worker](../../apps/extensions/sandbox.py) · [润色](../../apps/api/profile_polish.py#L37) · [调度](../../scripts/model_service.py#L31)|
|目录、Workspace 与前端|Studio 模型页、`RuntimeBindingPanel`、`Plugins` 和 Workspace 还读不同目录或 DSH 专属端点。`workspace_domain` 的默认根引用 DSH。把目录和原生设置集中到 A1 Registry／Binding，把 PAO 工作区默认根收回组织配置。 [Studio](../../apps/web/src/BotStudio.tsx#L585) · [旧目录](../../apps/api/main.py#L354) · [Workspace 根](../../apps/api/workspace_domain.py#L70)|

### 数据库设计

|记录|最终职责与约束|
|---|---|
|`bots`、`bot_profile_versions`、`profile_drafts`|Bot Identity 含稳定 ID、slug 和生命周期。Profile 内容采用严格 Schema，只有 **Role Card、Behavior Norms、Organization Context、Memory Policy、Organization Permissions** 五组。展示资料随角色卡，语言、指令、会话历史选择、知识／Skill 引用、通知和通用回复策略归入组织上下文或行为规范。组织权限表达上限，实际项目授权仍由 Project ACL 提供。Profile 草稿按修订保存，发布追加不可变版本并更新 `current_profile_version_id`。回滚追加带 `restored_from_id` 的版本。|
|`agent_runtime_bindings`、`agent_runtime_binding_versions`、`bot_agent_runtime_preferences`|复用 A1 身份、所属 Bot／Instance、用途、范围和默认／备用指针。版本唯一原生配置字段为带 `adapter_config_version` 的 `native_configuration`，由登记的 Adapter 校验，包含 **Provider、Model、Thinking Level、Native Permission、Tools、Session Parameters、Adapter Configuration**。原生 Provider 指模型供应配置，Agent Provider 目录仍用于分类。版本不可变，独立追加、发布、回滚并审计生效指针。用预期版本和幂等键防止并发覆盖。端点或凭据由 Instance 的受控连接引用解析，JSON 只保存获准的配置值和引用。|
|`agent_sessions`、`agent_invocations`、预览记录|正常执行前原子固定同一 Bot 的 Profile Version、Binding Version、Instance、有效策略及已解析原生快照。会话继续读取本代快照。后续版本与 ACL 只作当前授权检查。未配置 Agent 时可创建 Conversation，派发须等两版可固定。预览沿用 `profile_sandbox_tests` 的记录和历史，冻结草稿为仅预览的不可变 Profile 快照版本，固定所选已发布 Binding Version。使用隔离的 PAO 预览 Session 和原 Invocation。预览版本与正式发布列表和指针隔离。|

Profile 中的组织工具授权、ACL、文件范围、风险与审批是 PAO 策略。Binding 中的原生权限和工具是 Runtime 请求。有效权限受两边约束，每次领用、原生操作与交付都复核。Instance 无法应用所需隔离时拒绝派发，原生高权限确认也受该约束。修改默认 Binding、模型或发布 Profile 的设置只用于新计划，当前授权收窄立即阻止旧代次继续。显式重置后按现行授权固定新代次。旧代次创建快照和历史权限变更记录可追溯。R0 Task 和预览使用只读边界。

### API、Adapter 和前端

- Profile 保留 `/bots/{id}/profile` 的草稿、校验、发布、版本、差异与回滚入口，统一为新 DTO。Profile 发布可以在无 Agent 时生效，项目授权变更须由 Owner 明确确认并走组织 ACL 服务。回滚旧 Profile 仍受现行 ACL 约束，新增授予须单独确认。拒绝 `model`、原生 `runtime`、原生工具和任意厂商字段。现有业务回复策略一次映射到组织上下文的中立路由策略，由 A4 替换处理器分派。
- A1 `/bots/{id}/agent-runtime-bindings` 管理创建与发布，`POST /bots/{id}/agent-runtime-bindings/{binding_id}/versions/{version_id}/rollback` 以指定版本追加新的生效版，默认／备用继续由 `/bots/{id}/agent-runtime-preferences` 管理。写命令携带预期修订和 `Idempotency-Key`。Registry 提供当前实例的可选设置与带版本的配置 Schema。Owner 的原生高权限确认随 Binding 发布或回滚审计，使用已登记的原生能力和当前组织策略复核。Studio 分设「资料／组织权限」与「运行绑定」，分别展示未保存状态、版本、差异和回滚。
- 保留 `reset-agent-context` 的请求形状。显式指定 `binding_id` 时，换代沿用上一代已固定且仍获授权的 Profile。无上代时使用会话已固定的 Profile。单独重置上下文时可采用当前发布版。换绑前检查原代次可关闭，校验失败保留原版本与映射。
- `AgentRuntimeAdapter` 继续使用 `describe`、`health`、`prepare`、`invoke`、可选原生会话动作和标准事件。A3 为 Binding 新增 Adapter 提供的 `configuration_schema` 和只读 `validate_configuration`。`prepare` 接受确定的 Binding 配置、PAO 有效策略及受权范围，输出 `Preparation`。续用校验读取当前 Binding 的权限上限和当前 PAO 策略。Profile 仅通过 Context Builder 提供固定指令及已授权上下文。DSH 将稳定指令写入受权 cwd 的 `AGENTS.md`，校验历史字节和 SHA-256。逐轮 Adapter 按同一组织快照接收上下文。 [A1 契约](../architecture/AGENT_ADAPTER_CONTRACT.md) · [实际接口](../../apps/api/runtime_contract.py)
- 沙盒和润色通过预览命令固定草稿修订与显式选定的 Binding Version，在预览范围使用同一 Adapter 执行端口和账本。发送前重查项目权限、只读能力、输入和预算。草稿只能进一步收窄授权。未发布 Bot 的预览仅使用提交的文本和组织范围的隔离目录。前端展示所用两版、来源和状态。润色候选由用户采纳后写草稿。固定业务预览在 A4 由 Capability 的只读预览接管。

### 切换与删除

1. 先在开发库隔离副本列出当前、历史、草稿、预览及固定会话的来源。现行默认值取当时生效的配置，固定会话取已经记录的原生快照。104 的来源引用只作为证据。若同一旧 Binding Version 曾通过不同 Profile 取到不同原生请求配置，按可核验配置拆成确定的新版本映射，保留原版本、实际 Session 映射、调用键及审计关联。待发布草稿中的原生修改转换为待 Owner 核准的 Binding 配置，保留编辑内容和来源。无法确认的设置显式待配置。已派发且结果未知的调用沿原 ID 核验。
2. 一次转换 Profile 版本、草稿及可读预览快照，保留 Bot／Profile 版本 ID、编号、修订、来源、旧原文和指令 SHA-256。原文、旧命令签名和回执进入受保护的历史归档。仍在用的正式命令按规范化回执继续幂等。退役格式的回执仅供核验，切换后客户端发送新 DTO。
3. 同批替换所有读写者，删除 `with_dsh_model`、`configuration_source`、`source_profile_version_id`、旧 Profile／回执执行投影、旧签名序列化和直接 DSH 预览／润色派发。收敛 `/providers`、`/models`、`/runtime-adapters`、`/runtime/adapters`、`/runtime/dsh/*`、`/plugins/dsh-agent` 的旧配置和目录面。DSH 真实原生诊断和插件操作归对应 Adapter 的管理入口。现有组织工作区绑定及原生 cwd 以已登记路径保留，新根由 PAO 配置。运行路径只读规范化 Profile 和 A1 Binding Version。

### 验收与完成条件

在迁移副本验证固定的历史字节和回执、失败回退、重复迁移、并发草稿与版本发布、两套配置各自修改／回滚、撤权、无 Agent 发布、预览隔离、已派发原请求保护。新 Schema 和 OpenAPI 拒绝厂商字段。以现有受控逐轮 Adapter 验证增加原生设置只改 Adapter Schema。有较新的发布 Profile 时，分别核验显式换绑仍固定原 Profile、单独重置可取新版。真实 DSH 经 Chrome 操作角色卡、生效卡、规范、草稿预览、润色候选、Binding 发布与回滚，验证新会话生效、已有 Chat/Thread 仍用固定版本、权限降级阻断、附件和 R0 Task 回归。关闭全部可选上下文后核验必需指令。

完成条件是两套版本和审计可独立操作，Session 只按固定两版执行，旧 Profile 兼容 DTO／配置来源已从 API、Worker 和 Web 删除，迁移和实机证据齐备。A3 范围之外包括领域 handler 迁移、通用空白安装产品化与 Codex 接入。

## A4 领域能力扩展

### 成员、资产和执行契约

|概念|归属和职责|
|---|---|
|Bot|拥有稳定身份、Profile、Conversation、Memory、Knowledge、Workspace、Agent Binding 和工作职责的普通数字成员。Dolphin 报表、Dolphin 问题调查和 SDK 客服 QA 均按普通成员设置和验收。|
|Skill|组织内可学习、采用、迭代和共享的专业方法及知识资产。复用现有资产版本和采用记录。|
|Tool|可由 Bot 在授权范围内调用的具体工具。需要组织执行的工具关联已登记的 Capability 和动作，沿统一调用入口执行。|
|Capability|PAO 管理的版本化执行契约，定义输入、输出、作用域、授权、风险和结果证据。多个 Bot 或项目可获准使用同一契约。|
|Extension|提供可选集成、具体 Tool 或 Capability 实现的静态模块。以外部集成或可复用业务服务为拆分依据。|

普通 Bot 的专业职责由 Profile、采用的 Skill 和当前授权表达。共享 Skill 或 Capability 时，Bot 各自持有身份、记忆、工作区和项目权限。金融、厨艺、文档及生活类 Bot 走相同创建与配置流程。通用 Agent 和组织能力即可支撑没有专用集成的成员。 [业务扩展模型](../architecture/DOMAIN_EXTENSION_MODEL.md) · [Owner 决策](DECISIONS.md#adr-a4-01--capability-与通用审批边界)

### 源码核对

|位置|当前耦合|
|---|---|
|`core.py`、`chat_delivery.py`、`bot_studio.py`|按四个 Bot slug、关键词及 Profile `response_mode` 调试点服务。Studio 发布校验以固定 Bot ID 决定可用回复模式。Core 直接查 `pilot_reports`，取消／核验 Task 按 `builtin.document_excerpt` 和 `builtin.report_snapshot` 分支。 [聊天分流](../../apps/api/core.py#L62) · [任务动作](../../apps/api/core.py#L396) · [聊天投递](../../apps/api/chat_delivery.py#L550) · [Studio 校验](../../apps/api/bot_studio.py#L440)|
|`main.py`、`worker.py`、`gates.py`|启动无条件迁移并挂载扩展，运行 090/092 试点改写。Worker 按域动作调用 `automation`，保留 `demo_receipt` 默认执行。Gate 直接读 `change_proposals` 并调用 Dolphin 治理摘要函数。 [启动](../../apps/api/main.py#L64) · [Worker](../../apps/api/worker.py#L133) · [Task Gate](../../apps/api/gates.py#L27)|
|`apps/extensions`|`pilot.check` 将固定 slug 转成 `uuid5(OWNER, slug)`。`pilot.import_report` 和 `assistant` 使用固定项目。`automation`、`growth`、`sharing` 固定文档和报表目标、评估 Bot 或证据来源。现有 Router 无条件装配。 [试点检查](../../apps/extensions/pilot.py#L23) · [总助手](../../apps/extensions/assistant.py) · [自动化](../../apps/extensions/automation.py#L477) · [评估](../../apps/extensions/growth.py#L142) · [共享](../../apps/extensions/sharing.py#L190) · [Router](../../apps/extensions/router.py#L17)|
|Web|本地总览、审批、知识进化、自动化和评估使用写死的 `dolphin`、`documents`、Bot slug 以及 `/pilot/*`。保留通用布局和受权资源选择、迁出专属表单与详情。 [总览](../../apps/web/src/Local.tsx#L68) · [专属表单](../../apps/web/src/Modules.tsx#L80) · [自动化与评估](../../apps/web/src/GrowthAutomation.tsx#L85) · [知识页](../../apps/web/src/Assets.tsx#L1587)|

### 数据库设计

|记录|最终职责与约束|
|---|---|
|静态注册、扩展启用|Registry 按 `(capability_id, version)` 注册组织服务或可选扩展的实现、动作、适用范围、输入输出、风险、证据类型和可选 UI key，关联可调用该动作的 Tool。可同步最小关系登记以建立 FK 和历史引用，只有当前代码注册项能执行。Owner 的 `domain_extension_states` 保存可选扩展启用状态和修订，缺省停用。启停及审计同事务。|
|Skill 版本与采用|沿用组织资产、不可变版本和采用记录，按真实 Bot、Skill Version、当前项目 ACL 与有效采用范围提供上下文。多个 Bot 可各自采用同一版本。Profile 引用表达配置意图，当前授权可撤销。|
|`capability_bindings`|保存 Owner、实际 Bot、Capability ID／Version、项目或显式组织范围、允许动作与授予／撤权证据。同一 Bot、能力和范围最多一条有效授权。换版写新授权，历史仍可查。Profile 的能力引用只表达使用意图，实际执行取当前 Binding 和 Project ACL 的交集。|
|`capability_invocations`、业务归属及证据|按调用 ID、attempt 和幂等键记录可信主体、授权范围、固定能力和 Binding、输入摘要、状态、确认回执与 Evidence／Artifact 引用。Chat 投递、Task Run 或 Owner 操作均关联实际 Invocation。Capability 使用自己的调用明细和同一组织状态机、Outbox、审批与证据服务，确定性执行无需 Agent Session。每次交付只归属一种执行目标。Agent 仍使用 A2 账本。|
|`approvals`、`task_requirements` 和领域记录|将审批票据收归通用组织服务，保存范围、主体、动作、资源及版本、参数摘要、风险、决策、执行窗口和有效期。`task_requirements.approval_id` 引用通用票据，Task Gate 校验这些约束。领域提案、执行验证、回滚与发布各自关联原票据和 Evidence，保留原 ID 和历史事实。报表、Finding、日志证据、QA 确认与缺口、文档及专属业务记录由各扩展管理。|

### Capability、API 与授权

- `CapabilityHandler.execute(context, input) -> CapabilityResult` 使用注册版本的输入／输出 Schema。`context` 由 PAO 注入 Owner／Actor、实际 Bot、范围、动作、Capability 与 Binding 标识、Invocation ID／attempt 和已核验的审批、预算。脱敏结果含状态、文本或结构化值、来源及经验证的 Evidence／Artifact 引用。已入队的调用固定版本和输入，复核授权后再执行。`dry_run` 仅在登记并验证无副作用时启用。
- 流程统一为解析可信主体 → 检查扩展已启用、Owner／Bot 的当前项目 ACL、动作与 Binding → 验证输入、门槛与预算 → 匹配或派发 → 验证输出与来源 → 事务提交结果和 Outbox。用户字段只表达选择意图。Owner 的管理动作须由注册契约明确允许。代表 Bot 的请求、自动化和评估沿已授权的真实 Bot 执行。委派如有调用，逐次校验双方范围并保留父 Invocation。领域服务使用带作用域的查询和写入服务，查找、计数、缺口写入与回执回读均在 ACL 之后。
- Tool Grant 将具体工具及允许动作授予实际 Bot。通过 Tool 调用组织能力时，同时核验 Tool Grant、Capability Binding、Profile 权限上限和当前 Project ACL。Skill 采用和工具描述仅为 Agent 提供采用内容与可选择的动作，运行时输入不能授予权限。
- Chat 在授权候选上运行无副作用匹配器，可显式选择能力。缺项目或有多个候选时返回 `needs_input` 并展示已授权选项。结果状态使用 `handled`、`needs_input`、`not_applicable`、`blocked`、`failed`，可能已受理却缺回执时保留原调用 `unknown_outcome`。仅在 `not_applicable` 且通用路由允许时考虑 Agent。已经匹配的业务拒绝、失败、未命中或未知结果保持原语义。
- `GET /domain-extensions` 列出扩展，`PUT /domain-extensions/{id}/enabled` 由 Owner 启停。`GET /capabilities` 提供可见目录和 UI 元数据，`/bots/{bot_id}/capability-bindings` 管理授予与撤权，`/capability-invocations` 承接显式调用与详情。`/approvals` 提供通用票据，取代旧试点提案 DTO。沿用正式 Conversation、Task、Worker、SSE 和 Gateway，Task 目标可为 Agent 或 Capability。专属资源读写位于 `/extensions/{extension_id}/…`，专属 UI 的动作走同一授权和调用服务。扩展停用阻止新执行，已有证据和来源在当前 ACL 下继续回读。
- `task.execute` 在创建、领取和恢复时都要与实际成员、风险、项目、目标和已固定来源版本吻合。总览显示实际项目与动作，审批卡在决策前展示受批成员及脱敏参数。Hybrid 成员的普通文字沿 Agent 路由，只有选择项目问答或使用其显式指令才触发问答检索。 [任务与审批契约](CONTRACTS.md#任务与恢复)

### 迁移与前端

|可复用服务|功能与保留事实|
|---|---|
|Dolphin 数据接入与报表服务|登记 `dolphin.reports.latest` 和 `dolphin.reports.snapshot`，与同一数据来源下的采集／导入工具一并管理。处理应用、平台、来源时间窗、分类、计数一致性和来源摘要。按项目和来源去重，保留原报告 ID 与模式。有数据授权的不同 Bot 可共享报表能力，回复标明来源。|
|报表调查与日志取证|登记可供不同成员使用的报表调查操作，例如 `dolphin.investigations.from_report`，通过带作用域的 Evidence 引用消费报表。保留报表、Finding、原日志定位、根因判断、修复决策、审批、执行窗口、验证、回滚和独立发布的逐项证据。证据不足保持未知。可复用的 Dolphin 日志解析随数据接入装配，通用审批服务负责授权。|
|项目问答与知识缺口|为有权限的任意成员登记查询、Owner 确认和修订动作。使用实际授权项目、平台、SDK 版本、有效期与来源，项目范围不明确时先澄清。未命中按项目、规范化问题、平台和版本去重登记知识缺口。保留确认历史与证据。|
|文档摘录|共享的 `document.excerpt` 能力和文档存取使用实际项目授权。固定文档版本、输入和摘要，生成可核验的 Artifact。保留事件触发、预算、全局停止和历史运行，数据表按项目 ACL 判定范围。|
|总助手、自动化、评估和共享|总助手用通用项目进度能力，通过显式绑定取得获准的领域能力。通用调度从登记读取事件、目标及参数 Schema，评估读取已登记评估器，共享检查产物范围、输出契约及证据。迁移保留事件身份、消费游标、预算、规则归属、评估结果和采用关联。|

Web 由构建时 UI 注册表解析服务端已授权的 `ui_key`。报表及调查、QA 确认、文档、变更与发布表单留在扩展页。全局总览、Chat、Task、审批、知识和活动只消费通用资源、能力状态、来源和证据。按实际 ACL 选择项目与 Bot，通用历史详情展示已保存的来源及当前可访问的扩展入口。

在 A3 已验收的隔离副本上，沿同一 Bot ID 保留成员、Profile、职责及各自组织资产。把原有授权和使用记录映射到实际 Owner／Bot／项目、采用的 Skill、Tool 和能力版本，由 Owner 核对启用和授权清单。迁移历史 Task／Run、事件、证据和审批关联，保留原状态、原 ID、来源与摘要，无法证明授权或执行结果的条目保留相应待核验状态。Core 读取通用证据引用。`main.py` 和 Worker 装配静态清单，旧种子和 090/092 业务迁移移出正常启动，供一次性历史导入使用。

切换后删除 `core.chat_reply`、`organization_service_request`、固定 `builtin.*` 派发／核验分支、按种子 UUID 的 `pilot.check` 和业务 SQL、`/pilot/*` 及旧专属变更／发布入口。用通用审批与扩展资源路由接管实际调用方。删除正式链路中的 `demo_receipt` 和旧本机文本派发。它们的消息、交付及用量作为历史来源保留。`text_runtime.py` 内为 A2 服务的上下文构造、领取和结果投影迁回通用 Chat/Worker。Capability 和 Agent 各经其登记的执行端口。同一工作无旧路由可再次派发。

### 验收与完成条件

在 PostgreSQL 隔离环境和 Chrome 中创建普通 Bot、发布 Profile、绑定 Skill、授予 Tool／Capability。使用现有 Dolphin 和 SDK QA Bot 与新成员共享 Skill 或 Capability，逐个核对身份、记忆、工作区及权限。验证撤销某成员的采用或授权后，其他成员的授权持续生效。增加专业 Bot 时只操作组织配置，验证无须更改 Core 或登记专属 Extension。

验证注册版本冻结、重放、能力停用、伪造主体、越权审批及跨项目拒绝。断言权限拒绝发生在检索和写入前，未匹配才按配置尝试 Agent。用受控脱敏档案和 Chrome 分别核验报表窗口、调查与审批证据链、SDK 问答和缺口去重、文档事件与摘录 Artifact。获准的实时只读采集单列证据。移除可选登记后验证普通 Bot、通用 Chat／Task 及项目授权继续可用。阶段报告逐项列出原设计修正及对应证据。

完成条件是 Core 源码、Task Gate、Worker 和通用 UI 通过授权与登记契约执行，旧路由已移除，普通 Bot 的创建和专业化只依赖组织配置。A4 范围之外包括扩展市场、远程动态加载、通用 Agent 自行安装工具、未上线的上游调查编排及真实生产执行或发布。

## A5 空白安装与 Demo Pack

### 源码核对

`db.seed_core()` 在初始化时创建 Dolphin、SDK 沙盒、四名 Bot、Profile 及项目授权。`automation.sql` 又创建 `documents` 和总助手的授予。旧 084、086、090/092、102 等包含 DSH、试点和历史转换假设。当前 `/projects` 提供列表，项目创建缺少公开入口。Bot 项目授予跟随 Profile 发布，Task DTO 默认 DEMO 回执。有些本地页面把试点项目当默认值。空白安装要求替换启动基线和这些默认行为。 [种子](../../apps/api/db.py#L142) · [文档种子](../../apps/extensions/automation.sql) · [迁移装配](../../apps/api/main.py#L64) · [项目入口](../../apps/api/main.py#L485) · [Task DTO](../../apps/api/models.py#L337)

### 数据库设计与数据保留

- **单一开发基线。** 用 A3/A4 已验收的目标结构重整开发迁移基线。空 PostgreSQL 只装 Core schema、Owner、PAO 组织基础、必要的默认策略和元数据。启动后 Project、Bot、Profile、业务、Workspace、运行实例、能力授权及 Pack 安装均为空。静态目录可以列出可配置类型。启用扩展和配置 Runtime Instance 都是显式命令。采用最终约束的扩展 schema 在对应启用／导入时应用，重启不启用扩展、不执行旧种子。
- **通用组织数据。** `projects` 使用新建时生成的稳定 ID，现有文本 ID 原样保留。显示标题独立，领域能力由绑定决定。沿用 Owner 项目授权、时效性 Bot Membership、Profile、Conversation、Task 和 Workspace 的外键及审计。项目创建原子登记 Owner 的项目访问。Bot ACL 按作用域显式授予或撤销，当前 ACL 与 Profile 权限上限同时生效。
- **Pack 安装。** `demo_pack_installations` 记录 Owner、Pack ID／Version、状态和修订，条目关系用稳定条目键关联已创建资源，操作使用幂等回执及 Outbox 审计。首个本机 Pack 装配四名示例 Bot、项目、组织 Profile 与合成样例。安装前预览范围与冲突。重放回读原回执，升级补齐经确认的新增条目，不覆盖 Owner 编辑。停用、恢复和卸载只管理 Pack 自己的安装／调度关系。由 Owner 另行确认扩展启用、Bot ACL、Capability Binding 和 Agent Instance。卸载和重装保留原资源、归属、历史和 Pack 来源。
- **存量导入。** A3/A4 对各自边界做一次性结构与数据切换。A5 为经盘点的快照提供显式离线导入，把验收报告中的 101、已合并的 107 及已完成 A3/A4 转换的快照归入同一最终结构。固定来源版本与校验和。有实测数据需要保留时，使用隔离副本核对后才切换连接。旧迁移源码和已应用账本归档供还原证据，正常启动只运行新基线及其后续结构迁移。

|必须保留|回读和核验方式|
|---|---|
|Owner、组织、项目、Bot Identity、Profile 版本／草稿及 ACL|原 ID、版本及有效授权关系一致。规范化内容对账保留字段、原文摘要、迁移映射及撤权历史。|
|Conversation、Thread、Message、附件、Request、Task、Run、Session 与 Invocation|保留引用、时间与顺序、原生 Instance／Session／原请求键／attempt、派发与核验状态。已投递事件沿原 Outbox cursor 可追溯。保留原始回复及实际来源。|
|Memory、Knowledge、Experience、Skill、采用、反馈、自动化与评估|保留版本内容、作用域、来源、决策、失效状态、计划关联与 Owner 修改，保持历史权限。|
|Workspace、Artifact、Evidence、报表／调查／QA／文档和治理事实|同时备份库与已登记 Workspace 及资产文件。保留路径或明确迁移映射、版本、哈希和访问权限。保持报表、Finding、日志、修复、执行、回滚及独立发布的关联。备份和导入日志不纳入 Git。|

切换前暂停领取与旧写入，保全库和文件的一致快照。优先排空进行中的调用，记录未完成条目。能验证尚未派发的工作保留身份、计划与队列状态，经现行策略决定是否可继续。待结算的已派发或无法确定的调用保留原身份及回执定位，只通过原受权 Adapter／Capability 的只读核验结算。无法映射或核验时继续待核验，禁止重新派发、换绑和伪造成功。核对表级计数、保留字段指纹、ID、关系、文件 SHA-256、Outbox 游标和作用域后才开放目标库写入。开放前可恢复原连接。开放后出现差异时先冻结目标库和新调用，保留新增事实并向前修复。每个时刻只有一套服务可写。

### API、工具与控制台

- 新增通用 `POST /projects`、`PUT /projects/{project_id}/members/{bot_id}` 的 ACL 授予／撤销，以及 `POST /agent-runtime/instances` 的本机实例登记和实例启停命令。继续使用 Bot 创建、Profile 发布、Conversation、Request／Task、Workspace、Binding 和审批服务。新项目、授权、成员和运行器均从 API 读回真实标识。缺 Binding 可保存任务和聊天，界面提示待配置，Worker 在创建 Run 前阻止派发。
- 扩展在 Owner 执行启用后才能使用，Pack 通过 `/demo-packs` 的目录、预览和生命周期命令显式安装。Pack 调用相同组织命令。启动路径删除 `SEED`、固定项目／Bot 补建、默认 Demo 回执和从旧 Profile 引导运行器的逻辑。浏览器 DEMO 是独立、只读的合成展示，可保留独立入口。
- 总览、Studio、Chat、Task、Workspace、审批、知识和自动化使用已授权的响应数据。空白页提供创建项目／Bot、授予 ACL、发布资料、建立对话与 Workspace、添加运行器或启用扩展等实际操作。选择器只给当前可用选项，归档对象使用历史详情。无数据、无绑定、被撤权、扩展停用和运行器断连有各自明确状态。

### 验收与完成条件

验收三套彼此独立的隔离环境。第一套从空数据库和空目录启动，移除 Demo 数据和业务扩展的启用配置，连续启动两次核对初始状态。在 Chrome 用任意命名创建 Project、Bot、Profile、ACL、Chat、Task、Workspace，再显式登记受控逐轮实例，走真实 API／Worker 交付 Artifact。第二套独立验收 Pack 的预览、启用、安装与重放、Owner 修改、升级、停用、恢复及卸载，并截图。第三套以受控开发备份验收离线导入，核对数据指纹、ACL、文件、原请求和迁移前后的历史引用。

完成条件是空库可完全独立创建与使用组织资源，Pack 和扩展只按显式命令生效，默认启动只有一套最终结构，保留数据由验证过的离线导入承接。A5 范围之外包括生产在线迁移、滚动双写、托管多租户身份、远程 Pack 市场和更多示例领域。

## A6 接入真实 Codex

### 源码核对与接入范围

以 A2 的真实 DSH 和受控逐轮证据为起点。A6 先核验部署平台、CLI 及其生成的 App Server v2 schema。当前实测 CLI 为 `0.173.0-alpha.4.1`。记录初始化、账号模式、Thread、Resume、Interrupt、流式输出、工具及原轮次查询。 [运行目录](../../apps/api/runtime_registry.py) · [App Server 正式协议](https://developers.openai.com/codex/app-server/)

按实机选择受控本机传输。当前 macOS 验收覆盖同用户私有 Unix Socket 上的 WebSocket 和 capability token 认证的 `127.0.0.1` WebSocket。两者使用同一 JSON-RPC v2 客户端，传输选择留在 Codex Adapter 内。固定协议版本、账户引用和原生命名空间，API 与 Worker 经同一 Instance 查找映射。运行目录使用静态 Provider、Type、Adapter 和 Owner 显式登记的 Instance。实机验收使用合成数据及本机已经获准的登录。

### 数据库与 Adapter

- 复用 `runtime_adapter_registrations`、`runtime_instances`、`agent_runtime_bindings` 与 Binding Version。Codex 的模型、思考强度、权限、工具与会话参数以 A3 的版本化 Adapter 配置存储。使用同一 `agent_sessions` 原生映射、`agent_invocations`、`agent_runtime_events`、Task Run、Artifact、Evidence 与 Outbox。A6 无需新增 Core 表、列、工作类型或 Codex Session API。若原生协议使用单独的 turn ID，Adapter 可保留其与原 Instance、PAO Invocation 和 attempt 的受控关联。组织状态和终态只从 A2 账本结算。
- Adapter 实现 A1 的描述、探测、配置校验、准备和调用。其余能力逐项声明。Workspace 使用 PAO 校验的逻辑视图和工作目录。App Server 固定只读关闭网络的沙箱，关闭原生 shell、外部 MCP、插件和审批。Profile、Binding、项目和调用租约允许时，通过动态工具和 Workspace Gateway 读取当前会话中的文本。Task 以受控只读边界执行，文件产物由 PAO 从确认输出经 Gateway 提交并校验 SHA-256。硬费用限额缺少可核验约束时阻止派发。
- 使用 A2 `AgentExecutionService`、Session Registry、Invocation Ledger 和 Runtime Events。派发前写入派发意图，通知和回执归属原调用和 attempt，按稳定键去重。断连或 Worker 重启只核验原调用。仅在有明确未派发证据且符合 A1 规则的全新计划评估备用。轮次已受理却缺少匹配终态时保留 `unknown_outcome`。

|能力|标为支持所需的独立实机证据|
|---|---|
|原生 Session／Resume|两轮用同一真实原生映射，已完成一轮后重启 Worker，继续原上下文。显式恢复核对原 ID、范围和固定配置。无原生会话的形态只使用 PAO 代次及授权历史。|
|Interrupt 与对账|沿 A2 的取消意图和 `active` 回调，验证只请求停止匹配的原生轮次。区分停止请求与确认终态。受理后缺回执按原身份做只读核验。仅对验证成功的能力开放动作，能力不可用时保持实际运行状态。|
|Workspace 与权限|回读隔离目录、有效沙箱与工具限制。主线、Thread、不同 Bot 和 Task Run 目录相互隔离。真实只读 R0 可生成经 PAO 提交的 Artifact。撤权与越界请求被阻止。|
|事件和用量|区分已确认终态、可去重片段及工具事件。只填原调用实际报告且可归属至该轮的计数，缺值显示未知。硬费用限额缺少可验证保障时拒绝相应计划。|

### API、前端与验收

从现有运行目录登记 Codex Instance，在同一个 Bot 下发布 Codex Binding，经已有建聊、发送、Thread、重置／显式换绑、引用到 Task、Task Run 和 Workspace 路径执行。前端根据 Registry 显示适配器、设置 Schema、有效能力及限制，通用 Chat、Task、Session、SSE 和 Artifact API 延用 A1～A5 的契约。普通刷新只读。换绑开始新 PAO 代次，保留原 Bot Identity、获准的固定 Profile、Memory、Knowledge、Artifact 和原消息及审计关系。单独的 Profile 重置可应用最新发布版。

在同一真实本地组织用 Chrome 对 DSH 与 Codex 分别完成多轮 Chat、Thread、独立 Task Worker、经 Gateway 提交与回读 Artifact，并截取来源、版本、运行事件与能力提示。对同一 Bot 做 DSH → Codex → DSH 显式换代，核对两套原生映射、权限、持久资产及原调用归属。实测可恢复的原请求和已确定中断。用受控故障验证回执丢失、重复事件、过期审批、已获批 R1 阻塞、撤权和无能力动作。报告记录实机版本、账户模式、有效沙箱、实际支持与受控故障窗口。验收 PostgreSQL、Worker 和 API 启动均走 A5 基线。

完成条件是两个真实 Agent 通过同一 Core、Chat／Task／Session 契约和 Worker 交付，Codex 专属实现和注册留在 Adapter 边界，能力矩阵与实拍可复核。A6 范围之外包括第三种 Agent、Codex 专属任务类型、跨厂商复制原生线程、额外的集群执行器、未验收的原生工具和生产发布。

## 最终架构依赖审计

|检查|结论与证明条件|
|---|---|
|1. A3 后 Profile 是否完全不依赖 Agent 厂商？|Profile Schema、草稿、发布和回滚在无 Agent 时可用，原生配置来自 Binding Version。两套独立变更与固定快照已验收。 [A3 报告](../../reports/agent-agnostic/A3-acceptance.md)|
|2. A4 后 Core 是否完全不依赖领域业务？|可选服务由静态装配处理，Core、Gate、Worker 和通用 UI 通过 Capability 契约交互。共享版本及普通成员的独立授权与撤销已验收。 [A4 报告](../../reports/agent-agnostic/A4-acceptance.md)|
|3. A5 后空白安装是否完全独立于 Demo？|空库两次启动仅创建组织基础与 Owner。完整业务链由通用 API 和 UI 创建。Pack 与历史导入使用独立库验收。 [A5 报告](../../reports/agent-agnostic/A5-acceptance.md)|
|4. A6 后能否证明同一个 Core 支持 DSH 和 Codex？|同组织、同 Core 和同一 Bot 交替换代已实测。两种 Adapter 的 Chat、Task、Worker 和 Artifact 通过同一入口完成。 [A6 报告](../../reports/agent-agnostic/A6-acceptance.md)|
|5. 第三个 Agent 是否只需 Adapter 和注册配置？|现有契约覆盖的能力通过 Adapter、静态登记、配置 Schema 与 Instance／Binding 接入。定向测试登记额外 Type 和 Instance，A6 保持 Core 和数据库基线。|
|6. 怎样增加新的专业成员或外部集成？|普通成员通过发布 Profile、采用 Skill 和授权 Tool／Capability 即可工作。需要新外部集成或共享业务服务时，再登记实现、契约和适用的 UI。分别验证只配置成员与替换可选登记两条路径。|
|7. 是否还有旧 API、旧数据模型、旧业务路由或双轨执行？|标准在线路径使用最终 Profile、Binding Version、Capability 和统一账本。历史原文与回执由一次性导入和审计保留。浏览器 DEMO 继续独立展示。 [阶段删除与验收追踪](TRACEABILITY.md#a3a6-最终验收追踪)|

## 阶段交付

以远端 `main@cc5d40e68054d8810a62b5f04b1f921795182b92` 为基线，A3、A4、A5 和 A6 各保留独立检查点。阶段报告详细记录定向用例、真实验收、历史指纹和失败修正。 [实施计划](PLAN.md#a1a6-正式实施路线) · [验收追踪](TRACEABILITY.md#a3a6-最终验收追踪)
