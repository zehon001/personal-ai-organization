# A1 Runtime Registry 实施方案

Owner 已批准 A1 开工。A1.1 在 `3c912b8` 合入 main，A1.2 主体审查通过。2026-12-04，A1.3 从该 main 建立分支，并在分支内纳入 A1.2 `aac0cc7` 后完成定向验收，等待 Owner 审查。A1.1 的审计基线为 `f87269d`，包含 Foundation Cleanup 和 Context Builder 最终修正。 [A1.3 验收](../../reports/agent-agnostic/A1.3-acceptance.md) · [基线与提交覆盖](../architecture/AGENT_AGNOSTIC_AUDIT.md#a1-实施基线) · [正式决策](DECISIONS.md#开工前补充决策)

## 实施范围与保护条件

A1.1 交付可查询的运行目录，A1.2 交付独立的 Bot Binding 容器、版本及授权预检，A1.3 交付 Adapter 契约与最小集成。每单元可以在其前置单元完成后独立验收。A1 通过新接口和旁路结构增加能力。正式 Chat、Task、隐含默认值、旧 DSH 路由和 Worker 派发继续沿用现行路径。执行解耦归 A2，原生配置迁移归 A3，领域扩展装配归 A4。

- A1.1 使用迁移 102 和 103，A1.2 预留 104。后续按顺序追加迁移，保存已执行版本原文及历史行为。
- DSH 是唯一需要对接的真实 Adapter。Codex、Claude、Cursor 接入和动态插件市场均在 A1 范围之外。逐轮 Adapter 仅登记在测试 Registry。
- 历史 Session、Message、Task Run、Artifact、现有 Workspace 和原生映射保留原数据。A1 不回写这些行，也不重写已经执行的 SQL Migration。现有 `bot_runtime_bindings` 及其引用继续使用迁移 087 和 089 的语义。
- A1 验证使用隔离 PostgreSQL 与临时 Workspace。原库及其 DSH 会话供只读对照，真实新会话验证如需写入则使用专用验收对象。Dolphin 生产资源无操作入口。证据只保存脱敏的版本、计数、指纹、能力和状态结果。 [当前 Session 约束](../../apps/api/087_agent_sessions.sql) · [历史不可变约束](../../apps/api/089_session_history.sql) · [DSH 既有契约](CONTRACTS.md#bwc-运行契约)

## A1.1 Provider、Type、Instance 和 Registry

|项目|实施与验收契约|
|---|---|
|数据模型|`AgentProvider` 和 `AgentType` 为内置静态目录。Type 关联 Provider、`adapter_id` 与契约版本。`RuntimeInstance` 保存 UUID、Owner、Type、稳定实例键、显示名、启用状态和内部连接引用。按 Owner/实例键唯一。声明能力和探测结果独立，实例不在线时仍能从目录读取声明。|
|数据库迁移|`102_runtime_registry.sql` 从旧配置登记一项稳定的 Desktop Instance。`103_runtime_adapter_registrations.sql` 保留已登记实例，用组合外键约束 Type、Adapter 和连接标识。服务启动从静态 Registry 幂等同步可登记组合。迁移只涉及运行目录，原生 Session 与 Workspace 沿用既有创建路径。|
|API|在 `/api/v1/agent-runtime` 下新增只读 `GET /providers`、`GET /types`、`GET /instances`、`GET /instances/{instance_id}` 和 `GET /instances/{instance_id}/health`。健康给出观测时间、状态与脱敏原因。`permission_mode` 表示支持配置原生权限模式，`observed_permission_modes` 列出有效观测中的可选模式。沿用旧 `/runtime/dsh/*`、`/runtime-adapters` 与 `/plugins/dsh-agent` 的形状及行为。|
|Service|Registry 通过稳定 Type ID 解析静态目录，按可信 Owner 查询已登记实例。按需调用限时只读探测，按实例返回结果，单个失败保留该实例及检查状态。复用当前 DSH 健康读取，Registry 列表可在实例离线时使用。|
|Adapter 接口|先接入 `describe(instance)` 与 `health(instance)` 的只读契约。A1.1 从现有 Desktop 探测实现获得状态，A1.3 完成统一端口。声明能力可被实例观测收窄。探测仅访问受控工作环境。|
|前端入口|在现有管理界面增设「运行目录」只读入口，展示 Provider、Type、实例、启用及健康。用不同状态区分此处未登记、未探测与暂不可用。DSH 插件及原生设置继续由原入口提供。|
|安全边界|沿用本机 Owner 入口与权限检查，服务端确定实例归属。公开 DTO 只返回元数据和脱敏诊断，连接细节及凭据由 Adapter 管理。探测仅针对已登记实例，不从请求体接收任意地址、路径或凭据。|
|定向测试|核对 Provider/Type 关联、实例 ID 与隔离、重复初始化、未知或跨 Owner 实例、健康就绪/断连/超时、声明能力与观测冲突。通过受控 DSH 接口验证探测只读，浏览器验证目录的就绪和离线状态。 [测试清单](#定向验证清单)|
|迁移与回滚策略|在隔离库模拟 101→102→103 和重复启动，核对存量表数据、迁移账本及实例 UUID。回滚恢复旧 API/UI 装配，保留数据库中的目录及登记记录。原 DSH 执行仍由既有路径处理。|
|Definition of Done|静态目录、实例详情和健康能从正常 API 读取，未知或不可达实例可区分。迁移可重放，历史行及原目录契约保持一致。界面实操截图与定向结果已收录。|

## A1.2 Binding 版本与授权

|项目|实施与验收契约|
|---|---|
|数据模型|新增 `agent_runtime_bindings`（稳定 Binding ID、Owner、Bot、Runtime Instance、启用状态及生效版本指针）、`agent_runtime_binding_versions`（版本 ID、序号、用途、范围限制、配置来源及审计元数据）与 `bot_agent_runtime_preferences`（同一 Bot 的默认/备用指针和修订）。Binding Version 追加写入，默认与备用需属同一 Bot、合法且彼此不同。一个 Instance 可供不同 Bot 的 Binding 引用。默认未选时新目录显示待配置。|
|数据库迁移|103 后追加 `104_agent_runtime_bindings.sql`。按同 Owner、同 Bot、同 Binding 的外键或事务校验约束归属，版本序号按 Binding 唯一。只从能明确识别为 DSH 的现行发布配置或运行绑定登记兼容关联。归属不明确的成员保留原执行路径。回填只写新增结构，既有 Session 外键继续指向旧 `bot_runtime_bindings`。|
|API|新增 `GET/POST /api/v1/bots/{bot_id}/agent-runtime-bindings` 及其 `/{binding_id}/versions` 的 GET 和 POST。`PUT /api/v1/bots/{bot_id}/agent-runtime-preferences` 接受 `default_binding_id`、`backup_binding_id` 与 `expected_revision`。列表返回指针、修订和版本摘要。写命令复用幂等回执和修订冲突检查，两条选择在同一事务中更新。旧 `/bots/{bot_id}/runtime-bindings` 继续返回旧记录。Task 的 Binding 入参和生产选路归 A2。|
|Service|Binding Service 校验当前 Owner、目标 Bot、实例、用途及有效范围。基于服务端的执行请求和固定 Profile 生成可校验的选择快照，包含 Bot、Instance、Binding Version、Profile Version、配置来源及本次组织授权。快照的有效值用当前策略和既有配置解析。A1 通过服务验收核对固定版本，A2 才将快照接入新 Session/Invocation。|
|Adapter 接口|绑定预检从 Registry 读取实例能力和健康。可评估默认与备用，按七类错误决定是否允许备用。DSH 所用原生模型、权限、工具和 Session 参数仍来自旧 Profile 或运行快照。新版本登记兼容来源及约束，A3 才接管原生字段。 [配置归属](../architecture/AGENT_DOMAIN_MODEL.md#binding-版本与配置所有权)|
|前端入口|在 Bot 管理的「运行绑定」区展示新增 Binding、独立版本及默认/备用配置，保留既有运行绑定历史入口。管理员只操作允许的实例和组织用途。旧模型、权限、角色卡与 Studio 发布仍使用原入口。|
|安全边界|Binding 只收窄既有授权。预检同时检查 Owner、Bot 生命周期、项目 ACL、Profile 限制、允许用途和实例归属。先授权再读取幂等回执。共享 Instance 时本次快照、组织主体及作用域相互隔离。组织作用域的 Binding 执行也须按组织范围提供上下文。界面选择和外部 ID 只表达意图，服务端决定可用范围。|
|定向测试|覆盖一 Bot 多 Binding、共享 Instance 的两个 Bot、并发改默认/备用和旧修订拒绝、不可变版本、重复提交及越权。验证显式选择、权限拒绝、配置错误、限流及未知结果的预检决策。断言改新默认、发布新 Binding Version 后原 Session 仍回读旧绑定及权限快照。 [测试清单](#定向验证清单)|
|迁移与回滚策略|验证 101→102→103→104 的隔离升级及重放。以旧表逐行指纹核对保护范围，检查跨 Owner/Bot 外键和历史读回。撤回新版入口时让原装配继续用旧绑定。需要撤销 A1 配置选择时恢复指针或追加版本，保留原审计和兼容关系。|
|Definition of Done|一个 Bot 可有多条 Binding。两个 Bot 可共享 Instance 且无法互选 Binding。默认/备用及组织授权由服务端校验，固定版本可回读。当前 Chat/Task 和历史实体均沿既有路径运行。API 定向结果、迁移指纹和管理界面截图已收录。|

## A1.3 Adapter 契约、DSH 兼容和逐轮验证

|项目|实施与验收契约|
|---|---|
|数据模型|交付应用内 `AgentRuntimeAdapter`、能力声明、执行准备输入、回执及七类错误的中立形状。PAO 标识与原生映射可独立表达，原生 Session ID、cwd 与 Workspace 投影按能力可空。受控 Adapter 使用测试专用 Type 和 Instance。|
|数据库迁移|复用 A1.1、A1.2 的结构。本单元没有新应用表或历史行转换。逐轮测试使用隔离库的目录和 Binding，基础调用标识由测试夹具提供。正式执行账本的外键调整及新写入归 A2。|
|API|为新 Registry 的实例详情与健康采用统一能力和错误形状。保留旧 DSH 健康、能力及会话 DTO。最小集成从应用内 Service 调用 Adapter，生产 HTTP 不开放测试派发入口。|
|Service|按 Instance 找到已登记 Adapter，读取 A1.2 的授权与版本快照后准备调用。将原生证据转换为稳定状态和错误类别。正式 Chat/Task 继续使用原函数及 Worker，A1 服务只用于目录、预检和受控验收调用。|
|Adapter 接口|统一 `describe`、`health`、`prepare`、`invoke`。Session 创建或核验、Resume、Interrupt、查结果、归档、权限更新各按能力提供。DSH 封装复用现有 Desktop 接口及私有 socket、模型/权限核验、附件与回执语义。逐轮 Adapter 只支持合成文本输入与输出，声明无原生 Session、无 Workspace 投影、无 Resume 和 Interrupt。 [中立接口与七类错误](../architecture/AGENT_ADAPTER_CONTRACT.md)|
|前端入口|运行目录显示能力、限制和标准化错误。对不可用或未知能力展示实际状态，逐轮测试实现仅在受控验证环境可见。现有会话操作、插件、Bot Studio 与 Task 界面继续使用原契约，通用操作改造归 A2/A5。|
|安全边界|保留 DSH 原生登记和实际 cwd、预设、权限核验，旧会话绑定及工具权限各自隔离。标准 Adapter 对外只显示脱敏错误。仅已授权、获有效的调用上下文能通过 `prepare`。`unknown_outcome` 对同一 Invocation 冻结自动换 Agent 与重复派发。|
|定向测试|从 Registry 按测试 Binding 找到逐轮 Adapter，使用 PAO 标识完成隔离调用，断言原生 ID 和 Workspace 投影可空。继续一轮时提供 PAO 输入，未实现的 Resume 和 Interrupt 返回能力限制且没有重放。另对 DSH 运行目录、原生权限声明、已有映射、原回执恢复以及已验收的权限同步做回归。 [测试清单](#定向验证清单)|
|迁移与回滚策略|封装保留旧 DSH 入口及 DTO，先比较同一受控输入在新旧接口看到的能力与权限状态。撤回新端口时恢复旧装配。新旧历史记录的引用可继续解析，隔离测试不改生产或原始开发数据。|
|Definition of Done|Registry→授权 Binding→Adapter 的最小集成通过。DSH 专项受控回归通过，原生实机复验有独立证据或明确待验状态。逐轮路径无 DSH Session/Workspace 依赖，正确反馈能力限制。无新代码路径接管 Chat/Task 或改写历史。能力界面已实际验证并留图。|

## 定向验证清单

以下仅定义实施后的验证。每组留出数据、运行方式和断言结果。库迁移指纹、受控适配器和真实本地 DSH 分别留证。已有用例只运行下列范围或等价定向选择。新文件名供 A1 实施使用。

|阶段|验证范围|关键断言和可复用入口|
|---|---|---|
|A1.1|Registry、Instance 查询及健康|`test_a1_runtime_registry.py` 已通过。验证实例可见性、迁移幂等、健康 ready/unknown/unavailable、独立超时和能力状态收窄。只读请求无 Workspace 或 Session 创建副作用。 [实际执行记录](../../reports/agent-agnostic/A1.1-acceptance.md#定向验证)|
|A1.2|多 Binding，默认/备用与历史版本|`test_a1_runtime_bindings.py` 已验证多条绑定共存、指针与修订、幂等命令、版本追加和历史不可变。 [定向验收](../../reports/agent-agnostic/A1.2-acceptance.md#定向验证)|
|A1.2|越权拒绝、共享实例隔离、备用决策|同一 Instance 两个 Bot 分别预检，跨 Bot 绑定、项目撤权和未获批准用途先拒绝。对七类错误逐个验证默认不可用或缺必需能力才有备用机会。显式指定、已派发、`unknown_outcome` 时断言备用和重复派发计数为零。|
|A1.3|Adapter 最小集成及逐轮差异|`test_a1_agent_adapter_contract.py` 已沿 Registry、Binding、`prepare` 和 `invoke` 完成两次逐轮调用。在 DSH Socket 缺席且 DSH 探测槽被占用时，逐轮实现仍正常运行。原生 Session、原生 Workspace、Resume 和 Interrupt 的限制分别验证。 [定向验收](../../reports/agent-agnostic/A1.3-acceptance.md#定向验证)|
|A1.3|DSH 声明、现有会话及权限|用受控原生接口验证声明及健康中的读回限制。复用下表用例核对实际 cwd、固定与生效权限、旧映射、原 request ID 及历史保真。桌面可用且已获本机验收授权时，使用隔离测试会话单列实机结果。|
|各单元|迁移与浏览器操作|对照 101 恢复副本逐项核对历史表及 payload 指纹、约束和幂等。界面验证运行目录健康状态、Binding 版本及默认/备用更改、缺能力提示，按该单元提交截图。|

|已有回归入口|A1 读取或复验的边界|
|---|---|
|[原生目录和权限](../../tests/test_dsh_agent.py#L226)|优先选 `test_native_workspace_and_permission_are_verified`、`test_native_permission_mode_and_workspace_are_pinned`、`test_update_existing_native_session_requires_scope_and_readback`。|
|[旧 Session 与原回执](../../tests/test_bwc8_recovery.py#L39)|优先选 `test_external_session_replacement_keeps_history`、`test_running_external_archive_checks_original_request`。|
|[开放会话权限界面](../../apps/web/tests/dsh-permission.spec.ts#L162)|核对同一旧会话显示生效权限与创建时权限。权限同步与新目录能力状态各自可读。|
|[Context Builder 与指令](../../tests/test_chat_prompt.py#L33) · [历史指令回放](../../tests/test_profile_instructions.py#L434)|核对必需内容在可选项全关时仍加载，以及迁移后历史原始指令和命令回执可读。|
|[桌面 DSH 实机入口](../../tests/test_bwc_live.py#L20)|按需只选 `test_native_permission_snapshots_and_execution_roots` 与 `test_native_adapter_leases_resume_and_cancel`，使用隔离的会话、Workspace 和数据库。|

A2 另用正常 Conversation、Chat 与 Task Worker 端到端验证 PAO Session 和 Artifact。A1 最小集成证据只证明接口、实例和选路隔离。 [A2 逐轮验收](PLAN.md#逐轮-adapter-验收) · [需求追踪](TRACEABILITY.md#a1-开工与验收追踪)
