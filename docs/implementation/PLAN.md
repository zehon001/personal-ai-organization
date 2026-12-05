# 实施路线

## A1～A6 正式实施路线

阶段顺序在 2026-12-04 冻结。A0 审计参考 `f87269dc3b470d4089b965499a62f265273161d8`，A2.0 从 `main@1fcbbb16dad1a4ef3f2a4f9553cd6a770ea39742` 开始。2026-12-05 从远端 `main@cc5d40e68054d8810a62b5f04b1f921795182b92` 开始实施 A3～A6。每阶段验收后更新状态、需求追踪和阶段报告。前端经实际浏览器操作并截图，分别标注 DEMO、受控执行、真实本地资产和实时 Agent。 [最终路线图](A3_A6_FINAL_ROADMAP.md) · [最终决策](DECISIONS.md#a3a6-最终实施决策) · [验收追踪](TRACEABILITY.md#a3a6-最终验收追踪)

A1、A2 的增量迁移及历史行为以各自报告为准。A3 和 A4 在各自切换点统一配置与执行入口。A5 整理单一开发基线，用显式离线导入保留真实数据。切换前核验隔离副本和可恢复备份。已派发的待核验调用保留原身份并只读核验。 [数据保留方案](A3_A6_FINAL_ROADMAP.md#a5-空白安装与-demo-pack)

### A1 运行目录、绑定和 Adapter 契约

|工作单元|交付与出口|
|---|---|
|[A1.1](A1_RUNTIME_REGISTRY.md#a11-providertypeinstance-和-registry)|已交付 Provider、Agent Type、Runtime Instance 与 Registry。只读目录、实例健康、能力数据和迁移幂等已通过定向验收。 [阶段报告](../../reports/agent-agnostic/A1.1-acceptance.md)|
|[A1.2](A1_RUNTIME_REGISTRY.md#a12-binding-版本与授权)|建立 Bot Runtime Binding 容器和不可变版本，验证默认/备用、共享 Instance、授权及选择快照。DSH 原生值继续由兼容来源提供。|
|[A1.3](A1_RUNTIME_REGISTRY.md#a13-adapter-契约dsh-兼容和逐轮验证)|完成 AgentRuntimeAdapter 契约、DSH 封装和无原生 Session 的受控逐轮实现。验证七类错误、原生能力差异、最小集成及 DSH 会话和权限回归。|

A1 的切换限于新运行目录和绑定管理入口，正式派发在 A2 切换。每单元的数据、迁移、API、Service、Adapter、UI、安全、测试、回滚和完成条件见 [A1 详细方案](A1_RUNTIME_REGISTRY.md)。

### A2 Session、Chat 与 Task 执行解耦

A2.0 基线已审查。A2.1～A2.6 完成统一执行服务、会话治理、正式 Chat 和 Task、运行事件及 13 项联合验收。A2.6 和 Task 风险收尾已合入本轮核验的远端 `main`。正式 Task Worker 仅执行 R0，只在已绑定审批和执行窗口均有效时执行有审批前置的任务。 [详细规格和阶段出口](A2_AGENT_EXECUTION_INTEGRATION.md) · [联合验收](../../reports/agent-agnostic/A2.6-acceptance.md)

- 正常的 Conversation、Thread、Task Run 和 Worker 入口使用 A2.1 建立的中立执行计划。Workspace 保有自己的生命周期，Adapter 按需取得授权视图。历史 DSH cwd、Session ID、模型和回执沿迁移后的原关联回读。
- 执行前固定 Profile Version、Binding Version 和有效权限快照。Task 可显式选获授权的 Binding。新执行按错误分类和未派发证据决定是否可用备用。保留请求键、队列租约、attempt、输出和结果待核验语义。A2 显式换绑开启新代次并固定当前发布 Profile，保留原代次和组织资产。A3 将换绑和 Profile 重置的选版语义分离。 [A2.2 验收](../../reports/agent-agnostic/A2.2-acceptance.md) · [错误与备用](../architecture/AGENT_ADAPTER_CONTRACT.md#错误分类与备用选择)
- 已通过 [逐轮 Adapter 验收](#逐轮-adapter-验收) 与真实 DSH 的正式 Chat、Thread、引用到 Task、附件、原请求和 Artifact 验证。已派发但缺回执的样本保持原 Instance，跨 Agent 派发次数为零。 [会话模型](../architecture/AGENT_DOMAIN_MODEL.md#会话映射与上下文迁移) · [既有恢复契约](CONTRACTS.md#任务与恢复)

### A3 Profile 与 Adapter 原生配置分离

已完成迁移 108、真实 DSH 和受控逐轮验收。 [A3 阶段报告](../../reports/agent-agnostic/A3-acceptance.md)

- Profile 管理角色卡、行为规范、组织上下文、记忆策略和组织权限。原生 Provider、模型、思考强度、权限、工具、Session 参数和 Adapter 配置归 A1 Binding Version。两者各自发布和回滚，Session 固定所用两版。显式换绑沿用仍获授权的固定 Profile，单独重置应用当前发布版。 [配置所有权](DECISIONS.md#adr-a3-01--profile-和-binding-的配置所有权)
- 将 Studio、沙盒和润色切到固定 Profile／Binding 与统一 Adapter 端口，保留指令、原回执和历史权限证据，删除旧 Profile 投影、旧配置来源及目录 API。用隔离迁移、受控逐轮和真实 DSH 验收独立编辑、发布、回滚和旧代次复用。 [A3 最终规格](A3_A6_FINAL_ROADMAP.md#a3-分离-profile-与-agent-binding)

### A4 Domain Capability 插件化

已完成普通成员、组织授权、通用执行和审批的隔离验收。 [A4 阶段报告](../../reports/agent-agnostic/A4-acceptance.md)

- 普通 Bot 通过发布 Profile、采用共享的版本化 Skill 和显式 Tool／Capability 授权形成专业能力。保留 Dolphin 报表、调查及 SDK QA 成员的身份、职责和组织资产，用同一流程配置新成员。 [成员与扩展边界](DECISIONS.md#adr-a4-01--capability-与通用审批边界)
- 静态 Registry 登记通用能力及可复用集成的实现、版本、输入输出、证据和 UI 入口。PAO 在检索和派发前核验真实主体、Tool Grant、Capability Binding 与 Project ACL。Task Gate 使用通用审批票据，Agent 沿用 A2 执行基础。 [A4 最终规格](A3_A6_FINAL_ROADMAP.md#a4-领域能力扩展)
- 删除试点分支及旧 `/pilot/*`，保全报表、调查、修复、运行与发布证据。验收共享、跨项目隔离、独立撤权以及新增普通 Bot 的配置流程，记录原有设计的修正。 [A4 验收](TRACEABILITY.md#a3a6-最终验收追踪)
- 合并前核验 Task 票据绑定实际请求、成员、运行版本和能力来源，覆盖不同文档及执行窗口。用任意命名的 hybrid 成员验证普通聊天和显式项目问答，并实操总览与审批。 [合并前验收](../../reports/agent-agnostic/A4-acceptance.md#合并前任务审批与普通成员复验)

### A5 空白安装、可选 Demo Pack 与通用 UI

基线 111 已通过两次空白启动。三套独立环境经真实 Chrome、Worker 或离线恢复分别验收。 [A5 阶段报告](../../reports/agent-agnostic/A5-acceptance.md)

- 重整单一开发迁移基线，默认只初始化 Owner 和组织基础。扩展启用、Runtime Instance 登记、Demo Pack 安装均由 Owner 显式操作。存量开发库按可核验的备份离线导入，保留组织资产与历史事实。 [基线与导入](DECISIONS.md#adr-a5-01--空白基线离线导入和-demo-pack)
- 补齐项目创建和 ACL 管理，以实际数据驱动 Studio、Chat、Task、Workspace、总览和审批。分别验收空库、显式安装 Pack 和存量导入，回读真实标识、授权、证据和原请求。 [A5 最终规格](A3_A6_FINAL_ROADMAP.md#a5-空白安装与-demo-pack) · [空白数据库验收](#空白数据库验收)

### A6 Codex 作为第二种真实 Agent

- 在 A3～A5 验收后，通过 A1 Runtime Registry、Binding 和 Adapter Contract 接入受控版本的 Codex 本机 App Server。通过 A2 执行服务、Session、账本及事件验收真实 Chat、Task、Worker 与 Artifact。 [接入决策](DECISIONS.md#adr-a6-01--第二个真实-agent-的验收边界)
- 同库核验 DSH 与 Codex 显式换代、原身份和组织资产、各自回执及权限隔离。原生 Session、Resume、Interrupt、Workspace、权限和用量逐项实测声明。通用核心协议沿用既有契约。 [A6 最终规格](A3_A6_FINAL_ROADMAP.md#a6-接入真实-codex)
- 在 macOS 实测 App Server v2 的私有 Unix 与认证回环传输。固定账号与原生线程，动态只读工具经 PAO 工作区授权。回读原轮次确认失联结果和中断，按原轮次计算已知用量。 [A6 阶段报告](../../reports/agent-agnostic/A6-acceptance.md)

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

1. 从全新 PostgreSQL 和空 Workspace 根两次启动，核对只有 Owner 与组织基础。通过通用 API 和实际浏览器创建任意项目、Bot、Profile、ACL、Conversation、Task 和 Workspace。无运行绑定时展示待配置，显式配置受控逐轮实例后，通过正式 Worker 交付 Artifact。
2. 在独立库显式启用扩展和安装 Demo Pack。验证预览、幂等重放、升级、停用、恢复、卸载及 Owner 修改保留，分别核对安装、项目授权、能力绑定及真实执行。
3. 在第三套隔离库导入受控历史快照，核对原 ID、历史回执、权限、证据、Workspace SHA-256、事件顺序和待核验原请求。空白库、Pack 生命周期、离线导入各自留存报告及界面截图。 [验收设计](A3_A6_FINAL_ROADMAP.md#a5-空白安装与-demo-pack)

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
