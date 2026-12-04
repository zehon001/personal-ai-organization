# Bot & Chat Foundation Cleanup 1.0

2026-12-03，基线为干净的 `main@708e074`。交付分支为 `codex/bot-chat-foundation-cleanup`。

## C0 · 清理前的调用关系

|入口|实际依赖与重叠|
|---|---|
|Profile|Studio 已发送角色卡，BotProfile 仍接受 split V2。CreateBot 还接受 V1。三条弃用路由可重新生成或改写旧 Role/Persona，草稿与注册表还会临时转换历史。正式 Web 的版本、差异与回滚已使用新版路由。|
|上下文|Local Text 和 DSH 指令文件已复用 chat_prompt 的角色卡与规范渲染。DSH 每轮只发本轮消息和授权引用，旧 context_sections 枚举仍使用 role/persona。|
|Chat|本地模式进入 LocalChat、ChatComposer、useMessages 和 AgentPanels，经 chat_registry、chat_delivery 与独立 Worker 持久化。DEMO 进入 Chat.tsx，在 localStorage 保存独立消息并合成固定回复。|
|Workspace|workspace_domain 验证 Binding 标记与活动根。Studio 和迁移代码还会拼接默认根、目标根。managed_workspaces 对账并分配执行目录。Task 规划和 Session 分配对同一目录各执行一次准备。|
|文件与执行|workspace_files 的文件描述符操作、gateway 的授权与文件回执、migration 的封存与回滚、artifacts 的来源与版本各有调用方。agent_sessions 登记映射、租约与快照，adapter/dsh_agent 执行原生协议。|
|前端|Studio 页头和角色卡已经是写入口，Profile 读取仍回退到 role/identity。LocalChat 同时管理路由、成员菜单、消息行、主时间线和 Thread。两条时间线已共享分页、滚动及 Composer。|

开发库迁移号 99。68 个版本含 4 个 V1、63 个 split V2、1 个角色卡 V2。23 份旧草稿含 2 份 dirty，另有 1 份角色卡草稿。3 名活跃 Bot 的已发布版本仍需历史转换。启动前 Web/API 未监听，本轮用 scripts/db.sh 启动私有 PostgreSQL。已在 Git 外记录 68 份有效配置和 AGENTS.md 指纹、24 份草稿的修订及指纹，并记录历史业务表指纹。65 条 Conversation、286 条 Message、20 条 Thread、10 条 Agent Session、19 个 Artifact。基线定向验证 3 项通过，覆盖种子 Profile 权限、指令边界与 Workspace 代次隔离。

V2 只读规格中的旧 Profile 传输形态和当前 Blueprint 卡片发布契约有差异。保留稳定身份、追加版本、Session 固定、项目授权和历史可读等验收行为，按本里程碑收敛写入契约。

## C1 · Profile、版本与上下文

正式 Profile 保留 `schema_version: 2`，顶层字段为 `role_card`、`behavior_norms`、`model`、`runtime`、`context`、`memory_policy`、`knowledge_policy`、`skill_refs`、`tools`、`permissions`、`behavior`、`notifications`、`appearance`、`advanced`。[JSON Schema](../../docs/phase-1-bot-chat/schemas/bot-profile.schema.json) 和 [样例](../../docs/phase-1-bot-chat/schemas/bot-profile.example.json) 使用同一组上下文分区名。

- `role_card.identity` 固定 slug、显示名、头像、语言和时区。简介和标签由 `active_card_id` 选中的卡片投影。身份中保留的简介与标签供读取，服务端从卡片重新计算。各卡独立保存有序小节。共享的 `behavior_norms` 保存前言和全部有序小节。创建、草稿、润色、发布、Diff、Rollback 只接受或返回这套结构。
- 迁移 100 以原版本 ID 登记规范化投影。新发布直接读写版本表。历史与新版本共用 `effective_profile_versions`。草稿就地转换前保留完整原行，base、修订、dirty 和时间不变。待执行沙盒按快照转换，已结束的 22 条继续保留原文。266 条历史 Profile 命令回执有独立读取投影，原签名和原响应保留。新 Profile 不再携带旧 JSON 副本。
- 迁移 101 为确有重复正文的旧发布版本保存原始指令文本，开发库命中 0 条。新指令从当前卡和共享规范各读取一次，按完整正文去重。系统指令与提示词附录只作追加。Local Text 的系统消息与 DSH 的 AGENTS.md 共用渲染器，DSH 单轮消息继续只带本轮和授权引用。原生权限、工具授权和既有 Session 的 SHA 校验仍由原模块负责。
- 删除运行时 Role/Persona、双向 Markdown 拆解与回写、旧请求签名重构，以及旧 Profile 三条路由和独立 metadata PATCH。历史数据转换仅在迁移中执行，早期 090/092 种子升级保留在迁移目录。旧的 Studio 分区书签仍可定位正式角色卡编辑器。
- 数据核验覆盖 68 份发布快照、24 份草稿及相应指令，转换前后只规范化分区名称，全部指纹一致。15 张历史/业务表的行数和全行指纹一致。隔离库另外验证了旧头像、长文本、草稿嵌套小节、重复命令、权限确认、旧版回滚、DSH 新旧 Session 以及具有重复正文的历史指令。
- Python 定向集合 26 项、OpenAPI 192 个子检查通过。Chrome 3 项通过，覆盖新增/切卡、规范保存、头像、固定 slug 和发布。[角色卡操作实拍（合成数据）](profile-cards.png)

## C2 · Chat

本地模式的 `#/chat`、成员入口和 Thread 深链均进入 LocalChat。Conversation、Message、Thread 和 Invocation 来自 PostgreSQL。useMessages 处理 SSE/分页，ChatComposer 管理草稿及不可变发送回执，AgentPanels 读取 Session 和上下文分界。DEMO 的 DemoChatHistory 只读既有浏览器记录或示例，保留上下文及任务链接。固定回复、模拟发送状态和 localStorage 写入均已移除。

定向测试暴露基线查询丢失 `thread_id IS NULL`，分支回复会改写主线最近摘要。恢复原主线范围，保留实际发送/完成时间排序。分支仍在自己的根消息和摘要中更新。原有 Thread 和最近活动断言同时通过。后端 14 项覆盖图文、提及、并发建分支、引用/重试、附件事务与分页。受控 Chrome 8 项覆盖 DEMO 只读刷新、正式入口、多文件、草稿恢复、停止、Thread 及上翻分页。[分支入口实拍](chat-thread.png)

## C3 · Workspace 与 Agent Session

|职责|唯一入口与保留的约束|
|---|---|
|Binding、根与代次|workspace_domain 负责查找/确保 Binding、事务锁、当前根、默认根、旧 Studio 目录及已登记迁移目标。Studio 展示、迁移 apply/rollback/verify、备份和历史盘点共用解析。85 号偏好锁和 86 号 Binding 锁保护不同对象。|
|目录与文件|managed_workspaces 对账布局、配额和不可变资料，用同一分配函数创建 Chat/Thread epoch、Task Run 和沙盒目录。Workspace 文件仍通过 workspace_files 的描述符、权限、标记和完整性检查，workspace_gateway 校验 Owner/项目、Session 与代次。|
|Session 与运行器|agent_sessions 分配并持久化固定的版本、cwd、权限、上下文和租约。agent_adapter/dsh_agent 继续核验原生映射并执行、停止、恢复。Task 规划和登记在同一事务共享已锁定的 Binding 与 Profile，目录只分配一次。R0 Task 保留只读快照。|
|Artifact 与迁移|workspace_artifacts 继续通过已有 stage/commit、来源及版本机制提升产物。没有 Agent Session 的固定服务任务仍需准备输出目录。workspace_migration 负责清单、复制、封存和回滚，目标及历史根都取自同一 resolver。|

25 项后端定向测试通过，覆盖 Resolver、Workspace 安全、跨 Session/代次拒绝、Task/Chat 恢复、Artifact、备份恢复、回滚后的历史回执和三种 DSH 原生权限。Task 恢复用例额外断言每次领取只分配一次目录。

## C4 · 后端职责

- HTTP 路由只处理输入、当前资源授权、幂等和输出。会话列表、创建、主 Session 及 Thread 重置由 chat_delivery 编排。固定版本和当前版本都须允许该项目。Profile Diff 对派生简介/标签的排除归 bot_studio。
- 当前版本就是固定版本时，接收者解析、Thread 建立、Session 创建和 Worker 授权复用已经读取的配置。版本不同时仍分别核验，暂停中轮次只按自身固定中断策略完成。Thread 重置一次读取并锁定 Conversation，保留原 Session/Bot 身份核验和命令回执。
- 删除 Workspace 偏好保存中不可能生效的 directory 比较。chat_registry 仍负责模型/Provider/Runtime 选择。旧 Provider 创建返回 410，历史已排队模型任务仍依赖按固定连接读取客户端。Thread 列表在原生对账前后分别读取，会话可能在对账中关闭，保留此处刷新。
- 隔离库、受控原生接口和契约定向集合 16 项、192 个 OpenAPI 子检查通过，覆盖组织和项目聊天、发布后固定版本、主/分支重置、撤权、权限同步、独立提及与历史回执。

## C5 · 前端职责

LocalChat 负责路由参数、成员和会话选择、创建及上下文面板。ChatTimeline 管理主线与 Thread 的定位、消息展示和操作。两者共用消息行、分页 hook 和 Composer。ChatMenus 负责新建及成员菜单、关闭后的焦点和 Studio 弹窗。目录与聊天共用成员显示名、头像、生命周期和时间格式，Studio 与新建会话共用 Profile 模型和 DSH 权限读取函数。保留原有 CSS、布局和交互。

ProfileCardsEditor 编辑自由分节。BotStudio 管理草稿和发布。ProfilePanel 读取固定版本。ChatComposer 继续负责图文、引用、发送与草稿恢复。AgentPanels 展示上下文分界与权限，WorkspacePanel、WorkspaceFiles、WorkspaceArtifacts、WorkspaceMigration 分别管理导航、文件回执、版本产物和迁移操作。

TypeScript、受影响源文件的 ESLint 和 13 项受控 Chrome 测试通过，覆盖成员归档、卡片发布、弹窗、图文草稿、Thread 重置、滚动锚点、停止生成及 DSH 权限。首次检查发现菜单提取时监听器清理位置有误，修复后用相同用例复验。

## C6 · 清理后的调用关系

|入口|写入与读取路径|持久化边界|
|---|---|---|
|Bot Studio|ProfileCardsEditor → Studio 草稿 → bot_studio 校验与发布。版本、差异及回滚共用有效版本视图|草稿按 revision 检查并发。发布和回滚都追加版本，保留版本 ID、恢复来源和事件。|
|正式聊天|LocalChat → ChatTimeline / ChatComposer → FastAPI → chat_delivery。useMessages 订阅事件、分页和重连|Conversation、Message、Thread、Invocation、命令回执和 Outbox 属于组织服务。本地草稿可跨刷新恢复。|
|新建与恢复 Session|chat_delivery 或 task_agent → agent_sessions → managed_workspaces → workspace_domain。原生协议由 agent_adapter 与 dsh_agent 执行|记录版本 ID、Binding 及代次、工作目录、权限/上下文快照和 Lease。新建会话或显式重置选当前发布版。现有会话继续使用自己的版本。分支沿用 per_conversation / per_thread 策略。|
|文件及产物|workspace_gateway.authorize → workspace_files。workspace_artifacts 使用原有 stage、commit、来源和版本|文件按项目、Session、代次和 SHA 校验，Artifact 按版本登记。迁移服务负责清单、封存、切换与回滚。|

### 删除与保留

|清理的逻辑|现行入口或保留理由|
|---|---|
|Role、Persona、ROLE_TEXT_GROUPS、NORMS_TEXT_GROUPS、merge_split_profile、write_legacy_role_text、read_legacy_text、_legacy_prompt_sections 和双向转换|运行时和编辑器只使用角色卡及规范。迁移目录保存 V1、split V2 的一次性读取规则，以及升级前的 AGENTS.md 渲染规则，仅在对应迁移尚未应用时加载。|
|旧版 Profile 写入、旧历史/回滚和 Bot metadata PATCH，创建时的 V1 联合输入|统一创建、草稿、发布、不可变版本、Diff 与 Rollback。已执行版本的原 JSON、旧命令原签名、草稿和未完成沙盒转换前的原行有各自的存储位置。|
|DEMO 的固定回复、发送表单、模拟消息状态和 localStorage 追加|DemoChatHistory 只读先前保存在浏览器的 DEMO 记录。正式聊天的历史文本消息仍可按文本块展示，正式输入框已有的本地草稿及待确认回执继续支持恢复。|
|默认根、旧 Studio 根、迁移目标的重复拼接，Task 规划与登记重复对账/建目录|根定位归 workspace_domain。目录操作、迁移复制、文件安全和 Artifact 版本有不同的一致性边界，分别保留。|
|路由内的会话建单、重置与 Diff 规则，同版本多次读取，Workspace 偏好中不可命中的目录分支，跨页重复的菜单关闭和成员标签映射|使用现有服务及组件。固定版本与当前版本不同仍分别核验。原生对账、事务锁、Outbox、幂等回执及 Worker 重领继续保留。|
|新发布版本附带旧 Profile 副本|仅历史迁移 090/092 写其原始格式。在空库或旧备份上重放仍先产生当时的上下文分区名，再由 100 转换。两类发布共用版本激活与事件写入。|

此外，归档成员的显式读取、早期 Thread 提及接收者的版本查找、旧 Workspace 代次的回执核验、只读 Provider 退役响应和按旧句柄恢复运行均有实际调用方。物理 Workspace 中历史版本文件仍保留原始序列化，业务读取经过有效视图。旧 Studio 分区链接继续定位新编辑器。

### 定向验收结果

|阶段|环境和用例|结果|
|---|---|---|
|C0|开发库只读盘点。种子权限、原生指令边界、工作区隔离基线|3 项通过|
|C1|Profile Schema、迁移、身份/卡片、头像、版本、回滚、固定指令及 API 契约。受控 Chrome 编辑卡片|Python 26 项、OpenAPI 192 个子检查、Chrome 3 项通过|
|C2|Conversation、Thread、附件、引用、重试、最近活动。受控 Chrome 正式入口及 DEMO 只读|Python 14 项、Chrome 8 项通过|
|C3|Resolver、物理文件权限、Session 目录、三档原生权限、Artifact、迁移、备份和恢复|Python 25 项通过|
|C4|会话服务、版本权限、撤权、重置、独立提及和回执。OpenAPI|Python 16 项、192 个契约子检查通过|
|C5|角色卡和权限编辑、主线与 Thread、菜单/焦点、弹窗、移动布局、草稿、重连及停止|受控 Chrome 13 项、TypeScript 和定向 ESLint 通过|
|C6|复验 Profile/历史升级/固定快照与核心调用，另复验 Chat、Workspace、恢复及契约|两组分别 25 项与 20 项通过，后者含 192 个契约子检查|
|C6|Chrome → Vite → 真实本机 FastAPI → 隔离 PostgreSQL 与临时 Workspace。DSH 使用受控适配器|2 项通过。从聊天页创建 Bot、发布 v2 后读取原会话 v1。提交文件、模拟丢失 HTTP 回执、核验原操作、刷新并预览窄屏引用。|

C0–C6 复用了部分场景，计数按运行批次记录。真实模型推理、全量 pytest、全量 Playwright 和生产构建均未运行。旧浏览器用例曾等待不带参数的成员目录。基线聊天页实际请求含归档身份的目录。用例现等待该精确请求和成功状态，继续断言关闭后草稿、URL 与已发布版本，并增加读取原会话 v1 的断言。卡片和共享规范出现同一正文时，定向用例还核验两个原小节标题均保留，正文在规范下只出现一次。去重单位是去除首尾空白后的完整正文，保留自由 Markdown 中的段落和顺序。

最终只读复核了开发库 27 个 Bot 的正式版本列表。68 个版本全部通过 BotProfile 校验，65 个 Conversation 及 10 个 Agent Session 的固定引用均可解析。迁移前后 15 张业务表的行数及全行指纹相同，含 286 条 Message、20 条 Thread、129 条 Chat Invocation、19 个 Artifact 和 644 条命令回执。另逐项核对了 24 份草稿。5 个已登记的 Workspace 均可通过现行 resolver 以只读方式打开。原始配置、消息正文、业务文件和指纹明细只留在开发机。SQL 历史仅新增 100、101。另从 main 基线和本分支分别初始化空库，逐项比对六个种子版本的原始 Profile、历史副本和两个已生成的 AGENTS.md，结果一致。

实操截图分别展示新版本的发布反馈、核验回执后的 Workspace 文件和窄屏输入框的固定版本引用。[发布 v2](published-profile.png) · [文件回执](workspace-desktop.png) · [窄屏附件预览](composer-mobile.png)

下列命令在仓库根目录运行。第一组复验历史库升级、权限和快照。第二组复验会话与物理文件边界。

```sh
.venv/bin/python -m pytest -q tests/test_bot_profiles.py tests/test_profile_avatars.py tests/test_profile_instructions.py \
  tests/test_bwc_recovery.py::test_reporter_migrates_open_native_chat_and_routes_each_message \
  apps/api/tests/test_core.py::test_chat_worker_recovery_snapshot_and_history \
  apps/api/tests/test_core.py::test_profile_rollback_draft_isolation_and_atomic_decomposition \
  tests/test_phase1_chat.py::test_old_v2_context_keeps_selected_sections_in_order \
  tests/test_assets.py::test_private_recall_correction_and_sensitive_guard -k 'not live_agents'
.venv/bin/python -m pytest -q tests/test_phase1_chat.py::test_conversation_keeps_version_and_message_contract \
  tests/test_phase1_chat.py::test_concurrent_thread_creation_and_scope_checks \
  tests/test_phase1_chat.py::test_thread_context_response_and_image \
  tests/test_phase1_chat.py::test_thread_survives_unavailable_runtime_and_retries \
  tests/test_chat_attachments.py::test_multiple_attachments_atomic_send_and_concurrent_replay \
  tests/test_chat_workspace_stability.py::test_recent_activity_and_bidirectional_history_pages \
  tests/test_chat_workspace_stability.py::test_thread_reset_is_scoped_idempotent_and_has_durable_boundary \
  tests/test_bwc7_resolver.py tests/test_bwc7_files.py::test_chat_and_task_stages_cannot_cross \
  tests/test_bwc7_files.py::test_recheck_file_descriptor_and_refuse_oversize_or_secret \
  tests/test_bwc7_artifacts.py tests/test_bwc7_backup.py \
  tests/test_bwc_recovery.py::test_task_worker_loss_and_no_duplicate_delivery \
  tests/test_dsh_agent.py::test_native_permission_mode_and_workspace_are_pinned tests/contracts/test_openapi.py
npm --prefix apps/web run typecheck
```

浏览器复验使用已就绪的隔离栈。PAO_STABILITY_LOCAL 选择真实 HTTP 用例，PAO_E2E_BASE_URL 指向该隔离栈的前端。

```sh
PAO_STABILITY_LOCAL=1 PAO_E2E_BASE_URL=http://127.0.0.1:18975 \
  npm --prefix apps/web test -- tests/chat-layout.spec.ts tests/chat-stability-local.spec.ts --workers=1 -g '真实本地 API'
```

### 保留的技术债务

- ChatTimeline 仍集中处理跨主线/Thread 的滚动锚点、键盘焦点和消息动作。ChatComposer 与 WorkspaceFiles 保留各自的异步回执和恢复状态。三个组件仍较长，状态边界由跨刷新、迟到响应和换代用例保护。
- 历史原文、有效投影和少数原始指令快照需要一起备份。开发库没有重复正文的旧指令特例，也没有待运行的历史沙盒。隔离库用合成样本验证了重复指令，以及 queued/running 沙盒升级、completed/failed 原行保留。
- 原生模型实机及 Worker 领取 COMMIT 确认丢失的端到端场景沿用已有独立验证与限制。当前覆盖原生接口、租约及恢复路径的定向用例。[已有稳定性记录](../bot-chat-stability/acceptance.md)

### 后续 Memory、Knowledge、Skill 的依赖接口

|需要的能力|现有接口及使用边界|
|---|---|
|读取 Bot 策略|通过 bot_studio.current / lookup_version 按 Bot 和版本取回有效 Profile，再读 memory_policy、knowledge_policy 和 skill_refs。角色卡文字仅进入上下文。项目授权取当前服务端记录。|
|读私有记忆|assets.read_memories(conn, bot_id, project_id, query) 先调用 db.authorize_project，再过滤当前 Bot、有效期及状态。项目与 Bot 身份必须来自服务端已验证的会话或任务。|
|取得 Knowledge / Skill 固定版本|assets.pins(conn, bot_id, project_id) 解析已采用、已发布且证据有效的版本。agent_sessions.allocate 把可用引用写入 context_snapshot，runnable 在派发时复核可见性。组织级会话保持独立范围。|
|进入上下文|上下文只接收固定 Profile 和经授权的引用。chat_prompt 生成文本模型系统消息及 DSH 本轮输入。profile_instructions 管理发布版 AGENTS.md 和 Session cwd 的不可变副本。|
|保存证据或交付文件|先经 workspace_gateway.authorize 确认 Owner、项目、Session 与 Binding 代次。文件由已有 stage/commit 操作写入，产物用 workspace_artifacts.promote / deliver 登记来源及版本。|

以上接口均已存在。本里程碑的实现范围止于 Bot、Chat、Workspace 与 Agent Session 基础层。

## 最终复核 · 必需上下文

生效角色卡和行为规范固定加载，当前用户消息始终发送。`context_sections` 控制可选项目上下文、最近消息及 DSH 授权引用，支持空列表。Local Text 系统消息和 DSH 的 `AGENTS.md` 共用固定 Profile 指令。两项补充指令按变量展开后的完整正文去重，历史 DSH 指令文件按已固定的字节恢复。[Profile 配置说明](../../docs/phase-1-bot-chat/spec/03_bot_profile_schema.md#7-context)

24 项 Context Builder、Profile Schema 和固定快照定向测试通过。覆盖默认及空列表、单独选择授权引用、可选历史、两项补充指令去重、旧分区标记归一化和草稿回执重放。开发库迁移号 101，68 份版本和 24 份草稿均通过只读校验。FastAPI、OpenAPI 快照和独立 JSON Schema 的分区定义一致。

Chrome 通过 3 项受控角色卡页面用例及 1 项真实本地 FastAPI 和隔离 PostgreSQL 用例。操作覆盖键盘切换、分区保存、刷新、全关后校验和 390 px 窄屏。全量测试和真实 DSH 推理本轮未运行。[上下文页面截图](studio-required-context.png)

## Git 交付

审计、Profile、Chat、Workspace/Session、后端、前端和最终兼容性复核的提交依次为 `f64dfbf`、`3636f25`、`2beb291`、`27067c7`、`d481fce`、`eb8ffe3`、`e7138fb`。分支 `codex/bot-chat-foundation-cleanup` 已推送，2026-12-03 读回远端 `origin` 的提交为 `9b27e75`。本次必需上下文复核作为同一分支的本地提交交付。main 基线为 `708e074`。

私有开发库已升级到 101，启动时应配套本分支的 API 和 Worker。复现 99 号契约可使用单独的旧版数据库。验收结束后已移除本轮的隔离测试库结构和临时 Workspace，关闭测试栈，并将私有数据库恢复到审计前的停机状态。
