# A2 · Agent Execution Integration

2026-12-04，Asia/Shanghai。开工时本地 `main`、`origin/main` 与远端公布的 `main` 均为 `1fcbbb16dad1a4ef3f2a4f9553cd6a770ea39742`。该提交包含 A1.1、A1.2、A1.3 的合并提交 `3c912b8`、`7220744`、`1fcbbb1`。从此 SHA 建立 `codex/a2-0-execution-baseline`。第 1 节记录源码基线，第 2–16 节为待 Owner 验收的实施规格。 [A2.0 验收](../../reports/agent-agnostic/A2.0-acceptance.md)

A2 将正式 Chat、Task、Agent Session 操作和 Worker 收敛到 `AgentRuntimeAdapter`。DSH Desktop 提供真实执行。受控逐轮 Adapter 通过同一正式入口验证无原生会话的执行。A3 接管原生配置所有权，A4 迁移领域能力，A6 接入第二种真实 Agent。Local Text、DEMO、确定性业务服务继续按实际来源交付。

设计依据为 [V2 Runtime](../../Personal_AI_Organization_V2_Spec/02_architecture/02_runtime_agent.md)、[V2 可靠性与事件](../../Personal_AI_Organization_V2_Spec/02_architecture/03_events_reliability.md)、[V2 Task 状态机](../../Personal_AI_Organization_V2_Spec/05_workflows/01_task_state_machine.md)、[A0 审计](../architecture/AGENT_AGNOSTIC_AUDIT.md)、[Agent 领域模型](../architecture/AGENT_DOMAIN_MODEL.md)、[Adapter 契约](../architecture/AGENT_ADAPTER_CONTRACT.md)、[业务扩展](../architecture/DOMAIN_EXTENSION_MODEL.md)、[耦合清单](../architecture/COUPLING_INVENTORY.md)、[A1 实施规格](A1_RUNTIME_REGISTRY.md) 与 [兼容契约](CONTRACTS.md)。

## 1. 当前执行链路和 DSH 耦合

|面|实际代码与持久化|A2 处理|
|---|---|---|
|入口和 Chat 选路|新建 Conversation 经 `core.new_conversation → provision_conversation → agent_sessions.chat_anchor` 探测并建原生会话。首次发布创建默认会话并从后台尝试同一入口。发送经 `chat_delivery.send → recipient/response/invoke`，根据 Profile 和 `chat_registry.inspect_route` 选路。`recipient` 在路由不可用时直接探测桌面并读取原快照，`response` 调用 DSH 附件能力。|收敛创建、首轮、续轮、主线、Thread、提及和重置入口。确定性路由先匹配既有授权业务，Agent 分支再委托执行服务。 [Chat API](../../apps/api/main.py#L1018) · [建聊](../../apps/api/core.py#L52) · [选路与投递](../../apps/api/chat_delivery.py#L353)|
|Chat Worker|`chat_delivery.invoke` 写用户消息、占位回复、`chat_invocations`、可选 `agent_invocations` 和 `text_jobs`。独立 `scripts.model_service` 领取兼容模型/DSH 和沙盒。DSH Chat 在 `text_runtime.claim_job/generate_dsh/stop_job` 准备附件、调用 `desktop.invoke/interrupt`、核验或回写。|正式 Agent Chat 由执行服务领用 Agent 账本。Local Text 和沙盒保留各自入口和实际来源。 [入队](../../apps/api/chat_delivery.py#L641) · [Chat 领取](../../apps/extensions/text_runtime.py#L462) · [发送与恢复](../../apps/extensions/text_runtime.py#L755) · [调度](../../scripts/model_service.py#L30)|
|Session 与权限|`agent_sessions` 同时持有 PAO 主键、原生句柄、cwd、原模型与权限。其 `chat_anchor/provision/reconcile/recover/sync_chat_permission/deliver_archive` 直接调用 Desktop 的健康、创建、继续、结果、权限及归档，`native_workspace_id` 参与就绪判断。Conversation 另写 `dsh_*` 投影。组织活动读接口通过 `activity` 直接取 Desktop 健康。|Session Registry 接管 PAO 身份、租约和生命周期。Adapter 承接原生动作与诊断，包括历史会话的核验。通用活动读取 Registry 与账本的实例状态。 [Session 分配](../../apps/api/agent_sessions.py#L221) · [原生权限](../../apps/api/agent_sessions.py#L418) · [原生会话](../../apps/api/agent_sessions.py#L519) · [组织活动](../../apps/api/agent_sessions.py#L1135)|
|Task 与 Task Worker|`worker.claim_one` 对 `execution_mode=dsh_agent` 调 `task_agent.plan/register`，固定旧 DSH 配置，`Task Run.id` 也用作当时代次的 PAO Session ID。 `task_agent.acquire_job/finish_one` 准备目录和 Prompt，直接 `desktop.invoke`。取消与人工回执经 `core.apply_action → task_agent.interrupt/reconcile_receipt`。|保留 Request、Task 和 Run 编排，Agent 分支统一走执行服务，去掉核心状态机里的运行器名称判断。 [领取](../../apps/api/worker.py#L21) · [Task Agent](../../apps/api/task_agent.py) · [任务操作](../../apps/api/core.py#L390)|
|两套 Binding|087 的 `bot_runtime_bindings` 汇总 DSH 模型、权限、工作区，一 Bot 最多一条 enabled。102–104 的 `runtime_instances`、`runtime_adapter_registrations`、`agent_runtime_bindings/versions`、`bot_agent_runtime_preferences` 支持版本化多 Binding。A1.3 预检 `select → candidate → prepare` 已中立，正式入口尚未使用。|读取旧绑定回放原快照。新计划统一保存 A1 Binding、版本和实例，按原选择执行或对账。 [087](../../apps/api/087_agent_sessions.sql) · [104](../../apps/api/104_agent_runtime_bindings.sql) · [选择实现](../../apps/api/runtime_binding_preflight.py)|
|Invocation|Chat 有 `chat_invocations` 记录投递与占位回复，`agent_invocations` 记录每次尝试、`idempotency_key`、输入摘要、`dispatched_at`、状态和确定性。Task 的 Agent Invocation 经 Session 关联 Run。`observe("dispatching")` 先写派发账本，恢复按原键查询。DSH 轮次查询窗口为最近 64 条原生消息。|保留两层职责。将快照、领取令牌、派发与回执证据持久化，对账接口依原 Invocation。 [写账本、租约和结算](../../apps/api/agent_sessions.py#L666) · [派发和恢复](../../apps/api/agent_sessions.py#L902) · [DSH 轮次查询](../../apps/api/dsh_agent.py#L651)|
|Outbox 和 Stream|`agent_sessions.event` 更新 Session 顺序后写 `agent_runtime_events` 和 `agent.*` Outbox。业务消息、Task、Evidence 同库写 Outbox。 `db.emit` 用 71304 序列化游标分配。SSE 按 Outbox cursor 和 ACL 读到已提交记录，Task Worker 单独投递到 `activities` 并有退避/死信。|复用账本、同一 Outbox 游标与 SSE。事件语义和作用域按第 8 节扩展。 [写入](../../apps/api/db.py#L86) · [续传](../../apps/api/main.py#L1447) · [消费](../../apps/api/worker.py#L202)|
|Workspace 和 Artifact|逻辑 Binding 及代次统一分配 cwd。Task 交付经 `runtime.deliver_output → workspace_artifacts.deliver/commit_output`，以确定性 stage ID、SHA-256、`artifact_sources`、`run_evidence` 留痕。Chat 按已确认回复从 Workspace 保存，可回读原附件。|用 PAO Session/Invocation 实现归属，保留目录、回执、证据与权限。 [目录分配](../../apps/api/managed_workspaces.py#L177) · [交付](../../apps/api/runtime.py#L121) · [产物](../../apps/api/workspace_artifacts.py#L188)|

直接的调用链为 `agent_adapter.desktop.invoke → dsh_agent.native_turn`。桌面端还通过 `dsh_agent` 处理附件能力、受限文件授权、原生 cwd 检查和权限回读。 `main` 的会话读/恢复/中断/归档、`core` 的创建和任务取消同样能到达这些调用。A2 将这些正式执行调用移入 DSH Adapter。另有 DSH 插件设置、Studio 草稿测试、Profile 润色及 DSH 专项诊断入口，继续由对应 Adapter/兼容模块管理，和正式任务队列分开。 [旧 Desktop 端口](../../apps/api/agent_adapter.py) · [桥接提交](../../apps/api/dsh_agent.py#L532) · [草稿沙盒](../../apps/extensions/sandbox.py#L145) · [润色](../../apps/api/profile_polish.py#L70)

### 当前 Chat 时序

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

### 当前 Task 时序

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

|模块|接口和职责|
|---|---|
|`chat_delivery.py`、`core.py`、`task_agent.py`|解析已授权的业务入口，构造可信 `ExecutionRequest`，提交领域对象和交付投影。Chat/Task 指定自己的结果应用函数，分别更新 Message 或 Task/Run/Artifact/Evidence。|
|`agent_execution.py`|协调 `plan(request)`、`enqueue(conn, plan, source)`、`execute(claim)`、`interrupt(invocation_id)`、`reconcile(invocation_id)`。以同一状态机认领、冻结输入、维护租约、发布事件、验证结果。数据库事务由各步骤界定。原生调用放在事务外。|
|`runtime_binding_preflight.py`|唯一 Binding 选择服务。校验主体、固定/当前 Profile、范围、用途、版本、版本修订、实例、能力、预算及有效授权。返回可序列化的 `ExecutionSelectionSnapshot`。提供 `validate_pinned` 固定校验入口。|
|`agent_sessions.py` 和 Workspace/Context Builder|用 PAO ID 提供会话目录、归属锁、快照、事件顺序、状态和租约。Context Builder 复用 `chat_prompt`、引用、Profile 指令、Skill、Knowledge、Memory 和 Workspace Resolver。|
|`runtime_registry.py → runtime_contract.py → Adapter`|Registry 按已固定实例、Type、协议版本解析实现。Adapter 完成配置、会话能力和输入输出转换。DSH Adapter 委托 Desktop 私有传输，受控逐轮实现只处理 PAO 输入。API 和两个 Worker 由同一装配入口登记。|
|`scripts.model_service` 与 `worker.py`|分别负责 Chat 和 Task 队列、进程心跳、并发调度及回收。共同调用 `AgentExecutionService`，各自按账本写投影。|

`ExecutionRequest` 由服务端构造。字段为 `owner_id`、`bot_id`、`purpose`、`project_id?`、`profile_version_id`、`source`、`explicit_binding_id?`、`pao_session_id?`、`required_capabilities`、`risk_level`、`deadline` 和 `budget`。Chat source 带 Conversation、Thread、接收 Bot、Message 和命令幂等身份，Task source 带 Task、Run、attempt、前置条件和输入/审批引用。客户端只能指定可选择的 Binding UUID、业务输入及命令身份。

## 3. PAO Session、Native Session、Invocation 与 Task Run

|账本|字段与不变量|
|---|---|
|PAO Session `agent_sessions`|PAO 在任何原生调用前生成 `id: UUID`。固定 `owner_id`、`bot_id`、`project_id?`、`kind`、`scope_key`、`conversation_id?` 或 `task_run_id?`、`runtime_instance_id`、`runtime_adapter`、`adapter_contract_version`、`binding_id`、`binding_version_id`、`profile_version_id`、`workspace_binding_id` 和 `workspace_generation`、`context_snapshot_id/JSON`、`permission_snapshot`、`adapter_capability_snapshot`。保留状态、`lease_id/expires_at`、`last_sequence` 和各时间戳。|
|Chat 归属|同一 `(conversation_id, bot_id, scope_key)` 至多一个开放 Session，沿用 `open_chat_scope`。主线 `main`，独立 Thread 用 `thread:<id>`，无历史或隔离提及用 `message:<id>:<attempt>`。Context Snapshot 保存 `previous_session_id?`、分界 `context_start_sequence` 和 `generation_reason`。同一代次继续使用原 Profile 和 Binding Version。换代先验证新计划，旧代次排空后在同一事务结束旧代次、建立新代次并记下分界。|
|Native Session 映射|一个 PAO Session 代次最多对应一个有效 Native Session 映射。`native_session_id` 与 `native_workspace_id` 各自可空。提交的原生会话引用按 `runtime_instance_id + native_namespace + native_session_id` 做部分唯一，命名空间由 Adapter 解释，历史原生标识仍查原字段。逐轮 Session 由 PAO 调用与上下文维持，原生字段为空。|
|Agent Invocation `agent_invocations`|记录 `id`、`agent_session_id`、`chat_invocation_id?`、Message 或经 Session 关联的 Run、`attempt`、固定 `idempotency_key`、`input_digest`、`runtime_command_version`、`execution_protocol`、`execution_selection_snapshot`、`invocation_context_snapshot?`、`dispatch_permission_snapshot?`、`dispatch_phase`、派发时间与回执证据、`result_snapshot?`、`delivery_state`、`usage_json`、失败码、确定性和序号。输入与快照只写一次，已确认结果不可覆写，未知状态只能经原记录对账推进。Chat attempt 唯一约束沿用 `(chat_invocation_id, attempt)`。每个 Task Run 一个 Session，中立 Task Invocation 以 `agent_session_id` 做部分唯一。|
|Task Run `task_runs`|由 PAO 为每个已选路的 Task attempt 生成独立 Run UUID。Session 另生成 UUID 并以唯一 `task_run_id` 关联。Run 固定 Profile 和 `input_snapshot`，带 PAO Session/Invocation 与 Binding 版本引用、运行器来源、状态及用量。历史 Run 中 ID 恰与 Session 相同的记录照原关联读取。|

Session 生命周期为 `provisioning → ready → running → ready`。失败后按原因进入 `runtime_unavailable`、`needs_reset` 或 `unknown_outcome`，已确认故障可保留 `failed` 诊断。空闲可关闭为 `closed`，有排队、租约、原生准备待核验或未知调用时拒绝关闭和换代。历史状态读取继续可辨认。

### 原生会话复用与代次

- 支持原生 Session 的 Adapter 在正常连续对话中优先复用同一有效 Native Session。首次执行可为从未绑定的代次建立原生映射。后续普通消息、页面刷新和 Worker 重启只读取、核验或继续原映射，不触发 Session 重建。
- 已有映射只在明确重置、明确切换 Agent，或 Adapter 确认原生会话已经失效时才能建立替代映射。PAO 按现有重置、切换或恢复流程创建新代次、记录历史分界，并在新代次登记新映射。原映射和历史保留。连接中断、探测超时和回执未知均不足以确认失效。
- 发布 Profile 不改变已打开代次固定的版本。明确重置或按上述规则创建新代次时，固定当时生效且获授权的发布版 Profile。有新发布版本时，新代次采用该版本，历史代次继续按原版本和分界回读。

## 4. Chat 执行流程

1. 创建 Conversation 时固定 Bot、拥有者、Scope 与 Profile。可选指定主线 `binding_id`，先校验归属、用途和范围。现有自动建立的默认组织会话走相同组织逻辑。尚未建立执行会话时，可在首次 Agent 消息或主动建立会话时生成初始 Session。一个 Conversation 的 Binding 提示仅作用于主线接收 Bot，其他 Bot 与 Thread 必须各自授权和选路。
2. 提交消息时先解析主线、Thread、引用、结构化提及与附件，逐一鉴权。幂等重放先验证当前可见性，再返回原 Message、回复和调用 ID。确定性命中的分支使用原服务和原来源。进入 Agent 分支时，当前代次从原 Session 读取固定版本。只有建立初始代次或按第 3 节换代时才调用统一预检选择 Binding。使用短读事务取得材料，限时探测和只读 `prepare` 后在写事务中复核 ACL、Profile/Binding/Workspace 修订与幂等竞争。
3. 在一次写事务内登记 Message、附件关联、回复占位、`chat_invocations`、已选中计划的 PAO Session 与 `agent_invocations`、排队记录和 Outbox。已合法接收的文本遇运行不可用或预算限制时保留 Message 和带规范错误的 Chat Invocation。无合格 Session 时 Agent Invocation ID 可空，绝不生成占位原生 ID。输入或 Scope 拒绝按既有 4xx 返回。附件所需能力不足时保留草稿，返回可判别错误。只有既有「仅保存图片」选择才可保存不传给 Agent 的图片。
4. Chat Worker 按主线或 Thread 及 Bot 的 Session 排序领用。重新核验引用、ACL、限额与租约，准备 Workspace 授权视图和 Context Snapshot。原生连续对话包括 Worker 重启后的后续轮次，均在原有效映射继续。逐轮实现按第 10 节从 PAO 构造本轮输入。执行服务经 Adapter 投递，结算同事务写回原占位回复、Invocation 状态和 Outbox。
5. 普通刷新只读取已授权的会话、消息及调用状态，再按 `Last-Event-ID` 或保存游标续传。停止通过原调用操作。显式单次重试使用原用户消息及附件，创建新 attempt。未知或已派发且未确认的原调用转对账入口。换绑和 Profile 重置按第 3 节的新代次规则推进。

### 目标 Chat 时序

```mermaid
sequenceDiagram
    participant U as Chat API 和浏览器
    participant C as Chat Delivery
    participant E as Agent Execution Service
    participant P as Preflight 和 Registry
    participant DB as PAO Ledger 和 Outbox
    participant W as Chat Worker
    participant A as Agent Runtime Adapter
    U->>C: 发送消息及幂等键
    C->>E: 已授权的 Agent 请求
    E->>P: 复用固定 Binding 或选择新 Binding
    P->>A: 受控 probe 和只读 prepare
    A-->>P: 配置、权限和能力证据
    E->>DB: 消息、Session、Invocation、选择快照、队列原子提交
    C-->>U: 原 Message 和调用 ID
    W->>E: 领取 Chat Invocation
    E->>DB: 复核 ACL、领取租约、冻结输入
    opt Adapter 提供原生会话
        alt 新代次首次建立映射
            E->>A: 创建原生会话并注入固定指令
        else 已有有效映射
            E->>A: 复用原 Native Session ID
        end
    end
    E->>A: invoke 固定调用
    A->>E: 派发前握手
    E->>DB: 先提交派发意图
    alt 取得确认的结果
        A-->>E: 回执、进度和终态
        E->>DB: 结算回复与账本，写入 Outbox
    else 派发后回执不足
        E->>DB: 固定原调用为结果待核验
        E->>A: 按原实例和请求键核验
    end
    U->>DB: 经 API 用游标续读已授权 SSE
```

## 5. Task 执行流程

1. 直接创建、引用消息创建均接收可选 `binding_id`，在 Task 上保存请求身份和选择，校验 Owner、负责 Bot、项目、用途与 Binding 归属。依赖、输入和审批继续由 `gates` 和 Task 状态机处理。等待阶段无派发和 Workspace 授权，绑定变动后须再次确认当前有效配置。
2. Worker 从现有按优先级/时间队列领取候选，推进 `assigned`，核对依赖、Gates、Task 归属、固定 Profile、版本和输出要求。探测退出写事务，回到写事务时比较 Task 当前 attempt、状态、输入修订和 ACL。预检不合格进入带结构化原因的 `blocked`，记录选择拒绝，禁止切换到 DEMO 或其它业务模式。
3. 成功时一次事务写入下一 attempt、独立 `task_runs`、PAO Session、Agent Invocation、选择快照和 Outbox。Task Envelope 沿用 `task_id/request_id/correlation_id/idempotency_key`，固定 `workspace_id`、`working_scope`、Input Artifact/Skill/Knowledge/Memory 引用、目标、验收条件、输入答复、`allowed_tools/denied_actions`、截止时间和 Output Contract。R0 Task 的组织侧执行目录可由 PAO 交付写入，Adapter 的原生工作区权限仍为只读。
4. 同一执行服务领取 Invoke，复核预算/Gates 及当前授权并执行。Worker 恢复沿原 Run 的 Session 和有效原生映射，新 Run 使用自己的 Session。结果通过通用 `agent-result.md` Markdown 验证，来源来自实际执行投影。经 `runtime.deliver_output → Workspace Gateway/Artifact` 用 Run 和文件名稳定定位 stage，登记来源、哈希、Evidence 和版本。结构化结果或文件仅在 Capability/Output Contract 声明且验证后交付，逐轮 Adapter 直接返回受控文本，PAO 负责写产物。
5. 已确认的结果先固定在原 Invocation 上，以私有 `result_snapshot` 保存回执、校验和及已验证内容，并将 `delivery_state` 置为 `pending`。交付事务核对该记录，提交 Artifact/Evidence 后将交付标为 `delivered`，更新 Invocation、Run、Task、Request、反思和 Outbox。文件提交失败保留可重试的交付错误，沿原结果和 stage 继续。Workspace Artifact 校验由已获确认的回执及领取令牌驱动。

### 目标 Task 时序

```mermaid
sequenceDiagram
    participant U as Task API
    participant W as Task Worker
    participant E as Agent Execution Service
    participant P as Preflight 和 Registry
    participant A as Agent Runtime Adapter
    participant DB as PAO Ledger 和 Outbox
    participant F as Workspace 和 Artifact
    U->>DB: 持久化 Task 和可选 Binding
    W->>DB: 领取候选并核验依赖和审批
    W->>E: 规划已授权的 Task attempt
    E->>P: 校验固定 Profile、实例、范围、能力和预算
    P->>A: 只读 prepare
    E->>DB: 提交独立 Run、Session、Invocation 和快照
    E->>F: 验证独立 Run 目录并准备授权视图
    E->>A: invoke 同一固定 Invocation
    A->>E: 派发前握手
    E->>DB: 提交派发意图与进度
    alt 原请求结果已确认
        A-->>E: 返回原请求结果
        E->>F: 校验并以原 Run 和 Invocation 登记产物
        E->>DB: 结算 Run、Task、Evidence 与 Outbox
    else 接收或结果待核验
        E->>DB: 记录未知状态并保留原 Run
        E->>A: 查询原请求回执
    end
    U->>DB: 读回状态、结果和产物
```

## 6. Runtime Binding 选择与备用

1. 验证可信 Owner、Bot 生命周期和当前成员关系、父级 Conversation/Thread 或 Task、用途及项目 ACL。随后读取固定 Profile Version，交叉核对当前 Profile 的项目范围、动作拒绝、审批和发布记录。ACL 在任何上下文检索或 Adapter 探测前完成。
2. 已存在 Invocation 仅加载该调用。已有可续 Chat Session 使用其固定 Binding Version、Instance 和 Profile Version，通过按 ID 读取的版本进行重验。检查 Binding 本体仍启用，当前版本的用途和范围只可进一步收紧授权。当前活动版本的模型/设置不能替换会话固定值。Task 的新 Run 只在新 attempt 选择一次。
3. 新计划按显式 Binding 或 Owner 设置的默认 Binding 查找 A1 容器及活动版本。校验用途、范围、版本关系、实例启用、静态注册 Type 和契约版本。缺默认返回 `configuration_error`。一次计划内同实例复用健康结果。检查声明、有效观测和 `prepare` 证据。能力支持用 `supported / unsupported / unknown` 表达，未知能力以受控只读探测澄清。若实例声明支持且必须等原生映射才可探测会话级能力，快照记录该待核验条件并在派发握手前确认。例如 DSH 原生附件的会话级探测失败时，将本轮置为明确的未派发失败。
4. 检查组织预算与权限。预检做只读校验，领取与实际派发分别重验。Budget/Policy 失败优先返回其本身，防止运行器离线掩盖拒绝。派发的预算名额与租约原子取得，沿用 Owner/Bot 并发 12/4、最近 24 小时 240 次/240,000 已报告输出 token 的上限和沙盒计数。未报告用量为 `null`。要求硬性计量而运行器无法执行时返回能力或配置错误。
5. 成功后持久化不可变的 `ExecutionSelectionSnapshot`。包含 `schema_version`、owner/bot/purpose/project、`profile_version_id`、`policy_profile_version_id`、`binding_id/version_id`、`runtime_instance_id`、`agent_type_id`、`adapter_id/contract_version`、`workspace_binding_id/generation`、`required_capabilities`、能力/健康证据与时间、`configuration_source`、脱敏的准备结果、PAO Policy/预算、`selected_by=default|backup|explicit|pinned`、`preferences_revision?` 和选择原因。凭据留在 Adapter 私有解析，快照记引用而非密钥。

|错误|只有新计划预检时的处置|
|---|---|
|`runtime_unavailable`、`capability_unsupported`|仅默认候选、无显式 Binding、未固定 Session、账本确认 `not_dispatched` 时可评估预设备用一次。备用完整重做用途、项目、版本、实例、能力、权限和预算校验，保存原默认错误与所选版本。|
|`permission_denied`、`configuration_error`、`rate_limited`、`execution_failed`|返回原错误，备用派发次数为零。|
|`unknown_outcome`|原 Invocation、原 Binding、原 Instance、原 attempt 和请求键核验。会话重置、切换默认、恢复、重新领取均不能重发。|

一个计划固定并入队后，即使尚未发出也保持所选 Binding。预检没有产生计划或资源时，评估备用有效。DSH 原生权限和 Profile 配置来源依 [ADR-A0-07](DECISIONS.md#adr-a0-07--a1-binding-容器与-a3-配置所有权) 保留 A1 兼容解释。A1 的 `authorize` 当前拒绝显式 Chat Binding，A2.1 只调整经父级作用域校验的新计划入口。

## 7. Adapter Prepare、Invoke 和 Result

|阶段及签名|输入、输出和异常|
|---|---|
|`describe`、`health`|沿用 A1 Registry。能力键分开表达 `native_session`、`native_workspace`、`session_inspection`、`session_close`、`resume`、`interrupt`、`reconcile`、`streaming`、`tool_events`、`file_tools`、`native_attachments`、`vision`、`token_usage` 和原生权限。静态声明为上限，实例观测可收窄。轮次事件和文本增量分开表述。|
|`prepare(PrepareRequest, RuntimeHealth)`|A1 Scope、固定/当前 Profile、发布证据加 Requirements、有效组织 Policy、Budget、可选非句柄 Workspace 视图。返回 `Preparation` 的权限、有效原生配置、能力证据和限制。有限时只读检查，无会话创建、工具授予或权限更新。|
|`create_session/inspect_session/resume_session/close_session(ExecutionTarget)`|按能力调用。新代次首次创建时，PAO 先提交 Session 及操作身份，以 PAO UUID 为幂等输入并按第 10 节注入固定指令。验证原生归属后保存标识。后续核验和续接沿同一 Native Session ID，超时沿原操作查询或保留待核验状态。无原生 Session 的 Adapter 在本地 Registry 直接就绪。|
|`invoke(RuntimeInvocation, sink, active)`|固定 Invocation ID、attempt、原请求键、PAO Session、可空 Native Ref、限时和有效预算。输入含当前文本、带来源的结构化上下文、可选授权附件描述符和 Workspace 视图。首次可能提交原生轮次前须经 `sink.before_dispatch` 同步握手。A1 的 `dispatching` 回调在内部转为该握手。未持有匹配租约、或账本已登记意图即停止提交。|
|`RuntimeResult`|校验 `invocation_id/attempt` 与派发证据。状态为 `accepted`（仅回执）或已确认的 `completed/failed/interrupted`。结果可含 `text`、`artifact_refs`、`model_id?`、`usage?`、`receipt_ref?` 或规范 `error?`。已接收缺终态时按原 ref 追踪，回执不足返回 `unknown_outcome`。未知或未报告用量以空值保存。|
|`reconcile(InvocationRef)`、`interrupt(InvocationRef)`|只接收从账本构造的原 Session、实例、版本、请求键和 attempt。`reconcile` 区分原终态、明确未接收和无充分证据。 `interrupt` 区分 `requested`、`confirmed` 和待核验。能力缺失返回 `capability_unsupported`。 |

受控逐轮 Adapter 从 `tests/fixtures/turn_based_adapter.py` 提升到运行代码，以静态 `pao.turn_based` 类型、`turn-based` Adapter 和 `turn_input` 配置来源实现受控同步文本。API 与 Worker 使用同一显式启用配置 `PAO_ENABLE_TURN_BASED=1`。启用时初始化在静态注册后按 `(owner_id, instance_key='turn-based-controlled')` 幂等登记本机 Instance，再由 Owner 通过 A1 管理入口创建 Binding。停用时拒绝新调用，历史投影可读。扩展 A1 绑定创建/发布逻辑，由已登记 Type 的配置来源填写版本，DSH 使用 `profile`，受控逐轮使用 `turn_input`。调用者不能上传实现、指定可执行文件或直连端点。逐轮实例无原生 Session、Resume、Interrupt、Reconcile、文件/图片工具或原生 Workspace，SSE 可传 PAO 状态及最终文本，实际模型与用量为空。该实现的标准来源为 `controlled_turn_based`。

## 8. Runtime Event 协议

复用 `agent_runtime_events` 的每 Session 顺序和 `event_outbox` 的全局 cursor。应用事件 envelope 保存 `event_id`、`schema_version=1`、`event_type`、`occurred_at`、`actor`、`scope`、`aggregate_type/id`、`correlation_id`。Runtime payload 保存 `pao_session_id`、`invocation_id`、`attempt`、`sequence`、`runtime_instance_id`、`binding_version_id`、`source_event_key` 与当类所需字段。诊断 `adapter_metadata` 用 `adapter_id + schema_version` 命名，独立脱敏后在授权高级详情读取。

|Runtime kind|发布条件和主要载荷|
|---|---|
|`invocation_started`|PAO 留存本次领取，`attempt`、执行来源、已知模型和可用动作。|
|`execution_accepted`|Adapter 确认接收本次请求，含可核验的回执引用。|
|`execution_started`|观测到实际开始。源于 Adapter 证据，允许缺省。|
|`output_delta`|支持增量的 Adapter 给出 `index` 和安全文本。按顺序追加，最终文本由确认结果校正。|
|`tool_started`、`tool_completed`|支持的情况下带稳定 `tool_call_id`、工具标识与安全状态。工具参数、私有路径和响应数据留在各自授权存储。|
|`waiting_approval`|PAO Gates 存在有效待处理审批，带 PAO `approval_id` 与动作摘要。审批前如还没有 Agent Invocation，展示现有 Task Outbox 事件。|
|`execution_completed`|验证并提交结果，带回复或产物引用、实际模型和有来源的用量。|
|`execution_failed`|明确失败终态或确认的未派发失败，带标准错误、是否可新尝试和恢复动作。|
|`execution_interrupted`|PAO 撤销未派发调用，或 Adapter 已确认原调用中断。|
|`execution_unknown`|可能派发且缺可信终态，带错误、派发阶段与原调用核验动作。|

公共 Outbox 名称为 `agent.<kind>`。序号分配、证据去重、业务投影和 Outbox 写入同事务。按 `(invocation_id, attempt, source_event_key)` 去重，原生事件无稳定 ID 时由 Adapter 生成可重复推导的键，控制和终态事件按阶段稳定键。拒绝不匹配 Invocation/attempt 或失效领取令牌的事件。终态复核只允许 `unknown_outcome` 经核验证据转为真实结果。已确认终态及增量位置不被迟到事件覆写。

历史 `invocation.queued/started/completed` 等及 `dispatching/accepted/turn.started` 保留原记录。在读取投影映射能证实的通用状态，历史 `dispatching` 仅表示意图，保留诊断。Conversation 和 Thread 保持原 SSE，Task 的规范事件以 `task` 为 aggregate 并携带 `run_id`，同时支持按 Session 的历史读取。SSE 使用全局 cursor 续传，Session 请求用各自 sequence。首次加载从同一已授权快照取状态和 `event_cursor`，再订阅更大的游标。ACL 在查询和每轮 SSE 轮询都重查，关联的 Conversation、接收 Bot、Thread 或 Task/Run 均须仍可读。

## 9. 取消、中断、恢复和未知结果

|观察状态|服务端动作和返回|
|---|---|
|`queued` 或已领取尚无派发意图|同一事务检查租约及意图后撤销，作废领取令牌，清理临时授权。 `agent_invocations=interrupted`，Chat 投影 `cancelled`，Task/Run 投影 `cancelled`。|
|已写意图，运行器支持 Interrupt|固定本次 `stop_requested_at` 与操作键，调用原 Adapter。仅确认请求受理时返回 `requested`，账本保持实际执行状态。原终态为完成、失败或中断时据实更新。若超时或仅剩停止请求，转 `unknown_outcome`。|
|已写意图，Interrupt 不支持或尚无法核实|返回 `409 capability_unsupported` 或 `runtime_unavailable` 的规范错误，保留调用状态。UI 显示继续等待或按原请求核验。|
|进程退出、网络断连或派发提交确认丢失|按原领取令牌和派发证据处理。确认没有意图且已回收租约时，按可恢复错误登记安全重试。同一 Session 只有一个有效执行令牌。意图存在或提交结论不明时先读回账本，转原调用核验。|
|`unknown_outcome`|以原 Invocation/Instance/Binding/attempt/request key 复核。只读回调查证据，确认为已提交时幂等结算原结果，确证未接收则记录原失败及证据，随后经原授权流程新建 attempt。无法查询时保持未知，提供 Owner 核验入口与授权审计，禁止按主观判断重跑。|
|无原生 Session 或无 Resume|显式原生 Resume 无能力时返回 `capability_unsupported`。无原生 Session 的 Adapter 在原 PAO Session 中通过 Context Builder 逐轮续接。仅缺 Resume 能力不触发原生映射替换。|
|原生会话不可用或失效|暂时不可用时保留原映射，继续核验或报告不可用。确认 DSH 外部归档或会话丢失时，沿原 Binding 的恢复流程按第 3 节创建新代次。漂移或工作目录丢失仍要求显式重置。有未知结果的原调用继续按原请求对账。|

派发阶段在账本上为 `not_dispatched → intent_recorded → accepted → terminal`，持久化确认可以补记缺失的中间阶段。调用状态为 `queued → running → completed/failed/interrupted/unknown_outcome`，审批与文件交付状态另存。取消、结果提交和租约回收比较 `invocation_id + attempt + claim_token`。暂停成员时按现有 `finish_running` 策略处理已领取且仍有授权的调用。流断开只影响展示。失权时马上停止新领取和文件授权，将已派发工作留给具备权限的对账者处理。

## 10. Workspace、Profile 和权限快照

- 继续使用 `managed_workspaces.execution_directory`、`workspace_domain` 与 File Gateway。新 Chat 目录按既有 `sessions/chat/<conversation-id>/<pao-session-id>` 分配。Task 按 `sessions/task/<run-id>` 分配。Thread 和不同 Bot 得到各自的 Session 目录，逻辑根、代次、项目和文件归属均复核。PAO 保有隔离执行目录，Adapter 可以不看到目录或原生 Workspace。
- `SessionContextSnapshot` 保存 `schema_version`、Context/Workspace ID、generation、Profile、Scope、主线/Thread/接收 Bot、上下文分界、必需来源及授权引用 ID/版本、指令摘要和回读依据。入队时 `input_digest` 覆盖已提交 Message 或 Task Envelope 的输入与引用。领取后在 `invocation_context_snapshot` 固定已授权的引用、已确认历史的 ID/顺序/摘要、Task 输入与资产引用，并对 Adapter 实际接收的冻结输入另记 `rendered_input_digest`。从 PAO 构造上下文时只读取同范围、同接收 Bot 且在分界内的授权记录，根据 `context_sections`、历史条数和输入预算裁剪。
- `PermissionSnapshot` 固定 `policy_profile_version_id`、Scope、审批/政策证据、`risk_level`、`allowed_tools`、`denied_actions`、Workspace 读写能力和 Adapter 有效沙箱摘要。创建快照独立于每轮一次性写入的 `dispatch_permission_snapshot`。新 DSH Chat 的 Adapter 准备取固定 Profile 的指令和模型、当前发布的原生模式及该版本的 Owner 确认。开放 DSH Chat 的发布权限同步经 Adapter 保存意图并回读实际值，原初快照不可改写。已有排队消息等待同步，派发用最新可核验授权与原选择快照，实际权限追加审计。DSH 完全访问确认按生效发布版本查证。Task 的原生只读与零工具保持固定。
- 附件元数据含 ID、文件类型、大小、SHA-256、来源作用域及授权过期时间。PAO 负责检查与隔离 input 副本，DSH Adapter 负责会话能力探测、原生附件清单、授权、回执和撤销。确认终态清理临时副本，未知时保留核验所需证据，撤权立即撤销访问。历史附件保留在原消息。产物只登记经现有 Gateway 校验的内容。

### 稳定 Prompt 注入

- **有 Native Session。** 创建时注入固定 Profile Version 对应的角色卡、行为规范及已授权的稳定组织指令。DSH 继续通过已核验 cwd 和 SHA-256 对应的 `AGENTS.md` 加载。正常后续轮次仅传当前输入与必要的动态授权上下文，不重复发送完整历史或原生会话已持有的稳定指令。
- **无 Native Session。** 每轮使用现有 Context Builder，按固定 Profile Version 构造稳定指令，结合当前已授权的历史、工作状态及本轮输入。上下文依据现有 Context Snapshot 和第 3 节的分界生成。
- **当前授权优先。** 每轮在读取上下文、复用会话或缓存之前复核当前 ACL 和安全策略。权限撤销、安全策略更新或无法确保原生历史符合现行权限时，阻断受影响的复用和派发，并返回现有授权或恢复状态。固定 Profile、历史快照及缓存均不能延长旧授权。

### Prompt Cache 边界

PAO 优先复用有效 Native Session，按固定 Profile 和当前有效授权保持稳定 Prompt 前缀，避免重复提交原生历史。Prompt Cache 由 Agent Runtime 或模型服务管理。PAO 沿用现有 Context Builder 和 Context Snapshot，不建设独立 Context Cache Service，也不引入 Redis、向量数据库或其它缓存基础设施。

仅当底层回执或运行观测提供真实统计时记录缓存数据及其来源。统计缺失、能力不支持或来源无法确认时，按 `unknown` 呈现。真实报告的零值可照实记录，复用的 Session ID、稳定前缀和响应耗时不得用于推算命中率。

## 11. 数据库迁移和历史兼容

|阶段|迁移和读写约束|
|---|---|
|基线 102–104|102 建 Runtime Instance，103 记录静态 Registry 组合，104 建 Binding/Version 和默认/备用。A1.3 沿用 104。原开发库为 101，隔离副本已升到 104。103/104 之前的 SQL 以既有原文运行。 [基线实测](../../reports/agent-agnostic/A2.0-acceptance.md#数据库与迁移)|
|A2.2 · 105|扩展既有 Session/Invocation 账本，加入第 3 节中立字段、`execution_protocol`，以及派发阶段、回执/终态证据和领取令牌。旧行标为 `legacy`，中立行用 `adapter_v1`。新增以协议判别的 CHECK 和组合 FK，核对 Owner、Bot、Binding Version、Instance、Workspace 与 Profile；不允许把别的 Bot 的版本填入。旧 `runtime_session_ref`、旧 `runtime_binding_version_id`、`model_profile_id` 放宽非空，历史值及唯一性保持可回读。新增 Session Native Ref 的部分唯一约束及 Worker 领取索引。不可变触发器扩展到新快照和归属字段，一次性保存原生映射与冻结字段。|
|A2.3 · 106|保存 Conversation 的可空 `requested_binding_id`，落执行切换状态 `chat_mode/task_mode` 与 `epoch`。每个 lane 由 `legacy` 进入 `paused` 后才开启 `adapter_v1`，状态切换原子增加 epoch。A2 Chat 以 `agent_invocations` 排队，旧 `text_jobs` 只取旧协议或 Local Text。同一次 A2 调用只有一条可领取记录。|
|A2.4 · 107|增加 Task 的可空 `requested_binding_id` 与执行模式 `agent_runtime`，`task_runs.runtime_session_ref` 对中立行允许空。Run 以 Session 外键关系读取 PAO ID。中立 Task 的派发状态转换由新 Worker 在事务中设置 `pao.execution_epoch`。触发器对进入/离开运行态或修改 attempt 的写入核对当前 lane 和 epoch。旧 Worker 的误领更新及同事务 Run 写入一起回滚。|
|A2.5 · 108|为既有 `agent_runtime_events` 增加可空 `source_event_key`、`schema_version` 和受限 Adapter 元数据，中立事件要求去重键。历史事件仍按原顺序读取。Outbox cursor 保持原语义。|

兼容读取用存储事实构造 Legacy DSH Target，使用旧 `runtime_config`、`runtime_session_ref`、原生 Workspace 和原 `bot_runtime_bindings` 外键。`runtime_session_ref` 是旧字符串载体，其中可能是待准备的原生标识。只在原生登记能一致核实的情况下投影可用的 `native_session_id`。已有 DSH Session、Conversation、Invocation、Message、Run、Event 和 Artifact 的 ID、payload、位置与来源保留。旧调用核验使用原身份和 102 对应的原实例登记，由 DSH Adapter 解释旧回执，缺证据时维持未知。开放旧 Chat 的新调用仅在 104 的 `legacy_runtime_binding_id`、Owner/Bot、Instance 和授权均可证且一致时，沿原 PAO Session 与原生映射登记中立 Invocation，保存经过核验的 A1 Binding Version 并固定旧原生配置。无唯一映射时要求 Owner 显式选择新代次。旧 Session 的兼容快照独立保留，各次调用按自己的协议领取。

初始化沿 `main.initialize` 与 `pao_migrations`，在 71303 迁移锁下原子执行 DDL、数据和版本写入。重复启动核验已登记模式。事务失败时回滚并拒绝开启执行路由，旧服务切换期保持入口关闭。迁移验收在干净隔离库、101/104 隔离副本及注入失败的副本完成。用原列投影核对全行指纹、43 条已有记录、原生 ID、未决调用、Outbox 游标和 Artifact 哈希。对真实迁移 99 的测试 fixture 固定测试启动上限并补齐后续升级顺序，保持原验收断言。 [已知基线故障](../../reports/agent-agnostic/A2.0-acceptance.md#已知基线问题)

## 12. API 与 Worker 改造

延续 `/api/v1`、现有命令幂等语义和原 DTO 的兼容字段。以下为新增或行为改变。

旧请求未带新增参数时，签名按旧字段规范化，保持已保存命令回执可读。提交新 Binding 或选择参数时签名覆盖其值。读回回执前重验当前可见性。新增 `execution` 为可空投影，字段含 `pao_session_id?`、`invocation_id?`、`attempt?`、`runtime_instance_id?`、`binding_version_id?`、`agent_name?`、`source_kind`、`model_id?`、`status`、`usage?`、`error?` 和 `actions`。动作的可用性由归属、状态与实际能力共同计算，包含可用、禁用原因与下步操作。消息同时有多位 Bot 回复时，各回复 Invocation 各有一份投影。

|入口|新的读写或动作|
|---|---|
|`POST /conversations`、`POST /conversations/{id}/messages`|建聊接受 `binding_id?`。发送沿用 `client_message_id/Idempotency-Key`，返回原 `assistant_message_ids/invocation_ids`，新增可空中立 `execution` 投影。旧 `runtime:"dsh"` 作为兼容的运行类型要求，经 Registry/Binder 校验。|
|`GET/POST /conversations/{id}/agent-session`、`POST /conversations/{id}/reset-agent-context`、`POST /threads/{id}/reset-agent-context`|GET 只读组织账本。续接复用同一代次及原 Profile 版本。重置或明确换绑按第 3 节创建并固定新代次，支持 `binding_id?` 和旧 Session ID 比对。缺能力和待核验返回结构化错误。|
|`GET /bots/{bot_id}/sessions`、`GET /agent-sessions/{id}`、`GET /agent-invocations/{id}`|统一 `execution` 含来源、实例/Agent、模型、状态、可用动作和规范错误。 `native_session_id/native_workspace_id` 可空。高级诊断与旧 `dsh_*` 或 `runtime_session_ref` 兼容字段从同一授权事实投影。|
|`/agent-sessions/{id}/resume\|interrupt\|close`、`/agent-invocations/{id}/cancel`、`/messages/{id}/stop`、`/conversations/{id}/invocations/{invocation_id}/retry`|按原 Session 或 Invocation 委托执行服务。只有 Stop/Resume 等预期动作能力足够时执行。统一返回当前执行状态或 `{code,message,dispatch,recovery_action}`。新增原 `POST /agent-invocations/{id}/reconcile` 作为有幂等操作键的核验命令。|
|`POST /tasks`、`POST /messages/{id}/create-task`|`execution_mode:"agent_runtime"`、`binding_id?`。旧 `"dsh_agent"` 请求仍识别为要求 DSH 类型的 Agent 执行。持有显式 Binding 的任务重新分派时要求显式更换或清除旧 Binding。|
|`GET /tasks/{id}`、`/tasks/{id}/cancel\|retry\|reconcile`|Run 回传 PAO Session/Invocation 与可空原生指标。Task 状态机经执行服务止停、核验，Artifact/Evidence 沿原位置。|
|`GET /agent-sessions/{id}/events`、现有 Chat/Thread/全局 SSE 和 Task timeline|续读第 8 节的事件及作用域，保留兼容历史事件。|

Worker 在一个可复核的事务领取 `queued` 行，先锁领域父级，再按现有 Workspace/Session 锁顺序、`FOR UPDATE SKIP LOCKED`、预算锁与 CAS 固定 `claim_token`、attempt 和 epoch。只允许所属协议和当前 lane 执行。准备后再验证授权、预算、Workspace 代次及领取令牌，事务提交派发意图后允许外部提交。Worker 心跳、超时、升级和恢复沿原请求推进。 `openapi.yaml` 在对应 API 里程碑增量更新并核对旧参数及状态。

## 13. 中文控制台状态和错误展示

|位置|数据与交互|
|---|---|
|LocalChat 与 ChatTimeline|新建时从 Bot 的 A1 Binding API 展示已获该 Scope 的执行入口。主线和 Thread 按本次 `execution` 展示实际 Agent、已知模型、来源、排队/运行/结束及操作。保持草稿、引用恢复、附件预览和引用到 Task。无原生能力时依据服务器动作给出下一步。|
|AgentPanels 与 Task 详情|显示 `queued/running/waiting_approval/completed/failed/interrupted/unknown_outcome`，分别对应排队、执行中、等待审批、完成、失败、已停止、结果待核验。展示可用的工具活动、审批入口、Artifact、Run 和来源。已发停止请求显示「停止请求已提交」直到原调用确认。高级详情展示授权可见的原生诊断及权限。|
|失败恢复|`configuration_error` 给出配置入口，`capability_unsupported` 说明所需能力并保留输入，`permission_denied` 提示检查项目与用途授权，`rate_limited` 显示可获知的退避，`runtime_unavailable` 允许查看实例状态。 `unknown_outcome` 只显示「核验原请求」及证据回读。缺 Interrupt 的运行不显示可停止成功的假状态。|
|来源和恢复|DSH、受控逐轮、Local Text、确定性服务、DEMO 依据服务端 `source_kind` 显示。模型、用量和缓存统计缺省时按未知呈现。刷新先读已授权快照再接续 SSE，按 cursor 和稳定事件 ID 去重，已确认终态优先。保持窄屏 Thread、分页、滚动和历史操作。|

## 14. 安全边界

- PostgreSQL 和 PAO Policy 决定组织身份、ACL、权限、审批和预算。运行器仅接收已授权输入和最小 Workspace 视图，只报告执行证据。每轮读取、投递、工具/文件访问、停止和回执交付重验权限。A2 沿用本机单 Owner 与 R0 任务范围。
- 文件使用受管目录、代次、符号链接检查、配额、内容摘要和现有授权规则。运行器返回路径须经 Gateway 解析为可证的本 Session 文件。DSH 仅 Adapter 接触 Unix Socket、原生权限及 Workspace。模型输入与 Adapter 元数据不得成为授权。
- Registry 固定代码和已登记连接，公开 API 只接收登记 UUID。不得接受 Socket 路径、远端地址、工具白名单、任意权限快照或密钥。真实 DSH 仍按已有原生预设、实际 cwd 和权限回读执行，R0 任务保持只读，完全访问证据只来自 Owner 发布。
- 事件和日志只保存必要的脱敏诊断、摘要、引用与时间。项目撤权后历史内容、附件、Artifact 和事件均沿当前 ACL 读取。已有业务仓库、试点数据采集或外部发布按原授权边界处理。

## 15. 里程碑、定向测试和出口

每项从重新读回的最新 `main` 建分支。完成该行实现和定向验证后更新 STATUS、TRACEABILITY、DECISIONS 和阶段报告，检查 Git diff，提交该分支并交 Owner 验收。经验收合并后再开始下一阶段。测试按行选择已有用例和明确增加的覆盖，浏览器仅验证该行影响的流程并截图。DSH 实机和受控逐轮证据分别记载。

|里程碑 / 分支|实施任务与定向测试|验收标准|
|---|---|---|
|A2.0 · `codex/a2-0-execution-baseline`|审计实际 SHA、八段执行链、直接调用、只读开发库与隔离 104、绘制当前及目标 Chat/Task 时序。定向 A1 Registry/Binding/Adapter、Chat/Task 恢复、Workspace/Artifact、SSE/Outbox、DSH 权限及 OpenAPI。|基线、迁移、历史未决调用和测试结果可复核，已知问题单列。交规格和报告，Owner 审验。|
|A2.1 · `codex/a2-1-execution-service`|建立协调层、统一预检和 Adapter 协议演进。提升受控逐轮静态装配，梳理迁移 99 测试 fixture 的启动边界。定向 `test_a1_runtime_bindings`、`test_a1_agent_adapter_contract` 和新增 claim/错误/fallback 单测。|Chat/Task 的计划只有一个选择实现。断言七类错误、权限先于探测、实例复用、原 attempt 对账、作用域及预算。已有有效 Native Session 时沿原映射，计划和普通领取不会创建替代映射。无原生能力的调用可沿 PAO 输入执行。在 99 的专项历史测试能执行原断言。|
|A2.2 · `codex/a2-2-session-registry`|迁移 105、Session 快照和历史/Native 兼容投影。定向 Session/Invocation、`test_bwc8_recovery`、`test_bwc7_resolver`，验证 101/104 升级、全新初始化、失败回滚和重启。|独立 PAO UUID、主线/Thread/Run 的所有权、可空 Native ID、禁止越权换绑、隔离目录和历史指纹验证通过。每个代次最多一个有效映射。重置、切换或确认原生失效后，按历史分界建立新代次并固定当时获授权的发布版 Profile。|
|A2.3 · `codex/a2-3-chat-integration`|迁移 106，正常 Chat API、真实 Chat Worker、Thread/提及、显式 Binding、附件、停止、刷新、恢复。定向 Chat Delivery、`test_chat_attachment_files`、Worker 失效与 `bwc8/chat-attachments/chat-stability-local` 的相关浏览器场景。|DSH 连续三轮使用同一 Native Session ID，Worker 重启和普通刷新均不会新增映射。核对创建时的稳定指令与续轮的动态输入。正式逐轮 Chat 每轮从 PAO 上下文继续，在 DSH Socket 缺席时仍无原生调用。保留无 Resume/Interrupt、重放幂等、待核验及权限用例，DSH 受控多轮与真实运行分别留证。|
|A2.4 · `codex/a2-4-task-integration`|迁移 107，Task/引用/Worker/Gates/取消/原请求对账接入。定向 Task Worker、`test_bwc_recovery`、`test_bwc7_artifacts` 和新增显式 Binding、审批/撤权、Artifact 重试、旧 Worker 写栅栏。|Run、Session 和 Workspace 独立且固定版本/权限。同一 Run 恢复沿有效原生映射，逐轮 Task 沿现有 Context Builder 取得工作状态和输入。正式 API 和真实 Worker 的逐轮结果经 Gateway 登记并可刷新回读。不同类型任务保持真实来源。|
|A2.5 · `codex/a2-5-runtime-events`|迁移 108，事件归一、同事务 Outbox、SSE 重连、界面与错误动作。定向 `test_transport`、Event/ACL/cursor/去重、OpenAPI 和受影响 Chat/Task 浏览器操作。|事件顺序和幂等、迟到结果、权限/审批边界、停止状态和高级诊断经验证。缓存统计只记录底层实报，缺失保持 `unknown`。按第 16 节演练切换及回退，两个 lane 的真实完成状态可核对。|
|A2.6 · `codex/a2-6-acceptance`|隔离环境走下面 13 条联合验收，真实 DSH 与逐轮分别留证。复用 `test_bwc_live` 的多轮、权限、独立任务与恢复用例并补当前执行链断言。|每项有实际 API/Worker/界面证据和结果，缺测条目保留待验并列明原因。|

|A2.6 验收|可核验断言|
|---|---|
|1. DSH 原生多轮|连续三轮使用同一 PAO 代次和 Native Session ID。第一轮后重启 Worker，第二轮后普通刷新页面，创建计数均不增加，后两轮仍能引用首轮合成标记。每轮使用独立调用键，并核对固定指令只在创建时注入，续轮只传当前输入和必要的授权上下文。|
|2. 逐轮多轮|经过正式 Chat API 和独立 Chat Worker，重启后仍沿同一 PAO Session。每轮用现有 Context Builder 读取固定指令、已授权的历史和工作状态及当前输入。各轮原生引用均为空。|
|3. 两类 Adapter 交替服务|两个 Bot 交替回复，账本、来源、ACL、目录和模型各自独立。|
|4. 同 Bot 不同 Binding 与 Profile 换代|选择两个合法 Binding，从不同 Conversation 或已验证的新代次分别建立独立 Session，各自固定 Binding Version。发布新 Profile 后核对原代次续轮保留旧版本，明确重置或切换后的新代次采用新发布且获授权的版本，并留下历史分界。|
|5. Task 显式 Binding|真实 Task Worker 使用指定实例、独立 Session/Run/Invocation，保存只读快照和可回读产物。|
|6. 安全备用|默认实例在预检离线或缺所需能力，唯一获授权备用成功。原默认无派发记录。|
|7. 权限拒绝|项目撤权、跨 Bot Binding、不允许用途或审批失效，备用探测和派发均为零。权限撤销及安全策略变更后，既有原生 Session、历史和缓存均需通过当前授权才能复用。|
|8. 未知结果|提交后丢失回执，重启、重试、换默认、重置均无二次派发。按原实例与请求回执结算同一条。|
|9. 无 Resume|显式 Resume 返回能力限制。无原生 Session 的续聊从当前授权快照构造本轮上下文，跨 Thread/Bot 的历史不可读取。|
|10. 无 Interrupt|派发后显示限制且能完成，本地排队仍可取消，未知时保持实际状态。|
|11. Workspace 隔离|主线、Thread、另一个 Bot 和 Task Run 的目录/代次各自隔离，越权与符号链接失败，合法产物哈希一致。|
|12. 历史保真|旧 DSH Session、Invocation、Message、Task Run、Artifact、Evidence 和原生标识按原身份回读，核对迁移前后原列。|
|13. DSH 原生权限与缓存统计|真实 Desktop 回读原模式、cwd、Scope 和发布确认。现有 Chat 权限同步继续有待处理/生效记录，R0 Task 仍只读。核对底层提供的缓存统计及来源，缺失时保持 `unknown`，无推算命中率。|

## 16. 切换、回退和风险

1. **预演。** 用同一开发库的一致性副本比较原列指纹。记录 Worker liveness、队列、租约、派发意图、未决对账和 Workspace 保留项。核对 104 按设计只登记兼容 Binding。新默认和可选备用由 Owner 在 A1 管理入口选定，历史映射先检查归属和默认切换的影响。
2. **切换点。** 在启用对应 lane 前停止新 Agent 请求，停止并核实旧 API、Chat Worker 和 Task Worker 进程退出。旧版本不认识新开关，因此以进程和就绪检查作为部署前提。事务执行增量迁移，确认 schema、Registry、兼容读取和 epoch 后启动同版本 API/Worker。对新计划写 `adapter_v1`，未完成的旧记录由兼容处理器按其旧协议和原实例处理；同一 Invocation 同时只被一个匹配协议的处理器领取。旧 Worker 的启用窗口和新版 Agent 请求接收窗口不重叠。
3. **未决调用。** 旧队列、未派发意图、在途、未知和终态按真实账本区分。确认旧未派发的可沿原配置处理或经 Owner 取消后登记新计划。旧已派发的只开放原回执核验。无法确认的历史调用阻止其所属 Session 或 Task 重放和关闭，其他独立且授权的工作可继续。切换后按 Run/Session/Invocation 逐项核对领用事实。
4. **失败回退。** 事务失败即回滚版本与 DDL，执行入口保持关闭至核对。已有中立数据后，先将新计划暂停并停止出队，保留新 schema 和读入口，回退到具备双协议读取及原调用核验的最近已验收代码。已写中立 Invocation 后禁止用不识别其协议的旧 Worker 启动。需要恢复到 104 时限于没有 105+ 写入且无新增外部派发的已验证恢复点。业务原记录、已产生的外部副作用和 DSH 原生状态必须随演练核对。

|主要风险|控制与验证|
|---|---|
|重复派发或迟到写覆盖|协议路由、部署 epoch、会话独占、派发前原子账本和原请求 reconcile。注入领取/提交/回执窗口故障，断言原请求计数。|
|权限或 Workspace 漂移|固定 Session/Invocation 并重复校验当前 ACL。回读原生权限和 cwd，隔离受限附件。测试撤权、漂移、跨代次及原生确认缺失。|
|迁移和默认指针断层|只追加兼容结构，隔离证明回读并列出缺默认的 Bot。Owner 明确改选后再打开对应 lane，对旧行不依赖现行默认。|
|误报来源、能力或完成|运行器来源由账本决策，能力由声明及观测确认，未知用量为空。用两种 Adapter 和 DEMO/确定性旧路径对照核验。|
|Worker 完成但文件或事件提交失败|保存原收据及内容摘要，使用持久 stage 和 Outbox 按原 Invocation 幂等补交。检查 DB 回滚、存储异常、SSE 重连与 Artifact 重试。|
