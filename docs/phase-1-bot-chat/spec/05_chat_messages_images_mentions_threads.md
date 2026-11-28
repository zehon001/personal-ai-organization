# 05 — Chat 消息、图片、@Bot、Reply/Thread

## 1. 消息数据模型
消息正文不再仅有 `text: str`。采用结构化 content blocks：
- `{type:"text", text:"..."}`
- `{type:"image", attachment_id:"...", alt_text:"..."}`
- `{type:"mention", bot_id:"...", display_name:"...", start:0, end:...}`

消息顶层：
- id
- conversation_id
- sequence
- sender_type / sender_id
- content_json
- reply_to_message_id nullable
- thread_id nullable
- delivery_status
- created_at
- client_message_id/idempotency_key

保留当前 API 对纯文本 `{text}` 的兼容输入，服务端归一化到结构化 blocks，旧消息读取时兼容旧 JSON 结构。

## 2. 图片
- 支持 PNG/JPEG/WebP/GIF（若解码/安全检查可验证）；第一版可明确限定 PNG/JPEG/WebP。
- 每条消息最多 10 张图片；单张大小默认 10 MiB，可配置。
- 支持文件选择、剪贴板粘贴、拖拽。
- 上传先创建 Pending Attachment，服务端校验 magic bytes、MIME、大小、像素尺寸和恶意文件策略。
- 私有存储；不公开猜测 URL。
- 消息发送时绑定 Attachment，验证 Owner、Conversation、Project Scope。
- 失败可重试；未被消息引用的 Pending Attachment 定期清理。
- 前端图片预览和点击放大。
- Runtime 通过受控 Attachment Ref/短期 URL 读取。
- 模型没有 Vision Capability 时，发送前提示“当前 Bot 模型不支持图片理解”，可选择更换模型；不能默默忽略图片。
- 图片消息可不带文字。

## 3. @Bot
Mention Token 是结构化实体，不能只在 text 中用正则解析。
- Picker 根据 Owner 可用 Bot 和当前 Project Scope 过滤。
- 默认最多 3 个 Mention。
- 提及 Bot 必须 Active、已获项目授权且模型/Runtime 可用。
- 消息发送后，为每个被提及 Bot 创建独立 Response Invocation，记录状态 queued/running/completed/failed。
- 每个 Invocation 固定 Profile Version、Model/Runtime、附件引用和授权上下文。
- 每个 Bot 的上下文最小化；不自动注入其他 Bot 的私有 Memory。
- 没有 Mention 时发给当前会话主 Bot。
- 明确 Mention 时仅发给被提及者，不自动附加当前主 Bot。
- 当前阶段不创建 Request/Task，不触发 Dispatcher。
- 部分 Bot 失败不丢失其他成功响应，UI 展示每个 Bot 状态。

如果完整的多 Bot 单消息回复会显著扩大当前实现复杂度，可将 Phase 1 第一小步限定为“一个消息只允许 @ 一个 Bot”，但 API 和数据结构必须预留多个 Mention；必须在 PLAN 中说明，不得默默假装支持多 Mention。

## 4. Reply / Thread
- 消息可回复任意同 Conversation Message。
- `reply_to_message_id` 必须指向同一 Conversation 可见消息。
- Thread 具有 root_message_id、conversation_id、created_at。
- Thread 消息保存 thread_id。
- 默认 Thread Context = root message + 当前回复链，不自动加入主会话之后的消息。
- 用户可在 Thread 中继续文字/图片消息。
- 点击引用卡片跳转原消息并高亮。
- Thread 右侧面板可关闭，窄屏进入独立子页面。

## 5. SSE 与持久化
- 消息先持久化，再推事件。
- 事件包含 message_id、sequence、sender、invocation_id/status。
- 重连使用 Last-Event-ID 或游标。
- 客户端按 message_id 去重，按 sequence 排序。
- 流式模型回复更新同一逻辑消息，不重复插入多条最终消息。
- 发送失败保留用户消息并提供重试；重试使用相同 client_message_id，防止重复。

## 6. 当前附件兼容
当前 `MessageAttachments.tsx` 仅支持小型 UTF-8 文本附件。图片需新增独立 image attachment API/组件；不能将二进制图片 Base64 塞入当前 JSON text endpoint。
