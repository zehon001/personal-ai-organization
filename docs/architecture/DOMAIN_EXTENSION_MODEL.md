# PAO 业务扩展模型

普通 Bot 保有身份、Profile、职责、会话、组织资产、Workspace 与 Agent Binding。Bot 可采用共享的版本化 Skill，并在各自的项目权限下使用获准的 Tool 和 Capability。报表、调查、知识问答和文档摘录通过 Capability 接入 Chat、Task、Approval 及事件链。首期可选集成采用仓库内静态登记，沿用 PostgreSQL 和当前部署拓扑。 [V2 模块边界](../../Personal_AI_Organization_V2_Spec/02_architecture/01_system_architecture.md) · [A4 决策](../implementation/DECISIONS.md#adr-a4-01--capability-与通用审批边界)

## 扩展依赖与注册

|组成|责任与依赖|
|---|---|
|PAO 组织服务|提供 Bot、项目 ACL、Workspace、消息、Request/Task、审批、预算、幂等、Artifact/Evidence、知识与评估的稳定接口。业务扩展通过授权上下文调用。|
|Skill 和 Tool|Skill 是可共享、采用和迭代的组织资产。Tool 是 Bot 可在具体授权下选择调用的工具。关联 Capability 的 Tool 走同一授权和 Invocation 边界。|
|Capability 声明|由组织服务或提供可复用实现的 Extension 以稳定 ID 和版本登记。包含用途、输入输出、作用域、风险、权限、数据读写、来源和可选的 Agent 能力要求。按需登记意图匹配器、事件订阅、评估器和 UI 入口。|
|Capability Binding|PAO 记录对 Bot 的显式授权，关联 Capability ID/Version、允许作用域、动作与授权状态。Profile 的能力引用供配置选择，执行时核验有效绑定。激活、换版本、撤权均审计。|
|Domain Extension 实现|拥有业务 DTO、数据表、查询/验证规则、外部只读采集、证据类型、界面文案和评估数据。执行输入采用 PAO 已认证的 Owner/Bot、作用域、Capability Version、调用 ID 和授权对象。|
|组合入口|API 和 Worker 使用同一仓库内注册清单和启用配置。静态注册标明可用扩展，实际挂载按 Owner 启用状态。前端读取已启用且有权可见的 UI 入口。|

Capability 与 Adapter 能力通过执行要求关联。比如 `sdk.qa.lookup` 表达一个组织可授权的业务动作。Runtime 的图片输入和原生会话继续属于执行环境条件。确定性业务可直接调用 PAO 服务。将来允许 Agent 触发已登记 Capability 时，继续通过 PAO Tool Gateway 逐次鉴权和记录，项目和执行主体均取自可信上下文。[Adapter 能力](AGENT_ADAPTER_CONTRACT.md#能力和限制) · [现有项目授权](../../apps/api/db.py#L68)

## Chat、Task 和治理执行

1. Chat 解析 Conversation、Thread、接收 Bot 和固定 Profile，查验当前 ACL 和生命周期。选择显式 Capability 或运行无副作用的意图匹配。匹配器只使用本轮输入和已授权的范围。先在能力声明的范围内过滤候选，再查业务数据。需要项目且缺少有效范围时请求澄清，多条规则冲突时可要求显式选择。
2. 有匹配项时登记 Capability Invocation，调用有作用域的 handler。统一结果使用 `handled`、`needs_input`、`not_applicable`、`blocked`、`failed` 等。匹配后业务失败、缺权限或数据未知按其确定语义保存。只有 `not_applicable` 且路由明确配置允许时才转入 Agent 回复。成功使用结构化结果带回文本、来源和授权的证据引用。对话编排按通用规则持久化消息、来源和事件。
3. Task 继续使用 Request、Task、Run、attempt、审批、租约和幂等。短小且同库的操作可以在同一事务提交业务记录和事件。耗时、跨系统或有副作用的操作由 Worker 按固定 Capability/Adapter 及版本执行，采用明确的接收、结果和核验协议。领域结果通过 PAO 的 Artifact/Evidence 服务提交。可交付文件仍受 Workspace Gateway 约束。
4. 组织治理服务按通用的执行主体、资源、作用域、动作、参数摘要、有效期及执行窗口管理 Approval。领域扩展决定证据是否足以提出变更、目标是否合法、如何验收与回滚。发布保持独立审批和证据链。外部写入和发布须按其自身 PAO 授权路径执行。沙盒测试以回滚事务或能力明确提供的无副作用 dry run 运行，输出保留可核验来源。 [Task 状态机](../implementation/CONTRACTS.md#任务与恢复) · [当前沙盒事务](../../apps/api/bot_studio.py#L765) · [当前变更与发布](../../apps/extensions/governance.py#L75)

新增专业成员时由 Owner 创建普通 Bot、发布 Profile、采用 Skill、配置项目范围和 Agent Binding，按需授予 Tool 或 Capability。多个成员可共享 Skill 或 Capability，同时维持各自的身份、资产及有效授权。只有项目需要新的外部接入或可复用服务实现时才登记 Extension。Chat、Task 和 Approval 使用稳定的能力契约、可信资源及权限。

## Dolphin、SDK 和其他当前场景的拆分

|模块或场景|迁移目标|兼容验收条件|
|---|---|---|
|Dolphin 数据接入|可选接入提供共享报表查询、时间窗快照和日志解析，按应用、平台、窗口和来源过滤。Dolphin 报表和调查成员可按独立授权共享能力。|保留原报表和调查的 ID、项目、来源与证据。根因需要独立证据，证据不足显示未知及所需资料。已选 Agent 承接成员的普通提问。|
|研发变更与发布试演|先保留与 Finding 和沙盒标签耦合的 handler 及表，批次、票据、执行/回滚、发布计划各按原模型留痕。共用组织审批和授权。|原参数摘要、执行环境、窗口、验证、回滚和发布证据可逐层核验。历史记录和 ID 按原关系读取。|
|跨项目 SDK QA|普通成员通过 Profile、组织 Skill 和授权使用共享的项目问答、知识缺口以及确认／修订服务。|用实际授权的项目和 Bot Capability 先过滤。范围不明确时澄清，未命中产生按项目和问题范围去重的缺口。缺口写入纳入重放保护和审计，保留已确认记录的证据和历史版本。|
|总助手|项目任务进度是通用 Capability，可独立挂到任意获准 Bot。Dolphin、SDK 意图可以配给示例总助手，必要时按授权代理给处理能力。|原示例继续回答任务进度、已授权项目的报表及 QA。每次委派核查调用方与被委派方的实际范围，并保存归属。|
|文档摘录|将文档输入和证据提取登记为共享能力。Automation 通用层保留触发、预算、全局停止和幂等，Growth 通用层保留评估及反思。|同一文档和周期产生相同来源指纹。Sharing 通过产物的输出契约及证据校验判断资格。|

业务页面经 Capability UI 和获授权的服务资源装配。切换 handler 时保留检索前的 ACL 检查和旧消息、来源、缺口去重、权限撤销、调查与发布历史。现有 Dolphin／SDK 的脚本、fixture 和真实验收继续覆盖各自使用场景。 [A4 切换与验收](../implementation/A3_A6_FINAL_ROADMAP.md#a4-领域能力扩展)

## 可选 Demo Pack 与历史迁移

新安装默认只初始化 Owner 和 PAO 组织核心。Dolphin、SDK 项目、四个示例 Bot 与业务扩展在默认引导后均未创建或启用。业务扩展由 Owner 显式启用。可选 Demo Pack 随仓库提供，描述示例项目、四个普通 Bot、Profile、能力引用及合成示例数据。安装记录 Pack 版本、稳定条目键和回执，重复安装可安全回读原结果。授权和运行实例由 Owner 明确配置。浏览器只读 DEMO 继续使用自己的合成数据，与 Pack 安装、真实本地资产和实时服务分别标注。 [A5 交付](../implementation/PLAN.md#a5-空白安装可选-demo-pack-与通用-ui)

已有数据库沿原身份保留 Bot、项目、Profile、ACL、消息、业务证据与关联。前向迁移按既有授权建立 Skill 采用、Tool Grant 与 Capability Binding。历史 Migration 的源码、编号和审计记录归档。A5 用相同的最终结构验证独立空白引导和一次性离线导入。 [空白数据库验收](../implementation/PLAN.md#空白数据库验收)
