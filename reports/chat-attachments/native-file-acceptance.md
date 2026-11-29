# 原生文件附件验收

2026-11-29，Asia/Shanghai。Owner 在当前聊天明确授权修改现有 `dsh-agent-bridge`。PAO 原工作分支为 `codex/chat-composer-attachments`，配套桥接原工作分支为 `codex/chat-file-attachments`；按 Owner 后续要求均已合并、推送至各自 `main` 并清理功能分支。初版交互与正文内联的历史记录保留在 [初版报告](acceptance.md)。

## 合并与推送

- PAO 功能提交 `dabf38b`、`1c9ce00` 通过合并提交 `15537f7` 进入 `main` 并正常推送。
- 桥接功能及兼容修订截至 `81ad92f`，通过 `c42740a` 合入并推送至 `dsh-plugins/main`。
- 两个合并均无冲突，合并后的代码与已验收的功能分支文件树一致；仅追加合并状态文档。两个本地功能分支已删除，远端同名功能分支均不存在，没有改写提交历史或强制推送。
- 本次未重复运行测试或构建，沿用下方既有定向验收；安装包所指目录的代码未变，无需为分支切换重启服务。

## 最终行为

1. Composer 发送接口、原子消息关联、幂等、历史查看和下载保留，历史追加入口继续关闭。原生能力缺失在提交前明确拒绝，不回退到正文内联。
2. Worker 获得授权与原生租约后，只将当前消息附件投影到所属 Session 的 `input/<message-id>/<attachment-id>.txt|md`。文件为 `0400`，路径由服务端生成；复用描述符安全 I/O，检查归属、代次、配额、符号链接、硬链接、大小、权限和 SHA-256。
3. 桥接使用 DSH 原生 `fileUploads`，取得仅属于该 Session 的 receipt。相同 request/manifest 幂等；消息以 `type:file` 原生块附带，文件正文不进入 PAO 构造的 Prompt。
4. 按 Owner 截图反馈，删除原生用户消息中的内部 JSON 清单和工具说明。原生文件卡片负责展示文件；Agent 通过句柄中的原生路径调用 `read_message_attachment`。该工具只将精确已授权句柄映射回当前 PAO 输入副本，不打开调用者传入的任意路径。读取窗口最多 200 行、正文 16 KiB，长行通过列游标继续。
5. 全局工具继续全部关闭。专用读取工具注册在每个实际 Agent 的局部作用域；原生权限、角色卡和长期资料配置不变。附件与工具结果仍是不可信用户资料，不能授予权限。
6. 确认完成、失败或停止后撤销 grant 并删除 PAO 临时副本；结果未知保留副本等待对账。运行、重启恢复和会话对账发现撤权时立即撤销 grant。旧 grant 暂时未撤销时，下一轮先按已确认调用 ID 重试撤销。历史数据库附件不删除；没有新建 Workspace File 或 Artifact。

用户正文仍保留原有项目和显式引用上下文，此次删除的是附件元数据与工具实现说明。只有附件而没有文字时，使用简短的「请阅读本轮附件。」。原生文件句柄及工具读取进入 DSH 自己的上下文管理；PAO 的发送预算约束其文字与固定引用，文件大小单独校验。60000 字节文件已验证可发送，不再被正文预算拒绝。

## 真实 DSH 与 Chrome

真实桌面 `deepseek-flash` 在隔离 PostgreSQL schema 和独立 Session 中接收 `.txt` 与 `.md`。实际 `session/prompt` 的文本只有普通提问与项目上下文，另外两个原生 file receipt；没有附件正文、文件 JSON、PAO UUID、SHA-256 或读取工具说明。模型确实两次调用专用工具，参数为原生句柄路径，两个 tool/result 均非错误，最终回答包含只存在文件中的随机编号。结束后 input 文件数为 0，原始数据库附件仍可通过 GET 读取。测试会话及桌面登记已清理。[原生请求、工具调用与真实回复](native-file-evidence.json)

本地开发服务已重启。Chrome 在新建的合成组织会话中选择两份文件并发送，真实模型返回「山茶三九」「星河二六」，刷新后附件仍可预览和下载，没有历史追加入口。[Chrome 回执](native-live-ui-evidence.json) · [待发送截图](native-live-composer.png) · [完成截图](native-live-sent.png)

切换前的 18 份历史附件按原 ID 核对元数据指纹一致，并逐份验证正文与原 checksum 匹配。切换没有迁移、删除或重新关联历史记录。只提交合成测试资料与回执，没有业务原始报告或凭据。

## 定向验证

| 检查 | 结果 |
| --- | --- |
| 消息 API、附件输入及预算 | 7 通过：多文件/纯附件、60000 字节、并发幂等、非法输入、原子回滚、固定引用预算和作用域 |
| 临时输入投影 | 6 通过：幂等、权限与配额、篡改/链接、隔离、终态清理、撤权和历史 cwd |
| 上下文与真实 DSH | 6 通过：干净用户正文、无内联文件、原生上传失败清理及原消息重试、隔离、能力缺失拒绝、真实读取 |
| Worker 与对账恢复 | 3 通过：撤权时撤销、未知结果保留、旧 grant 撤销失败恢复 |
| 原生适配器回执 | 2 通过：按附件 ID 匹配乱序回执，错配时拒绝派发 |
| 既有附件审计、聊天/图片/提及/Thread/Runtime 与 API 快照 | 8 通过 |
| 桥接定向 Node 测试 | 8 通过：上传与读权限、原生路径、窗口、链接/篡改、实际 SDK 作用域及 Cordis 服务解析 |
| Composer 浏览器回归 | 1 通过：选择、多选预览、移除、提交、历史预览/下载与无追加入口；附件消息显示「已提交」 |
| TypeScript、修改文件 ESLint、Python Ruff、Git 空白 | 通过 |

PAO 联合定向 **32 通过、0 跳过**，包含真实 DSH；桥接 **8 通过**；浏览器 **1 通过**。仅有既有 Starlette TestClient/httpx 弃用提醒。没有运行全量 pytest、全量 Playwright 或生产构建。

```sh
PAO_ATTACHMENTS_LIVE=1 PAO_ATTACHMENTS_EVIDENCE=reports/chat-attachments/native-file-evidence.json .venv/bin/python -m pytest \
  tests/test_chat_attachments.py tests/test_chat_attachment_files.py \
  tests/test_chat_attachment_context.py tests/test_chat_attachment_recovery.py \
  tests/test_native_file_adapter.py \
  apps/api/tests/test_core.py::test_text_attachments_and_permission_audit \
  tests/test_phase1_chat.py::test_conversation_keeps_version_and_message_contract \
  tests/test_phase1_chat.py::test_image_real_bytes_scope_normalization_and_limit \
  tests/test_phase1_chat.py::test_mentions_are_directed_and_acl_audited \
  tests/test_phase1_chat.py::test_thread_context_response_and_image \
  tests/test_phase1_chat.py::test_independent_partial_failure_and_same_message_retry \
  tests/test_text_runtime.py::test_model_jobs_access_and_replay \
  tests/contracts/test_openapi.py::OpenAPIContractTests::test_current_api_matches_valid_openapi_snapshot -q

npm --prefix apps/web test -- tests/chat-attachments.spec.ts --grep 输入框多文件 --workers=1
npm --prefix apps/web run typecheck
# dsh-plugins/plugins/dsh-agent-bridge 中执行：
node --test test/scoped-socket.test.js test/attachment-inputs.test.js test/restrict-tools.test.js
```

## 范围限制

本次仍仅支持 UTF-8 `.txt/.md`，64 KiB/文件、256 KiB/消息，与图片合计最多 10 个。HTTP 201 表示 PAO 已接收并排队；后续原生传输或推理失败显示失败调用，可基于原消息重试。DSH 自有内容寻址附件存储由 DSH 管理，没有声称 PAO 会删除它；它也没有被登记为 Bot 长期资料。通用 Workspace File Gateway 的 Agent provider 仍不支持，本次仅增加当前消息附件的受限读取。
