# Phase 1 本地基线审计

2026-11-28 Asia/Shanghai。HEAD、origin/main 本地引用、git ls-remote 的 main 均为 `bf37fd11c53f7765e55d46ede34981eb5e68e505`。开工时唯一未跟踪目录为本阶段用户提供的规格。对照 M1、M2 与联合验收报告，检查了本地源码、数据库及运行实例。

|范围|实际状态|本地证据与改造点|
|---|---|---|
|Bot 查询与创建|真实持久化，部分实现|db.seed_core 使用 UUIDv5 创建四个角色。main 的 POST /bots 创建 draft 但同时立刻写入 v1。默认无 membership。无复制、成员创建界面或安全发布门。|
|Bot 生命周期|真实持久化，部分实现|main 白名单转换写 bots 及 Outbox。configured → active 不检查运行器。core.active_bot 与现有 SQL 生效期视图拦截新工作。|
|Profile、历史、回滚|真实持久化，部分实现|001_core.sql 中不可变 bot_profile_versions、(bot_id,id) 外键、唯一版本号。旧 PATCH 直接追加，按 expected_version 乐观并发；历史按版本降序；回滚复制旧 JSON。ProfilePanel 只编辑名称、简介、职责和语气。无 Draft/Validate/Test/Diff。|
|Provider / Model / Runtime|文本推理真实，配置未实现|text_runtime.py 通过 text_jobs、90 秒心跳与 scripts/model_service.py 驱动本机 Qwen；Unix socket 和固定权重。其他任务的 runtime.py 是另一条执行链，含 DEMO 回执。旧 model_policy 字符串无连接、模型、密钥目录或 Provider API。|
|业务聊天|真实持久化|core.chat_reply 可调用 assistant_reply、SDK lookup、报表、调查。项目 ACL 先于查询。总助手自由聊天在模型不可用时返回确定性帮助。未知 SDK 进入知识缺口。未识别 slug 原本返回 DEMO Runtime 回执。|
|DEMO 与 LocalChat|分别为静态演示和正式持久路径|Chat.tsx 使用 org-demo-chat-* localStorage 及静态首屏。Local.tsx 使用本机 API，但未知成员头像错误继承第一条演示记录。core-client 只显示字符串错误，LocalChat 有会话、同序号更新和停止。|
|会话、消息与 SSE|真实持久化，部分实现|001_core.sql 按 conversation/sequence 唯一。core.message_pair 事务中追加双消息及 Outbox。Last-Event-ID TCP 测试存在。Conversation 未钉住 Profile。生成时 text_jobs 固定入队版本，现有历史查询未区分接收 Bot。|
|文本、图片附件|文本真实，图片未实现|MessageAttachments.tsx 使用独立 JSON 文本 API，限 UTF-8 TXT/Markdown 64 KiB；检查文件名、MIME、内容、同会话 ACL。无图片二进制、预上传、预览或清理。|
|引用、Thread、@Bot|任务引用真实；聊天功能未实现|既有 quote-to-request/create-task 保存来源并有验收。无 reply_to、持久 Thread 或结构化提及。|
|测试|真实 PostgreSQL、TCP、浏览器和少量前端模拟|test_core.py、test_transport.py、test_text_runtime.py 覆盖权限、并发幂等、旧版本、取消与撤权。console.spec.ts 有 DEMO、真实跨标签与 Worker 验收，Profile 仅模拟旧 PATCH。|

已运行服务在 5173 / 8875，API 返回本机模型 available。公共开发 schema 有 4 个 v1 Bot、7 项现有 membership、12 个会话、28 条消息。总助手有旧 Profile expertise 未列出的 documents membership（由 automation.sql 加入）。启动中的 API 尚未应用仓库的迁移 032，后续升级要以代码重新启动。数据库未读取业务原文。

开工回归 `pytest -q apps/api/tests tests/contracts tests/test_text_runtime.py` 为 17 通过、1 失败，135 子检查通过。失败为旧 OpenAPI 与当前代码的 nullable 响应差异。保留此证据，随 Phase 1 API 导出同一份新快照。
