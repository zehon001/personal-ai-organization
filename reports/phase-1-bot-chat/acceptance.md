# Phase 1 本地验收

后续的 Thread 对话分支、真实 DSH 三轮隔离与桌面、手机交互见 [Chat Thread 专项验收](thread-acceptance.md)。

## 基线

2026-11-28。记录旧 API 快照差异与正在运行的本机模型状态。详见 [基线审计](../../docs/phase-1-bot-chat/BASELINE_AUDIT.md)。

## A — Schema 与旧数据

隔离 PostgreSQL 通过旧 JSON、UUID 与项目的保留检查。Phase 1 示例通过两套校验，未知字段类型被拒绝。定向 API 回归 11 项通过。升级前开发库已恢复核对 62 张表，备份位于 Git 外的 .local/backups。

## B — Registry

隔离 PostgreSQL 验证新 Bot 无发布版本及项目授权，空表单和重复 slug 被拒绝。复制保留资料而清除模型和授权，草稿不能直接激活。定向 API 回归 12 项通过。现有成员页仍由旧入口读写，Studio 接线在 D。

## C — 发布契约

PostgreSQL 定向回归 13 项通过。保存过期修订返回 409；视觉能力和工具 Grant 错误定位到字段。重复发布返回同一版本。发布前草稿不可被正式读取，回滚生成第 3 版并保留历史。两个既有聊天/模式切换浏览器检查通过。

## D–E — Studio 与 Runtime

在 1440×900 Chrome 按向导创建新 Bot，检查 15 个分区，跨分区保存并刷新，选择 Provider、模型和 Runtime。Qwen 沙盒返回真实文本并显示 Draft 修订号。本地发布、嵌套 Diff 与回滚产生 v1、v2、v3。1024×768、390×844 实际调整视口并截图。真实本机模型也在新 Bot 的正式会话生成候选回复。Secret 加密、只写不回显和回环地址校验通过隔离 API 测试。

## F–I — 消息契约

数据库/API 定向回归 21 项通过，覆盖会话快照、消息幂等、真实图片字节及下载边界、定向接收者、审计、Thread 根与隔离上下文。Chrome 真实上传、图片预览、键盘提及、原消息跳转及 Thread 重新打开均通过。模拟一次 HTTP 上传失败后从同一界面重试，第二次写入真实开发库。

## 发布配置支持情况

|Studio 分区|生效范围|
|---|---|
|身份|名称、简介和稳定 slug 写入 Registry，语言进入推理；标签、时区与头像引用可保存。|
|职责|使命、职责、边界、质量、升级和输出偏好写入模型提示。固定业务服务保留其原有业务输出规则。|
|人设|语气、示例、表达规则与禁止行为写入模型提示。|
|模型|独立 Provider/Model 目录，模型选择、采样、预算、超时、视觉与候补校验。发送时选择可用快照。|
|运行时|固定业务服务、总助手混合策略、本机 llama.cpp、本机兼容接口。会话或 Thread 固定 Profile。|
|上下文|系统指令、顺序、历史裁剪、回复引用、图像输入及可授权的项目上下文。摘要与压缩为保存偏好。|
|记忆策略|结构化保存和回显。聊天注入暂未接入。|
|知识与技能|可编辑项目范围和 Skill 版本引用，校验存在性与允许范围。聊天注入暂未接入。|
|工具|项目上下文只读工具有输入结构、预演、调用次数与双层权限检查。模型无工具调用入口。|
|权限|Owner 项目范围、显式 Bot membership、Allow/Deny 与工具 Grant 在后端生效。文件、网络、审批和风险引用为配置。|
|行为|澄清、回复总结、状态展示和暂停中断策略。主动行为限定用户请求。|
|通知|保存站内事件、安静时段和级别偏好。投递未接入。|
|外观|主题头像颜色、聊天标签和模型徽标。头像资产引用可保存。|
|高级|提示词附录与沙盒输入快照。实验标记和备注保存到版本。|
|版本历史|不可变快照、按分区只读查看、嵌套 Diff、理由及回滚来源。|

沙盒模型实测使用经校验的本机 Qwen2.5 0.5B 和 llama.cpp。固定业务沙盒在回退事务内执行，测试结果独立于会话及业务状态。视觉数据经过本机兼容协议桩验证，当前开发实例的 Qwen 是文本模型，浏览器走显式保存图片的路径。

## 截图

- 工作台：[身份](studio-identity.png)、[人设](studio-persona.png)、[模型](studio-model.png)、[Runtime](studio-runtime.png)、[知识引用](studio-knowledge.png)、[工具](studio-tools.png)、[权限](studio-permissions.png)、[版本 Diff](studio-history.png)。
- 本地聊天：[模型正式回复](chat-local-model.png)、[Bot 操作](chat-menu.png)、[图片查看](chat-image-preview.png)、[键盘提及](chat-mention-picker.png)、[桌面 Thread](chat-thread-desktop.png)。
- 响应式：[Studio 平板](studio-tablet.png)、[聊天平板](chat-tablet.png)、[Studio 手机](studio-mobile.png)、[Thread 手机](chat-thread-mobile.png)。

## J — 联合验收

2026-11-29 Asia/Shanghai。前端 5173、API 8875、私有 PostgreSQL、任务 Worker、文本模型 Worker、兼容模型 Worker 均在运行。实测四个种子 UUID、原发布 v1 与所有既有会话的固定版本绑定；未读取原业务报告正文。

|入口|结果|
|---|---|
|`PAO_UI_SMOKE=1 .venv/bin/python -m pytest -q apps/api/tests tests`|48 项通过，159 个子检查通过。包含隔离数据库、TCP SSE 续传、既有业务与本阶段协议测试。|
|`PAO_E2E_LOCAL=1 npm --prefix apps/web test`|10 项通过。实际建立新 Bot 并编辑全部配置分区，草稿沙盒、发布 v1/v2、Diff、回滚 v3、正式回复、停止、暂停、恢复和归档。图文、引用、@Bot 与 Thread 在真实 API 上操作。|
|`npm --prefix apps/web run lint` 与 `run build`|ESLint、TypeScript、Vite 构建通过。|
|`.venv/bin/ruff check apps scripts tests`、`git diff --check`|通过。|
|`tests/contracts/export_openapi.py` 与运行实例深比较|OpenAPI 3.1 有 103 条路径、125 个操作，快照与实际实例完全一致。|
|开发库迁移和恢复|`073–081` 已应用。升级前快照恢复核对 62 张表，升级后核对 73 张表。快照在 Git 外的 `.local/backups/`。|
|视觉核对|1440×900、1024×768、390×844 共 17 张 PNG，经 Chrome 实操并检查截图。|

## 实施位置

- `apps/api/profile_schema.py`、`bot_studio.py` 与迁移 073–075 提供 Registry、草稿、历史、Diff、发布及回滚。旧 Profile API 继续接受 v1，当前工作台使用新的 `/bots/{bot_id}/profile/...` 接口。
- `apps/api/chat_registry.py`、`provider_secrets.py`、`apps/extensions/sandbox.py` 和 `text_runtime.py` 提供目录、沙盒、授权的提示上下文和模型 Worker。公开目录为 `/providers`、`/models` 和 `/runtime-adapters`。
- `apps/api/chat_delivery.py`、`chat_images.py` 与迁移 077–080 扩展会话、图片、Invocation 和 Thread。沿用 `/conversations/{chat_id}/messages`、SSE 与 Outbox，追加 `/attachments/images`、`/bots/mention-picker`、`/threads/{thread_id}` 等接口。
- `apps/web/src/BotStudio.tsx`、`LocalChat.tsx`、`ChatComposer.tsx` 为正式浏览器入口。前端验收新增 `apps/web/tests/phase1.spec.ts`，可按本节命令复跑。
