# BWC-8 · Bot 生命周期、组织会话与 DSH 恢复

2026-11-29，Asia/Shanghai。BWC-8 在 `codex/bwc-8` 完成。本机 Chrome 和真实桌面 DeepSeek Harness 使用隔离的 PostgreSQL 数据库、独立 Bot 工作区和合成消息实测。开发服务已重新启动并应用迁移 098–099。

## 数据库、API 与 UI

| 层 | 变更 |
| --- | --- |
| 数据库 098 | `conversations.project_id` 可空，派生 `scope`，新增 `is_default` 和 Owner/Bot 默认会话唯一索引。Chat Agent Session 可用空项目，Task Run 仍必须有项目。保存原生归档状态、对账事件和旧映射时复用原有台账。 |
| 数据库 099 | 会话图片、Workspace 暂存和回收、内部能力及 Bot 私有产物允许空项目。Task Artifact 和项目分享继续要求项目。组织与项目文件使用不同目录和提交范围。 |
| API | `POST /conversations` 支持组织和项目范围。项目范围校验 Owner、Bot Membership 与 Profile。发布、激活和 Bot 查询可返回 `default_conversation_id`。`GET /conversations/{id}/agent-session` 读取原生状态，现有 POST 用于重试。在组织会话使用报表、排查、QA 或创建任务时进入相应项目边界。 [OpenAPI](../docs/implementation/openapi.yaml) |
| UI | 首次发布后直接进入默认聊天。新建会话和 Workspace 可以选择组织全局或授权项目。外部归档显示状态和「重试连接」，文本草稿按会话或 Thread 保存到当前标签页。刷新或收到较晚的发送回执时，可继续编辑后续草稿。 |

Profile 首发与默认会话在同一事务提交，原生 provisioning 在提交后进行。唯一索引为默认会话去重。发布回执或重试都可定位同一个 Conversation。默认会话使用其固定 Profile 和 Bot 工作区。开启新的 Profile 版本后，已有会话继续使用创建时的 Profile。项目授权按当前有效授权重新检查。

会话对账区分 `ready`、`running`、`archived`、`missing`、`interrupted`、`runtime_unavailable` 和 `unknown_outcome`。在桌面端，已归档的 Session 仍可能返回正确的原生投影，PAO 结合本机 DSH v2 工作区归档登记与实际投影判定。登记无法读取或桌面离线时，保留已有映射并显示运行时不可用。补建使用独立原生 ID 和执行目录，保留同一 Bot Binding、固定 Profile 和适用的发布权限。

排队调用在确认尚未派发时可安全换绑。已派发调用先按原 request ID 查找已确认的终态，结果缺失则记录 `unknown_outcome`，阻止重复发送该轮。显式重置可开启新的上下文，历史中的待核验记录继续可查。

## 真实 Chrome 与桌面 DSH

| 本地时间 | 操作与结果 |
| --- | --- |
| 10:19:07 | 从「新建 Bot」创建草稿，确认 0 个项目 Membership、0 个 Agent Session。发布 v1 后自动打开「与 BWC-8 组织验收 Bot 聊天」。原生 Session `…73d870a28918` 就绪。 [默认聊天截图](bwc8/organization-default-chat.png) |
| 10:19:09 | 从 PAO 发送第一条消息，真实 DSH 回复「纸鸢七三」。模型 `deepseek-flash`，权限只读。 |
| 10:19:28 | 在 DeepSeek Harness 桌面会话列表点击「归档会话」，桌面显示「会话已归档，可撤销」。PAO 确认 `session.archived`，标记 `external: true`，保留第一轮和下一条草稿。刷新 Chrome 后草稿仍在。 [归档提示和草稿截图](bwc8/desktop-archive-draft.png) |
| 10:19:34–36 | 在同一 PAO Conversation 发送原草稿一次，自动创建 `…bb92a5be837a`。模型回复「海风六八」，即收到第一条原生消息时应答的校验词。新旧原生工作区和执行目录分别登记，复用同一 Bot Binding、Profile 与指令哈希。再次打开时四条消息按原序显示。375 px 视口可操作输入框，无页面横向溢出。 [恢复截图](bwc8/desktop-archive-recovered.png) · [原生映射、事件和回复记录](bwc8/desktop-archive-evidence.json) |

## 定向验证与历史兼容

- PostgreSQL 隔离用例覆盖零项目新建与聊天、项目双重授权和撤销、全局越权拒绝、首次发布和幂等、离线补建、归档或缺失后替换、运行中及排队时归档、结果未知禁止重发、Worker 在原生完成后写回前退出、历史读取、图片及 Workspace 隔离。使用可控 Runtime 接口制造归档时序、断线和 Worker 中断，真实桌面操作记录见上表。 [作用域](../tests/test_bwc8_scope.py) · [恢复](../tests/test_bwc8_recovery.py) · [文件隔离](../tests/test_bwc8_workspace.py)
- 34 项后端定向测试与 192 个 OpenAPI 子检查通过。受影响的既有回归覆盖 DSH 原生权限、模型与请求匹配、Profile 固定、Thread、图片、工作区能力与 Artifact。唯一提示来自既有 Starlette TestClient 对 httpx 的弃用提醒。Ruff 和 Git 空白检查通过。
- 两项 BWC-8 Playwright 用例与一项既有 DSH 权限 UI 回归通过。TypeScript 和修改文件的 ESLint 通过。验证包括显式重试失败、刷新保留草稿、迟到回执与 `unknown_outcome` 禁止重复发送。 [浏览器用例](../apps/web/tests/bwc8.spec.ts)
- 复制迁移前开发库至隔离数据库，按原字段计算逐表行指纹。27 个 Bot、68 个 Profile、62 个 Conversation、276 条消息、6 条 Agent Session 主映射、10 次 Agent Invocation、69 个 Agent 事件、34 个图片记录和 19 个 Artifact 均一致。所有旧 Conversation 仍为 `project`。开发库随后经 `scripts/dev.sh` 应用同一组迁移。

验收范围限本地控制台、隔离业务数据、私有开发库和桌面 DSH。本次仅运行定向 pytest、Playwright 和类型检查，跳过全量测试和生产构建。
