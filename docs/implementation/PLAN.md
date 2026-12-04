# 实施路线

## A1～A6 正式实施路线

2026-12-04 已冻结阶段顺序。A0 审计参考 `f87269dc3b470d4089b965499a62f265273161d8`，包含 Foundation Cleanup 和 Context Builder 修正。A2.0 从开工时核验的远端 `main@1fcbbb16dad1a4ef3f2a4f9553cd6a770ea39742` 开始。每阶段完成后更新状态、需求追踪和阶段报告。前端交付须经实际浏览器操作并截图，受控测试、真实本地资产及实时 Agent 各自标明。 [A0 核对](../architecture/AGENT_AGNOSTIC_AUDIT.md#a1-实施基线) · [架构决策](DECISIONS.md#开工前补充决策) · [需求追踪](TRACEABILITY.md#a0-架构决策与验收追踪)

迁移按追加结构、验证旧数据回读、启用新记录写入的顺序推进。每个切换点记录可恢复的兼容读取和新调用默认选择，保留已提交的历史。进行中或待核验调用继续沿原执行路径处理。A1 范围限于方案内的增量结构和定向验证。

### A1 运行目录、绑定和 Adapter 契约

|工作单元|交付与出口|
|---|---|
|[A1.1](A1_RUNTIME_REGISTRY.md#a11-providertypeinstance-和-registry)|已交付 Provider、Agent Type、Runtime Instance 与 Registry。只读目录、实例健康、能力数据和迁移幂等已通过定向验收。 [阶段报告](../../reports/agent-agnostic/A1.1-acceptance.md)|
|[A1.2](A1_RUNTIME_REGISTRY.md#a12-binding-版本与授权)|建立 Bot Runtime Binding 容器和不可变版本，验证默认/备用、共享 Instance、授权及选择快照。DSH 原生值继续由兼容来源提供。|
|[A1.3](A1_RUNTIME_REGISTRY.md#a13-adapter-契约dsh-兼容和逐轮验证)|完成 AgentRuntimeAdapter 契约、DSH 封装和无原生 Session 的受控逐轮实现。验证七类错误、原生能力差异、最小集成及 DSH 会话和权限回归。|

A1 的切换限于新运行目录和绑定管理入口。正式 Chat/Task 的派发、历史行、旧 `bot_runtime_bindings` 及 DSH 原生会话继续走原路径。每单元的数据、迁移、API、Service、Adapter、UI、安全、测试、回滚和完成条件见 [A1 详细方案](A1_RUNTIME_REGISTRY.md)。

### A2 Session、Chat 与 Task 执行解耦

A2 分为 A2.0 基线、A2.1 执行服务、A2.2 Session Registry、A2.3 正式 Chat、A2.4 正式 Task、A2.5 事件与状态、A2.6 联合验收。A2.1 已提交迁移 105、统一执行服务、Session Registry 基础及正式 Chat、Task 入口。A2.2～A2.6 在 `codex/a2-1-execution-service` 连续推进，每个里程碑留存定向测试、独立报告和检查点提交。由 Owner 决定合并。 [详细实施规格、时序和阶段出口](A2_AGENT_EXECUTION_INTEGRATION.md) · [A2.1 验收](../../reports/agent-agnostic/A2.1-acceptance.md)

- 正常的 Conversation、Thread、Task Run 和 Worker 入口使用 A2.1 建立的中立执行计划。Workspace 保有自己的生命周期，Adapter 按需取得授权视图。历史 DSH cwd、Session ID、模型和回执沿迁移后的原关联回读。
- 执行前固定 Profile Version、Binding Version 和有效权限快照。Task 可显式选获授权的 Binding。新执行按错误分类和未派发证据决定是否可用备用。保留请求键、队列租约、attempt、输出和结果待核验语义。切换 Agent 开启新 PAO Session 代次，保留 Bot、固定 Profile 和既有组织资产。 [错误与备用](../architecture/AGENT_ADAPTER_CONTRACT.md#错误分类与备用选择)
- 新增并通过 [逐轮 Adapter 验收](#逐轮-adapter-验收)。回归 DSH 的正式 Chat、Thread、引用到 Task、附件、原请求对账与 Artifact。用已派发且失去回执的样本验证跨 Agent 派发次数为零，且同一请求只走原 Instance 对账。 [会话模型](../architecture/AGENT_DOMAIN_MODEL.md#会话映射与上下文迁移) · [既有恢复契约](CONTRACTS.md#任务与恢复)

### A3 Profile 与 Adapter 原生配置分离

- 以 A1 的版本容器为基础迁移原生配置所有权。角色卡、行为规范、组织上下文、记忆策略和组织权限继续由 PAO 保存。原生模型、Provider、Thinking Level、权限、工具和 Session 参数移入由 Binding Version 管理的 Adapter 配置。 [阶段边界](DECISIONS.md#adr-a0-07--a1-binding-容器与-a3-配置所有权)
- 为已有 Profile、草稿和待执行沙盒建立版本化映射。分离组织配置编辑及原生设置编辑的服务边界。支持旧 API 的读写兼容及签名校验，保留历史 Profile 原文、已固定指令文件及哈希。DSH 旧权限同步保存生效审计，固定的创建快照仍可查。
- 验收独立修改或回滚 Profile 与 Binding，旧会话仍读取原版本。新 Profile 拒绝厂商专属字段。核查 DSH 沙盒、角色卡、行为规范、权限确认、旧回执和快照指纹，验证 Agent 切换沿用 Profile 和授权资产。 [配置与权限决策](../architecture/AGENT_DOMAIN_MODEL.md#配置与权限决策) · [Profile 基线](../../reports/foundation-cleanup/acceptance.md#最终复核--必需上下文)

### A4 Domain Capability 插件化

- 在 API 和 Worker 建立相同的静态注册清单，按 Capability ID 和 Version 管理处理器、作用域、输入/输出、证据类型和可选 UI 入口。PAO 从有效 Capability Binding 和 Project ACL 解析权限，向扩展注入可信调用主体、Capability Version 和 Invocation。将 Dolphin 报表/调查、SDK QA 和文档摘录迁到各自扩展。 [可信执行边界](DECISIONS.md#adr-a0-10--domain-extension-可信调用上下文)
- 通用 Chat、Task 和 Approval 面向 Capability、可信调用主体、授权动作和证据契约。移出领域 slug、种子 Bot UUID 与固定项目 ID 分支。旧试点路径通过有授权的兼容入口承接，自动化、评估和共享以注册能力及证据契约为准。
- 验收普通 Bot 在显式授权后可使用同一能力，未授权和已撤权必须在检索前拒绝。SDK 未命中仅登记可去重的知识缺口。Dolphin 混合回复、报告窗口、调查证据、修复决策、执行窗口、回滚及独立发布回执均按原关系可查。验证文档摘录与共享证据路径。 [能力及治理](../architecture/DOMAIN_EXTENSION_MODEL.md#chattask-和治理执行)

### A5 空白安装、可选 Demo Pack 与通用 UI

- 提供默认核心引导，只初始化 Owner 和 PAO 组织核心。扩展启用与 Demo Pack 安装由 Owner 显式选择。Pack 实现安装、重复安装、升级、停用、恢复及卸载的状态与回执。已有库沿前向升级，保存原始资源、历史业务数据及 Owner 修改。已执行迁移按原文和原语义保留。 [Pack 生命周期](DECISIONS.md#adr-a0-11--demo-pack-生命周期与数据保全)
- 补齐从空库创建项目和授予项目成员权限的通用入口。Studio、Chat、Task、Workspace、首页和审批读取通用数据及能力可用性。界面基于当前授权的项目、成员与绑定展示空状态或操作。DSH 原生设置与领域界面仍从各自入口进入，旧 URL 与历史记录可读。
- 通过 [空白数据库验收](#空白数据库验收)。在独立副本逐项对比已有库的 ID、原文、授权和证据指纹，并验证已排队或待核验调用。对 Pack 安装、重放、升级、停用及卸载验证历史不丢、Owner 修改不被覆盖。实际操作空白、已配置及已安装试点的页面并截图。 [空白引导与历史](../architecture/DOMAIN_EXTENSION_MODEL.md#可选-demo-pack-与历史迁移)

### A6 Codex 作为第二种真实 Agent

- 在 A1～A5 验收后登记 Codex Provider、Type、Instance 和 Adapter。按当阶段授权与实际协议选择接入方式，声明能力、限制、凭据引用与工具/权限映射。由 Owner 将 Codex 绑定到获准 Bot 或 Task。
- 通过 A2 的通用入口实测 Codex Chat 与 Task 交付，同库验证 DSH 和 Codex 并存、显式切换、原资产与权限延续及各自的回执隔离。只将实测支持的原生操作标为可用，记录断连、取消能力限制、待核验与预算的真实边界。
- 验收以 Adapter 和注册配置为集成入口。通用 Chat、Task、Profile 和 Approval 保持使用既有中立契约。分别保存 DSH 与 Codex 的运行证据。 [Adapter 能力契约](../architecture/AGENT_ADAPTER_CONTRACT.md#能力和限制)

### 逐轮 Adapter 验收

在 A1 准备一个独立于 DSH 的测试 Adapter，支持固定文本输入及输出，每轮由 PAO 注入当前上下文。它声明无原生 Session、Workspace 投影、Resume 和 Interrupt。A2 新增一条隔离 PostgreSQL 的端到端集成回归，使用实际 PAO API 与 Worker，按以下动作断言结果。

|场景|可观察的验收结果|
|---|---|
|新建 Conversation 并发送两轮|PAO Session ID 与 Conversation 均存在。`native_session_id` 或等价原生引用为空或省略，无合成原生 ID。首轮确认终态后重启 Worker，第二轮在同一 PAO Session 使用已授权历史。|
|断开并监测 DSH 依赖|使 DSH socket 与目录不可用，并将意外的 DSH RPC、Workspace 注册或目录访问视作用例失败。逐轮回复、Task 和产物仍正常完成。|
|无 Resume|能力返回不支持。显式请求原生恢复得到可判别的能力限制，继续聊天仍能从 PAO 历史构造本轮输入。|
|无 Interrupt|让受控调用保持运行，提交停止请求。返回可判别的能力限制，调用保持实际状态，后续按真实终态结算。排队任务仍可由 PAO 撤销。|
|Task 与 Artifact|从 Conversation 发起 Task，指定已授权的逐轮 Binding。得到独立 PAO Session 和 Task Run，按输出契约保存可读 Artifact，其来源、权限、账本和证据均可核验。|
|原请求与两条链路隔离|模拟派发后回执丢失，原请求进入 `unknown_outcome`，再次领取和编辑默认 Binding 均不会增加派发次数。在同一隔离组织另走 DSH 受控路径，核对原生字段、回执及恢复，两条路径的身份、文件授权和事件各自归属。|

### 空白数据库验收

1. 在 A5 从全新隔离 PostgreSQL 和空测试 Workspace 根启动核心引导，不提供 Demo Pack、业务扩展或 DSH 实例配置。检查默认生成一个 Owner 与核心结构。Bot、项目、Profile 和业务示例数据从空集合开始，业务扩展均未启用。再次启动仍符合该状态。
2. 走公开入口创建任意新项目和普通 Bot，发布 Profile 并配置该项目 ACL，再创建 Conversation、Task 及 PAO Workspace。逐一回读真实 ID、项目归属、关联关系和权限。创建流程在无已配置 Adapter 时仍给出明确执行状态。需要执行 Task 时，仅显式登记受控逐轮 Binding，验证与 Demo Pack 无依赖。
3. 另用隔离副本显式安装 Demo Pack，核对安装回执、示例数量和授权范围。修改示例 Profile 或 ACL，再验证重复安装、升级、停用及卸载都保留原资源和修改。对历史数据库副本走升级分支，核对迁移原文与版本、原始数据和证据指纹、待恢复请求与历史可读性。分别保存空白引导、Pack 生命周期和已有库升级的证据。

## 历史实施记录

**Bot & Chat Foundation Cleanup 1.0 已在独立分支完成。** C0 盘点历史快照，C1 统一角色卡和规范，C2 收敛正式聊天，C3 统一 Workspace/Session 分配，C4、C5 整理服务与界面职责，C6 在隔离栈和开发库分别核验。开发库已应用新增迁移 100、101。后续 Memory、Knowledge、Skill 可依赖固定版本与授权引用接口。[验收与依赖接口](../../reports/foundation-cleanup/acceptance.md)

**稳定性修复与两项局部前端收尾已合入 main。** 功能末提交 `168c712`，快进合并保留全部实现和验收历史，清理 `codex/bot-chat-workspace-stability` 分支。本次只更新 Git 交付记录，领取 COMMIT 确认丢失仍按既定范围后置。[合并记录](../../reports/bot-chat-stability/acceptance.md#git-合并交付)

**局部前端收尾两项已完成并结束本轮。** Workspace 重试前持久 pending、执行中禁止解除、后续更新核对原 ID，区分新操作登记；引用恢复结果只绑定仍选中的引用。5 项准确场景回归通过。领取 COMMIT 确认丢失仅记录触发条件和现有恢复途径，本轮不扩展服务端、调度或恢复框架。[验收与限制](../../reports/bot-chat-stability/acceptance.md#局部前端收尾基线-d953e97)

**稳定性收尾 8 项已完成。** 在 `12b7cd2` 上优先修复三项 P1，再完成历史文件回执、回滚、附件恢复、权限等待和 Thread 事件边界。22 项后端/契约与 12 项受控 Chrome 通过，未扩展到全量回归或真实 DSH 推理。[逐项验收](../../reports/bot-chat-stability/acceptance.md#稳定性收尾审查基线-12b7cd2)

**Bot／聊天／Workspace 三批稳定性修复已本地验收。** 12 项覆盖完整草稿、原请求与文件回执恢复、迁移核验、分支重置和持久分界、暂停策略、有界并发、附件复用、活动排序、滚动及历史分页。18 项后端定向集合、11 项受控 Chrome 和 1 项真实本地 API Chrome 通过；最小真实 DSH 3 轮验证双 Session 并行与附件重新授权。未运行全量回归，桥接仓库未改动，Git 交付分支为 `codex/bot-chat-workspace-stability`。详见 [实施清单、限制与截图](../../reports/bot-chat-stability/acceptance.md)。

**Bot 归档后跨页候选残留修复已完成。** 统一日常目录与项目成员接口的生命周期过滤，保留显式历史读取；覆盖私有记忆、知识与共享、成长评估、自动化目标和预算的失效选择与跨窗口刷新。实际服务及隔离库的归档后跨页回归通过。[修复验收](../../reports/bot-directory/acceptance.md)

**本地额外 Bot 清理已完成。** 按 Owner 名单保留四名成员，额外成员通过既有归档 API 移出日常目录，保留历史和工作区。备份、数据指纹、页面数量和浏览器回归已核对。[清理记录](../../reports/bot-cleanup/acceptance.md)

**聊天界面改造已完成。** 成员优先，成员与最近会话均可折叠，成员默认展开、最近会话默认收起；搜索旁「+」统一新建入口。Bot Studio 编辑改为大弹窗，发布后关闭才刷新聊天数据。通过真实 API 隔离库操作及桌面、窄屏回归，成员折叠追加 3 项定向浏览器验收。[验收记录](../../reports/chat-layout/acceptance.md)

**聊天附件交互与原生文件传递已完成。** 附件仅随新消息提交，历史只读；DSH 使用 Session 临时 input、原生文件 receipt 和受限按需读取，用户正文不含文件内容或内部 JSON。[原生验收](../../reports/chat-attachments/native-file-acceptance.md) · [初版交互验收](../../reports/chat-attachments/acceptance.md)

**BWC-7.6** BWC-7 本地验收完成。四名 Bot 均使用第 2 代 Binding，5 个旧根只读封存，90 张表及 217 个文件系统条目已恢复。83 项后端测试、221 个子检查和 18 项浏览器用例通过。 [验收记录](../../reports/milestone-BWC-7.6.md)

**BWC-7.5** Task 和 Chat 文件产物统一登记，真实 DSH 与 Chrome 验证了提交来源、哈希、预览及刷新。 [验收记录](../../reports/milestone-BWC-7.5.md)

**BWC-7.4** 当前桌面传输标记 Agent 文件工具 unsupported，受限 socket 实测与权限页已验收。 [验收记录](../../reports/milestone-BWC-7.4.md)

**BWC-7.3** Owner 浏览、上传、版本化提交、下载、回收恢复和窄屏活动已通过真实 Chrome 操作。 [验收记录](../../reports/milestone-BWC-7.3.md)

**BWC-7.2** 四个试点已完成清单复制与切换，26 个文件核验成功，旧根与全部既有原生映射保留。 [验收记录](../../reports/milestone-BWC-7.2.md)

**BWC-7.1** 统一 Resolver、旧绑定只读和新 Chat epoch 隔离已通过 PostgreSQL 测试。 [验收记录](../../reports/milestone-BWC-7.1.md)

**BWC-7.0** 开发库四个 Binding、两套目录和 DSH 投影已盘点，68 项后端与 16 项浏览器基线通过。 [验收记录](../../reports/milestone-BWC-7.0.md)

**BWC-6 已完成。** 迁移与联合回归。真实回归在临时组织库和目录中执行，退出后核对桌面工作区清理结果。 [验收记录](../../reports/milestone-BWC-6.md)

**BWC-5 已完成。** Bot 管理与聊天控制台。 [验收记录](../../reports/milestone-BWC-5.md)

**BWC-4 已完成。** 独立 Task Agent Session。 [验收记录](../../reports/milestone-BWC-4.md)

**BWC-3 已完成。** 真实多轮聊天已覆盖 Dolphin 报表 Bot 的普通提问。浏览器用同一会话依次验证「你是谁」的原生模型回执、「最近报表」的项目查询及刷新后的来源显示。 [验收记录](../../reports/milestone-BWC-3.md)

**BWC-2 已完成。** 桌面 Adapter 与 Session Registry。 [验收记录](../../reports/milestone-BWC-2.md)

**BWC-1 已完成。** 四名成员的持久工作区。 [验收记录](../../reports/milestone-BWC-1.md)

## Bot Workspace、DSH Agent Session 与 Chat

|阶段|前置|本地工作单元及验收出口|
|---|---|---|
|BWC-0|已合入规划与本地 Studio 提交|实测 CLI、NDJSON、原生多轮、跨进程接续、停止、权限和模型身份。当前证据见 [Spike](../discovery/dsh-headless-spike.md)|
|BWC-1|BWC-0 桌面验收已通过|在迁移 085 上扩展四名试点成员的持久工作区、Task 目录、限额与生命周期。验证隔离、路径和重启对账|
|BWC-2|BWC-1 验收通过|复用 PostgreSQL、已有 Invocation 与事件，增加桌面原生 Adapter、Session 映射、独占租约和恢复|
|BWC-3|BWC-2 验收通过|接入既有持久消息与独立 Worker。总助手及 Dolphin 排查分别验证多轮、停止、刷新、上下文隔离|
|BWC-4|BWC-3 验收通过|将独立 Session、目录和权限快照绑定现有 Task Run。验证 Chat/Task 并行与结果未知时的重放限制|
|BWC-5|BWC-4 验收通过|扩展现有 Studio、Chat 与总览。通过真实 API 和浏览器验证桌面、窄屏、断线、不可用状态并截图|
|BWC-6|BWC-5 验收通过|验证旧数据、来源、负例、备份恢复和联合回归，归档 OpenAPI、真实运行证据与阶段报告|
|BWC-8|BWC-7 与 Chat Thread|Bot 可独立于项目发布并进入默认组织会话。验证项目数据隔离、桌面 DSH 归档后的恢复、未知结果对账、历史迁移和浏览器实操。见 [阶段报告](../../reports/milestone-BWC-8.md)|

按依赖验收。同一阶段中可独立的子任务分别交付。各项证据见 TRACEABILITY 和 reports。

|任务|前置|交付与验收条件|
|---|---|---|
|M0.1 基线与环境|项目根目录|快照基线、依赖清单、独立 Git，开发库可以迁移及重新启动|
|M0.2 集成审计|本机只读资料|审计十项文档、版本定位、历史对照、UNKNOWN 与范围|
|M0.3 契约|规格逐模块审核|路径/鉴权/状态/版本/可信度差异有结论，正反例验证 Schema|
|M1.1 控制台|M0.1|十一入口、四名成员、中文设计系统、DEMO 边界|
|M1.2 主路径|M1.1|总览下钻、聊天引用与上下文、经验步骤证据与版本、关键详情|
|M1.3 验收|M1.2|构建、桌面和手机操作、五种状态、截图及溢出检查|
|M2.1 组织持久化|M0.3|数据库约束、成员 Profile 固定版本、会话顺序、项目授权|
|M2.2 任务编排|M2.1|引用→Request/Task，事件和 Outbox 同事务，幂等、取消、恢复、失败及终态|
|M2.3 Runtime|M2.2|固定上下文的独立 Worker、断点 SSE、交付物可追溯；逐适配器验收|
|M3.1 Dolphin 报表|M0.2/M2|全链过滤、历史 Golden 对照，数据质量和统计结论|
|M3.2 排查与 QA|M2/M3.1|有证据的 Finding、项目歧义澄清、未知只建缺口、权限负例|
|M4.1 记忆与经验|M2|私有记忆来源/纠正、可读卡片、验证与发布审批、不可变知识版本|
|M4.2 Skill 与采用|M4.1|契约/扫描/回归门槛、固定采用、实际使用反馈、可追溯回滚|
|M5.1 变更治理|M3.2/M2|证据→修复决策→批准参数/时效→窗口→受控开发环境执行→验证，发布另批|
|M6.1 反思与评估|M4|独立案例及期望、样本数、失败记录、趋势、候选与版本回归|
|M7.1 自动化|M2/M5/M6|触发/预算/权限门/停止、幂等、运行记录；在第二领域跑通并验证恢复|

## 当前验收后的依赖

- 试点、共享、治理、评估、自动化各自的本地完成范围已记录在 M0–M7 报告。联合回归与截图见 reports/acceptance.md。
- M3.2 外部排查编排接入的前置为上游提供可调用版本、依赖锁和已脱敏的真实故障样例。接入后第一项验证是同一故障在两平台的过滤贯穿 Evidence、Finding 与报告，证据不足只记录假设。
- M6.1 长期效果的前置为 Owner 审核的独立历史案例和预期。用现有评估功能登记，按固定 Profile/Skill 版本重复运行，记录样本、失败与修订。
- DSH/第三方运行器和远程生产治理是独立扩展。绑定新增服务的身份、权限与费用范围后，先验收沙盒、断线重放及工具拒绝。本次完成的是单 Owner 本机验收版。

## Bot & Chat Phase 1

从 `bf37fd1` 增量实施 Registry、Bot Studio、配置化 Runtime 与本地 Chat Workspace。工作单元 A–J、契约和验收入口见 [Phase 1 工作单元](../phase-1-bot-chat/PLAN.md)。

### Bot Studio、插件与 DSH 会话

1. 对照 Blueprint Studio、dsh-bots 和本机 DSH Release 源码，锁定会话、工作区、权限、模型与插件的原生调用契约。
2. 加入迁移 082、私有 DSH 服务与插件管理 API。在原生服务读回工作区、只读权限、模型和插件安装状态，回归 ACL、固定业务路由和已有会话。
3. 改造本地 Studio、聊天、插件页，逐项走浏览器操作和截图。验收记录在 [Bot Studio 与 DSHAgent](../../reports/dsh-agent-studio/acceptance.md)。

### 样式与 DSH 模型选择修订

1. 复核 Blueprint Studio 的主题、一级菜单与小节编辑器。应用全站深色 token 和按一级菜单过滤的二级分区。
2. 以 DSH 原生目录作为模型来源，连接就绪后直接选择 DSHAgent。在草稿沙盒与已发布 Bot 的项目会话中验证选中模型。
3. 回归桌面、移动、DEMO、本地页面切换及原有 Profile 发布链路。见 [验收与截图](../../reports/blueprint-style/acceptance.md)。
