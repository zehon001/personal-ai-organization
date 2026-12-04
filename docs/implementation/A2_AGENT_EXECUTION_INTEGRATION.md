# A2 · Agent Execution Integration

2026-12-04，Asia/Shanghai。开工时本地 `main`、`origin/main` 与远端公布的 `main` 均为 `1fcbbb16dad1a4ef3f2a4f9553cd6a770ea39742`。该提交包含 A1.1、A1.2、A1.3 的合并提交 `3c912b8`、`7220744`、`1fcbbb1`。从此 SHA 建立 `codex/a2-0-execution-baseline`。第 1 节记录源码基线，第 2–16 节包含 A2.1 架构整理后的实施规格。 [A2.0 验收](../../reports/agent-agnostic/A2.0-acceptance.md)

A2 将正式 Chat、Task、Agent Session 操作和 Worker 收敛到 `AgentRuntimeAdapter`。DSH Desktop 提供真实执行。受控逐轮 Adapter 通过同一正式入口验证无原生会话的执行。A3 接管原生配置所有权，A4 迁移领域能力，A6 接入第二种真实 Agent。Local Text、DEMO、确定性业务服务继续按实际来源交付。

A2.1 将 Session Registry 与迁移 105 提前到执行服务所在分支，并同时切换两个正式 Agent 入口。后续里程碑在同一账本上补足交互和验收。 [架构整理](../../reports/agent-agnostic/A2.1-architecture-cleanup.md)

设计依据为 [V2 Runtime](../../Personal_AI_Organization_V2_Spec/02_architecture/02_runtime_agent.md)、[V2 可靠性与事件](../../Personal_AI_Organization_V2_Spec/02_architecture/03_events_reliability.md)、[V2 Task 状态机](../../Personal_AI_Organization_V2_Spec/05_workflows/01_task_state_machine.md)、[A0 审计](../architecture/AGENT_AGNOSTIC_AUDIT.md)、[Agent 领域模型](../architecture/AGENT_DOMAIN_MODEL.md)、[Adapter 契约](../architecture/AGENT_ADAPTER_CONTRACT.md)、[业务扩展](../architecture/DOMAIN_EXTENSION_MODEL.md)、[耦合清单](../architecture/COUPLING_INVENTORY.md)、[A1 实施规格](A1_RUNTIME_REGISTRY.md) 与 [兼容契约](CONTRACTS.md)。

## 1. A2.0 执行链路基线与 DSH 耦合

|面|实际代码与持久化|A2 处理|
|---|---|---|
|入口和 Chat 选路|新建 Conversation 经 `core.new_conversation → provision_conversation → agent_sessions.chat_anchor` 探测并建原生会话。首次发布创建默认会话并从后台尝试同一入口。发送经 `chat_delivery.send → recipient/response/invoke`，根据 Profile 和 `chat_registry.inspect_route` 选路。`recipient` 在路由不可用时直接探测桌面并读取原快照，`response` 调用 DSH 附件能力。|收敛创建、首轮、续轮、主线、Thread、提及和重置入口。确定性路由先匹配既有授权业务，Agent 分支再委托执行服务。 [Chat API](../../apps/api/main.py) · [建聊](../../apps/api/core.py) · [选路与投递](../../apps/api/chat_delivery.py)|
|Chat Worker|`chat_delivery.invoke` 写用户消息、占位回复、`chat_invocations`、可选 `agent_invocations` 和 `text_jobs`。独立 `scripts.model_service` 领取兼容模型/DSH 和沙盒。DSH Chat 在 `text_runtime.claim_job/generate_dsh/stop_job` 准备附件、调用 `desktop.invoke/interrupt`、核验或回写。|正式 Agent Chat 由执行服务领用 Agent 账本。Local Text 和沙盒保留各自入口和实际来源。 [入队](../../apps/api/chat_delivery.py) · [Chat 领取](../../apps/extensions/text_runtime.py) · [发送与恢复](../../apps/extensions/text_runtime.py) · [调度](../../scripts/model_service.py)|
|Session 与权限|`agent_sessions` 同时持有 PAO 主键、原生句柄、cwd、原模型与权限。其 `chat_anchor/provision/reconcile/recover/sync_chat_permission/deliver_archive` 直接调用 Desktop 的健康、创建、继续、结果、权限及归档，`native_workspace_id` 参与就绪判断。Conversation 另写 `dsh_*` 投影。组织活动读接口通过 `activity` 直接取 Desktop 健康。|Session Registry 接管 PAO 身份、租约和生命周期。Adapter 承接原生动作与诊断，包括历史会话的核验。通用活动读取 Registry 与账本的实例状态。 [Session 分配](../../apps/api/agent_sessions.py) · [原生权限](../../apps/api/agent_sessions.py) · [原生会话](../../apps/api/agent_sessions.py) · [组织活动](../../apps/api/agent_sessions.py)|
|Task 与 Task Worker|`worker.claim_one` 对 `execution_mode=dsh_agent` 调 `task_agent.plan/register`，固定旧 DSH 配置，`Task Run.id` 也用作当时代次的 PAO Session ID。 `task_agent.acquire_job/finish_one` 准备目录和 Prompt，直接 `desktop.invoke`。取消与人工回执经 `core.apply_action → task_agent.interrupt/reconcile_receipt`。|保留 Request、Task 和 Run 编排，Agent 分支统一走执行服务，去掉核心状态机里的运行器名称判断。 [领取](../../apps/api/worker.py) · [Task Agent](../../apps/api/task_agent.py) · [任务操作](../../apps/api/core.py)|
|两套 Binding|087 的 `bot_runtime_bindings` 汇总 DSH 模型、权限、工作区，一 Bot 最多一条 enabled。102–104 的 `runtime_instances`、`runtime_adapter_registrations`、`agent_runtime_bindings/versions`、`bot_agent_runtime_preferences` 支持版本化多 Binding。A1.3 预检 `select → candidate → prepare` 已中立，正式入口尚未使用。|读取旧绑定回放原快照。新计划统一保存 A1 Binding、版本和实例，按原选择执行或对账。 [087](../../apps/api/087_agent_sessions.sql) · [104](../../apps/api/104_agent_runtime_bindings.sql) · [选择实现](../../apps/api/runtime_binding_preflight.py)|
|Invocation|Chat 有 `chat_invocations` 记录投递与占位回复，`agent_invocations` 记录每次尝试、`idempotency_key`、输入摘要、`dispatched_at`、状态和确定性。Task 的 Agent Invocation 经 Session 关联 Run。`observe("dispatching")` 先写派发账本，恢复按原键查询。DSH 轮次查询窗口为最近 64 条原生消息。|保留两层职责。将快照、领取令牌、派发与回执证据持久化，对账接口依原 Invocation。 [写账本、租约和结算](../../apps/api/agent_sessions.py) · [派发和恢复](../../apps/api/agent_sessions.py) · [DSH 轮次查询](../../apps/api/dsh_agent.py)|
|Outbox 和 Stream|`agent_sessions.event` 更新 Session 顺序后写 `agent_runtime_events` 和 `agent.*` Outbox。业务消息、Task、Evidence 同库写 Outbox。 `db.emit` 用 71304 序列化游标分配。SSE 按 Outbox cursor 和 ACL 读到已提交记录，Task Worker 单独投递到 `activities` 并有退避/死信。|复用账本、同一 Outbox 游标与 SSE。事件语义和作用域按第 8 节扩展。 [写入](../../apps/api/db.py) · [续传](../../apps/api/main.py) · [消费](../../apps/api/worker.py)|
|Workspace 和 Artifact|逻辑 Binding 及代次统一分配 cwd。Task 交付经 `runtime.deliver_output → workspace_artifacts.deliver/commit_output`，以确定性 stage ID、SHA-256、`artifact_sources`、`run_evidence` 留痕。Chat 按已确认回复从 Workspace 保存，可回读原附件。|用 PAO Session/Invocation 实现归属，保留目录、回执、证据与权限。 [目录分配](../../apps/api/managed_workspaces.py) · [交付](../../apps/api/runtime.py) · [产物](../../apps/api/workspace_artifacts.py)|

直接的调用链为 `agent_adapter.desktop.invoke → dsh_agent.native_turn`。桌面端还通过 `dsh_agent` 处理附件能力、受限文件授权、原生 cwd 检查和权限回读。 `main` 的会话读/恢复/中断/归档、`core` 的创建和任务取消同样能到达这些调用。A2 将这些正式执行调用移入 DSH Adapter。另有 DSH 插件设置、Studio 草稿测试、Profile 润色及 DSH 专项诊断入口，继续由对应 Adapter/兼容模块管理，和正式任务队列分开。 [旧 Desktop 端口](../../apps/api/agent_adapter.py) · [桥接提交](../../apps/api/dsh_agent.py) · [草稿沙盒](../../apps/extensions/sandbox.py) · [润色](../../apps/api/profile_polish.py)

### 基线 Chat 时序

```mermaid
sequenceDiagram
    participant U as Chat API
    participant C as Chat Delivery
    participant S as 旧 Session Ledger
    participant D as DSH Desktop
    participant DB as PostgreSQL
    participant W as Chat Worker
    U->>C: 新建 Conversation 或发送 Message
    C->>C: 校验 ACL、接收 Bot、Profile 和业务路由
    alt 建聊或 DSH 消息
        C->>S: chat_anchor 或 for_message
        S->>D: 探测、创建或续接原生 Workspace 和 Session
        S->>DB: 保存 DSH 快照及映射
    end
    C->>DB: 提交消息、占位回复、Invocation、队列和 Outbox
    W->>DB: 领取 text_jobs、取得租约
    W->>S: 核查 cwd、权限、指令和附件
    W->>D: desktop.invoke 经 native_turn 提交原请求
    W->>DB: 提交原生事件、消息状态和 Outbox
    D-->>W: 最终文本或原请求核验结果
    W->>DB: 结算 Invocation 和消息
    U->>DB: 经 API 按 cursor 读 SSE
```

### 基线 Task 时序

```mermaid
sequenceDiagram
    participant U as Task API
    participant W as Task Worker
    participant T as task_agent
    participant D as DSH Desktop
    participant DB as PostgreSQL
    U->>DB: 写 Request、Task、前置条件和 Outbox
    W->>DB: 领取任务并核验 ACL、依赖、审批
    alt dsh_agent
        W->>T: plan 和 register
        T->>D: 读取桌面目录和原生配置
        T->>DB: 保存 Run、Session、Invocation
        W->>T: acquire_job
        T->>D: 创建隔离的原生会话并派发
        D-->>T: 返回结果或按原键对账
        T->>DB: 结算 Run，登记 Artifact、Evidence、Outbox
    else DEMO 或内置只读任务
        W->>DB: 按固定执行模式交付并标明来源
    end
```

## 2. 目标模块与边界

|模块|职责|
|---|---|
|`agent_sessions.py`|PAO Session 的组织身份、父级作用域、代次、历史分界、固定 Profile、Context Snapshot、Native 映射和事件顺序。|
|`execution_ledger.py`|唯一 PAO Invocation 账本。管理入队、输入签名、attempt、Session 独占租约、claim token、派发意图、结果、用量和终态。|
|`runtime_binding_preflight.py`|校验 Owner、Bot、当前和固定 Profile、项目、用途、预算、版本及能力。仅对新选择探测和准备，返回 `ExecutionSelectionSnapshot`。|
|`agent_execution.py`、`agent_worker.py`|协调预检、领取、准备、派发和原请求核验。共享 Worker 入口处理恢复和 Adapter 生命周期操作。探测、原生操作、调用和核验均离开数据库事务。|
|`runtime_registry.py`、`runtime_contract.py` 和 Adapter|按固定 Instance、Type 和契约解析 Adapter。Adapter 负责原生实现、状态核验、权限约束和输入输出转换。受控逐轮 Adapter 用 PAO 提供的输入同步执行。|
|Chat、Task 与 Context Builder|`chat_delivery` 登记获授权的输入和回复占位，`text_runtime` 构造聊天输入并投递。`task_agent` 接收 Task Run、复用 `chat_prompt` 并投递产物。`scripts.model_service` 和 `worker.py` 共享执行入口，分别负责业务调度和进程心跳。|

`ExecutionRequest` 由服务端从 Owner、Bot、项目、Conversation 或 Task Run、固定 Profile 和用途构造。选路另携必需能力、可选绑定、R0 和期限。客户端可提交业务输入和幂等键。显式 Binding 交互上线后，仅接受受该主体授权的 Binding UUID。

## 3. PAO Session、Native Session、Invocation 与 Task Run

|实体|记录|
|---|---|
|PAO Session `agent_sessions`|独立 PAO UUID。固定 Owner、Bot、可空项目、Chat 或 Task 的父级关联、`scope_key`、代次、历史分界、Profile Version 和 Context Snapshot。预检完成后写一次 Binding Version、Runtime Instance 和 `selection`。检查能力时使用该快照。|
|Native 映射|`native_session_id` 和 `native_workspace_id` 各自可空。原生会话 ID 在实例内做部分唯一约束。选定 Adapter 需要工作目录时登记 PAO 工作区 Binding、代次和目录。已保存的原生映射不可改写。|
|Agent Invocation `agent_invocations`|一次尝试一条记录。固定 Session、原业务输入引用、attempt、幂等键和输入摘要；领取后保留冻结输入、claim token、派发时间、错误、确定性、结果和用量。Chat 的 `(chat_invocation_id, attempt)` 唯一。每个 Task Run 由唯一 Session 承载一条调用。|
|Task Run `task_runs`|业务 attempt、Profile、输入快照、审批状态与交付结果。新 Agent Run 经 `task_run_id` 关联独立 PAO Session。历史上相同的 Run/Session ID 保持原样，已关联的产物和证据保留原外键。|
|Chat 投递|消息、`chat_invocations` 和 `text_jobs` 提供回复状态及消息去重。正式 Agent 由 `agent_invocations` 领取。|

同一 Conversation、接收 Bot 和作用域最多一个开放代次。主线用 `main`，Thread 用 `thread:<id>`。领用同一代次时，Session 租约和 Invocation 的 claim token 相同。有运行、排队或待核验请求时拒绝关闭或重置。被确认失效的会话进入 `needs_reset`。

### 原生会话复用与代次

- 首次 Agent 执行可为从未映射的代次建立原生会话。正式的普通消息、页面刷新和 Worker 重启沿原映射，刷新只读。中断连接、超时和未知回执保留原映射。
- 明确重置、明确选择新 Agent 或 Adapter 确认原会话失效后，经 PAO 建立新代次。当前实现对确认失效要求 Owner 显式重置。原有 ID 和历史留在原代次。关闭原会话通过持久化待办交给原 Adapter。
- Profile 发布先更新当前组织策略。已打开代次继续使用固定 Profile 的稳定指令和模型。合法换代固定当时获授权的发布版 Profile，并记录与旧历史的分界。
- 无原生会话的 Adapter 在同一 PAO 代次逐轮续接。历史过滤以项目、接收 Bot、Thread 和分界为准。

## 4. Chat 执行流程

1. 建聊固定组织身份，Agent 消息首次提交或主动连接时登记 PAO Session。确定性命中的报表和问答仍交给授权业务处理。
2. 发送先校验当前 Conversation、接收 Bot、引用及附件。HTTP 命令幂等回读与请求关联校验复用原入口。Agent 分支同事务保存用户消息、占位回复、投递记录、可信执行请求和 Outbox。
3. Chat Worker 领取当前代次队首请求。新代次在短事务读授权资料，离开事务探测和准备，再在落盘事务复核版本、当前授权和租约。固定 Binding 的后续轮次只重验原计划。
4. 收到可核验结果后，先写原 Invocation；Chat 投递按原 attempt 更新回复并写 Outbox。Worker 中断可按已提交账本恢复投递。
5. 普通刷新读取 Session、消息和事件。停止及核验沿原调用。仅确认未派发或已有终态证据时允许业务侧显式重试。

## 5. Task 执行流程

A2 的正式 `agent_runtime` Task 仅执行 **R0 只读**任务。服务端创建 Task 时固定风险等级为 R0。Worker 在创建 Run 和读取运行上下文前将 R1 及以上任务置为 `blocked`，已获得有效审批的任务也适用。

审批是 R0 任务的可选前置条件。满足输入要求后，绑定审批待通过或执行窗口尚未开始时，任务进入 `waiting_approval`。审批已批准或已执行、摘要一致且处于有效窗口内时，满足其余执行条件的 R0 任务可以创建 Run，继续使用只读权限。审批被拒绝、撤回、过期或摘要变化时，任务进入 `blocked`。

1. `agent_runtime` 标记正式 Agent Run。已有 Request、依赖、前置输入、审批和执行窗口继续由业务服务控制。Task Run 固定目标、可访问引用、验收项、期限和 Markdown 输出契约。
2. Worker 在 Task 已获准运行后登记 PAO Session 和调用，共用预检、租约、Adapter 和结果核验。任务用独立 Session，读取工作资料以前先校验当前项目、成员和审批。
3. 确认结果落入原 Invocation。Task 投递通过 Workspace Gateway 校验并写入 `agent-result.md`，留存 Run、Session、Invocation、Artifact 和 Evidence 的关联。没有原生目录的 Adapter 由 PAO 管理产物目录。
4. 派发后取消只请求停止，结果按原调用的证据更新。Owner 提交的回执校验和必须匹配原 Adapter 的结果。未知结果时禁止用其他 Agent 或本地演示重复执行。

## 6. Runtime Binding 选择与备用

先校验身份、项目、用途和当前策略，再从原 Session、显式请求或 Bot 的 A1 默认选择中确定 Binding。快照固定 Binding Version 与 Instance。后续额度、Binding 启用状态、当前授权和必要能力继续复核。

|错误|备用条件|
|---|---|
|`runtime_unavailable`、`capability_unsupported`|仅默认选择的新计划，在未派发、明确允许备用且备用本身获授权时尝试一次。|
|`configuration_error`、`permission_denied`、`rate_limited`、`execution_failed`、`unknown_outcome`|保留原错误或原调用上下文。|

显式绑定请求沿指定 Binding。任一调用提交派发意图后始终以原 Invocation、Instance、Binding Version、attempt 和幂等键核验。活动版本可收紧用途或项目授权，原绑定的配置内容保持固定。

## 7. Adapter Prepare、Invoke 和 Result

- `prepare` 读取当前与固定 Profile、授权范围和健康观测，返回原生配置及权限快照。入队与派发阶段重验已固定的选择。
- Adapter 负责准备原生 Session 输入、创建、核验、恢复和关闭。DSH 用 PAO UUID 构造可重入的原生 ID，对同一代次保持稳定。无相关能力的操作返回 `capability_unsupported`。
- `invoke` 使用冻结输入、已核准目标、attempt 和幂等键。事件回调成功提交 `dispatching` 意图后才可发出本轮请求。确认结果须匹配原 Invocation 与 attempt。
- `reconcile` 对已记录意图的原请求做只读核验，沿原 Instance 和幂等键，结算核验成功的原记录。

## 8. Runtime Event 协议

沿用 `agent_runtime_events` 的 Session 顺序和现有 Outbox 游标。队列、领取、派发意图和结果随相应事务记录。107 固定 Session 与 Invocation 的事件归属及来源去重键，Chat、Thread 和 Task 经授权读取及重连补读。终态由账本生成，只有原实例提供匹配的事实才确认已派发调用。历史事件保留原顺序和语义。 [A2.5 验收](../../reports/agent-agnostic/A2.5-acceptance.md)

## 9. 取消、中断、恢复和未知结果

|情况|账本与动作|
|---|---|
|排队或领取后尚无派发意图|同事务作废原领取，登记 `interrupted`。Chat 与 Task 投递对应取消。|
|派发后请求取消|记录取消时间。原 Worker 持有租约直到执行退出，Adapter 可按实际能力响应。无终态时保留 `unknown_outcome`。|
|Worker 中断|有效租约期间保持独占。过期时根据持久化派发意图区分可安全停止和必须核验的调用。|
|原生会话失效|Adapter 确认失效后标记需要重置。连接暂时不可用保留原映射。有未知结果的会话先核验。|
|`unknown_outcome`|不重放、不换绑。已核验结果结算原记录。回执 unavailable 或 Adapter 不支持查询时保持未知。|

## 10. Workspace、Profile 和权限快照

工作目录由现有 Workspace Resolver 根据 PAO scope 和工作区代次计算。原生 Adapter 取得受控目录视图。逐轮 Adapter 从 PAO 收到文本输入，Task 的输出由现有 File Gateway 交付。附件保留原消息归属和校验和，Native 附件使用原调用的授权和回收。SHA-256、读取范围、租约及当前授权在对应入口复核。

固定权限快照随首次选择落账本。领取、上下文和派发前复核当前组织策略，DSH Adapter 检查原生权限快照及会话实际范围。A2.1 发现发布权限收窄时停止复用旧权限并要求重置，后续评审原地更新需要的 Adapter 回读与保障。R0 Task 的原生权限保持只读。

### 稳定 Prompt 注入

- **有 Native Session。** 创建时注入固定 Profile Version 的稳定角色卡、行为规范和组织指令。DSH 使用经 cwd 和 SHA-256 校验的 `AGENTS.md`。后续轮次仅传当前输入和必要的动态授权上下文。
- **无 Native Session。** 每轮复用现有 Context Builder，读取固定指令及已授权历史、项目或工作状态与当前输入，按快照和分界裁剪。
- **当前授权优先。** 权限撤销或安全策略更新阻断受影响的上下文读取、会话及缓存复用。已有 Session 的固定 Profile 只在明确换代后替换。

### Prompt Cache 边界

优先利用有效原生会话，由 Runtime 或模型服务管理 Prompt Cache。PAO 复用 Context Builder、Context Snapshot 和稳定前缀，原生续轮只传本轮输入和必要动态上下文。独立 Context Cache Service、Redis、向量数据库和额外缓存设施不在 A2 范围。

缓存统计只接受运行端实际提供的值。底层缺失时语义为 `unknown`，PAO 不从原生 ID、前缀或时延估算命中率。

## 11. 数据库迁移和历史兼容

|阶段|数据处理|
|---|---|
|102–104|保持 Runtime Registry 和 A1 Binding 历史迁移。|
|A2.1 · 105|扩展原 Session/Invocation 表。保留历史标识、状态、引用、事件和已持久化的回执。将相关 DSH 绑定版本登记到 A1 表，将无法绑定的 Conversation 原生历史登记为审计证据。保留受授权的已有偏好，为唯一可信的原 DSH 登记补缺省偏好。移除旧 Binding 表、Conversation 原生投影、执行协议分流和专用于执行的私有命令收据。|
|A2.2–A2.5|在同一账本完善会话治理、显式选择、交付及事件契约。106 保存 Task 的显式 Binding，107 约束事件归属与来源标识。|

开发库先盘点待核验调用、Workspace 和业务证据。在隔离 101、99、104 以及空库验证升级和重复启动。原状态未知且存在派发意图的记录保留全部核验身份。数据库和 Workspace 原始数据留在受控本机环境。

## 12. API 与 Worker 改造

|入口|A2 交付|
|---|---|
|Conversation 和 Message|采用现有幂等入口。Agent Session 查询读取注册表，新建和重置经 PAO 代次，消息由通用 Worker 执行。|
|Session 与 Invocation|独立 PAO ID 和可空原生字段。`POST /agent-invocations/{id}/reconcile` 核验原 Chat 请求。Task 核验沿现有 Task 入口和原回执校验和。|
|Task|Agent 模式统一为 `agent_runtime`，接收可选 `binding_id`。Run 回读原执行身份，已确认结果可在原 Run 恢复交付。|
|运行绑定|统一使用 Bot 的 A1 Binding 和版本 API，历史登记版按原用途只读。|
|Worker|Chat 和 Task 共用同一账本与租约。Studio 沙盒、DEMO、Local Text 和确定性服务各自保留业务入口。|

## 13. 中文控制台状态和错误展示

显示 PAO Session、可用的原生标识和固定 Binding。Chat 和 Task 在未知结果时提供原请求核验，已派发且缺少 Interrupt 的运行显示能力限制。事件面板采用共同状态和 SSE 游标。缓存直接读取标准回执中的已报告计数。

## 14. 安全边界

Owner、Bot、Project ACL、当前 Profile 及 Task Gates 先于检索和 Agent 探测。一次尝试由 Session 租约和 Invocation claim token 共同保护。Agent 网络调用在数据库事务外。派发意图先于 Agent 提交。原有未知记录和外部副作用沿原键核验。客户端参数无法授予权限、改变派发事实或指定宿主路径。

## 15. 里程碑、定向测试和出口

|里程碑|范围与出口|
|---|---|
|A2.0 · 执行基线|已完成依赖、历史迁移和源码基线，Owner 已审查。|
|A2.1 · 执行核心与 Session Registry 基础|已交付 105、统一账本、正式 Chat 与 Task 入口、原生生命周期及受控逐轮。99/104/101 升级、历史保全和受控运行见阶段验收。A2.2～A2.6 在同一分支补全验证并独立提交。 [A2.1 验收](../../reports/agent-agnostic/A2.1-acceptance.md)|
|A2.2 · Session Registry 验收|在现有 Registry 上验收换绑、转换失败、历史分界和 Scope 隔离，确认旧工具和查询可在新字段下运行。|
|A2.3 · Chat 接入验收|显式绑定、Thread、附件、停止、重置及真实 Desktop 多轮。核对页面刷新和 Worker 重启后沿原映射。|
|A2.4 · Task 接入验收|显式 Binding、Gate、Task Run 对账与产物异常恢复。|
|A2.5 · 运行事件|事件幂等、Outbox、SSE、状态、能力动作及实际缓存统计。|
|A2.6 · 联合验收|下表 13 项均经定向核验，分别留存真实 DSH、受控逐轮和历史数据库证据。 [联合验收](../../reports/agent-agnostic/A2.6-acceptance.md)|

|A2.6 验收|可核验断言|
|---|---|
|1. DSH 原生多轮|连续三轮使用同一 PAO 代次和 Native Session ID。第一轮后重启 Worker，第二轮后普通刷新页面，创建计数均不增加，后两轮仍能引用首轮合成标记。每轮使用独立调用键，并核对固定指令只在创建时注入，续轮只传当前输入和必要的授权上下文。|
|2. 逐轮多轮|经过正式 Chat API 和独立 Chat Worker，重启后仍沿同一 PAO Session。每轮用现有 Context Builder 读取固定指令、已授权的历史和工作状态及当前输入。各轮原生引用均为空。|
|3. 两类 Adapter 交替服务|两个 Bot 交替回复，账本、来源、ACL、目录和模型各自独立。|
|4. 同 Bot 不同 Binding 与 Profile 换代|选择两个合法 Binding，从不同 Conversation 或已验证的新代次分别建立独立 Session，各自固定 Binding Version。发布新 Profile 后核对原代次续轮保留旧版本，明确重置或切换后的新代次采用新发布且获授权的版本，并留下历史分界。|
|5. Task 显式 Binding|真实 Task Worker 使用指定实例、独立 Session/Run/Invocation，保存只读快照和可回读产物。|
|6. 安全备用|默认实例在预检离线或缺所需能力，唯一获授权备用成功。原默认无派发记录。|
|7. 权限拒绝|项目撤权、跨 Bot Binding、不允许用途或审批失效，备用探测和派发均为零。绑定审批待通过的 R0 无 Run，审批与窗口有效后可以运行。已获批的 R1 及以上任务在创建 Run 前阻塞。权限撤销及安全策略变更后，既有原生 Session、历史和缓存均需通过当前授权才能复用。|
|8. 未知结果|提交后丢失回执，重启、重试、换默认、重置均无二次派发。按原实例与请求回执结算同一条。|
|9. 无 Resume|显式 Resume 返回能力限制。无原生 Session 的续聊从当前授权快照构造本轮上下文，跨 Thread/Bot 的历史不可读取。|
|10. 无 Interrupt|派发后显示限制且能完成，本地排队仍可取消，未知时保持实际状态。|
|11. Workspace 隔离|主线、Thread、另一个 Bot 和 Task Run 的目录/代次各自隔离，越权与符号链接失败，合法产物哈希一致。|
|12. 历史保真|旧 DSH Session、Invocation、Message、Task Run、Artifact、Evidence 和原生标识按原身份回读，核对迁移前后原列。|
|13. DSH 原生权限与缓存统计|真实 Desktop 回读原模式、cwd、Scope 和发布确认。原生权限收窄后禁止沿旧权限派发，重置采用新授权。R0 Task 仍只读。核对底层提供的缓存统计及来源，缺失时保持 `unknown`，无推算命中率。|

## 16. 切换、回退和风险

1. 预演时通过隔离副本核对迁移前后的业务数据指纹、原生 ID、在途请求和未决回执。记录开发工作区及原生会话的保全范围。
2. 切换前停止旧版本 API 和两个 Worker，核实全部退出。应用迁移至 107，再启动同版本 API 和 Worker。检查 Registry、授权默认和待核验记录。
3. 已派发且终态未知的历史尝试只对账原请求。确认未派发的按安全重试规则处理。遇升级或投递失败保留已提交 Invocation 与业务证据，暂停派发后排查。
4. 事务失败回滚结构与数据。已有新版本派发或新增证据时保留当前账本，使用理解当前修订的应用版本恢复。验证环境只有在执行与证据未改变时才可整体回到旧快照。
