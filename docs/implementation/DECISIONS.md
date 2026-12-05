# 实施决策

## A3～A6 最终实施决策

2026-12-05，Owner 授权从核验后的远端 `main@cc5d40e68054d8810a62b5f04b1f921795182b92` 实施 A3～A6，并澄清 A4 组织成员与扩展的边界。当前实施以本节及最终路线图为准。A0 决策与 A1/A2 报告保留各阶段设计和验收事实。 [最终路线图](A3_A6_FINAL_ROADMAP.md) · [阶段顺序](PLAN.md#a1a6-正式实施路线) · [验收追踪](TRACEABILITY.md#a3a6-最终验收追踪)

### ADR-A3-01 · Profile 和 Binding 的配置所有权

Profile 只保存角色卡、行为规范、组织上下文、记忆策略和组织权限。A1 Binding Version 保存一份经 Adapter Schema 校验的原生 Provider、Model、Thinking Level、Native Permission、Tools、Session Parameters 和 Adapter Configuration。分别修改、发布、回滚和审计。A2 Session 固定两版及有效权限。显式换绑沿用仍获授权的固定 Profile，单独重置可应用当前发布 Profile。当前 ACL、组织策略及 Binding 权限收窄立即约束新派发，旧代次原生权限越界时要求显式重置。沙盒和润色固定预览 Profile 快照与显式 Binding Version，使用只读隔离 Session。

一次迁移历史配置、草稿、已固定指令和回执。原文、原签名及已发生的权限变更进入受保护历史，删除在线兼容 DTO、投影和 `configuration_source`／`source_profile_version_id`。DSH 的原生设置、指令投影及诊断由 Adapter 承担。 [A3 现状与交付](A3_A6_FINAL_ROADMAP.md#a3-分离-profile-与-agent-binding)

迁移 108 将历史指令原文和 SHA-256 保存在不可变档案。既有 Session 沿原文件摘要核验，新代次从组织 Profile 的版本指令生成文件。润色固定同一草稿快照，使用独立的只读编辑指令将原文作为输入。 [A3 验收](../../reports/agent-agnostic/A3-acceptance.md)

### ADR-A4-01 · Capability 与通用审批边界

API、Worker 和 Web 通过静态登记装配。Capability ID／Version 唯一标识 Handler、输入输出和证据契约。PAO 从实际主体、范围、当前 Project ACL、有效 Capability Binding 和已核验审批派生 Invocation 上下文，权限复核先于领域数据访问。Task Gate 使用通用审批票据。域提案、根因、修复决策、执行／回滚和发布有各自证据。

Owner 澄清后，以可复用外部集成或业务服务划定可选 Extension。Dolphin 报表、Dolphin 问题调查及 SDK QA 继续作为普通 Bot，保留各自身份、Profile、职责、Conversation、Memory、Knowledge、Workspace 与 Agent Binding。Skill 是可采用的版本化组织资产。Tool 是获准调用的具体工具。Capability 是管理用途、输入输出、作用域、授权和结果的执行契约。Extension 提供特定实现。共享 Skill、Tool 或 Capability 的成员仍分别授权和审计。

通用 Skill 采用、Tool 授权和 Capability Binding 先于可选实现接入。移除固定业务 slug、Bot UUID、项目 ID、旧 `/pilot/*` 及旧派发分支。已交付结果沿原消息、Artifact、Evidence 和业务记录核验。A4 阶段报告记录本次修正和普通 Bot 创建、共享、隔离与撤权的验收。 [A4 现状与交付](A3_A6_FINAL_ROADMAP.md#a4-领域能力扩展) · [成员、资产和扩展模型](../architecture/DOMAIN_EXTENSION_MODEL.md)

A4 用迁移 109、110 切换执行入口。版本化 Skill 采用保持独立撤销。原始审批票据、证据、作用域、发布回执和已派发结果保留在原关联上。旧种子迁至一次性离线入口。 [A4 修正清单与证据](../../reports/agent-agnostic/A4-acceptance.md)

合并前将 `task.execute` 的固定参数约束落实到实际 Task 与 Run，沿用组织票据及摘要。Agent 目标固定已选 Binding Version，Capability 目标使用登记版本及完整固定输入。任何重新执行仍需现行权限和匹配票据。普通 hybrid 对话以成员配置及显式能力指令路由，文本中的 SDK 字样只作为正文。 [票据参数与恢复规则](CONTRACTS.md#任务与恢复)

### ADR-A5-01 · 空白基线、离线导入和 Demo Pack

开发库采用一套最终迁移基线。默认引导只创建 Owner 与组织基础。扩展启用、运行实例登记和 Pack 安装各自显式授权。Pack 按 ADR-A0-11 保留幂等、来源、历史与 Owner 修改。Web 以当前受权数据驱动项目、Bot、配置、聊天、任务和工作区。

旧库从受控快照导入最终结构，验证 ID、原文、版本、归属、ACL、证据、文件和事件。历史迁移原文和账本保留在源码及审计归档。已派发未知结果只沿原身份核验，禁止重放。应用启动删除旧种子链及旧库兼容分支。 [A5 现状与交付](A3_A6_FINAL_ROADMAP.md#a5-空白安装与-demo-pack)

基线 111 独立于旧应用账本。Project ACL 与 Profile 的项目上限交集构成当前授权。Pack 版本升级按冻结条目键补齐资源，并保留 Owner 编辑。离线导入先比较数据和文件，再提交目标库。原 Session 的原生映射和派发身份保持固定，受迁移影响的活跃会话使用新代次。 [A5 交付与验收](../../reports/agent-agnostic/A5-acceptance.md)

### ADR-A6-01 · 第二个真实 Agent 的验收边界

Codex 通过版本受控的本机 App Server 接入 A1 Registry、Binding 和 Adapter Contract，所有真实 Chat 与 Task 经 A2 执行服务、Session Registry、Invocation Ledger 和 Runtime Events。保持 Chat、Task、Session、Workspace 和 Artifact 的通用契约。Codex 与 DSH 在同一组织实测、在同一 Bot 显式换代，组织身份、Profile 和授权资产保留。原生能力逐项核实才能宣称可用。不确定的终态沿原 Invocation 核验。 [A6 验收边界](A3_A6_FINAL_ROADMAP.md#a6-接入真实-codex)

本机环境实测后采用 App Server v2 上的私有 Unix WebSocket 或认证回环 WebSocket。配置探针发现原生只读 shell 仍能读到相邻的合成文件。Codex 执行保留原生只读沙箱，关闭 shell 及外部工具，当前会话文本读取由动态工具交给 Workspace Gateway。适配器私有目录只登记原生 Thread、Turn、作用域与用量参考值，PAO PostgreSQL 保有组织授权和结算事实。 [A6 协议与能力报告](../../reports/agent-agnostic/A6-acceptance.md)

## A0 架构决策

2026-12-04。Owner 已审阅 A0.1 架构设计并批准 A1 开工。实施证据按 A1～A6 逐阶段登记。 [A0 审计](../architecture/AGENT_AGNOSTIC_AUDIT.md) · [实施路线](PLAN.md#a1a6-正式实施路线) · [需求追踪](TRACEABILITY.md#a0-架构决策与验收追踪)

### ADR-A0-01 · Bot 与 Agent 分离

**背景** 当前默认模型和单一启用的 Runtime Binding 将 Bot 与 DSH 绑定。

**决策** 一个 Bot 可以配置多个 Agent Runtime Binding。已配置 Agent 的 Bot 有一个默认 Binding，可另设一个备用 Binding。一个 Runtime Instance 可以通过各自的 Binding 服务多个 Bot，按 Bot 和执行范围隔离上下文、文件与权限。Task 可显式指定该负责 Bot 在当前任务范围内获准使用的 Binding。自动选择只执行预先配置的确定性规则。

**影响** 已有代次使用固定 Binding Version 和 Profile Version。显式切换 Agent 启动新的 PAO Session 代次，沿用同一 Bot Identity，保留 Memory、Knowledge 与 Artifact 的身份、版本和归属。Profile 按 A2 的代次规则固定。`unknown_outcome` 将原调用留给原实例核验，冻结自动换 Agent 和重复派发。 [绑定选择与会话模型](../architecture/AGENT_DOMAIN_MODEL.md#多个-agent-与选择规则) · [A1](PLAN.md#a1-运行目录绑定和-adapter-契约) · [A2 代次规则](#adr-a2-02--pao-session-和可空原生映射)

### ADR-A0-02 · Profile 与 Adapter 原生配置分离

**背景** 当前 Profile 同时保存组织内容和 `dsh_permission` 等 DSH 原生值。

**决策** Role Card、Behavior Norms、组织上下文与记忆策略属于 Bot Profile。原生模型 ID、原生 Provider、Thinking Level、权限预设、工具和 Session 参数由 Adapter 定义，通过版本化 Binding 管理。Session 创建时固定 Profile Version、Binding Version 和有效权限快照。Profile 写入拒绝新增 DSH、Codex、Claude 等厂商专属字段。

**影响** PAO 继续决定项目、工具和风险授权。原生权限兼容同步以审计记录更新生效视图，保留 Session 初始快照并在每轮重新核验。旧 Profile、命令签名和指令文件通过原文与兼容投影读取。 [配置与权限归属](../architecture/AGENT_DOMAIN_MODEL.md#配置与权限决策) · [A3](PLAN.md#a3-profile-与-adapter-原生配置分离)

### ADR-A0-03 · 静态注册 Domain Capability

**背景** 固定业务分派依赖试点 Bot、项目和 slug，测试样例演变成组织级约束。

**决策** Domain Extension 通过仓库内受控注册表登记稳定的 Capability ID 和 Version。Bot 必须经明确授权的 Capability Binding 执行。Dolphin、SDK QA、文档摘录各自拥有业务实现、数据及证据规则。Chat、Task 和 Approval 只读取通用契约及服务端解析的执行主体、动作和作用域。首期交付范围为静态注册。

**影响** 项目 ACL 先于领域检索。现有试点 API、治理证据和历史来源由扩展及兼容入口承接。扩展启用、能力绑定与项目授权各有可验证的状态。 [业务扩展模型](../architecture/DOMAIN_EXTENSION_MODEL.md#扩展依赖与注册) · [A4](PLAN.md#a4-domain-capability-插件化)

### ADR-A0-04 · 空白引导与可选 Demo Pack

**背景** 当前迁移与启动同时初始化组织核心、业务扩展和试点示例，无法独立验证核心安装。

**决策** 全新安装默认只初始化 Owner 和 PAO 组织核心。Dolphin、SDK 项目、首批四个 Bot 与示例数据由 Owner 显式安装 Demo Pack。业务扩展显式启用。已有库保留所有原始 Bot、项目、Profile、ACL、消息与业务证据，同时保留来源引用和原始版本。

**影响** 新库引导与既有库增量升级分别验证。已执行的 Migration 保持原文、编号及兼容语义，新增结构及关联通过前向迁移或兼容视图交付。Demo Pack 重复安装须可核验且幂等。 [示例安装与历史](../architecture/DOMAIN_EXTENSION_MODEL.md#可选-demo-pack-与历史迁移) · [A5](PLAN.md#a5-空白安装可选-demo-pack-与通用-ui)

### ADR-A0-05 · 冻结 A1～A6 与第二个真实 Agent

**背景** A0 初稿的运行绑定、执行解耦、原生设置、领域与种子混在几个里程碑中，缺少独立切换点。

**决策** 按 A1 运行目录与契约、A2 执行解耦、A3 Profile 分离、A4 Domain Capability、A5 空白安装与通用 UI、A6 Codex 的顺序实施。DSH 作为第一个真实 Adapter，Codex 是第二个。具体 Codex 接入方式和能力在 A6 根据协议和实测确定。

**影响** 进入下一阶段前核验当前阶段验收、兼容回读及可回退路径。DSH 的既有验收行为和历史数据作为迁移基线。 [正式路线](PLAN.md#a1a6-正式实施路线)

### ADR-A0-06 · 以逐轮 Adapter 和空白安装验收边界

**背景** 现有受控测试主要重现 DSH 协议和试点种子，无法验证核心的独立运行。

**决策** A1 准备一个无原生 Session 的受控逐轮 Adapter，通过目录、Binding 选择和 Adapter 契约做最小集成。A2 通过 PAO 的 Chat 和 Task 入口新增一条端到端回归，验证无原生 ID、无 DSH Workspace、无 Resume、无 Interrupt 时的正常结果或能力反馈，并核对 DSH 隔离。A5 从全新隔离 PostgreSQL 走默认引导，验证无 Demo Pack 时可创建 Bot、项目、Conversation、Task 和 Workspace。

**影响** 受控数据、已有 DSH 验收记录与新增真实运行证据分别登记。以上用例是实施门槛，A0 阶段完成用例设计。 [逐轮验收](PLAN.md#逐轮-adapter-验收) · [空白库验收](PLAN.md#空白数据库验收)

## 开工前补充决策

2026-12-04，以下五项与既有 ADR 共同生效。各工作单元按已核准基线和阶段验收继续。 [基线核对](../architecture/AGENT_AGNOSTIC_AUDIT.md#a1-实施基线) · [A1 工作单元](A1_RUNTIME_REGISTRY.md)

### ADR-A0-07 · A1 Binding 容器与 A3 配置所有权

**背景** 现有 `bot_runtime_bindings` 同时保存 DSH 已解析的模型和权限快照，历史 Session 持有该表外键。过早切换配置来源会改变旧会话与发布语义。

**决策** A1 增加独立的 Binding 容器、不可变版本及默认/备用指针。版本保存 Instance、用途、授权约束和配置来源。DSH 原生模型、权限、工具及 Session 配置继续从既有 Profile 和运行快照读取。A2 接入新执行快照，A3 完成原生配置所有权切换和 Profile 写入口收敛。

**影响** A1 以增量结构承接数据，既有 DSH `bot_runtime_bindings`、历史版本、外键和会话投影继续提供原契约。新增默认/备用只供新目录的选路预检。 [A1.2](A1_RUNTIME_REGISTRY.md#a12-binding-版本与授权) · [配置边界](../architecture/AGENT_DOMAIN_MODEL.md#binding-版本与配置所有权)

### ADR-A0-08 · Adapter 错误分类

**决策** 统一七类错误。不可用 `runtime_unavailable`、能力不足 `capability_unsupported`、配置错误 `configuration_error`、权限拒绝 `permission_denied`、限流 `rate_limited`、执行失败 `execution_failed`、结果未知 `unknown_outcome`。Adapter 提供稳定错误码、脱敏说明和可核验的派发或回执证据，限流可附退避时间。PAO 依据账本决定执行状态。

**影响** 实例探测、派发前检查、已派发失败和接收未明有不同语义。回执缺失时保持待核验。DSH 旧接口的错误和状态按兼容契约响应。 [Adapter 错误与备用规则](../architecture/AGENT_ADAPTER_CONTRACT.md#错误分类与备用选择)

### ADR-A0-09 · 错误与备用 Agent 选择

**决策** 对未显式指定 Binding 且明确尚未派发的新计划，只有默认 Binding 在预检报不可用或缺必需能力，才可评估已授权且满足约束的备用。配置错误、权限拒绝、限流、执行失败和结果未知沿各自状态处理，阻止自动换 Agent。已有 Session 保持本代次的 Binding。

**影响** `unknown_outcome` 永远只按原 Instance、原调用 ID 和 attempt 对账。重试、重置、改默认和 Worker 重启都不得触发原请求再次派发。已有请求以证据确认未生效后，可按现有授权登记独立新尝试。 [七类错误与处置](../architecture/AGENT_ADAPTER_CONTRACT.md#错误分类与备用选择)

### ADR-A0-10 · Domain Extension 可信调用上下文

**决策** PAO 在调用前解析真实调用主体、Bot、已授权的 Capability ID/Version、当前 Project ACL、允许动作及 Invocation ID/attempt。可信上下文由 PAO 统一注入，客户端字段、Agent 输入和扩展内部标识不能替代。领域处理器依该范围查询和提交数据。异步领取和实际敏感操作复核当前授权，越权时在检索或写入前拒绝。

**影响** 间接委派、旧业务 URL 和审批入口同样走组织授权。Approval 绑定获准动作及资源版本。领域模块禁止凭固定 slug、Bot UUID、项目 ID、客户端自报身份或自有连接绕过组织授权，审批也不扩大项目可见范围。该边界在 A4 接入并验收。 [域能力实现](../architecture/DOMAIN_EXTENSION_MODEL.md#chattask-和治理执行) · [当前项目授权](../../apps/api/db.py#L68)

### ADR-A0-11 · Demo Pack 生命周期与数据保全

**决策** Demo Pack 由 Owner 显式操作，安装记录持有 Pack ID/Version、稳定条目键与资源关联、状态、审计事件和幂等回执。Pack 生效状态与组织业务对象的生命周期独立。

|操作|约定的状态及副作用|
|---|---|
|安装|从未安装或已卸载开始。预检名称和归属，创建缺失的选定示例条目，登记资源关联与回执。现有同名资源冲突需要 Owner 处理。实例、项目 ACL 与扩展启用仍按各自授权。|
|重复安装|已安装的同 Pack/同版本回读原回执。保留标识、记录和 Owner 改动，避免重复创建。|
|升级|按目标版本预览差异，并在明确批准后追加 Pack 修订和允许新增的条目。已有资源保留原值，需变更时通过独立 Owner 编辑或采纳。升级保留当前启用或停用状态。|
|停用及恢复|停用停止 Pack 自有入口与新增调度，保留安装关系和组织资源。恢复须核验当前授权。已派发工作沿原请求处理。|
|卸载|终止 Pack 自身的启用和调度关系，保留安装及来源历史。已有 Bot、项目、Profile、ACL、消息、Artifact 和业务证据继续按原归属可读。重新安装先核对存量关联，继续保护 Owner 修改。|

**影响** 迁移、重放、升级、停用和卸载均禁止删除历史业务数据或覆盖 Owner 修改。原始值和来源可凭指纹与受权记录核验。A5 验证完整生命周期及空白库默认引导。 [A5 计划](PLAN.md#a5-空白安装可选-demo-pack-与通用-ui)

## A1 实施决策

### ADR-A1.1-01 · 静态运行目录与实例健康

**目录与归属** Provider 与 Agent Type 由服务端静态登记。PostgreSQL 为 Owner 保存独立 Runtime Instance，按 Owner 与实例键唯一。迁移 102 从旧 DSH Runtime Profile 登记本机实例。增量迁移 103 用组合外键引用已获准的 Type、Adapter 和连接标识。应用启动从静态 Registry 同步新登记，探测前再次按当前代码校验，已撤出代码的登记即使仍被历史实例引用，也会被拒绝。公共接口只接收实例 UUID。DSH 的配置、权限和正式执行继续由既有路径处理。 [迁移 103](../../apps/api/103_runtime_adapter_registrations.sql) · [Registry 实现](../../apps/api/runtime_registry.py)

**健康与能力** 上次观测仅保存在服务进程内，时效为 30 秒，重启后回到未检测。显式检测最多等候 2 秒，同一桥接同时只执行一次探测，超时后的迟到结果舍弃。列表与详情读取有效观测，过期返回 `unknown` 并保留最近观测时间。`permission_mode` 表示支持配置原生权限模式，只有 `read-only` 时仍支持配置。`observed_permission_modes` 单独返回当前观察到的可选模式，`null` 表示无有效观测。生效权限继续由原配置和调用路径核验。 [API 契约](openapi.yaml) · [验收证据](../../reports/agent-agnostic/A1.1-acceptance.md)

### ADR-A1.2-01 · 绑定版本与授权预检

**绑定与版本** 迁移 104 以独立表保存 Bot 与 Runtime Instance 关联、不可变版本以及默认/备用修订。实例归属与指针使用组合外键约束。兼容登记取已发布的 DSH 配置及当前获准范围，保留原绑定引用，默认和备用留给 Owner 设置。管理命令在读取幂等回执前核对当前 Owner、Bot 和所选范围，选择更新及审计事件在同一事务提交。 [迁移 104](../../apps/api/104_agent_runtime_bindings.sql) · [管理接口](../../apps/api/agent_runtime_bindings.py)

**配置与预检** 绑定版本记录用途、范围和发布时配置来源。新计划从可信请求固定的 Profile 解析原生配置，核对当前 Profile、Bot、项目 ACL 与实例能力。预检快照标识 Owner、Bot、Instance、Binding Version、Profile Version 和 Workspace 归属。R0 任务沿用原生只读权限。旧会话和调用继续使用原账本。 [预检服务](../../apps/api/runtime_binding_preflight.py)

**备用选择** 仅未派发且未显式指定 Binding 的新计划可在默认不可用或缺少必需能力时评估备用。备用重新核验用途与范围。已有调用转回原会话核验，同一实例的单次预检复用健康结果。正式派发接入归 A2。 [验收证据](../../reports/agent-agnostic/A1.2-acceptance.md)

### ADR-A1.3-01 · Adapter 准备与调用边界

**预检与准备** PAO 核对 Owner、Bot、项目、发布授权、绑定版本和组织预算，经静态 Registry 交给对应 Adapter 解释配置来源及原生限制。`prepare` 只读验证。成功后由 PAO 固定授权范围与准备结果，已有调用沿用原账本和实例。DSH 原生配置仍来自既有 Profile，正式 Chat 和 Task 继续使用兼容端口。 [中立契约](../../apps/api/runtime_contract.py) · [预检服务](../../apps/api/runtime_binding_preflight.py)

**调用与结果** `invoke` 使用 PAO 提供的 Session ID、调用 ID、attempt、固定请求键和当轮输入。原生引用及授权 Workspace 视图按需提供。Adapter 返回标准结果或七类错误及派发证据。桌面 DSH 只在取得原调用终态时报告已确认结果，接收后缺终态时按原请求查询。受控逐轮 Adapter 只注册在隔离测试。 [DSH 封装](../../apps/api/dsh_runtime_adapter.py) · [验收证据](../../reports/agent-agnostic/A1.3-acceptance.md)

## A2 实施决策

2026-12-04 在 `main@1fcbbb1` 核对现有执行链和数据。以下决策随 A2.0 规格提交 Owner 验收，实施按 A2.1–A2.6 分步进行。 [规格](A2_AGENT_EXECUTION_INTEGRATION.md) · [基线证据](../../reports/agent-agnostic/A2.0-acceptance.md)

### ADR-A2-01 · 单一执行选择和派发边界

正式 Chat、Task 与 Worker 共用执行服务、A1 预检和 Adapter 接口。新计划先校验项目、用途、固定 Profile、实例、能力、预算和权限，再持久化选择快照。仅符合 ADR-A0-09 的未固定新计划可评估备用。派发意图在外部提交前持久化。已固定 Invocation 的继续、停止和核验均沿原实例、版本、attempt 及请求键。受控逐轮实现可以经静态装配和 Owner Binding 进入正式入口，来源明确标记。 [选择与备用](A2_AGENT_EXECUTION_INTEGRATION.md#6-runtime-binding-选择与备用)

### ADR-A2-02 · PAO Session 和可空原生映射

继续用 `agent_sessions.id` 表达 PAO 会话。新 Task Run 与 PAO Session 分别生成 UUID，原生 Session 和 Workspace 分别可空。实例、Binding 版本、Profile、Workspace 代次、能力、上下文和授权快照固定。可验证的旧 DSH ID 保存在原 Session，相关绑定导入 A1 历史版本并用于原回执定位。原生权限收窄时暂停旧代次执行，明确重置后按现行权限准备。 [账本](A2_AGENT_EXECUTION_INTEGRATION.md#3-pao-sessionnative-sessioninvocation-与-task-run) · [迁移](A2_AGENT_EXECUTION_INTEGRATION.md#11-数据库迁移和历史兼容)

每个代次最多一个有效 Native Session 映射，连续对话沿原映射。普通消息、页面刷新和 Worker 重启不会重建会话。明确重置、明确切换 Agent 或确认原生会话失效后，才按历史分界建立新代次，固定当时获授权的发布版 Profile，保留旧代次的原版本及映射。 [复用与换代](A2_AGENT_EXECUTION_INTEGRATION.md#原生会话复用与代次)

原生会话创建时加载稳定指令，后续只传本轮输入与必要的授权上下文。无原生会话时沿用现有 Context Builder 和 Context Snapshot 逐轮构造输入。权限撤销和安全策略更新优先于会话及缓存复用。Prompt Cache 由 Agent Runtime 或模型服务管理，PAO 只记底层实报，缺失为 `unknown`。 [Prompt 注入](A2_AGENT_EXECUTION_INTEGRATION.md#稳定-prompt-注入) · [缓存边界](A2_AGENT_EXECUTION_INTEGRATION.md#prompt-cache-边界)

### ADR-A2-03 · 统一 Invocation 与业务投递

正式 Chat 和 Task 以 `agent_invocations` 记录调用、冻结输入、领取、派发意图和结果。`chat_invocations`、`text_jobs` 及 Task Run 负责各自交付投影。结果以原请求确认后，由交付入口幂等保存消息或产物并追加 Outbox。 [A2 实施规格](A2_AGENT_EXECUTION_INTEGRATION.md)

### ADR-A2.1-01 · 在现有账本固定执行

2026-12-05。迁移 105 将固定选择和执行回执归入正式 Session/Invocation，历史调用身份保持可核验。前序提交 `a74b04a` 的 `pao-execution/1` 与私有命令回执已收敛。 [A2.1 验收](../../reports/agent-agnostic/A2.1-acceptance.md)

### ADR-A2.1-02 · Session Registry 提前作为执行基础

A2.1 提交 105 与两个正式 Agent 入口。Session Registry 拥有组织身份、代次、固定 Profile 和映射，Ledger 拥有唯一执行账本与租约，原生生命周期由 Adapter 实现。保全已有原生标识、调用键、回执、消息及产物。将 087 的相关 DSH 绑定版本导入 A1 历史版本目录，移除旧表、旧绑定接口和 Conversation 的旧列。

A2.2 在既有 Registry 上补全会话验收，A2.3 和 A2.4 在相同执行核心上完善领域交互及证据。A2.1～A2.6 共用实施分支，各阶段独立提交。升级前停止旧进程并验证隔离副本。权限收窄时阻断旧会话派发，明确重置后按当前策略建立新代次。 [架构整理报告](../../reports/agent-agnostic/A2.1-architecture-cleanup.md)

### ADR-A2.2-01 · 显式换绑与恢复

显式 Binding 使用现有 A1 预检，结束读事务后准备 Adapter。写事务重新校验范围及选中的版本，并比较原 PAO Session，再原子地关闭旧代次与固定新选择。普通重置使用当前发布版和下一轮的默认选择。Thread 的命令作用于指定成员和分支。原生失效保留映射，显式 Resume 以原实例声明的能力为准。 [A2.2 验收](../../reports/agent-agnostic/A2.2-acceptance.md)

### ADR-A2.3-01 · 聊天重试和原生能力

重试属于原用户消息及原 Session 代次，显式重置或换绑后继续使用新消息。未派发的调用可停止。已派发时，仅声明 Interrupt 的原实例可接收停止请求，无 Interrupt 时保留运行并返回能力限制。原生附件每次尝试独立授权并在确认终态后释放。 [A2.3 验收](../../reports/agent-agnostic/A2.3-acceptance.md)

### ADR-A2.4-01 · 任务选择和原结果交付

任务登记可选 Binding，Run 冻结执行意图，Session 固定通过预检的 Binding Version。审批、输入与授权通过后才领取 Agent Run 和读取上下文。已确认的 Agent 结果可在原 Run 原地重新交付，仍沿原 Workspace Gateway 操作和 Invocation 身份。未知结果沿原回执核验。 [A2.4 验收](../../reports/agent-agnostic/A2.4-acceptance.md)

### ADR-A2.5-01 · 单一运行事件与游标

账本依据实际调用状态生成执行终态。Adapter 提供受限的接收、开始、片段、工具和审批观测。事件的 Session、Invocation、attempt 及 Outbox 顺序由 PAO 分配，按来源幂等，查询持续校验当前授权。Task timeline 和 SSE 沿 Run 的同一系列事件更新局部 UI。 [A2.5 验收](../../reports/agent-agnostic/A2.5-acceptance.md)

### ADR-A2.6-01 · 原生终态与已报告用量

DSH 基于原请求关联的 `aborted` 终态确认中断。发送停止请求先保留原调用身份，后续核验确认后投影到 Chat 或 Task 的停止状态。DSH 对原轮次实报的 `cacheReadTokens` 映射为缓存输入 Token，普通投递和只读核验使用同一解析路径。底层缺值时显示未知。启动迁移先取得与常规写入一致的命令锁。 [A2.6 联合验收](../../reports/agent-agnostic/A2.6-acceptance.md)

## 历史实施决策

**Foundation Cleanup 1.0 · 必需上下文** Local Text 系统消息和 DSH 指令文件共用生效角色卡与行为规范。补充指令按展开后的完整正文去重，DSH 已固化的历史指令按原文恢复。`context_sections` 选择可选来源，执行所需的授权范围仍由服务端提供。[最终复核](../../reports/foundation-cleanup/acceptance.md#最终复核--必需上下文)

**Foundation Cleanup 1.0 · C6** 旧 090/092 的原始数据和历史指令渲染封存在迁移路径。新上下文按完整正文去重，共享内容保留在行为规范下。后续能力使用项目 ACL、版本引用和 Session 快照。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C5** 主线与 Thread 共享消息行、分页与 Composer。成员展示和 Profile 模型选择跨页复用，保留独立的文件回执、Artifact 和迁移界面。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C4** 路由保留幂等和授权入口。Worker 复用当前/固定 Profile 读取。不同版本须分别核验。原生对账后重新查询开放 Session 有独立职责。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C3** Binding 与物理根定位归 workspace_domain。Task 规划只传递同一事务中已固定的版本和 Binding，执行目录统一由 Workspace 服务验证与分配。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C2** DEMO 只读历史演示记录。主线最近活动只取主线消息，Thread 活动由根消息摘要承载，两处均使用持久化数据。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C1** 正式输入只接受卡片和共享规范。历史版本用原 ID 的只读投影，存在重复正文的旧指令按原文固化，Session 仍按固定 SHA 恢复。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C0** 采用逐版本的只读投影保存历史版本 ID 与不可变原文。以转换前的有效配置、指令及业务数据指纹核验迁移。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**D39 · 稳定性收尾的异步身份与历史归属** 聊天重试前先持久标记待确认，执行期间 UI 与处理函数均不能解除原请求；附件恢复按仍存在的 ID 合并，尊重用户删除。文件草稿换代先核验界面存活与代次，再直接保存完整新记录，成功后删除旧记录。文件操作按代次独立保存，历史记录经当前 ACL 查询原数据库回执，不跨代次重放。文件版本核验依据迁移与回滚时间线定位原代次根，同时检查迁移复制的祖先回执。Future 保存原调用与 attempt，异常执行单独对账；未知结果持久标记并持续只读查询，数据库异常时保留恢复责任，不影响其他 Future。sandbox 以原请求与派发标记核验，未知时释放 running 配额并保留 `outcome_uncertain`。领取跳过等待权限同步的 Session，同步优先有排队工作的 Session；Thread 创建事件按根 sequence 刷新已加载记录。[收尾验收](../../reports/bot-chat-stability/acceptance.md#稳定性收尾审查基线-12b7cd2)

**D38 · 聊天与文件草稿、原请求恢复及连续使用** 本浏览器草稿元数据按会话/分支或 Bot/范围/Session/代次/路径隔离，Blob 使用 IndexedDB，不把图片 Base64 写入 sessionStorage。已提交请求与后续草稿分离，原 UUID、完整 body、文件操作键和 stage 保留到确认；异步回执只清理匹配修订。Thread 重置只针对指定 Bot/原 Session，采用当前发布版本；unknown_outcome 先核验原请求，不能重置绕过。上下文分界取持久创建事件的 sequence 和 Profile 版本。暂停的 finish_running 仅允许持当前运行租约的固定策略轮次完成，当前 ACL 继续有效。Worker 使用可配置小执行池与交替领取，原 Session 独占、配额和 Task Worker 保留。历史/Workspace 附件通过新消息的来源引用重新校验、投影和授予局部读取；Workspace 固定代次/SHA，不改原消息，不追加长期资产。日常迁移核验分别检查封存源/回执与活跃树/版本历史。主线与 Thread 首次读取最近页，旧引用按需补页，滚动按可见消息锚点保位。[本轮验收](../../reports/bot-chat-stability/acceptance.md)

**D37 · 日常成员候选由服务端过滤** `GET /bots` 默认排除 archived，历史身份解析显式使用 `include_archived=true` 或按 ID 查询；项目候选 `sharing/membership-options` 同样排除 archived，同时保持 Owner/Project ACL。此决策更新 D36 中完整名单的默认读取约定，不删除旧数据或授权历史。Assets、成长和自动化复用公共读取 Hook，在路径/修订变化及窗口恢复焦点或可见时重读；失效的已选成员不能作为新操作目标。自动化目标和成员预算从实际可选 Bot 推导，不继续显示已归档角色的固定标签。[回归与实测](../../reports/bot-directory/acceptance.md)

**D36 · 归档成员退出日常目录** Owner 清理额外 Bot 时使用既有生命周期归档，不绕过不可变历史约束做物理清空。聊天成员、最近会话、组织目录、总览和复制来源过滤 archived，默认聊天优先选择未归档成员；完整注册表用于解析历史作者和直达详情，既有 API 契约保持不变。本次开发库保留四名指定成员，其余 23 名归档，备份与核对见 [清理记录](../../reports/bot-cleanup/acceptance.md)。

**D35 · Bot 编辑保留当前页面** 按本轮界面需求，聊天和成员详情中的编辑、Profile 与版本历史在大模态弹窗复用 Studio，更新 Phase 1 §8 原全屏编辑入口约定。发布成功只登记刷新需求，关闭编辑弹窗时重读底页数据；嵌套发布/沙盒/权限弹窗关闭不关闭编辑器。原生 dialog 负责模态与焦点隔离，未保存修改仍需确认，执行中的保存或发布阻止关闭。新建、复制向导与既有 Studio 直达路由保持兼容；API、Profile 固定版本及权限契约不变。[验收](../../reports/chat-layout/acceptance.md)

**D34 · 聊天附件走原生文件句柄** 消息数据库仍是事实源，Composer 发送接口与历史下载保持原契约。仅投影当前消息的文件到所属 Session 的只读临时 input；原生 file receipt 随消息传递，附件正文、内部 JSON 清单和工具说明均不拼入 DSH 用户消息。原生句柄只能通过对应 Agent 的专用读取工具解析为本轮已核验的输入副本，不能变成任意路径读取。确认终态撤销授权并清理 PAO 副本，未知结果留待对账；DSH 自有附件存储由 DSH 管理。保持全局工具关闭，原生权限、角色卡与长期 Workspace 导入边界不变。Owner 在本次聊天已授权修改配套桥接。[接口核对](../../reports/chat-attachments/native-file-investigation.md)

**D33 · 组织会话与默认聊天** Bot 身份和工作区归组织所有。Conversation 的 `scope` 由 `project_id` 派生，组织范围以 `NULL` 存储。项目会话校验 Owner 授权、Bot Membership 和 Profile。全局聊天使用 Bot 私有目录，报表、排查、QA 查询及任务引用保留项目边界。Profile 首次发布并激活时按 Owner 与 Bot 唯一约束创建默认会话，提交后尝试建立原生 Session。运行器暂不可用时可在同一 Conversation 重试。

**D34 · 原生会话对账与补建** 桌面原生投影核对 cwd、Agent 预设和权限，桌面归档登记提供归档证据。已确认归档或缺失时关闭旧映射并保存事件，下一条消息或显式重试创建独立原生 Session 及执行目录。自动补建继续使用本次调用的固定 Profile，采用当前发布的权限。已派发且无法确认终态的调用保持 `unknown_outcome`，按原 request ID 对账。未派发的排队调用可安全换绑。[阶段报告](../../reports/milestone-BWC-8.md)

**D32 · DSH 的长期角色指令只来自 AGENTS.md** 参考 Blueprint Studio `2d1b4c8` 在实际执行工作目录写入指令文件的方式。PAO 在发布时按 Profile Version 生成不可变 Markdown，Session 按固定版本复制到自己的 cwd，现有 `runtime_config` 保存 SHA-256。兼容读取 V1/V2，不重写历史版本。旧 Session 缺文件时只补写自身固定版本；已有文件缺失、被改动或封存目录不可写则要求显式重置，不静默换角色。`pao-chat` 挂载 DSH 原生 `agent-instructions`，只发现实际 cwd 的 `AGENTS.md`，不依赖父目录搜索；原生组件维护并去重基线。原生 Session 管理连续历史，PAO 每轮只发送当前消息与必要的项目、授权引用和显式引用；Thread 仅首轮自动带根消息，此处替代 D31 的 DSH 历史补入方式。AGENTS.md 只提供工作指令，不授予权限；DSH 使用实际授权工具，Local Text 保持无工具限制，固定服务沿用业务逻辑。工具白名单与三种权限配置不变。桥接依赖、实际两轮与兼容边界见 [专项验收](../../reports/dsh-agents-md/acceptance.md)。

**D31 · Chat Thread 对话分支** 保留迁移 080 的分支表和引用字段。`thread_id` 决定时间线，`reply_to_message_id` 表达显式消息引用。`scope=main` 与分支分页分别读取，组合视图继续兼容旧客户端。根消息摘要从已持久化的分支回复计算。DSH 按分支与接收 Bot 固定 Session、工作目录及 Profile，既有 Bot 工作区的单轮归档与复用偏好继续适用于主会话。Thread 延续原生轮次，按预算补入同分支尚未由该 Session 处理的历史。链接、面板开关和刷新只读，失败重试复用原消息，结果待核验时保留原 Session 并禁止重放。[专项验收](../../reports/phase-1-bot-chat/thread-acceptance.md)

**D30 · Bot Studio 资料入口** 显示名和头像从页头写入 Profile 草稿，发布后用于已发布 Bot。简介和标签以生效角色卡的开场与标签为源，兼容字段从卡片投影。稳定标识在创建或复制 Bot 时设置，各张角色卡自动显示同一个禁用值。头像引用随 Profile Version 固定，图片按 Bot 隔离存储于本地。[验收记录](../../reports/bot-profile/acceptance.md#bot-资料入口)

**D29 · Bot Profile 的角色卡与行为规范** `role_card` 保存卡片列表与生效卡 ID，`behavior_norms` 保存共享规范。开场、前言与有序的小节正文使用自由文本，常用标题是添加模板。V1 和原 V2 内容在读取时投影到新结构，已有版本的存储原文保留。草稿保存卡片和生效标记，发布追加版本，新会话读取当版的生效卡和规范，已有会话继续使用固定版本。润色使用独立只读 DSH 会话生成候选，采用后才修改编辑器正文。[验收记录](../../reports/bot-profile/acceptance.md)

**D28 · 开放 Chat 权限实时同步** 已发布的 Bot 权限应用到开放、仍授权且具备可核验原生登记的 Chat，正在执行的 PAO 轮次结束后同步。同步调用现有 `session/permission`，先持久化同步目标，回读原生投影后登记生效权限和事件，并更新未派发的调用。创建快照、原生 ID 和工作目录保留。完全访问须由 Owner 在现代发布或回滚中明确确认后才向现有会话应用。R0 Task 保留独立快照，迁移封存目录仍受操作系统写权限保护。此决策更新 D27 对已建立 Chat 的权限应用方式。[实测](../../reports/milestone-DSH-permissions.md#已有会话原地同步)

**D27 · DSH 原生权限** `BotProfile.model.dsh_permission` 保存已发布的 Bot 默认模式，并随模型进入版本化运行绑定。缺省及历史空值为 `read-only`。启用 `danger-full-access` 复用当前本机 Owner 入口，保存启用草稿及发布或回滚启用分别要求确认，草稿试运行按次确认。新 Chat 把自己的执行目录登记为 DSH 工作区，当前 R0 Task 在独立 Run 目录固定只读模式。Session 恢复仅核对目录和原生权限投影，发生漂移须显式重置。此决策替代 D18、D20 和 D24 中对所有新 Session 固定只读的约定。工具白名单、项目 ACL 和 Artifact 权限继续按各自原有策略处理。[定向验收](../../reports/milestone-DSH-permissions.md)

**BWC-7.6** D26 新根绑定目录归属，旧根按原权限清单可逆封存。备份同时锁定组织写入和各 Binding，保存独立 SHA-256 清单并校验恢复后的纳秒修改时间。 [验收记录](../../reports/milestone-BWC-7.6.md)

**BWC-7.5** D25 只有 Gateway 成功提交的输出可 promotion。新文件默认 Bot 私有，项目可见集合只收录 Owner 显式共享的产物。 [验收记录](../../reports/milestone-BWC-7.5.md)

**BWC-7.4** D24 发起 Session 与发送旧队列前均检查 read-only。Owner 与组织 Worker 通过 Gateway 提交文件，DSH 使用空工具集。 [验收记录](../../reports/milestone-BWC-7.4.md)

**BWC-7.3** D23 Owner 文件操作使用项目和可选 Session 范围、短期暂存、哈希校验及追加审计。按目录描述符操作，在 macOS 使用排他原子发布。 [验收记录](../../reports/milestone-BWC-7.3.md)

**BWC-7.2** D22 迁移使用独立目标、内容验证和单事务指针切换。旧根在 PAO 内只读，保留历史 DSH cwd。7.6 的 D26 在核验原权限后补上可逆的文件系统只读封存。 [验收记录](../../reports/milestone-BWC-7.2.md)

**BWC-7.1** D21 085 作为偏好和旧路径证据，086 为唯一根。重置递增偏好代次，保留文件和已有 Session 快照。 [验收记录](../../reports/milestone-BWC-7.1.md)

**BWC-7.0** D20 当前安装的受限桥拒绝按 Session 注册与撤销文件 provider。采用 Owner Gateway 路径，原生预设保持只读空工具集。 [验收记录](../../reports/milestone-BWC-7.0.md)

- D19（BWC-3）内置 Dolphin 报表 Bot 使用混合策略。「最近报表」「最新报表」交给项目报表服务，普通提问交给桌面 DSH。每条回复按实际调用显示来源。迁移 092 只自动升级已启用原生聊天且仅使用过固定服务的开放旧版会话。显式重置上下文时重新校验项目授权，并采用当前发布的 Profile。 [报表聊天验收](../../reports/milestone-BWC-3.md)

**BWC-6 桌面测试清理。** 会话归档与工作区登记分开处理。真实联调使用临时目录与独立组织数据。测试进程用桌面管理接口移除本轮新登记且属于测试目录的条目，产品 Runtime 仍使用 PAO 专用 socket。[联合验收](../../reports/milestone-BWC-6.md)

**BWC-6 · 迁移与联合回归。** 旧会话显式重置后才创建原生绑定。恢复已派发的调用时只核对原请求 ID，无法确认终态则保存 unknown_outcome。独立 CLI 单列。 [验收记录](../../reports/milestone-BWC-6.md)

**BWC-5 · Bot 管理与聊天控制台。** 组织目录只展示逻辑名称。来源标签区分 DSH Agent、Local Text、Deterministic Service 和 DEMO；实时进度取自已提交的原生事件。 [验收记录](../../reports/milestone-BWC-5.md)

**BWC-4 · 独立 Task Agent Session。** 既有 DEMO 和固定只读任务保持原契约。新任务绑定实际模型、权限、工作区、知识和 Skill 版本，单次派发，停机后按原生请求对账。 [验收记录](../../reports/milestone-BWC-4.md)

**BWC-3 · 真实多轮聊天。** 同一会话保留固定模型及原生上下文。重置显式归档并更换原生 ID，历史消息仍存。Worker 重启仅对账已派发请求，未知结果阻止重放。原生事件和最终文本分开持久化。 [验收记录](../../reports/milestone-BWC-3.md)

**BWC-2 · 桌面 Adapter 与 Session Registry。** 采用 pao-chat、read-only、空工具集，固定具体模型及推理强度。桌面只提供轮次事件和最终文本，不合成 token 流。恢复按原 requestId 查找已确认的结束记录，未知结果禁止自动重发。 [验收记录](../../reports/milestone-BWC-2.md)

**BWC-1 · 四名成员的持久工作区。** 组织根目录由 PAO_WORKSPACE_ROOT 指定，085 的 Studio 文件配置和已有文件保留。归档逻辑只读，保留产物和历史；不提供递归删除入口。Profile 副本按版本和 SHA-256 验证。 [验收记录](../../reports/milestone-BWC-1.md)

- D16（BWC-0）本地 `296fa1c` 和远端 `88aebf9` 在 `be1b7f0` 合并。保留已有桌面桥接、Studio、消息与 Invocation、业务服务和 Task Run。桌面模型目录、原生 RPC 以及历史本机 Qwen 验收只证明各自链路。Headless 的首次调用从其 `session` 事件取得 ID，接续使用相同物理 cwd 与 `--session-id`。组织侧成功还须校验同一 ID、结构化完成原因、退出码与真实回复。运行证据见 [DSH Headless Spike](../discovery/dsh-headless-spike.md)。
- D17（BWC-0）Headless 采用独立数据目录、服务端固定的组件允许列表、只读 preset、审批策略 never 和零模型工具。桌面登录与 Headless 官方 API 路由的认证边界分别处理。缺少模型身份时记录不可用。原生 resume 失败时保留旧记录并显式建立新 Session，以授权 Context Snapshot 恢复。SIGTERM 可退出 0 且没有 final，监督者须联合取消意图、结构化终态和进程组退出证据作判断。后续 Worker 对已派发且无法确认结果的执行使用 `unknown_outcome`。

- D01 采用 React、TypeScript、Vite、FastAPI、psycopg、PostgreSQL 与独立 Worker。开发库使用项目私有目录的 Unix socket，可复用外部 PostgreSQL DSN。组织事实及版本不依赖 DSH 插件存储。
- D02 桌面以单 Owner 环回服务开发，演示和服务模式显式切换。外部监听部署需要单独鉴权、TLS、隔离与备份验收。
- D03 报表先支持已核实格式的本地历史产物，读取白名单字段，重复归档用内容摘要去重。旧结果缺少 appname 不能严格证明范围，跳过并记录。真实采集单独验证。
- D04 采用基线中更严格的业务语义。版本、事件和字段差异见 CONTRACTS.md。原始文档中的“M0 后停下”等执行节奏以本次目标文件为准。
- D05 基础设施采用本机环回 API 8875 和前端 5173。默认端口 8787 被用户既有程序占用。Worker 与 API 共享 PostgreSQL，模型服务只使用私有 Unix socket。
- D06 自由文本对话选择可选的 Qwen2.5-0.5B-Instruct、固定量化文件和 llama.cpp。用于检验真实本地推理、流式事件、取消与恢复；模型不能使用文件、Shell、外部 URL 或业务工具。受验证的知识和统计由独立服务产生。源为 https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/9217f5db79a29953eb74d5343926648285ec7e67 。固定权重不纳入 Git。

- D07 Bot & Chat Phase 1 的契约差异、旧版本读取、图片存储和本机 Provider 见 [Phase 1 技术决策](../phase-1-bot-chat/DECISIONS.md)。
- D08 Studio 两层标签用于在原 15 个分区间定位，职责、人设和上下文的整段编辑映射到原有结构化字段。整段格式错误时暂停保存与切换，修正或在模式切换时确认丢弃。
- D09 使用私有 DSH Web 的原生 Workspace 和 Session RPC。Blueprint Studio 的编排示例可创建会话，其接口未在创建时应用预设权限。PAO 在组织 ACL 后创建以项目隔离的工作区，通过专用 Agent 预设和原生投影读回只读权限与工作目录。授权在队列执行和完成时重新检查，DSH 生成接入既有消息状态和 SSE。
- D10 DSHAgent 模型目录、启用状态和默认选择在插件页管理，建聊时固定模型选择并沿用发布的 Profile。PAO 的业务服务按原回复策略执行。DSH 延续自身会话历史，PAO 负责本轮指令与引用的预算，在关闭历史、显式提及及 Thread 等范围生成独立 DSH 会话。DSH 支持文字推理，图片由 PAO 保存和展示。
- D11 支持公开 GitHub 仓库或 DSH format 1 索引。保存来源只读取清单，安装固定名称、版本和提交，使用 DSH 原生管理器。安装默认停用，启用和卸载由所有者确认。
- D12 全站采用一套深色语义变量，DEMO 和本地共享。三个一级类别各自拥有二级分区并记住当前访问的分区。正文和列表在同一张卡内直接编辑，空的可选节通过添加按钮打开。
- D13 DSHAgent Provider 由 PAO 私有 DSH 的可路由模型目录提供。Bot 可选择跟随 DSH 默认或保留具体模型引用。迁移 083 注册原生 Runtime。沙盒快照保存实际 DSH 模型，发布后的会话创建时固定该选择并核对项目与只读权限。`pao-local` 是开发联调 Provider，使用 `PAO_DSH_LOCAL_MODEL=1` 显式启动。DeepSeek 账号和 API Key 由私有 DSH 自己管理。
- D14 迁移 084 将当前模型配置切换到桌面 DSH 默认，历史 Profile、消息和附件可继续查看。PAO 通过本机用户专用 Unix socket 访问同一个桌面 DSH 的真实目录、项目工作区及只读会话。模型管理在桌面 DSH 中完成。项目报表和其他确定性业务回复使用各自的业务服务。
- D15 Bot Studio 保留「跟随 DSH 默认」并允许从实时目录选择具体模型。已发布 Profile 和沙盒使用所选模型，具体型号只写入目标会话。现有 `dsh-agent-bridge` 提供私有 Unix socket，源码在 [dsh-plugins](https://github.com/zehon001/dsh-plugins)。

- D18 由 Owner 确认使用 Blueprint 桌面原生路径完成 BWC-1 至 BWC-6，保留独立 CLI 的验证结果。PAO 通过专用 socket 使用 pao-chat 预设和只读权限。Blueprint 的归档台账在 PAO 归入 PostgreSQL。归档旧 ID 仍可能出现在原生目录，后继会话分配新 ID。
