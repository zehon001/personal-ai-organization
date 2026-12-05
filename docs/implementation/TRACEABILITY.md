# 需求追踪

基线 112 将 REQ-06 及 REQ-07、REQ-10 中的报表、专属调查、日志取证和发布演练移出正式产品。项目问答、审批、任务、Artifact、Evidence 仍通过通用入口验收。现行与历史范围见 [整理验收](../../reports/repository-cleanup.md)。

REQ-13 的现行备份与旧快照转换使用独立库。普通测试的启动路径只使用 112，旧版本由固定提交中的离线工具转换。 [恢复手册](../recovery.md)

## A0 架构决策与验收追踪

A0 的证据为源码审计和当时的验收对照。下表沿用 V2 需求编号。已验收阶段的记录适用于当时范围，A3～A6 的完成条件见本页最终验收追踪。 [A0 报告](../architecture/AGENT_AGNOSTIC_AUDIT.md) · [68 项耦合](../architecture/COUPLING_INVENTORY.md) · [最终验收追踪](#a3a6-最终验收追踪)

|要求|V2 需求与 ADR|实施阶段|验收证据要求|
|---|---|---|---|
|多 Agent Binding、共享实例、默认和备用、Task 显式选用|REQ-02/04/05/14 · [ADR-A0-01](DECISIONS.md#adr-a0-01--bot-与-agent-分离)|A1 运行目录与绑定，A2 执行选择|默认及备用按预设顺序生效，Task 只可选当前 Bot 的获授权 Binding。同实例两个 Bot 的 Session、文件及权限分别核验。|
|原请求对账和确定性回退|REQ-05/14 · [ADR-A0-08](DECISIONS.md#adr-a0-08--adapter-错误分类) · [ADR-A0-09](DECISIONS.md#adr-a0-09--错误与备用-agent-选择)|A1.2 选路预检，A1.3 错误映射，A2 执行接入|默认实例预检不可用或缺必需能力时，符合规则的新计划可用备用。覆盖七类错误、显式选择及派发阶段。`unknown_outcome` 只核验原调用，重复派发次数为零。|
|固定 Profile、Binding 与有效权限，切换保留组织资产|REQ-02/04/08/09/13/14 · [ADR-A0-01](DECISIONS.md#adr-a0-01--bot-与-agent-分离) · [ADR-A3-01](DECISIONS.md#adr-a3-01--profile-和-binding-的配置所有权)|A2 Session 及代次，A3 配置分离|读取同一 Bot Identity、固定 Profile Version、Memory、Knowledge、Artifact 和来源。对比旧 Session 快照、原权限变更审计与撤权行为，验证新 Profile 拒绝厂商字段。|
|普通 Bot 的 Skill、Tool 和 Capability|REQ-02/06/07/08/10/11/12 · [ADR-A4-01](DECISIONS.md#adr-a4-01--capability-与通用审批边界) · [ADR-A0-10](DECISIONS.md#adr-a0-10--domain-extension-可信调用上下文)|A4 通用使用和授权|验证成员独立身份、配置和资产，多个 Bot 可获准使用同一 Skill 或 Capability。PAO 注入主体、Capability Version、Project ACL 与 Invocation，在检索前拒绝越权、撤权及伪造主体或审批作用域。|
|空白引导、Demo Pack 生命周期与通用 UI|REQ-02/03/04/05/13 · [ADR-A0-04](DECISIONS.md#adr-a0-04--空白引导与可选-demo-pack) · [ADR-A0-06](DECISIONS.md#adr-a0-06--以逐轮-adapter-和空白安装验收边界) · [ADR-A0-11](DECISIONS.md#adr-a0-11--demo-pack-生命周期与数据保全)|A5 空白安装与 UI|从全新 PostgreSQL 核对默认空组织并创建 Bot、项目、Conversation、Task、Workspace。单列 Pack 装配、重放、升级、停用及卸载，核对历史数据和 Owner 修改。 [验收步骤](PLAN.md#空白数据库验收)|
|存量数据保真|REQ-02/04/05/06/07/08/10/13/14 · [ADR-A5-01](DECISIONS.md#adr-a5-01--空白基线离线导入和-demo-pack)|A1/A2 历史增量核验，A3/A4 切换，A5 离线导入|比对原身份、Profile、ACL、消息、资产、证据和文件指纹。原迁移账本归档，保留旧 Session、Run、队列及未知结果的原身份。|
|受控逐轮 Adapter 集成验收|REQ-02/04/05/13/14 · [ADR-A0-06](DECISIONS.md#adr-a0-06--以逐轮-adapter-和空白安装验收边界)|A1.3 最小集成，A2 端到端回归|两阶段都验证无原生 ID、无 DSH Workspace、无 Resume/Interrupt 和能力限制。A2 另经正式 PAO Session、Conversation、Task Run 与 Artifact 验收。 [A1 定向验证](A1_RUNTIME_REGISTRY.md#定向验证清单) · [A2 验收步骤](PLAN.md#逐轮-adapter-验收)|
|A1～A6 阶段门槛与 Codex 作为第二个真实 Agent|REQ-02/04/05/14 · [ADR-A0-05](DECISIONS.md#adr-a0-05--冻结-a1a6-与第二个真实-agent)|A1～A6 顺序实施，A6 实机验收|验证 A1～A5 的阶段报告。DSH 与 Codex 在同一组织并存，各自有实机能力与限制证据。Codex 通过通用 Chat/Task 契约产生可核验的结果与产物。|

## A1 开工与验收追踪

A1.1、A1.2、A1.3 已依次通过 `3c912b8`、`7220744`、`1fcbbb1` 合入 `main`。 [A1 方案](A1_RUNTIME_REGISTRY.md) · [A1.3 阶段验收](../../reports/agent-agnostic/A1.3-acceptance.md)

|工作单元|需求与决策|定向验收与保留条件|
|---|---|---|
|[A1.1](A1_RUNTIME_REGISTRY.md#a11-providertypeinstance-和-registry)|REQ-02/03/14 · ADR-A0-01、ADR-A0-05、[ADR-A1.1-01](DECISIONS.md#adr-a11-01--静态运行目录与实例健康)|已通过定向验收。102→103 保留 94 张已有表的数据及 DSH 实例 UUID。第二种受控 Adapter 通过静态注册进入目录，未获准组合及撤出代码的登记均被拒绝。覆盖 Owner 隔离、探测有效期、只有 `read-only`、多个权限模式及旧 DSH 聊天和权限回归。 [A1.1 验收](../../reports/agent-agnostic/A1.1-acceptance.md)|
|[A1.2](A1_RUNTIME_REGISTRY.md#a12-binding-版本与授权)|REQ-02/04/05/13/14 · ADR-A0-01、ADR-A0-07、ADR-A0-09、[ADR-A1.2-01](DECISIONS.md#adr-a12-01--绑定版本与授权预检)|定向验收覆盖多 Binding、不可变版本、默认/备用、共享 Instance 的作用域隔离、七类错误、并发修订及撤权后拒绝幂等重放。迁移 104 保留旧 `bot_runtime_bindings` 和历史实体指纹。新增选择及版本与既有 Session 的权限快照相互独立。 [A1.2 验收](../../reports/agent-agnostic/A1.2-acceptance.md)|
|[A1.3](A1_RUNTIME_REGISTRY.md#a13-adapter-契约dsh-兼容和逐轮验证)|REQ-02/04/05/14 · ADR-A0-06、ADR-A0-08、ADR-A0-09、[ADR-A1.3-01](DECISIONS.md#adr-a13-01--adapter-准备与调用边界)|定向验收覆盖 Registry→Binding→prepare→invoke、无 DSH Socket 的独立逐轮调用、原生 Session 和 Workspace 可空、Resume 与 Interrupt 不支持、七类错误及备用边界。DSH 原生 Session、三种权限、附件与原请求恢复通过定向回归。 [A1.3 验收](../../reports/agent-agnostic/A1.3-acceptance.md)|

## A2 执行链路接入与验收追踪

A2.0 已通过 Owner 主体审查。A2.1～A2.6 在 107 上完成联合验收，统一账本、原生复用、Prompt、缓存及权限约束均有真实或受控证据。2026-12-05 核对远端 `main@1653f106f117f8b89bacd014b3cb799b45146c82`，确认联合验收与 Task 风险收尾均已合入。 [详细规格](A2_AGENT_EXECUTION_INTEGRATION.md) · [联合验收](../../reports/agent-agnostic/A2.6-acceptance.md)

|阶段|需求与决策|证据和验收|
|---|---|---|
|A2.0 · 执行基线|REQ-02/04/05/13/14 · [A2 决策](DECISIONS.md#a2-实施决策)|八个执行环节、正式 DSH 调用、四张时序图、101→104 隔离升级和历史未知调用保真已通过 Owner 主体审查。|
|A2.1 · 执行核心与 Registry|REQ-02/04/05/13/14 · ADR-A0-08/09 · [ADR-A2.1-02](DECISIONS.md#adr-a21-02--session-registry-提前作为执行基础)|105 迁移、单一账本、正式 Chat 与 Task、受控原生三轮复用和重启、逐轮无原生资源、固定 Profile、幂等、权限及原请求核验已验证。真实桌面列入联合验收。 [定向证据](../../reports/agent-agnostic/A2.1-acceptance.md)|
|A2.2 · Session Registry 验收|REQ-02/04/05/13/14 · [ADR-A2.2-01](DECISIONS.md#adr-a22-01--显式换绑与恢复)|定向验收换绑及失败回滚、Thread 隔离、固定映射、原生失效、无 Resume 与未知结果保护。 [验收报告](../../reports/agent-agnostic/A2.2-acceptance.md)|
|A2.3 · 正式 Chat|REQ-03/04/13/14 · ADR-A2-01/02|双模式实拍通过。真实 DSH 三轮固定同一原生 ID，Worker 重启和普通刷新后继续。受控逐轮在无 Socket 下经正式 API 和 Worker 完成多轮、换绑及附件。定向核验重试分界、停止能力和原请求。 [验收与实拍](../../reports/agent-agnostic/A2.3-acceptance.md)|
|A2.4 · 正式 Task|REQ-05/10/13/14 · ADR-A2-01/02/03|真实 DSH 和受控逐轮分别通过正式 Worker、显式 Binding、独立 Run/Session 和 Chrome 交付。验证 Gate、Workspace 校验及原 Invocation 回执、Artifact/Evidence 原地恢复。 [验收与实拍](../../reports/agent-agnostic/A2.4-acceptance.md)|
|A2.5 · 事件和状态|REQ-03/04/05/13 · ADR-A2-02/03|107 验收 Session/Invocation 归属、来源去重、迟到保护、Outbox 授权、SSE 游标、Chat 和 Task 状态及能力动作。真实 DSH 工具事件与受控片段分别验证，缓存缺失显示未知。 [验收与实拍](../../reports/agent-agnostic/A2.5-acceptance.md)|
|A2.6 · 联合验收|REQ-02/03/04/05/10/13/14 · ADR-A0-06、ADR-A2-01/02/03|13 项通过。真实 DSH 三轮及原生权限和缓存，受控逐轮和能力限制，Workspace 及 101→107 历史迁移均有单独证据。收尾定向核验 R0 只读任务的审批等待与获批执行，以及已获批 R1 在创建 Run 前阻塞。 [逐项结果](../../reports/agent-agnostic/A2.6-acceptance.md#13-项联合验收) · [收尾核验](../../reports/agent-agnostic/A2.6-acceptance.md#task-风险与审批收尾)|

## A3～A6 最终验收追踪

阶段结果以实际验收记录为准。证据应记录基线提交、数据来源、操作及结果，附实际浏览器截图和数据核验。A4 按 Owner 修订的成员、组织资产和扩展边界验收。 [实施规格](A3_A6_FINAL_ROADMAP.md) · [当前实施决策](DECISIONS.md#a3a6-最终实施决策)

A3 的双版本配置、预览、权限与历史归档已完成实机和隔离数据库验收。 [逐项结果和截图](../../reports/agent-agnostic/A3-acceptance.md)

A4 的共享采用、可信执行、通用审批和业务证据链已通过隔离 API／Worker 与真实 Chrome 验收。开发备份在 110 校验，源库和 Workspace 保留。 [A4 验收与设计修正](../../reports/agent-agnostic/A4-acceptance.md)

A4 合并前核验相同成员和请求的不同文档、固定版本及执行窗口。普通 hybrid 文本进入 Agent，显式项目问答按授权登记缺口。Chrome 在决策前核对实际票据并经独立 Worker 交付。 [审批与普通成员复验](../../reports/agent-agnostic/A4-acceptance.md#合并前任务审批与普通成员复验)

A5 已通过空白组织和 Demo Pack 的独立 Chrome 验收，并核对三种历史快照的组织、证据、文件、原调用和 Outbox 指纹。 [A5 分项结果](../../reports/agent-agnostic/A5-acceptance.md)

A5 合并前复验移走了合成源组织的文件根。正式预览和下载按历史工作区代次读取，并保留源路径审计。已发布 Profile、历史版本和草稿引用的头像均完成恢复。 [跨机器恢复证据](../../reports/agent-agnostic/A5-acceptance.md#合并前跨机器恢复复验)

A6 已在同一真实组织核验 DSH 与 Codex 的两种原生映射、显式换代、独立 Worker、产物和 Evidence。GPT 推理在本机 App Server 有真实回执。原请求核验、工具边界、用量和历史导入均有定向复验。 [A6 五类证据与九项架构核对](../../reports/agent-agnostic/A6-acceptance.md)

A6 合并前在真实 Codex 上注入已受理但缺少 Turn ID 的两个故障。以固定账号、原 Thread、客户端标记和已派发输入只读核验。跨页歧义保持待核验，清晰的无阶段终稿可交付，消息模型沿用固定 Session。 [原轮次与模型证据](../../reports/agent-agnostic/A6-acceptance.md#合并前原轮次与模型复验)

A6 长 Thread 回归构造 201 轮和 21 页。只有完整遍历后的唯一匹配才补回 Turn 映射。末页歧义或循环游标保留待核验，三种场景的原生派发次数均为零。 [分页与 DSH 回归](../../reports/agent-agnostic/A6-acceptance.md#长-thread-分页收尾)

|阶段和验收项|V2 需求|完成所需证据|
|---|---|---|
|[A3 · 双版本配置](A3_A6_FINAL_ROADMAP.md#a3-分离-profile-与-agent-binding)|REQ-02/03/04/14|以 API、DB 和 Chrome 验证两套配置各自发布、差异、回滚、撤权与并发。有更新的发布版时，换绑沿用固定 Profile，重置可采用新版。无 Agent 可发布 Profile，厂商配置请求被 Profile Schema 拒绝。|
|A3 · 编辑、预览与删除|REQ-02/03/04/13/14|真实 DSH 验证角色卡、规范、必需指令、只读沙盒、润色候选、Chat／Thread、权限与 R0 回归。对比历史 Profile、指令字节、旧权限快照及原请求指纹。确认旧配置来源、兼容 DTO 和目录路由已下线。|
|[A4 · 普通 Bot 与共享资产](A3_A6_FINAL_ROADMAP.md#a4-领域能力扩展)|REQ-02/04/06/08/10/11/12|用 API 和 Chrome 创建新 Bot、发布 Profile、采用 Skill 并授予 Tool／Capability。以 Dolphin 和 SDK QA 成员验证共享同一版本、各自身份与资产、隔离和独立撤权。创建额外专业成员的过程只使用组织配置。|
|A4 · 可信执行与通用审批|REQ-04/05/06/07/10/12|验证固定版本和实际主体，越权、撤权和伪造请求在检索前拒绝。核对 Invocation、Evidence、幂等、Outbox、通用审批和能力失效。停用或移除可选登记后验证通用执行。|
|A4 · 业务服务与原有设计修正|REQ-03/06/07/08/10/11/12/15|核验报表窗、未知根因、修复与执行及发布证据、SDK 缺口去重、文档摘录、自动化与评估。阶段报告列出从按示例 Bot 划分扩展到按可复用服务划分的修正，核对固定分支及旧路由的删除。上游正式调查编排仍按 REQ-15 跟踪。|
|[A5 · 空白与可选 Pack](A3_A6_FINAL_ROADMAP.md#a5-空白安装与-demo-pack)|REQ-02/03/04/05/12/13|从空库和空根两次启动，只存在组织基础。实际操作创建 Project、Bot、Profile、ACL、Chat、Task 和 Workspace，使用显式受控绑定交付。另库验证 Pack 安装、重放、升级、停用、恢复及卸载，历史和 Owner 编辑受保护。|
|A5 · 存量离线导入|REQ-04/05/06/07/08/09/10/11/12/13/14|隔离副本导入同一最终基线，核对组织、知识经验、聊天、Artifact、Evidence、指令、Workspace 文件和审计关联指纹。逐项核验原派发身份、未知状态、Outbox 和恢复证据。|
|[A6 · 同 Core 双真实 Agent](A3_A6_FINAL_ROADMAP.md#a6-接入真实-codex)|REQ-02/03/04/05/08/13/14|同组织实际运行 DSH 与 Codex 的 Chat、Thread、Task、Worker、Artifact 及事件。显式换代保留同一 Bot、固定 Profile、Memory、Knowledge、Artifact。变更范围显示 Codex 通过新增 Adapter 和登记接入。|
|A6 · 真实能力与边界|REQ-04/05/10/14|按真实版本提供 Session、Resume、Interrupt、Workspace、权限和用量矩阵。区分未派发、停止请求、确认终态和原结果待核验。证据覆盖隔离、撤权、R0 Gate、无能力及断连后的回执保护。|

## 历史需求与验收记录

**Foundation Cleanup 1.0 · 必需上下文复核** REQ-02/03/04/14 · Profile Schema 和 Studio 的开关只列出可选来源。验证 Local Text 与 DSH 固定角色及行为规范、可选上下文过滤、补充指令去重、历史回执重放，以及关闭全部可选项后保存、刷新和校验。[用例与截图](../../reports/foundation-cleanup/acceptance.md#最终复核--必需上下文)

**Foundation Cleanup 1.0 · C6** REQ-02/03/04/05/13/14 · 开发库迁移 101，68 份版本、24 份草稿和 15 张业务表指纹核对通过。真实本地 API 浏览器 2 项通过，C6 后端两组 25 项和 20 项通过。[阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C5** REQ-03/04 · 正式 Chat 页面、主线及分支消息、成员菜单各有入口。13 项浏览器定向、TypeScript 与 ESLint 通过。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C4** REQ-02/04/05/14 · 会话授权、重置与 Diff 已回到服务层，同版本重复读取已清理。16 项定向测试和 192 个契约子检查通过。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C3** REQ-04/05/13/14 · 根解析、旧目录与代次目标统一。Chat/Task 共用安全分配。25 项 Workspace、Artifact、权限及恢复用例通过。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C2** REQ-03/04 · 正式 Chat 保留 API 路径，演示变为只读。14 项后端和 8 项 Chrome 通过。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C1** REQ-02/03/04/14 · 100/101 已应用，68 个版本与 24 份草稿逐项核对通过。Profile 定向 26 项、契约 192 个子检查和 Chrome 3 项通过。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C0** REQ-01/02/04/13 · 已核对 68 个版本、24 份草稿、两条聊天路径及 Workspace/Session 调用。3 项基线测试通过。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**REQ-03/04/13/14 · 稳定性 Git 交付** `12b7cd2`、`d953e97`、`168c712` 通过快进合入 main；合并前后功能树一致，沿用各轮已记录的验证，不新增功能范围。功能分支清理与 main 同步交付。[提交与清理记录](../../reports/bot-chat-stability/acceptance.md#git-合并交付)

**REQ-03/04/13 · 两项局部前端收尾** `d953e97` 后仅修 `WorkspaceFiles` 的失败重试 pending/原 ID 更新保护和连续新操作登记，以及 `ChatComposer` 的引用恢复 ID 绑定。受控 Chrome 5 项覆盖重试解除、迟到回执、连续保存和引用取消/更换/保留，静态检查与构建通过。领取 COMMIT 确认丢失保持后置。[逐项证据与边界](../../reports/bot-chat-stability/acceptance.md#局部前端收尾基线-d953e97)

**REQ-03/04/13/14 · 稳定性收尾 8 项** `12b7cd2` 边界复核后补齐原请求/attempt 保护、异常执行定向对账、草稿直接持久转移、历史代次只读回执、迁移回滚的版本归属、附件删除竞态、权限待同步 Session 跳过及 Thread 根 sequence 更新。22 项后端/契约与 12 项受控 Chrome 通过，截图使用合成数据；本轮没有新增真实 DSH 推理证据。[需求逐项对应与验证范围](../../reports/bot-chat-stability/acceptance.md#稳定性收尾审查基线-12b7cd2)

**Bot／聊天／Workspace 三批稳定性修复已本地验收。** 12 项覆盖完整草稿、原请求与文件回执恢复、迁移核验、分支重置和持久分界、暂停策略、有界并发、附件复用、活动排序、滚动及历史分页。18 项后端定向集合、11 项受控 Chrome 和 1 项真实本地 API Chrome 通过；最小真实 DSH 3 轮验证双 Session 并行与附件重新授权。未运行全量回归，桥接仓库未改动，Git 交付分支为 `codex/bot-chat-workspace-stability`。详见 [实施清单、限制与截图](../../reports/bot-chat-stability/acceptance.md)。

**REQ-03/04/08/11/12 · Bot 归档后选择器无残留** `bot_studio.registry` 与 `sharing.membership_options` 在服务端过滤日常候选，`include_archived=true` 和按 ID 查询保留历史身份。Assets/GrowthAutomation 复用 `useData` 的范围切换、修订刷新与窗口激活重读；成长、自动化与预算从当前成员推导有效选择。后端逐一归档四个试点验证两种候选来源即时移除且 Profile/授权历史保留；Chrome 验证选择后归档、切回窗口、跨页、空名单、禁用动作和真实开发库四名候选。[契约与证据](../../reports/bot-directory/acceptance.md)

**REQ-03/04/13 · 四名成员与额外 Bot 清理** 使用既有 `POST /bots/{id}/lifecycle` 归档额外成员，日常 UI 排除 archived；API 完整注册表、历史聊天与 Profile 详情继续可读。真实开发库核对四名保留成员和关联历史指纹不变，68 个 Profile、65 个会话、286 条消息、19 个任务保留；备份恢复核对 90 张表，Chrome 实测聊天/组织目录/总览均为 4。[证据](../../reports/bot-cleanup/acceptance.md)

**REQ-03/04 · 界面改造 Git 交付** 功能提交 `abe1279` 经 `fb64508` 合入 main，删除 `codex/chat-layout-modal` 后推送；远端 main 的提交已读回确认。沿用本轮已通过的前端与浏览器验收。[交付记录](../../reports/chat-layout/acceptance.md#git-交付)

**REQ-03/04 · Bot 成员折叠补充** `LocalChat.tsx` 的成员分组使用原生 details/summary，默认展开，标题支持鼠标、Enter 和 Space 切换，搜索自动展开；与最近会话共享折叠样式。3 项定向浏览器用例通过，覆盖桌面/手机折叠、搜索恢复、菜单和编辑弹窗回归。[截图与补充验收](../../reports/chat-layout/acceptance.md#bot-成员折叠补充验收)

**REQ-03/04 · 聊天布局与 Bot 编辑弹窗** `LocalChat.tsx` 调整成员与最近会话顺序、默认折叠、搜索和「+」菜单，移除独立聊天页头并增加消息区高度。`BotStudioModal.tsx` 复用原生 dialog 与 Studio，聊天和成员详情不跳转；发布、关闭刷新、未保存拦截、失败保留、嵌套弹窗 Escape 和焦点恢复均有 Chrome 操作。真实本地 API 在隔离 PostgreSQL 中创建、发布 v1/v2，并核对聊天地址和草稿不变。[验收与截图](../../reports/chat-layout/acceptance.md)

**REQ-03/04/14 · 聊天附件随消息发送与原生文件读取** 消息原子关联、Composer 操作和历史只读保留。仅将当前文件投影到所属 Session 临时 input，DSH 通过原生 receipt 附带；用户正文不含内部清单或文件内容。专用工具将原生文件句柄映射到当前消息授权文件，并核验路径、权限和 SHA-256。覆盖大文件、并发幂等、上传失败及原消息重试、撤权、未知结果、恢复清理和跨 Bot/Conversation/Thread 拒绝；真实工具读取和 Chrome 刷新下载通过。PAO 与桥接均已合入、推送至 `main` 并清理功能分支。[原生验收与合并](../../reports/chat-attachments/native-file-acceptance.md) · [初版交互与截图](../../reports/chat-attachments/acceptance.md)

**BWC-8 · REQ-03/04/14/16** 验证无项目 Bot 与独立 Workspace、唯一默认会话、首发提交后启动 DSH、项目越权隔离、原生归档与缺失补建、离线重试、排队和运行中归档、Worker 中断后的结果核对及历史不变。实际 Chrome 和桌面 DSH 完成两轮回执，隔离数据库覆盖并发和异常情况。[用例与证据](../../reports/milestone-BWC-8.md)

**REQ-04/05/14 · AGENTS.md 固定版本指令** `profile_instructions.py` 负责发布归档和 Session cwd 副本，既有 `runtime_config` 保存哈希，不增加表或修改协议。新旧 Profile 都输出 Markdown；Chat/Task 隔离、新旧版本、旧会话补写与文件漂移拒绝、Thread 首轮引用、Local Text 无工具边界均有定向测试。真实 DSH 验证仅 cwd 内的一份指令基线生效，第二轮未发送历史但正确回忆第一轮。[实际文件与 RPC 证据](../../reports/dsh-agents-md/acceptance.md)

**REQ-04/14 · Chat Thread** 已验证显式引用和分支时间线、幂等创建、分支分页与 SSE、跨项目与 Owner 拒绝和固定 Profile。真实桌面 DSH 三轮接续及隔离通过。Chrome 验证桌面摘要、手机独立页、滚动与草稿、引用定位、图片和 @Bot、刷新后复用 Session。[专项证据](../../reports/phase-1-bot-chat/thread-acceptance.md)

**REQ-03/04 · Bot Studio 资料入口** Chrome 核对页头改名、换头像，以及新增和切换角色卡时自动显示禁用的 Bot 稳定标识。稳定标识框屏蔽双击和拖选，Tab 跳过该框。Profile 读取与发布按生效卡提供简介和标签。[验收证据](../../reports/bot-profile/acceptance.md#bot-资料入口)

**REQ-03/04/14 · Bot Profile 角色卡与行为规范** Chrome 核对选卡、生效标记、模板与自定义小节、排序删除、分节与整段往返、润色取舍和发布。兼容 V1 与原 V2 Profile。定向测试截取 DSH 原生请求，核对已发布的生效卡、共享规范及旧会话的固定上下文。[验收证据](../../reports/bot-profile/acceptance.md)

**REQ-03 · 角色卡按钮对齐** Chrome 核对「正在用」徽标、删除按钮的默认与悬停样式、取消删除和 390 px 下的点击区域。[验收截图](../../reports/bot-profile/role-card-controls.png)

**REQ-03/04/14 · 已有 Chat 权限同步** 隔离库验证发布、运行租约结束、排队权限更新、原生同 ID/cwd、恢复及建立时快照。开发环境另核对报表 Bot 的真实原会话。[实测与截图](../../reports/milestone-DSH-permissions.md#已有会话原地同步)

**REQ-03/04/05/14 · DSH 原生权限** Profile 三种模式读写、Owner 高风险确认、原生 Session 参数和权限漂移都有定向用例。真实桌面 DSH 读回新旧 Chat、Thread 和 R0 Task 的独立 cwd 与权限，核对恢复前后快照。[定向验收](../../reports/milestone-DSH-permissions.md)

**REQ-03 · Bot Studio 工作区** 项目和会话使用模型页的 StudioSelect。概览展示迁移目标、文件数、冲突数和逐文件 SHA-256。待迁移时，原构建按钮可生成或查看计划，重新打开页面可继续核对当前绑定代次的草稿。[迁移实操](../../reports/milestone-BWC-7.6.md#旧工作区迁移入口与清单) · [选择器实操](../../reports/milestone-BWC-7.6.md#工作区选择器样式修订)

**BWC-7.6** BWC-7 本地验收完成。四名 Bot 均使用第 2 代 Binding，5 个旧根只读封存，90 张表及 217 个文件系统条目已恢复。83 项后端测试、221 个子检查和 18 项浏览器用例通过。 [验收记录](../../reports/milestone-BWC-7.6.md)

**BWC-7.5** Task 和 Chat 文件产物统一登记，真实 DSH 与 Chrome 验证了提交来源、哈希、预览及刷新。 [验收记录](../../reports/milestone-BWC-7.5.md)

**BWC-7.4** 当前桌面传输标记 Agent 文件工具 unsupported，受限 socket 实测与权限页已验收。 [验收记录](../../reports/milestone-BWC-7.4.md)

**BWC-7.3** Owner 浏览、上传、版本化提交、下载、回收恢复和窄屏活动已通过真实 Chrome 操作。 [验收记录](../../reports/milestone-BWC-7.3.md)

**BWC-7.2** 四个试点已完成清单复制与切换，26 个文件核验成功，旧根与全部既有原生映射保留。 [验收记录](../../reports/milestone-BWC-7.2.md)

**BWC-7.1** 统一 Resolver、旧绑定只读和新 Chat epoch 隔离已通过 PostgreSQL 测试。 [验收记录](../../reports/milestone-BWC-7.1.md)

**BWC-7.0** 开发库四个 Binding、两套目录和 DSH 投影已盘点，68 项后端与 16 项浏览器基线通过。 [验收记录](../../reports/milestone-BWC-7.0.md)

**BWC-6 · 迁移与联合回归。** 四名试点成员工作区已就绪。迁移前后五张历史业务表原字段指纹相同。桌面 DSH 通过多轮、独立任务、取消和进程重启实测。开发库和含原生会话的验收库均完成备份恢复。BWC-6 补充验证桌面导航清理。114 个历史测试入口移除后，完整重跑前后 48 项登记与会话映射指纹一致。 [验收记录](../../reports/milestone-BWC-6.md)

**BWC-5 · Bot 管理与聊天控制台。** Studio 提供组织工作区、文件浏览、Agent 会话与版本化运行绑定。聊天显示运行来源、固定上下文、原生事件、停止/重置和关联任务。总览按服务端数据统计成员活动。 [验收记录](../../reports/milestone-BWC-5.md)

**BWC-4 · 独立 Task Agent Session。** 任务新增 dsh_agent 执行模式，复用 Request、Task Run、审批、Artifact、Evidence 与复盘。每个 Run 独享目录和原生会话，运行与轮询在 HTTP 事务外。 [验收记录](../../reports/milestone-BWC-4.md)

**BWC-3 · 真实多轮聊天。** 总助手、Dolphin 排查及 Dolphin 报表 Bot 的普通提问使用桌面 DSH。报表查询、证据调查及 SDK 客服继续使用组织数据。报表旧版开放会话的迁移、历史消息保留、显式重置和离线分流有 API 回归，Chrome 验证了真实原生轮次、输出用量以及两种回复的来源。 [验收记录](../../reports/milestone-BWC-3.md)

**BWC-2 · 桌面 Adapter 与 Session Registry。** 迁移 087 保存版本化 Runtime Binding、主绑定、模型与权限快照、独占租约、调用摘要与顺序事件。仅 PAO 受限 socket 接收操作。 [验收记录](../../reports/milestone-BWC-2.md)

**BWC-1 · 四名成员的持久工作区。** 迁移 086 为四名试点成员绑定独立根目录。Worker 对账目录、所有者、权限、完整性、深度和配额。按 Conversation 或 Task Run 分配执行目录。 [验收记录](../../reports/milestone-BWC-1.md)

## BWC 增量

|需求|阶段与证据|当前状态|
|---|---|---|
|REQ-14 · CLI 协议、权限与模型|BWC-0，真实 `0.2.2-rc.5`。存储、进程接续、模型请求配置、同 ID 写锁、退出码、零工具和模型输入边界。[实测与样本](../discovery/dsh-headless-spike.md)|桌面真实 Flash 多轮、归档和新上下文已通过。独立 CLI 的模型推理仍为 `MISSING_CREDENTIAL`|
|REQ-03/04/05 · 四名 Bot 的工作区、Chat、Task Session 与 UI|四名成员目录、独占调用、Chat 与 Task 会话、迁移与恢复。[联合验收](../../reports/milestone-BWC-6.md)|BWC-1 至 BWC-6 已验收。旧记录原字段及来源保留，实时桌面服务与协议样本分别列证|

规格路径相对 Personal_AI_Organization_V2_Spec/。阶段报告位于 reports/。表中“已验证”限定于所列的适配器、数据与验收条件。生产执行权限与 DEMO 独立记录。

|编号|来源与章节|实施任务|实现位置|验收方法|证据与状态|
|---|---|---|---|---|---|
|REQ-01 独立仓库与只读审计|README；07/01 发现；09 主执行提示词|M0.1/2|docs/discovery、scripts/db.sh|定位版本/符号、远端只读、复算历史结果|milestone-M0，已验证|
|REQ-02 一致契约|03 字段、05 生命周期、schemas、openapi|M0.3|docs/implementation/CONTRACTS.md、schemas、openapi.yaml|正反例、OpenAPI 3.1 校验、逐字段比较运行时路由|tests/contracts，已验证|
|REQ-03 中文控制台与四名成员|01/01 首批成员；06/01-02|M1.1-3|apps/web/src|十一入口、三条主路径、详情、五种状态、移动无溢出|milestone-M1、m1-* 截图；DEMO 视觉与真实服务联调已分别验证|
|REQ-04 稳定身份与聊天|02/02 Profile；04/01-02|M2.1|apps/api/core.py、main.py；apps/extensions/text_runtime.py；apps/web/src/Local.tsx|Profile 版本、消息顺序、刷新/SSE、私有上下文、真实本机模型输出与停止|milestone-M2、M2-local-model.png、tests/test_text_runtime.py；已验证|
|REQ-05 可恢复任务与 Runtime|02/02-03；04/03；05/01|M2.2/3|apps/api/worker.py、gates.py、runtime.py|幂等、审批恢复、未知结果人工核对、两进程接力、死信和游标|apps/api/tests、milestone-M2；已验证。本地通用任务执行模式明确为 demo_receipt|
|REQ-06 范围一致的报表|07/02 Report Adapter|M3.1|apps/extensions/pilot.py；scripts/collect_report.py、replay_golden.py|重放、重复导入、错平台/窗口/应用、Android 和 iOS 各执行一个真实窗口|milestone-M3、测试指纹；历史及实时路径已验证|
|REQ-07 排查与跨项目客服|04/02；05/03；07/02 Troubleshooting、SDK QA|M3.2|apps/extensions/pilot.py、assistant.py、logs.py|确认及过期版本、缺口去重、跨项目拒绝、日志行号与时间窗、统计不推导根因|tests/test_pilot_changes.py、test_pilot_browser.py、M3-pilot.png；已验证。上游深度诊断见 REQ-15|
|REQ-08 私有记忆与知识版本|04/04-05、07；05/02|M4.1|apps/extensions/assets.py、sharing.py；apps/web/src/Assets.tsx|纠正/失效留痕、证据时效、不可变版本、跨项目脱敏审批、撤销成员权限|tests/test_assets.py、milestone-M4；本地 API/Chrome 已验证|
|REQ-09 Skill 生命周期|04/06-07；05/02|M4.2|apps/extensions/assets.py、sharing.py、growth.py|声明式权限/扫描、机器运行正反例、独立回归、固定采用、反馈、版本回滚|milestone-M4、M4-sharing.png；内置 R0 类型已验证|
|REQ-10 调查决策与变更治理|04/09-10；05/03|M5.1|apps/extensions/governance.py、release.py；apps/web/src/Modules.tsx|不改/观察/待证、票据参数/权限/时效、执行与回滚、R3 独立审批、重复记录|milestone-M5、M5-approval.png；真实本地 DB 写与模拟发布演练已验证|
|REQ-11 独立评估与反思|04/08；08/01 Evaluation|M6.1|apps/extensions/growth.py、growth.sql|固定预期和留出案例、样本门槛、失败与证据、重大事件及定时整合|tests/test_growth_automation.py、milestone-M6；机制已验证。长期效果见 REQ-17|
|REQ-12 自动化与第二领域|04/11；08/02 运维|M7.1|apps/extensions/automation.py；apps/web/src/GrowthAutomation.tsx|事件/定时/手动、幂等预算、撤权和全局停止、文档摘录实际交付|tests/test_growth_automation.py、milestone-M7；本地 R0 已验证|
|REQ-13 资产可迁移与恢复|02/03 部署；08/02 备份|M0.1/M7.1|scripts/backup.py、PostgreSQL 迁移|同一事务快照导出，独立新库恢复，比对全表行数及指纹|reports/acceptance.md；开发库已验证|
|REQ-14 DSH 适配|02/02 Runtime Adapter；09 审计|M2.3 扩展；Phase 1 补充|apps/api/dsh_agent.py；dsh-agent-bridge|在桌面 DSH 选择模型、创建项目会话并读回权限|见 [模型下拉与现有桥接插件](../../reports/blueprint-style/acceptance.md#模型下拉与现有桥接插件)。通用任务 Runtime 使用各自的验证路径|
|REQ-15 跨仓库/日志根因调查|07/01-02|M3.2 外部接入|bizarch-issue-investigation 上游登记、docs/discovery|需要可调用固定版本及同范围日志/源码案例|阻塞在上游正式调查编排尚未上线；只读聚合与音频日志补证可独立使用|
|REQ-16 第三方高风险工具与生产部署|04/06、09-10；08/02|M4.2/M5.1 部署扩展|开发沙盒与声明式类型边界见报告|第三方执行器的隔离、授权、审计及真实发布需单独验收|明确延期。当前仅本地受控演练；远程认证、二进制附件扫描及生产压测未执行|
|REQ-17 真实成长效果|04/08 Growth|M6.1 持续观察|独立评估案例与运行记录|跨期可比较的真实标注集、失败复核与追踪|未开始长期业务观察；目前案例验证机制，不据此推断能力提升|

## Bot & Chat Phase 1

REQ-03 和 REQ-04 的本地交互、配置、消息与会话能力在 [Phase 1 A–J 追踪](../phase-1-bot-chat/TRACEABILITY.md) 追加核验。既有项目试点、任务及知识的测试继续使用原需求 ID。

| 补充需求 | 契约与实现 | 验收 |
| --- | --- | --- |
| REQ-03 Bot Studio 视觉与双向文字编辑 | BotStudio.tsx、studio-text.ts；15 个分区与 Profile 草稿契约 | 浏览器双向编辑、独立保存并继续发布、Diff 与回滚。见 [Studio 截图](../../reports/dsh-agent-studio/studio-persona-whole.png) |
| REQ-04 DSH 原生聊天与项目权限 | 082、dsh_agent.py、chat_delivery.py；工作区及原生会话绑定 | ACL、幂等、权限漂移、实测 DSH 生成、图片、结构化提及及 Thread。见 [聊天截图](../../reports/dsh-agent-studio/chat-native-thread.png) |
| 插件来源、安装和模型设置 | 082、plugins.py、Plugins.tsx；GitHub 清单、固定版本及 DSH 真实安装状态 | 浏览器读取和刷新公开 GitHub 来源，真实 DSH 禁用安装、查询与卸载。见 [来源截图](../../reports/dsh-agent-studio/plugins-github-source.png) |

| 修订 | 浏览器验收 |
| --- | --- |
| REQ-03 全站深色与真实分组 | 控制台路由和 DEMO/本地模式共享根主题。Studio 3＋6＋6 分区、可选小节和整段往返。见 [分节](../../reports/blueprint-style/studio-persona.png) 和 [总览](../../reports/blueprint-style/overview-dark.png) |
| REQ-03 配色复核 | 截图像素核对一级菜单、分节开关和输入面。Playwright 断言菜单强调色、分节叠色与卡片色点。见 [配色取样](../../reports/blueprint-style/acceptance.md#配色复核) |
| REQ-04／REQ-14 直接选择 DSH 模型 | 在真实 DSH 连接下选择默认或指定模型，原生沙盒、发布和项目聊天使用绑定。见 [模型选择](../../reports/blueprint-style/studio-dsh-model.png) |
| REQ-03／REQ-14 控件与实例来源复核 | Chrome 核对按钮和下拉的尺寸、焦点及窄屏表现。对照桌面 DSH 与私有 DSH 目录，在现有联调实例跑通沙盒和原生项目聊天。见 [控件与模型来源](../../reports/blueprint-style/acceptance.md#控件与模型来源复核) |
| REQ-03／REQ-14 统一桌面 DSH | PAO 与 Blueprint Studio 实测模型和默认值一致。Chrome 核对只读配置、旧会话归档和新建项目会话。见 [统一桌面 DSH](../../reports/blueprint-style/acceptance.md#统一桌面-dsh) |
| REQ-03／REQ-14 模型下拉与插件合并 | Chrome 实测默认、Flash 和 Pro 可选。隔离测试库发布 Pro 后，原生 DSH 会话记录 Pro 且权限为只读。见 [模型下拉与现有桥接插件](../../reports/blueprint-style/acceptance.md#模型下拉与现有桥接插件) |
| REQ-03／REQ-04／REQ-14 模型设置与 Bot 工作区 | Chrome 核对思考强度和权限下拉、工作区二级入口、目录保存、构建、重置及窄屏。隔离库新建原生空会话，读回权限与工作目录。见 [模型设置与工作区](../../reports/blueprint-style/acceptance.md#模型设置与工作区) |
