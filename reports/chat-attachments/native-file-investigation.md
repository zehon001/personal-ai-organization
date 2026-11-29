# DSH 原生文件附件核对

这是修改前的只读核对记录。Owner 随后已在同一聊天授权修改桥接；当前实施和验证结果见 [原生文件验收](native-file-acceptance.md)。

2026-11-29，Asia/Shanghai。仅检查本机安装的 DSH 与现有桥接源码；未修改外部仓库、桌面 Profile、权限或工具配置，未通过通用 HTTP 绕过 PAO 专用 socket。

## 已确认的接口与边界

安装包源码根为 `/Applications/DeepSeek Harness.app/Contents/Resources/app.asar/dsh/node_modules/@deepseek-ai/`，下表路径相对此根。源码通过 Electron 的只读 ASAR 文件访问读取。

| 位置 | 实际接口或行为 |
| --- | --- |
| `dsh-api-session-controller/src/types.ts:80–88` | `PromptContentPart` 为 `{type:'text',text}`、编码图片或 `{type:'file',receiptId}`。没有通用 `resource_link` / `file://` 直接读取入口。 |
| `dsh-client-file-upload/src/index.ts:112–139` | `upload(agent, {data: base64, name?}, signal)` 或 `uploadStream({sessionId,data:AsyncIterable<Uint8Array>,signal?,name?})` 返回 `{receiptId,file}`。 |
| `dsh-attachment/src/types.ts:39–46` | 原生 `FileAttachmentRef` 为 `{attachmentId,name,bytes}`，`attachmentId` 是内容哈希标识，不是路径。 |
| `dsh-client-file-upload/src/index.ts:188–195` | `resolve(agent,receiptId)` 仅从该 Agent 的精确 Session 暂存集合解析；其他 Session 的 receipt 不可复用。 |
| `dsh-api-session-controller/src/commands.ts:340–375` | 原生 Prompt 先解析本 Session 的 receipt，再创建包含文件引用的消息；绑定与请求 ID 一同提交。 |
| `dsh-llm/src/content.ts:144–181` | 文件不会整体作为正文或二进制交给模型。原生文件块转成文件名、大小、哈希和只读文件路径的短引用，并要求模型按需调用文件工具读取。 |
| `dsh-llm/src/index.ts:1062–1075` | 路径通过 `attachments.fileHostPath(ref)` 与 `fs.processPathFromHostPath(hostPath)` 解析。仅提交原生文件引用，并不会自动授予读取工具。 |
| `dsh-attachment-local/src/index.ts:180,236–249` | 原生上传使用 DSH 自己的内容寻址附件存储。它不是 PAO 的 Session 临时目录，不能将它描述为发送结束后自动清理的临时文件。 |

PAO 当前桥接源码位于 `/Users/azusako/Project/AITools/dsh-plugins/plugins/dsh-agent-bridge/`：

- `lib/scoped-socket.js:151–159` 的 `prompt()` 强制 `content.length === 1` 且唯一元素为非空 `text`。原生文件 receipt 会被拒绝为 `bridge/invalid-prompt`；专用方法表也没有上传入口。
- `lib/scoped-socket.js:278` 挂载 `restrict-tools`；`lib/restrict-tools.js:4` 使用 `ctx.tools.restrict({allow: []})`。当前 `pao-chat` 没有读取工具。
- 因此，只在 PAO 写入 `Session/input` 再发送文件路径，当前 DSH 也读不到内容。不能把这种情况验收为“Agent 可读取附件”。

## 不能直接打开通用 read 工具

`dsh-fs-local/src/index.ts:69–72` 明确说明 cwd 只是相对路径默认值，不是隔离边界。`dsh-fs-sandbox/src/index.ts:5–8` 明确说明只对修改操作设限，所有模式都允许读取。即使维持 `read-only` 权限，直接允许通用 `read` 也会扩大可读范围，无法满足不同 Bot、Conversation 附件隔离的要求。

## 可审查的最小实施范围

本次需要以下三项配套变更。原生上传提供已验证的文件消息语义，专用工具提供实际读取与隔离；两者不能互相替代。无需把整份文件塞进 Prompt，也无需自动导入 Bot Workspace 或 Artifact。

1. PAO 在当前消息正式提交后、派发前，将其附件写入所属 Agent Session 的 `input/<message-id>/`。文件只读，目录和文件名由服务端生成；校验作用域、无符号链接、大小与 SHA-256。引用只包含附件 ID、文件名、类型、大小和受控相对路径。
2. 现有 `dsh-agent-bridge` 增加专用 Session 上传入口，先核对 Session、Workspace 和当前消息清单，再调用原生 `fileUploads` 获取该 Session 的 receipt；Prompt 允许文字与这些文件 receipt。增加版本及能力握手，只有原生上传和受控读取同时就绪时才声明支持。PAO 发送原生文件块及短引用，不传内联正文。DSH 原生附件存储与 PAO 临时副本的生命周期分别记录，不宣称原生存储会自动清理。
3. 桥接仅对 PAO 专用 Session 增加 `read_message_attachment`，参数为不透明附件 ID 和有界读取窗口。它核对原生引用与 PAO 清单的哈希后，只读取该 Session 当前已绑定消息的精确输入副本；不接受任意路径，不调用 Shell，不注册通用 `read`，不开放其他工具。Bot 角色卡和原生权限保持原值。能力缺失、清单错配、跨 Session、文件变化或清理后明确拒绝派发／读取，不退回内联全文。

重试沿用消息与附件 ID。结束、取消、失效或超时按同一清单撤销工具可读范围并清理 PAO 临时输入；消息附件事实源与历史下载仍保留。显式授权的后续任务需要自己的绑定，不能继承整个会话目录。定向验证须截取模型请求，确认只有短引用；真实桌面 DSH 调用工具读取文件中独有的校验值，并覆盖跨 Bot／Conversation／Session 拒绝、路径和符号链接负例、失败重试与清理。

**当前结论：单改 PAO 不能同时实现“文件引用、Agent 实际读取、原有隔离边界”。必须扩展现有只读范围内的桥接能力；以上为待授权的外部变更范围，不是已经完成或验收的能力。没有生成不完整的上传补丁，也没有启用任何新工具。**
