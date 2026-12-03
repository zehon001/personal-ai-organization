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
