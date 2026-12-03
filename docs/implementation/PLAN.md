# 实施路线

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
