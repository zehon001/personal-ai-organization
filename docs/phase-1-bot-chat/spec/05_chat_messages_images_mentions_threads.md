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

## 4. 引用回复、Thread 与独立会话

| 操作 | 聊天界面 | 数据与 Agent |
|---|---|---|
| 引用回复 | 消息菜单「引用回复」将原消息预览放到当前输入框上方。点击已发送消息的引用卡片定位并高亮来源。 | 保存同一 Conversation 内的 `reply_to_message_id`，沿用当前消息所属的主时间线或分支。引用本身沿用该范围的 Agent 策略。 |
| 在 Thread 中讨论 | 根消息打开桌面右侧讨论面板，手机打开独立子页面。Thread 内的消息可用「在 Thread 中继续讨论」打开当前分支。 | 每个根消息有一条 `chat_threads` 记录，保存 `conversation_id`、`root_message_id`、`profile_version_id`、`created_at`。用户及 Bot 回复写入 `thread_id`。用户显式引用时才写入 `reply_to_message_id`。 |
| 新建会话 | 通过现有会话导航新建独立话题。 | 写入新的 `conversations` 记录，使用该会话自己的主 Session。 |

- 面板固定展示根消息，回复按 `sequence` 升序加载。独立输入框支持文字、图片、@Bot 和引用。收起保留主时间线位置及分支草稿，URL 保存当前 Thread，刷新后读回根消息和已发送历史。
- 主时间线中的讨论卡片显示回复数、最近作者、摘要和最后活动时间。空分支显示「开始讨论」。回复数按持久化的用户与 Bot 分支消息计算，根消息在主时间线保留原位置。
- 新建时固定主 Bot 的 Profile Version。`per_conversation` 继承主会话固定版本，`per_thread` 采用建分支时已发布的版本。其他被提及的 Bot 在首次接收时按分支固定各自版本。实时 ACL 和已发布权限仍在读取、排队和执行时生效。
- DSH 按 Conversation、Thread 和接收 Bot 复用同一原生 Session 与执行工作区。原生历史延续已完成的轮次，根消息与当前显式引用按预算进入提示词，尚未进入该原生 Session 的分支历史按 Profile 预算补入。项目和引用使用已有授权检查。主时间线的后续文本、其他分支历史和其他 Bot 的私有记忆均排除在自动注入范围之外。
- DSH 暂不可用时保留分支及已提交消息，生成失败可原位重试。已派发而结果待核验的请求保留 `unknown_outcome` 并阻止重放。面板开关和页面刷新只读取分支。

### API

| 接口 | 行为 |
|---|---|
| `POST /messages/{message_id}/threads` | 创建或获取根消息的分支。已属于分支的消息返回所在分支。 |
| `GET /conversations/{chat_id}/messages?scope=main` | 仅加载主时间线，根消息附带计算得到的 `thread_summary`。省略 `scope` 的旧客户端继续获得组合视图。 |
| `GET /conversations/{chat_id}/messages/{message_id}` | 按 Conversation 定位引用来源或刷新单条消息。 |
| `GET /threads/{thread_id}?conversation_id=…&after=…&limit=…` | 返回根消息、分页分支消息、讨论摘要和当前 Agent Session 状态。校验可选的 Conversation 参数。 |
| `POST /conversations/{chat_id}/messages` | 携带 `thread_id` 向分支发送，沿用 `client_message_id` 幂等及 `reply_to_message_id` 显式引用。 |
| `GET /threads/{thread_id}/stream` | 拉取分支事件，接受 `cursor` 和 `Last-Event-ID`。Conversation SSE 保留原事件并携带分支及根消息定位信息。 |

Thread 与消息读取均检查 Owner、Conversation 及项目授权。新字段由原表查询生成，旧消息和旧分支继续读取。

## 5. SSE 与持久化
- 消息先持久化，再推事件。
- 事件包含 message_id、sequence、sender、invocation_id/status。
- 重连使用 Last-Event-ID 或游标。
- 客户端按 message_id 去重，按 sequence 排序。
- 流式模型回复更新同一逻辑消息，不重复插入多条最终消息。
- 发送失败保留用户消息并提供重试；重试使用相同 client_message_id，防止重复。

## 6. 当前附件兼容
当前 `MessageAttachments.tsx` 仅支持小型 UTF-8 文本附件。图片需新增独立 image attachment API/组件；不能将二进制图片 Base64 塞入当前 JSON text endpoint。
