# 聊天附件交互专项验收

本文为初版交互与正文内联的历史验收基线。原生文件传递的后续实现、Owner 截图反馈修订与最新证据见 [原生文件验收](native-file-acceptance.md)。

2026-11-29，Asia/Shanghai。初版在独立分支 `codex/chat-composer-attachments` 从 `main` 增量实施；初版验收时未修改其他仓库、未推送或合并。后续原生文件实现与 Owner 授权的两仓库合并推送见 [原生验收及合并记录](native-file-acceptance.md)。

## 实现与边界

- 已发送消息不再显示通用「消息附件」入口，菜单没有添加附件操作。删除 `POST /messages/{id}/attachments`，调用返回 405；原有 GET、数据库记录和不可变约束保留。
- 输入框左侧回形针打开系统多选文件框，紧凑卡片显示文件名、类型、大小与待发送状态。支持移除、读取失败重试、纯附件消息以及随文字发送。上传或消息提交失败时保留原输入和文件，提交期间阻止重复发送。
- 文本附件在选择时留于浏览器内存，发送时作为 `attachments: [{name,mime_type,content}]` 一次提交。消息、附件、回复排队和幂等回执在同一数据库事务完成。没有独立文本暂存文件或无主附件记录，事务失败全部回滚；同请求并发重放返回相同消息和附件 ID。
- 浏览器仅持久化请求 SHA-256 与幂等 ID，避免失败后已移除附件的正文残留在 `sessionStorage`。原有文字草稿及迟到回执保护继续工作。刷新页面后须重新选择尚未发送的文件。
- 保留 UTF-8 `.txt` / `.md`，扩展名与 MIME 须匹配。单文件 1–65536 字节，文本合计最多 256 KiB，与图片合计最多 10 个；还受已固定 Profile 的上下文预算限制。拒绝路径分隔符、控制字符、无效编码、空文件、疑似凭据和既有扫描规则禁止的内容。文件只存消息表，不使用用户文件名构造路径。
- 图片沿用原有选择、粘贴、拖入、上传进度、失败重试、暂存绑定和 24 小时无主记录清理。无法理解图片的接收者继续要求明确选择仅保存，未宣称扩展 DSH 图片理解能力。
- Worker 在授权后仅按当前 `user_message_id` 和 Conversation 读取实际附件正文，以不可信用户资料传给 DSH。附件不进入 System Policy、角色卡或权限配置；后一轮不会重新注入旧附件，原生 Session 自己管理连续对话。不同 Bot 和 Conversation 使用隔离 Session。
- 提交前先检查文件、接收能力和基础预算；解析实际 Session 后再连同固定记忆/知识/Skill 引用校验，避免排队后才发现已知超限。没有可读取附件的模型连接时明确拒绝，固定服务不会静默忽略附件。
- 本次不向 Session input 目录复制附件，不自动导入长期 Workspace，不登记为 Artifact。已有 Session 的空 input 目录可以存在。现有引用、Thread 和任务来源关系保留；没有新增跨任务自动导入附件的机制。

## 浏览器截图

修改前后均为本机 Chrome 实际渲染和操作；下列前后对照使用合成 API 数据，实时服务截图另列。

| 修改前：历史消息追加入口 | 修改后：Composer 多文件预览 |
| --- | --- |
| ![修改前](before.png) | ![修改后](after.png) |

[375 px 窄屏](mobile.png) · [实时服务待发送](live-composer.png) · [真实 DSH 完成及历史文件](live-sent.png)

## 真实本地 API 与桌面 DSH

隔离测试库的真实桌面 `deepseek-flash` 接收一份 `.txt` 和一份 `.md`，准确回复只出现在附件中的两个随机验收编号。捕获的实际 `session/prompt` 包含文件名、类型及完整正文；工作目录没有附件文件或正文副本。测试完成后清理本次桌面会话和工作区登记。[合成请求及真实回复](dsh-evidence.json)

私有开发服务通过 `scripts/dev.sh` 重新启动。Chrome 在新建的组织会话选择 `会议笔记.txt` 与 `补充资料.md`，随消息发送，DSH 准确回复「山茶三九」「星河二六」。刷新后两份附件仍关联原用户消息，预览和下载可用，已发送消息没有追加入口。[实时 UI 回执](live-ui-evidence.json)

开发库修改前的 15 份历史附件元数据指纹为 `992700439d78dbac1db9721c5faee8a336a93311a464b210bd621e2720fbf121`，排除本次新增的两份合成附件后核对完全一致。无数据库迁移、删除或重新绑定历史附件。没有读取或提交原始业务报告。

## 定向测试

| 检查 | 结果与范围 |
| --- | --- |
| `tests/test_chat_attachments.py` | 6 通过：多文件和纯附件、并发幂等、错误输入、原子回滚与重试、历史兼容、跨 Bot/Conversation/项目和固定引用预算 |
| `tests/test_chat_attachment_context.py` | 3 通过：两个 Prompt 路径的不可信边界与预算，实际 RPC 当前轮次及跨作用域，真实桌面 DSH 双文件读取 |
| 既有附件权限审计用例 | 1 通过：读取、权限撤销、历史追加拒绝和拒绝审计 |
| 既有相关聊天/图片/提及/Thread/Runtime 用例 | 6 通过：消息契约、图片校验、接收者 ACL、Thread 图文、独立失败重试和模型任务 |
| OpenAPI 当前快照 | 1 通过，导出并校验当前 `MessageCreate.attachments`、`Message.attachments` 与移除的历史 POST |
| Composer 与历史附件 Playwright | 6 通过：文件选择、多选预览、移除、提交及重试、上传失败、类型编码限额、只读历史下载、纯附件与缓存、375 px |
| 既有 BWC-8 草稿与迟到回执 Playwright | 1 通过 |
| 静态检查 | TypeScript、修改文件 ESLint、Python Ruff 和 Git 空白检查通过 |

合并后端定向命令 **17 通过、0 跳过**，包括真实 DSH；唯一提醒为既有 Starlette TestClient/httpx 弃用提醒。

```sh
PAO_ATTACHMENTS_LIVE=1 PAO_ATTACHMENTS_EVIDENCE=reports/chat-attachments/dsh-evidence.json .venv/bin/python -m pytest \
  tests/test_chat_attachments.py tests/test_chat_attachment_context.py \
  apps/api/tests/test_core.py::test_text_attachments_and_permission_audit \
  tests/test_phase1_chat.py::test_conversation_keeps_version_and_message_contract \
  tests/test_phase1_chat.py::test_image_real_bytes_scope_normalization_and_limit \
  tests/test_phase1_chat.py::test_mentions_are_directed_and_acl_audited \
  tests/test_phase1_chat.py::test_thread_context_response_and_image \
  tests/test_phase1_chat.py::test_independent_partial_failure_and_same_message_retry \
  tests/test_text_runtime.py::test_model_jobs_access_and_replay \
  tests/contracts/test_openapi.py::OpenAPIContractTests::test_current_api_matches_valid_openapi_snapshot -q

npm --prefix apps/web test -- tests/chat-attachments.spec.ts --workers=1
npm --prefix apps/web test -- tests/bwc8.spec.ts --grep 外部归档 --workers=1
npm --prefix apps/web run typecheck
```

没有运行全量 pytest、全量 Playwright 或生产构建。验收范围为本地单 Owner 控制台、既有安全规则和明确支持的文本格式；没有声称支持任意二进制文件或长期附件导入。
