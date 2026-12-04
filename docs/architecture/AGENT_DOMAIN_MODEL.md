# PAO Agent 领域模型

A0 冻结模型，待 Owner 确认 A1 开工。A1 建立运行目录、Binding 容器和版本机制，A2 接入执行映射，A3 切换原生配置所有权。 [架构决策](../implementation/DECISIONS.md#a0-架构决策) · [A1 实施方案](../implementation/A1_RUNTIME_REGISTRY.md)

## 模型与归属

|实体|归属及职责|关系与持久化|
|---|---|---|
|Bot Identity|组织核心。保存稳定 ID、slug、名称、生命周期、Owner 与成员关系。|一个 Bot 有多份不可变 Profile Version，可参加多个项目，有自己的记忆、资产采用和历史。切换运行器沿用原 Bot ID。|
|Bot Profile Version|组织核心。保存生效角色卡、共享行为规范、上下文与记忆策略、组织权限要求、Capability 引用和交付要求。|Conversation 或 Thread 的接收成员、Task Run 及 Agent Session 固定版本。回滚追加新版本。原生配置随运行绑定版本固定。|
|Agent Provider|运行配置目录。标识提供某种 Agent 产品或服务的来源，用于展示和归类。|一个 Provider 可提供多种 Agent Type。初期由注册代码提供。原生模型目录里的 `provider` 属于该 Adapter 的模型配置。|
|Agent Type|运行配置目录。标识具备相同协议与配置模式的一类运行器，例如 `dsh.desktop`。|由对应 Runtime Adapter 声明。一个 Type 可有多个 Runtime Instance。将来为不同协议登记单独的 Type。|
|Runtime Adapter|执行边界中的代码模块。声明能力，验证原生配置并转换调用、回执、错误和事件。|一个实现可登记它明确支持的 Type。调度按已固定的 Adapter 和协议版本调用。原生枚举、认证、探测、会话与 Workspace 投影由本模块解释。|
|Runtime Instance|PAO 运行配置。标识一套可寻址的安装、进程或服务连接。|属于一个 Type。登记受控的连接引用和启用状态，健康与能力观测单独提供。现有 DSH 连接由兼容路径解析。替换原生命名空间时登记新 Instance ID。|
|Agent Runtime Binding / Binding Version|PAO 运行配置。为一个 Bot 提供一个可选择的运行入口。|Binding 指向 Runtime Instance。A1 版本保存用途、范围和配置来源，A3 版本管理 Adapter 原生配置。多个 Bot 的 Binding 可指向同一 Instance。已配置运行器的 Bot 选择一条默认，可再选一条备用。|
|Agent Session|执行核心。PAO 管理的一段执行上下文，以自身 UUID 和代次标识。|固定 Bot、Profile Version、Binding Version、有效权限快照、作用域和上下文。归属 Conversation 主线、某个 Thread 或 Task Run。原生会话映射可空。|
|Conversation / Thread|组织核心。管理消息、参与者、引用与作用域。|Conversation 有多条 Message 和零至多条 Thread。每个主线或 Thread 的接收 Bot 同时只有一个活跃 Agent Session，历史代次可读。确定性回复可直接记录 Chat Invocation。|
|Task / Task Run|组织核心。Task 保存验收标准、依赖、状态和负责 Bot。Run 保存一次尝试及执行计划。|Request 对 Task 为 1:N。Task 对 Run 为 1:N。一次 Agent Run 有一个独立 Agent Session，确定性 Capability 执行可直接产出 Run 和 Evidence。Task Run 与聊天通过来源消息、Request 或 Artifact 关联。|
|Workspace / Workspace Binding|组织核心与文件服务。管理逻辑范围、存储根、代次、配额、文件回执与 Artifact。|沿用当前每 Bot 一个组织根和跨项目的逻辑隔离。一次执行可获独立且有限的文件视图。映射到 cwd、上传句柄或原生 Workspace ID 的方式由 Adapter 决定。|
|Capability|组织核心登记的可授权动作。稳定 ID 与版本标识可调用的组织能力，带范围、输入/输出、风险与审计规则。|Capability 可由组织服务或 Domain Extension 实现，也可声明执行所需的 Adapter 能力。|
|Capability Binding|PAO 对 Bot 的显式能力授权。|由服务端将 Bot、Capability ID/Version、允许的作用域与动作关联。Profile 可表达使用意图，实际执行由 PAO 按当前项目 ACL、绑定状态及主体解析。|
|Domain Extension|业务扩展。拥有特定领域的 Capability 实现、规则、数据、事件、评估与可选界面。|静态登记 Capability。执行由 PAO 注入的主体、Capability Version、Project ACL 和 Invocation 限定。`Domain` 仍指专业范围及知识边界。|

Runtime Instance、Binding 和 Agent Session 的关系需要可查询的 ID 和外键。原生设置及厂家回执适合用带 Adapter ID 和版本校验的 JSON 存储。现有 Profile、Run、Artifact、Evidence、事件及幂等回执都已有稳定标识，可继续作事实源。[V2 领域模型](../../Personal_AI_Organization_V2_Spec/03_data_model/01_domain_model.md) · [当前核心约束](../../apps/api/001_core.sql) · [当前会话账本](../../apps/api/087_agent_sessions.sql) · [历史不可变约束](../../apps/api/089_session_history.sql)

```mermaid
flowchart LR
    bot[Bot Identity] --> profile[Profile Version]
    bot --> binding[Agent Runtime Binding / Version]
    binding --> instance[Runtime Instance]
    instance --> type[Agent Type]
    type --> provider[Agent Provider]
    adapter[Runtime Adapter] -. implements .-> type
    session[PAO Agent Session] --> profile
    session --> binding
    chat[Conversation / Thread] --> session
    task[Task] --> run[Task Run]
    run -. Agent execution .-> session
    session -. optional projection .-> workspace[PAO Workspace]
    session -. optional mapping .-> native[Native Session Ref]
    bot --> grant[Capability Binding]
    grant --> capability[Capability / Version]
    extension[Domain Extension] -. implements .-> capability
```

## 多个 Agent 与选择规则

一个 Bot 可以配置多条有稳定 ID 的 Agent Runtime Binding，指向相同或不同 Type 的 Runtime Instance。已配置 Agent 的 Bot 选一条默认 Binding，可另设一条不同的备用 Binding。尚未配置 Agent 的 Bot 可先建立身份、资料或确定性能力授权，Agent 执行显示待配置。多个 Bot 可共享同一 Runtime Instance，各自固定上下文、租约、文件授权和调用归属。Adapter 无法提供所需隔离时拒绝对应执行。

1. **校验范围与输入。** PAO 先确认执行主体、Bot 生命周期、Owner 和 Bot 项目 ACL、任务风险、Capability 授权及必需能力。策略拒绝直接结束选择。
2. **按固定顺序选择。** 已有 Chat Session 沿用原 Binding Version。新 Task 可显式指定该 Bot 获授权的 Binding，由服务端校验用途、状态、能力和有效权限。新计划未显式选择且确认未派发时，只有默认的 `runtime_unavailable` 或必需能力对应的 `capability_unsupported` 允许评估已授权备用。显式选择和其它错误按原状态返回原因。没有合格 Binding 时进入待配置或阻塞状态。 [错误与备用规则](AGENT_ADAPTER_CONTRACT.md#错误分类与备用选择)
3. **固定后按原路径执行。** 派发前持久化 Binding Version、实例、能力要求、Profile Version、策略决定与上下文引用。`unknown_outcome` 只允许按原 Instance、调用标识和 attempt 对账，阻止自动换 Agent、重放或通过重置绕过。核验确认原操作未生效后，PAO 可按现有授权流程创建新尝试。 [Task 编排基线](../../Personal_AI_Organization_V2_Spec/04_modules/03_task_orchestration.md) · [现有对账流程](../../apps/api/agent_sessions.py#L923)

## 会话映射与上下文迁移

- PAO Session 指上述 Agent Session。单个代次最多一个原生 Session 映射，使用 `(runtime_instance_id, native_namespace, native_session_ref)` 定位，命名空间由 Adapter 校验，可对应安装或原生 Workspace。逐轮 Adapter 的 PAO Session 通过自身 UUID、账本和代次持续，原生引用为空。一轮独有的原生调用标识归 Invocation。
- 新建或重置执行上下文生成新的 PAO Session 代次。普通主线、独立 Thread、不同 `@Bot` 接收者和不同 Task Run 各保留现有隔离。现有 `task_run_id` 归属和 Conversation 的 `scope_key` 足以表达父关系，初期可延续。Workspace 绑定代次、实际运行配置与原生映射在历史视图可追溯。只有受权的诊断视图需要显示原生明细。
- 切换 Agent 时沿用 Bot Identity、固定 Profile Version、Memory、Knowledge、Artifact 及原 Conversation、Thread、Message、Evidence 和任务引用。确认原代次无排队、在途或未知结果，才创建新的代次并保存分界、原因与来源。选择重置到已发布 Profile 是独立操作。已确认外部归档的 DSH 会话可以按现有兼容规则补建，沿原 Adapter 核查归属及当前有效授权。
- Context Builder 读取同一 Bot 的角色卡、行为规范和 PAO 管理的记忆，并用当前 ACL 核验来源、有效期、版本和项目匹配。新代次按范围和预算选择 PAO 已存的已确认历史、显式引用及授权资料。现有可选来源开关仍生效，角色卡、行为规范和当前输入始终提供。需要携带摘要时由 PAO 保存来源和生成版本。Scope 已撤销时阻止执行，避免从旧原生上下文继续召回已撤权信息。
- PAO 管理的长期记忆、知识采用和历史可以跨 Agent 延用。仅存在于旧 Agent 内部的草稿、原生隐藏历史或其它过程状态留在旧映射，用户可从 PAO 已保存的记录继续。Adapter 可通过系统指令、启动文件或受支持的上下文接口接收同一组织快照。无法传递必需上下文时该绑定不可用。[Workspace 验收](../../reports/foundation-cleanup/acceptance.md#c3--workspace-与-agent-session) · [私有记忆及固定引用](../../apps/extensions/assets.py#L92)

## 配置与权限决策

|配置|冻结归属|
|---|---|
|Role Card、Behavior Norms、语言、组织上下文、知识/Skill 和记忆策略|Bot Profile Version。上下文构造复用现有必需来源和版本语义。|
|待完成任务需要的能力、允许输入、期限、预算和输出契约|PAO 执行要求，由 Task、Capability 或组织策略提供。Bot Binding 选择满足要求的已批准运行环境。|
|模型原生 ID、原生 Provider、Thinking Level、采样、权限预设、原生工具和 Session 参数|A1 保留既有配置来源。A3 将所有权迁到由 Adapter 定义、由 Binding Version 管理的原生配置。实例级可持端点、能力约束和 Secret 引用。会话创建时固定实际值。|
|项目 ACL、操作授权、工具白名单、风险、批准、撤权|PAO 策略与 Tool/File Gateway。Adapter 将有效授权映射到能力允许的原生沙箱及工具路由。权限请求与实际生效值分别记录。|

## Binding 版本与配置所有权

|阶段|Binding 版本与执行快照|
|---|---|
|A1|建立关联 Bot 和 Instance 的容器、不可变版本及默认/备用选择。版本记录支持的用途、范围限制和配置来源。新服务以服务端解析的 Profile Version、Binding Version 和策略快照产生可验收的选择结果。DSH 的 `model.dsh_permission`、模型和指令仍来自既有 Profile 与运行快照。|
|A2|正式执行写入 Session/Invocation 的固定 Profile Version、Binding Version、实际权限及上下文快照。存量 Session、Message、Task Run 和 Artifact 沿原关联读取。|
|A3|Binding Version 保存经 Adapter 校验的 `native_configuration`。Profile 只有角色卡、行为规范、组织上下文、记忆策略和组织权限，两个版本独立发布和回滚。一次迁移归档原文、旧签名和历史指令字节。|

组织授权从当前策略、调用主体及实际授权范围导出。显式换绑沿用原代次获授权的 Profile，单独重置可固定当前发布版。沙盒与润色冻结草稿和显式 Binding Version，使用独立的只读预览 Session 和 Invocation。 [A3 配置所有权](../implementation/DECISIONS.md#adr-a3-01--profile-和-binding-的配置所有权) · [Profile Schema](../../apps/api/profile_schema.py)

## 领域授权与 Pack 关系

Capability Binding 的使用先由 PAO 核验当前 Owner/Bot、项目 ACL、Capability Version 和有效动作，再注入可信 Invocation 上下文。领域查询、审批相关动作和回执必须服从这份范围。Demo Pack 的启用状态与 Bot、Project、Profile、ACL 及业务资产的生命周期分别记录。Pack 升级只追加或补齐明确批准的资源，停用和卸载只收束 Pack 自有入口及调度。历史数据和 Owner 修改仍按其原有组织身份保留。 [可信调用上下文](../implementation/DECISIONS.md#adr-a0-10--domain-extension-可信调用上下文) · [Demo Pack 生命周期](../implementation/DECISIONS.md#adr-a0-11--demo-pack-生命周期与数据保全)
