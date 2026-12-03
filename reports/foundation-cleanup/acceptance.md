# Bot & Chat Foundation Cleanup 1.0

2026-12-03，基线为干净的 `main@708e074`。交付分支为 `codex/bot-chat-foundation-cleanup`。

## C0 · 清理前的调用关系

|入口|实际依赖与重叠|
|---|---|
|Profile|Studio 已发送角色卡，BotProfile 仍接受 split V2；CreateBot 还接受 V1。三条弃用路由可重新生成或改写旧 Role/Persona，草稿与注册表还会临时转换历史。正式 Web 的版本、差异与回滚已使用新版路由。|
|上下文|Local Text 和 DSH 指令文件已复用 chat_prompt 的角色卡与规范渲染。DSH 每轮只发本轮消息和授权引用，旧 context_sections 枚举仍使用 role/persona。|
|Chat|本地模式进入 LocalChat、ChatComposer、useMessages 和 AgentPanels，经 chat_registry、chat_delivery 与独立 Worker 持久化。DEMO 进入 Chat.tsx，在 localStorage 保存独立消息并合成固定回复。|
|Workspace|workspace_domain 验证 Binding 标记与活动根；Studio 和迁移代码还会拼接默认根、目标根。managed_workspaces 对账并分配执行目录。Task 规划和 Session 分配对同一目录各执行一次准备。|
|文件与执行|workspace_files 的文件描述符操作、gateway 的授权与文件回执、migration 的封存与回滚、artifacts 的来源与版本各有调用方。agent_sessions 登记映射、租约与快照，adapter/dsh_agent 执行原生协议。|
|前端|Studio 页头和角色卡已经是写入口，Profile 读取仍回退到 role/identity。LocalChat 同时管理路由、成员菜单、消息行、主时间线和 Thread；两条时间线已共享分页、滚动及 Composer。|

开发库迁移号 99。68 个版本含 4 个 V1、63 个 split V2、1 个角色卡 V2。23 份旧草稿含 2 份 dirty，另有 1 份角色卡草稿。3 名活跃 Bot 的已发布版本仍需历史转换。启动前 Web/API 未监听，本轮用 scripts/db.sh 启动私有 PostgreSQL。已在 Git 外记录 68 份有效配置和 AGENTS.md 指纹、24 份草稿的修订及指纹，并记录历史业务表指纹。65 条 Conversation、286 条 Message、20 条 Thread、10 条 Agent Session、19 个 Artifact。基线定向验证 3 项通过，覆盖种子 Profile 权限、指令边界与 Workspace 代次隔离。

V2 只读规格中的旧 Profile 传输形态和当前 Blueprint 卡片发布契约有差异。保留稳定身份、追加版本、Session 固定、项目授权和历史可读等验收行为，按本里程碑收敛写入契约。

## C1 · Profile、版本与上下文

正式 Profile 保留 `schema_version: 2`，顶层字段为 `role_card`、`behavior_norms`、`model`、`runtime`、`context`、`memory_policy`、`knowledge_policy`、`skill_refs`、`tools`、`permissions`、`behavior`、`notifications`、`appearance`、`advanced`。[JSON Schema](../../docs/phase-1-bot-chat/schemas/bot-profile.schema.json) 和 [样例](../../docs/phase-1-bot-chat/schemas/bot-profile.example.json) 使用同一组上下文分区名。

- `role_card.identity` 固定 slug、显示名、头像、语言和时区。简介和标签由 `active_card_id` 选中的卡片投影；身份中保留的简介与标签供读取，服务端从卡片重新计算。各卡独立保存有序小节。共享的 `behavior_norms` 保存前言和全部有序小节。创建、草稿、润色、发布、Diff、Rollback 只接受或返回这套结构。
- 迁移 100 以原版本 ID 登记规范化投影。新发布直接读写版本表；历史与新版本共用 `effective_profile_versions`。草稿就地转换前保留完整原行，base、修订、dirty 和时间不变。待执行沙盒按快照转换，已结束的 22 条继续保留原文。266 条历史 Profile 命令回执有独立读取投影，原签名和原响应保留。新 Profile 不再携带旧 JSON 副本。
- 迁移 101 为确有重复正文的旧发布版本保存原始指令文本，开发库命中 0 条。新指令从当前卡和共享规范各读取一次，按完整正文去重；系统指令与提示词附录只作追加。Local Text 的系统消息与 DSH 的 AGENTS.md 共用渲染器，DSH 单轮消息继续只带本轮和授权引用。原生权限、工具授权和既有 Session 的 SHA 校验仍由原模块负责。
- 删除运行时 Role/Persona、双向 Markdown 拆解与回写、旧请求签名重构，以及旧 Profile 三条路由和独立 metadata PATCH。历史数据转换仅在迁移中执行，早期 090/092 种子升级保留在迁移目录。旧的 Studio 分区书签仍可定位正式角色卡编辑器。
- 数据核验覆盖 68 份发布快照、24 份草稿及相应指令，转换前后只规范化分区名称，全部指纹一致。15 张历史/业务表的行数和全行指纹一致。隔离库另外验证了旧头像、长文本、草稿嵌套小节、重复命令、权限确认、旧版回滚、DSH 新旧 Session 以及具有重复正文的历史指令。
- Python 定向集合 26 项、OpenAPI 192 个子检查通过。Chrome 3 项通过，覆盖新增/切卡、规范保存、头像、固定 slug 和发布。[角色卡操作实拍（合成数据）](profile-cards.png)

## C2 · Chat

本地模式的 `#/chat`、成员入口和 Thread 深链均进入 LocalChat。Conversation、Message、Thread 和 Invocation 来自 PostgreSQL；useMessages 处理 SSE/分页，ChatComposer 管理草稿及不可变发送回执，AgentPanels 读取 Session 和上下文分界。DEMO 的 DemoChatHistory 只读既有浏览器记录或示例，保留上下文及任务链接。固定回复、模拟发送状态和 localStorage 写入均已移除。

定向测试暴露基线查询丢失 `thread_id IS NULL`，分支回复会改写主线最近摘要。恢复原主线范围，保留实际发送/完成时间排序；分支仍在自己的根消息和摘要中更新。原有 Thread 和最近活动断言同时通过。后端 14 项覆盖图文、提及、并发建分支、引用/重试、附件事务与分页。受控 Chrome 8 项覆盖 DEMO 只读刷新、正式入口、多文件、草稿恢复、停止、Thread 及上翻分页。[分支入口实拍](chat-thread.png)

## C3 · Workspace 与 Agent Session

|职责|唯一入口与保留的约束|
|---|---|
|Binding、根与代次|workspace_domain 负责查找/确保 Binding、事务锁、当前根、默认根、旧 Studio 目录及已登记迁移目标。Studio 展示、迁移 apply/rollback/verify、备份和历史盘点共用解析。85 号偏好锁和 86 号 Binding 锁保护不同对象。|
|目录与文件|managed_workspaces 对账布局、配额和不可变资料，用同一分配函数创建 Chat/Thread epoch、Task Run 和沙盒目录。Workspace 文件仍通过 workspace_files 的描述符、权限、标记和完整性检查，workspace_gateway 校验 Owner/项目、Session 与代次。|
|Session 与运行器|agent_sessions 分配并持久化固定的版本、cwd、权限、上下文和租约；agent_adapter/dsh_agent 继续核验原生映射并执行、停止、恢复。Task 规划和登记在同一事务共享已锁定的 Binding 与 Profile，目录只分配一次；R0 Task 保留只读快照。|
|Artifact 与迁移|workspace_artifacts 继续通过已有 stage/commit、来源及版本机制提升产物。没有 Agent Session 的固定服务任务仍需准备输出目录。workspace_migration 负责清单、复制、封存和回滚，目标及历史根都取自同一 resolver。|

25 项后端定向测试通过，覆盖 Resolver、Workspace 安全、跨 Session/代次拒绝、Task/Chat 恢复、Artifact、备份恢复、回滚后的历史回执和三种 DSH 原生权限。Task 恢复用例额外断言每次领取只分配一次目录。

## C4 · 后端职责

- HTTP 路由只处理输入、当前资源授权、幂等和输出。会话列表、创建、主 Session 及 Thread 重置由 chat_delivery 编排；固定版本和当前版本都须允许该项目。Profile Diff 对派生简介/标签的排除归 bot_studio。
- 当前版本就是固定版本时，接收者解析、Session 创建和 Worker 授权复用已经读取的配置。版本不同时仍分别核验，暂停中轮次只按自身固定中断策略完成。Thread 重置一次读取并锁定 Conversation，保留原 Session/Bot 身份核验和命令回执。
- 删除 Workspace 偏好保存中不可能生效的 directory 比较。chat_registry 仍负责模型/Provider/Runtime 选择；旧 Provider 创建返回 410，历史已排队模型任务仍依赖按固定连接读取客户端。Thread 列表在原生对账前后分别读取，会话可能在对账中关闭，保留此处刷新。
- 隔离库、受控原生接口和契约定向集合 16 项、192 个 OpenAPI 子检查通过，覆盖组织和项目聊天、发布后固定版本、主/分支重置、撤权、权限同步、独立提及与历史回执。

## C5 · 前端职责

LocalChat 负责路由参数、成员和会话选择、创建及上下文面板。ChatTimeline 管理主线与 Thread 的定位、消息展示和操作；两者共用消息行、分页 hook 和 Composer。ChatMenus 负责新建及成员菜单、关闭后的焦点和 Studio 弹窗。目录与聊天共用成员显示名、头像、生命周期和时间格式，Studio 与新建会话共用 Profile 模型和 DSH 权限读取函数。保留原有 CSS、布局和交互。

ProfileCardsEditor 编辑自由分节；BotStudio 管理草稿和发布；ProfilePanel 读取固定版本。ChatComposer 继续负责图文、引用、发送与草稿恢复。AgentPanels 展示上下文分界与权限，WorkspacePanel、WorkspaceFiles、WorkspaceArtifacts、WorkspaceMigration 分别管理导航、文件回执、版本产物和迁移操作。

TypeScript、受影响源文件的 ESLint 和 13 项受控 Chrome 测试通过，覆盖成员归档、卡片发布、弹窗、图文草稿、Thread 重置、滚动锚点、停止生成及 DSH 权限。首次检查发现菜单提取时监听器清理位置有误，修复后用相同用例复验。
