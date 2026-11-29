# Chat Thread 专项验收

2026-11-29，Asia/Shanghai。Git 初始工作区干净。联调使用隔离的 PostgreSQL 数据和合成消息，真实推理走本机桌面 DSH 桥接。历史业务消息和 Bot 工作区继续由原数据和接口管理。

## 实施前审计

| 检查项 | 现状与缺口 |
|---|---|
| 普通引用 | Composer 保存 `reply_to_message_id`，点击引用卡片可定位已加载的消息。未显式引用的 Thread 发言也会被后端填入上条消息或根消息的 ID。 |
| 创建及打开 Thread | `POST /messages/{id}/threads` 通过唯一约束幂等建分支。URL 的 `thread` 参数恢复该分支，`GET /threads/{id}` 返回详情。已在分支内的消息会返回所在分支。 |
| `thread_id` | 用户消息和生成的 Bot 消息均写入对应分支。主界面从组合历史中筛掉分支回复。 |
| DSH Session | 普通 Thread 轮次使用 `thread:{id}`。显式 @Bot、部分历史设置和工作区的单轮偏好可切到临时 Session。 |
| 上下文 | 原生分支会收到根消息及显式引用。非原生路径沿 `reply_to_message_id` 递归取历史，遇到引用主消息就可能中断分支历史。 |
| 真实多轮 | 阶段测试验证了单轮分支提示词及不同原生工作区，真实 DSH 三轮接续缺少证据。 |
| @Bot、图片、引用 | 两个 Composer 共用图片处理、结构化提及和引用能力。引用定位依赖组合消息页。 |
| 关闭及重开 | 数据保留在 PostgreSQL。界面使用最早一页组合消息，记录超过 500 条时分支可能显示不全，关闭会销毁分支草稿。 |
| 主时间线 | UI 已隐藏分支回复，主列表查询仍会加载分支数据，回复及面板开关可触发主区域滚动。 |
| 回复摘要和状态 | 根消息仅有分支 ID。回复数、最新作者、摘要、活动时间和分支 Session 状态缺少独立读模型。 |

## 已有并保留

- 同一根消息唯一分支。沿用 `chat_threads`、`messages.thread_id`、`messages.reply_to_message_id`、原 PostgreSQL 消息和附件绑定。
- 新建独立 Conversation、纯文本输入兼容、结构化图文和 @Bot、图片预览、引用为任务、消息幂等、原位重试和 SSE 游标。
- 旧客户端的组合消息接口、既存分支 ID、原生 Session 范围及 Profile 快照。无新增迁移，无需回填旧消息。

## 本次新增

- 主时间线独立读取，根消息显示讨论卡片。分支回复单独分页和订阅 SSE，摘要随回复更新。
- 桌面右侧讨论面板、手机独立讨论页、根消息与会话状态展示、URL 恢复、分支草稿及引用定位。
- DSH 按分支及接收 Bot 固定 Session 和工作目录。分支内的 @Bot 接续该 Bot 的分支 Session。仅在明确引用时记录用户消息的 `reply_to_message_id`。
- 生成不可用时保留文本及已上传图片。结果待核验时保留 `unknown_outcome`，阻止重新派发原请求。

## 实际运行验证

| 层级 | 证据 |
|---|---|
| PostgreSQL 与 API | 并发创建返回同一分支。验证主线、分支、显式引用、附件幂等、队列重试、分页、旧 SSE 记录、Owner/项目撤权及跨会话拒绝。 |
| 真实桌面 DSH | 分支 A 同一原生 Session 连续三轮，第二轮通过 @Bot 追问。三者的原生 Session ID、Workspace ID、执行目录各自独立。提示词直接核验根消息，且第二及第三轮提示词未重复注入分支书签，真实回复仍能接续。询问其他分支或主会话后来设置的书签时，分支回答 `EMPTY`。 |
| 故障路径 | 隔离测试模拟建分支后 DSH 离线、领取消息后断连及派发后结果不明。分别验证历史留存、状态展示、原消息 ID 重试、Session ID 持久和禁止重放。 |
| Chrome 与 Playwright | 2 项定向用例通过。覆盖桌面讨论摘要、跨标签页更新、响应丢失后的幂等重试、刷新后的 Session ID、同分支和主时间线引用、关闭时的原滚动位置、手机草稿和 @Bot 图文发送。另用独立的断连 API 在 Chrome 核对 DSH 暂不可用及刷新后的消息。 |
| 本地开发服务 | `scripts/dev.sh` 重启后，Web 5173 和 API 8875 就绪，Worker 健康。163 条 OpenAPI 路径与运行实例深比较一致。 |

[桌面 1440 × 900](thread-special-desktop.png) · [手机 390 × 844](thread-special-mobile.png)

定向验证入口

```sh
PAO_BWC_LIVE=1 .venv/bin/python -m pytest -q tests/test_phase1_chat.py tests/test_bwc_recovery.py::test_thread_runtime_unavailable_and_unknown_preserve_branch tests/test_bwc_live.py::test_native_thread_context_isolation_and_three_turns
PAO_E2E_LOCAL=1 PAO_E2E_BWC=1 npm --prefix apps/web test -- --workers=1 -g '真实聊天：图片选取|桌面 Runtime 离线'
```

## 能力边界

- 草稿在同一 Conversation 内关闭和重开 Thread 时保留。浏览器刷新恢复已提交消息和原生 Session。
- 目前桌面 DSH 接收文字输入。图片仍可在两条时间线上传、保存、查看，引用图片时原生提示词带图片消息标识。真实视觉识别未在本专项验收。
- 已派发且无法确认结果的 Thread 保留可读历史。Thread 面板没有独立的上下文重置操作。

## 全量回归中的基线问题

- 首次全量 Python 回归有 106 项通过、226 个子检查通过、4 项失败。Dolphin 报表浏览器用例单独重跑通过。其余三项在未修改的 Git HEAD `828d575` 使用同一桌面 DSH 复现。排除这三个基线用例后，107 项及 226 个子检查通过。
- 全量 Playwright 22 项通过，1 项失败。唯一失败的 Studio 角色卡用例在 Git HEAD `828d575` 的独立 Chrome 与 API 环境复现。Thread 两个定向用例在最终前端版本再次通过。
- Python Ruff、前端 ESLint、TypeScript、Vite 生产构建及 `git diff --check` 均通过。

| 用例 | 基线现象 |
|---|---|
| BWC-7 原生文件工具门禁 | 旧断言要求桥接拒绝工作区可写会话。当前安装的桥接已支持该权限。 |
| 原生 Task 与 Chat 并行 | Task 已完成后，已有 Task Envelope 校验要求 `permission_snapshot.file_access` 等字段，实际快照只有 `preset`、`permission`、`allowed_tools`。 |
| Studio 工作区浏览器 | 迁移计划已显示为「待应用」。旧断言仍等待「迁移计划已生成」提示。 |
| Playwright Studio 角色卡 | 输入「标题格式错误」后，旧用例预期「保存本分区」禁用，当前角色卡编辑器保留该按钮为可用。 |
