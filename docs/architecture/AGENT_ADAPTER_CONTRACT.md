# PAO Runtime Adapter 契约

A0 冻结契约，待 Owner 确认 A1 开工。DSH Desktop 是第一个真实 Agent Adapter。A1 建立目录、Binding 版本和 Adapter 契约，通过隔离的最小集成验证两种能力形态。A2 接入正式 Chat 和 Task，A3 完成原生配置所有权迁移，A6 接入 Codex。 [当前 Agent 接口](../../apps/api/agent_adapter.py) · [A1 详细方案](../implementation/A1_RUNTIME_REGISTRY.md)

## 契约形状

|入口|要求|组织侧使用方式|
|---|---|---|
|`describe(instance)`、`health(instance)`|必需。返回 Adapter、Type、配置契约版本、声明能力、限制和实例可用状态。按需报告模型及设置目录。|Registry 将能力与健康分别展示。探测失败保留 `unknown` 或 `unavailable`，附时间和原因。|
|`prepare(requirements, configuration, policy, context, workspace_view)`|必需。验证本次执行配置能否应用，返回有效原生配置摘要、实际限制或结构化校验失败。`workspace_view` 按需提供。|验证后固定配置、授权、上下文和输入身份。读取健康、能力或模型目录可以在受控的事务外探测。任何原生资源创建和权限变更走已登记的操作。|
|`invoke(invocation, sink)`|必需。接收固定调用 ID、attempt、输入及有效策略，返回接收、拒绝或接收状态待核验。同步运行可直接返回确认的终态。|Runtime 只报告事实和结果。`sink` 汇入有序、去重的 PAO 事件。Worker 负责状态机、输出校验、Evidence、Artifact 和 Outbox。|
|`create_session`、`inspect_session`、`resume_session`、`close_session`|按能力声明。创建、验证登记、继续原生上下文、归档为独立语义。|检查点重建可产生新 PAO 代次。无原生 Session 的实现可直接按轮调用。PAO 的关闭和历史权限由自身管理。|
|`reconcile(invocation_ref)`|按能力声明。按原调用标识确认结果、确认未提交、或报告证据不足。|与原生 Session 是否可继续分别判断。原生回执不可查询的已派发调用保留可追踪的待核验状态。|
|`interrupt(invocation_ref)`、`update_permissions(session_ref, policy)`|按能力声明。中断区分请求已接受、终态已确认与结果待核验。原地权限更新需要回读生效值。|排队任务可由 PAO 撤销。运行中会话按其能力请求停止或等待核验。权限不能安全刷新时阻止后续调用，等待创建新的受控代次。|

调用输入包含 PAO Session 和 Invocation ID、attempt 与幂等标识、用途、Profile Version、Binding Version、Runtime Instance、可选原生映射、必需指令和授权上下文的版本或摘要、当前用户输入、按需提供的文件描述符或句柄、期限、有效权限和预算。Session 固定创建时的两版及有效权限快照。Adapter 由 `configuration_schema` 声明版本化配置，通过 `validate_configuration` 校验 Binding 的配置，`prepare` 接受所选原生配置和 PAO 计算的有效策略。继续执行时复核当前 Binding 权限上限、当前 Profile 策略和实际项目 ACL。凭据由 Instance 的受控连接引用解析。 [Binding 版本与配置所有权](AGENT_DOMAIN_MODEL.md#binding-版本与配置所有权)

通用事件覆盖派发意图、接收回执、开始、进度、确认终态和结果待核验。支持文本增量、原生工具事件或用量的实现可报告这些信息。用量带来源、单位和是否可核验。未报告的用量以未知表示。组织存储 PAO 顺序及幂等指纹，使用原生事件 ID 或 Adapter 的稳定去重标识对账。UI 展示服务器给出的操作能力、当前状态和来源。原生诊断、厂商状态文本及权限配置由对应的 Adapter 页面呈现。[当前事件与租约](../../apps/api/agent_sessions.py#L128) · [当前 Worker 补偿](../../apps/extensions/text_runtime.py#L900)

## 能力和限制

每项能力给出支持状态、可用条件和必要的限制。通用表示区分 `supported`、`unsupported`、`unknown`，具体子模式由契约定义。实例发现的能力可缩小声明能力。派发按所需能力核验实例启用、可达和 PAO 授权，只有本次需要模型覆盖或 Workspace 投影时才检查对应条件。

|能力|需区分的语义|当前 DSH Desktop 的源码与历史证据|
|---|---|---|
|Session 与连续性|有状态或逐轮。创建、原生段继续、会话核验与归档分别声明。PAO 上下文重建独立。|以专用 Session 维持历史。`resume()` 当前调用 `get_status()` 核验 cwd、预设、登记和权限，然后复用原 ID。|
|回执与幂等|仅接收回执、确认终态、原调用查询以及可重试范围分别声明。|DSH 用原 `requestId` 匹配原生轮次和结束事件。结果查询有窗口限制，当前 `maxMessages` 为 64。未匹配结果进入待核验。|
|中断及退出|支持中断请求、何时可确认终态、作用于调用或整条 Session。|存在 `session/cancel`。遇超时、桥接失败或结果未知，应按既有状态机保留核验义务。|
|流、输入和输出|无流、轮次事件或 token 增量。分别声明文本、图片、文件、结构化输出和输入预算。|桌面 PAO 路径交付轮次事件与最终文本。图片可由 PAO 保存但无法用于这条推理路径。未启用原生结构化输出。|
|Workspace 与附件|本地目录、受限原生读取句柄、显式远端投影分别登记。文件读取、写入与附件转交分开。|Desktop 的 cwd 是 PAO 分配的目录。原生附件须实测当前桥接版本和会话能力。通用 Agent Workspace File Gateway 和全局工具仍受现有禁用约束。|
|权限与原生工具|区分启动权限、运行时工具控制、可核验沙箱、原地降权、审批与拒绝能力。|支持已验证的 DSH 原生权限预设及开放 Chat 的同步。当前声明 `supports_approval_policy=false`、`allowed_tools=[]`。消息附件使用按轮授权的局部读取。|
|用量和费用|分别报告 token、调用数、工具调用、耗时、货币计量及可硬性限制的项目。|桌面报输出 token 与最终文本。`PAO_DSH_MAX_COST` 设定硬性费用约束时当前拒绝派发，因为桌面账户无法提供该限制。|

A6 的 Codex App Server 使用同一契约。工作目录与读权限按固定选择核验，文件工具经 Workspace Gateway 受控开放。Token 使用量只在原轮次的累计通知可归属时写入。通过本机 Transport 元数据和 Adapter 内部引用解析原生 Thread／Turn。 [A6 实机能力矩阵](../../reports/agent-agnostic/A6-acceptance.md)

桌面能力按桥接版本和实例验证。独立 CLI 的协议记录和桌面回放有不同的证据边界，CLI 成功推理仍待独立验收。Local Text 可作为逐轮文本与增量事件的既有参考。DEMO 回执仍明确标注为合成。[DSH 协议实现](../../apps/api/dsh_agent.py#L489) · [BWC-0](../../reports/milestone-BWC-0.md) · [附件实测](../../reports/chat-attachments/native-file-acceptance.md) · [Local Text 调用](../../apps/extensions/text_runtime.py#L676)

逐轮 Adapter 的 `native_session_id` 或等价外部引用可空，可直接接收 PAO 注入的授权上下文。Resume 与 Interrupt 分别声明。能力不足时返回结构化限制，运行中保留实际状态，未派发任务仍可由 PAO 撤销。A1 使用隔离调用验证这些契约。A2 再验证同一逐轮实现经 Conversation、PAO Session、Task Run 和 Artifact 的完整链路。 [A1 最小集成](../implementation/A1_RUNTIME_REGISTRY.md#a13-adapter-契约dsh-兼容和逐轮验证) · [A2 逐轮验收](../implementation/PLAN.md#逐轮-adapter-验收)

## 错误分类与备用选择

Adapter 向 PAO 返回稳定 `code`、脱敏说明和可核验的派发阶段。按需记录 `retry_after_seconds` 和原调用证据引用。PAO 合并自身账本与 Adapter 提供的可核验证据，决定是否已派发或接收未明。HTTP 超时、断连或原生错误文本本身无法证明未派发。旧 DSH API 继续使用其兼容错误契约。

|错误类别|判据与处理|自动选备用|
|---|---|---|
|不可用 `runtime_unavailable`|实例停用、明确不可达或健康探测失败。若原请求接收状态不明确，则归为结果未知。|仅对未指定 Binding 且有明确未派发证据的新执行计划允许。|
|能力不足 `capability_unsupported`|缺少必需输入能力、运行约束或所请求的可选操作。无 Resume 或 Interrupt 时报告相应限制。|仅在新计划预检缺必需能力时允许。针对已有调用的 Resume、Interrupt 等操作返回能力限制。|
|配置错误 `configuration_error`|模型引用、连接配置、版本或原生设置无效。返回可纠正的配置原因。|阻塞，等待修正配置或 Owner 重新明确选择。|
|权限拒绝 `permission_denied`|组织 ACL、风险、审批、范围或实际原生权限核验拒绝。|阻止执行及自动换绑。|
|限流 `rate_limited`|组织或实例配额不足。若有退避时间则按原策略等待，保留限流来源。|保留限制与原路由，避免绕过预算。|
|执行失败 `execution_failed`|有明确终态失败证据，保留原调用、attempt、计量及可能副作用。|保留失败终态。后续重试按原工作流、授权和副作用证据处理。|
|结果未知 `unknown_outcome`|已派发或可能已接收，缺可核验终态。|始终禁止自动换 Agent 或重复派发。只用原 Instance、原调用 ID 及 attempt 对账。|

自动备用须同时满足执行尚未派发、用户未显式指定 Binding、默认在预检中返回上述可备用类别、备用当前获授权且满足本次风险和能力约束。已有 Session 的固定 Binding、已有派发记录以及能力状态本身保留各自的身份。A1 只交付选路规则的无派发测试，正式 Chat 和 Task 从 A2 使用该规则。 [ADR-A0-08](../implementation/DECISIONS.md#adr-a0-08--adapter-错误分类) · [ADR-A0-09](../implementation/DECISIONS.md#adr-a0-09--错误与备用-agent-选择)

## 权限与 Workspace

1. PAO 根据 Owner、Bot 和项目授权、风险审批、当前 Tool/File Gateway 策略和绑定限制计算本次有效权限。Adapter 返回具体可执行的权限映射及回读证据。配置中的原生工具所需权限超过 PAO 授予范围，或沙箱与实际工具能力无法核验时，禁用对应操作或拒绝派发。R0 Task 和沙盒用途各自应用组织边界。运行器触发业务能力时由 PAO 重新鉴权并注入可信的调用主体、Capability Version、项目 ACL 和 Invocation。
2. DSH 的 `PermissionMode`、`pao-chat`、目录登记、`.targets`、bridge RPC、`DSH_HOME` 登记读取，以及 `AGENTS.md` 的实际写入、SHA 和旧版恢复归 DSH 模块。组织核心提供固定角色/行为内容、授权的文件视图、范围与策略。旧指令字节和原生路径随历史 Session 使用原始验证方法。
3. Workspace Gateway 按 Owner、Bot、作用域、Workspace 代次、PAO Session、Invocation 和文件版本发放最小权限。要求远端文件传输时检查有效的目的地授权、文件范围和保留策略。确认终态清理临时投影，撤权即时撤销读取。已派发且结果未知时按安全边界保留对账需用证据。既有 DSH 附件路线延用原生句柄和局部读取，保持用户正文及不可变原请求语义。[文件授权](../../apps/api/workspace_gateway.py#L89) · [原生附件与范围](../../apps/api/dsh_agent.py#L497) · [权限同步](../../apps/api/agent_sessions.py#L419)

## 派发与恢复

1. PAO 先以事务固定执行计划、输入摘要、工作区视图与调用身份。领取时重查授权和预算，按 Agent Session、Bot 和 Owner 约束领取租约，必要时按 Instance 限流。派发标记在外部调用开始前提交。新接口将 Session 创建、附件授予、运行、权限同步和归档视为各有持久意图及结果的操作，逐步缩短数据库与原生调用的共持锁时间。
2. 派发后使用原 Instance、原调用标识和原 attempt 对账。连接中断、超时、领取确认丢失和停止响应失联均保留可恢复证据。`unknown_outcome` 期间只核验原请求，禁止自动换 Agent、重复派发和借重置绕过。明确未派发的工作依当前授权恢复。已派发的请求需核验原操作确未生效，才可按 PAO 策略登记新尝试。
3. 收到结果时校验原调用、attempt、租约、授权和输出契约。确认终态与组织事件一次性提交，迟到结果可留审计证据并避免覆盖较新的尝试。PAO Close 追加自己的分界及历史，支持原生归档时排队核验。分别展示本地关闭和远端清理的实际状态。[会话账本](../../apps/api/agent_sessions.py#L701) · [Task 对账](../../apps/api/task_agent.py#L292) · [Foundation Cleanup 验收](../../reports/foundation-cleanup/acceptance.md#保留的技术债务)

## 实例配置与历史证据

当前目录、健康和设置由 `/agent-runtime/instances/{id}` 及其 `health`、`configuration` 子资源提供。Binding 发布和回滚确认所请求的原生权限。预览与 R0 Task 使用只读边界。DSH Adapter 在授权目录内写入固定指令，既有会话按登记的 SHA-256 核验。迁移档案保留历史指令原文、原生配置和原调用证据。 [当前 API 实施契约](../implementation/CONTRACTS.md#a3-profile与运行绑定)
