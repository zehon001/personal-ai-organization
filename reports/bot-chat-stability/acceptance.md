# Bot、聊天与 Workspace 稳定性验收

本报告所列功能已快进合入 main，最终功能提交为 `168c712`，本次同步清理功能分支。见 [Git 合并交付](#git-合并交付)。各轮验证范围和后置事项保持原记录。

当前增量仅为 `d953e97` 后的[两项局部前端收尾](#局部前端收尾基线-d953e97)。`12b7cd2` 后的[8 项收尾](#稳定性收尾审查基线-12b7cd2)、原 12 项及其真实 DSH 证据保留为各自前轮记录。

2026-11-29，Asia/Shanghai。实施基础为干净的 PAO `main@0e939bb`；审阅基线为 `a2b5728`，后续两个提交只处理归档 Bot 的显示。工作分支为 `codex/bot-chat-workspace-stability`。以下 12 项已实施并完成所列定向验证；真实模型、真实本地 API 和受控数据分别记录。

| 批次／项 | 实施结果 | 本轮证据 |
| --- | --- | --- |
| 1／完整聊天草稿与未知发送 | 按 Conversation/Thread 保存文字、提及、引用、图片、文本附件、上传状态和图片选择；Blob 使用 IndexedDB，复用有效上传 ID。不可变完整请求与后续草稿分存，原 UUID/幂等键不变；迟到回执通知重新挂载的编辑器，只清理匹配的独立修订 ID（编辑后改回同文也不清理）。旧版只有摘要的回执保留原 ID，先查询核验。 | Chrome 跨会话/刷新、完整图文/@Bot/引用、响应丢失、迟到回执、缺失图片、失效接收者、旧回执；PostgreSQL 验证图片恢复与范围拒绝。 |
| 1／Workspace 文件草稿 | 按 Bot、项目/组织范围、Session、代次和路径隔离，保存原 SHA 与独立编辑修订。跨目录、标签、范围、Studio 关闭和重开可从草稿列表恢复；Studio 关闭保护覆盖文件。显式丢弃、重新读取并保留修改；读/存/预览结果受界面代次保护。 | 受控 Chrome 与真实本地 API 验证关闭恢复；受控用例验证服务端版本冲突及预览回执前继续编辑不被清理。 |
| 1／文件保存与上传确认 | 保存稳定操作 ID、stage 请求体或上传 Blob、stage ID、确认状态及最终回执；stage 丢响应复用原身份，commit 丢响应重放原 stage。明确失败和未知分开，成功后刷新列表、SHA、预览；冲突保留正文。 | Chrome 同一组合场景丢弃 stage 与 commit 响应；真实 API 已 commit 后丢弃 HTTP 响应，原操作重试成功；PostgreSQL 原 stage 只产生一个版本。 |
| 1／迁移日常核验 | 迁移执行仍严格验证完整复制。日常检查所有仍封存迁移的源、清单及回执，活跃树检查结构/权限/配额，已有版本检查不可变 intent、previous 和数据库回执。 | 合法编辑、移动、删除通过；封存源或历史回执篡改拒绝；既有迁移回滚及文件版本用例通过。 |
| 2／Thread 独立重置 | 新 API 绑定 Thread、Bot 和原 Session；采用当前发布 Profile，仅切换该分支该 Bot 的映射。排队、运行、未知结果拒绝重置；失败回滚原映射，重放同键返回同回执。分支面板按 Bot 展示重置入口。 | PostgreSQL 验证主会话/兄弟分支不变、离线失败回滚、幂等和 unknown 拒绝；Chrome 重置后草稿、根消息保留。 |
| 2／持久上下文分界 | Session 创建事件保存起始 sequence、原因及 Profile 版本；主线/Thread 读取持久事件显示分界，版本可展开查看。无普通伪消息，无额外历史注入。 | 重置/刷新分界保留；原生归档/缺失恢复；新分支轮次不包含旧分支对话，既有根消息只注入一次的用例通过。 |
| 2／暂停语义 | 分开接收新工作和持当前租约的已运行轮次。固定策略为 finish_running 时可跨 paused/suspended 完成；中断策略继续停止。当前项目、Profile、文件、知识与指令校验保留。工作区按钮与提示明确为“重置偏好”，Thread 单独重置。 | 两种策略定向用例通过；暂停后新消息拒绝，运行中撤销项目 ACL 仍被拒绝。 |
| 3／有界并发 | 现有 Worker 增加执行池，默认 4，`PAO_CHAT_CONCURRENCY=1..12`。同 Session 保持原租约独占，不同 Session 并行；正式聊天/草稿测试交替领取，Bot 4、Owner 12 的上限计入草稿测试与原有 Session。心跳独立线程，每个执行单元独立事务；模型等待在事务外。Task Worker 未替换。 | 隔离库验证两 Session 同时等待、同 Session 顺序、心跳、Bot/Owner 上限、公平调度、原请求恢复；真实 DSH 两 Session 调用重叠约 1.35 秒。 |
| 3／历史与 Workspace 附件 | 历史卡片可引用到所属输入框；Workspace 预览明确选择同 Bot/项目的目标聊天或当前 Thread，固定代次和 SHA。发送前预览/移除与授权重检，来源引用随新消息持久保存并在领取时复核；每轮重新投影/授权，原消息不变。 | 越 Conversation/Thread/Bot/项目、文件版本变化拒绝；真实 DSH 从 Workspace 引用读第一行，清理后复用历史附件读此前未读的第二行。 |
| 3／最近会话 | 服务端按消息创建/回复完成时间计算实际活动与摘要；前端按时间排序，提交回执和消息事件触发刷新，后台每 4 秒兜底，不保留长期乐观摘要。 | A→B→A 排序和 Bot 最终摘要的 PostgreSQL/Chrome 用例通过；折叠、搜索、归档分组、当前选择继续沿用。 |
| 3／滚动 | 主线与 Thread 共用滚动逻辑，ResizeObserver 覆盖原位长文和图片尺寸变化；底部跟随，上翻按可见消息锚点保位，提供新回复/回到底部；Thread 开关保留原恢复和焦点。 | Chrome 验证同 ID 长文、图片加载、上翻保位及回底；桌面与 390 px 无横向溢出。 |
| 3／历史分页 | 首次最近 50 条，上滚或按钮按 before 读取更早页；sequence/SSE 语义不变，合并去重。引用可按目标 ID 定位并按需补齐连续历史，Thread 根消息独立读取。 | 后端 134 条及 Chrome 120 条验证最近页、更早页、去重、锚点、旧引用定位与刷新直达、根消息访问。 |

文件 stage/commit 的后端幂等和版本回执、Thread 的独立 Session/cwd 与 URL 恢复、消息幂等、原请求对账均为既有能力。本轮复用并补齐客户端恢复与入口，没有新建文件事务平台或附件适配器。无新增数据库迁移，无新增前端依赖；固定版本 AGENTS.md、DSH 三种原生权限、无项目 Bot 和既有 Task 路径保留。

## 验证结果

- 最终后端定向集合 **18 项通过**：`tests/test_chat_workspace_stability.py` 的组合场景，以及原请求完成恢复、运行中归档、附件撤权/未知保留、旧 grant 撤销、Thread 根消息、原生文件 receipt 校验。分批另验证过迁移复制/回滚、Owner 文件版本与原生归档/缺失恢复。
- 受控 Chrome **11 项通过**：`chat-attachments.spec.ts` 和 `chat-layout.spec.ts` 中“稳定性：”及图片失败场景。文件组合用例补充验证版本冲突、stage/commit 双响应丢失和迟到预览。
- **真实本地 API Chrome 1 项通过**：`chat-stability-local.spec.ts`，独占临时 PostgreSQL 数据库、临时目录与真实 API/Worker。页面关闭后恢复未提交文件；真实 commit 成功后拦截并丢弃响应，重试原操作；已选 Workspace 版本刷新后在窄屏可预览。本用例没有发送模型消息。
- **真实 DSH 1 项通过，共 3 个推理轮次**：`test_stability_native_workspace_regrant_and_two_sessions_overlap`。两个 Bot 使用不同 Session/cwd 并行；第一轮工具只读第 1 行，原生事件里不含第 2 行随机编号；下一轮复用历史附件，在同 Session 通过新 grant 实际读出第 2 行；终态 PAO 投影清理。摘要位于 Git 外 `.local/verification/chat-stability-native.json`，报告只保留合成验证结论。
- 桥接 `attachment-inputs.test.js` **5 项通过**。实际桌面 profile 的包链接指向 `/Users/azusako/Project/AITools/dsh-plugins/plugins/dsh-agent-bridge`，Git 为 `c42740a3234a03a0bc34fdd5d50d128af4fb7a06`，与审阅版本一致；scoped socket 配置指向本项目。现有协议支持每轮重新授权，无桥接源码修改或发布。
- Python Ruff、前端 ESLint、TypeScript、生产构建、`git diff --check` 通过；OpenAPI 167 条路径快照导出并与运行时 Schema 比较通过。

复核命令：

```sh
.venv/bin/python -m pytest -q tests/test_chat_workspace_stability.py tests/test_bwc8_recovery.py::test_worker_recovers_completed_result_before_pao_save tests/test_bwc8_recovery.py::test_running_external_archive_checks_original_request tests/test_chat_attachment_recovery.py::test_lost_authorization_revokes_grant_but_preserves_unknown_inputs tests/test_chat_attachment_recovery.py::test_next_message_retries_prior_confirmed_grant_release_before_native_prepare tests/test_profile_instructions.py::test_native_thread_only_seeds_root_once tests/test_native_file_adapter.py
npm --prefix apps/web test -- tests/chat-attachments.spec.ts tests/chat-layout.spec.ts --workers=1 -g '稳定性：|图片上传失败'
PAO_BWC_LIVE=1 .venv/bin/python -m pytest -q tests/test_bwc_live.py::test_stability_native_workspace_regrant_and_two_sessions_overlap
```

真实浏览器用例复用已构建的 `tests.fixtures.live_console` 临时服务，设置 `PAO_E2E_BASE_URL` 和 `PAO_STABILITY_LOCAL=1`，避免自动额外构建或跑其他真实用例。临时数据库、原生工作区登记和路径授权由现有夹具清理。

## 截图

受控合成 API 数据：[完整草稿桌面](draft-desktop.png) · [完整草稿窄屏](draft-mobile.png) · [Thread 上下文分界](thread-context.png)。

真实本地 API、隔离数据库与合成文件：[Workspace 桌面](local-workspace-desktop.png) · [已选版本窄屏预览](local-composer-mobile.png)。

## 交付与限制

- 主要实现位于 `ChatComposer`、`WorkspaceFiles`、`useMessages`、共用滚动/草稿存储，以及 `agent_sessions`、`chat_attachments`、`workspace_migration`、`text_runtime`、`sandbox` 和 `model_service`。接口、决策与需求追踪已同步。
- 草稿元数据在本标签页 sessionStorage，Blob 在本浏览器 IndexedDB。跨标签页、浏览器或设备同步不在本轮范围。存储失败保留当前可用内容并显示提示；旧版未持久化的提及/附件不能凭空恢复，旧请求 ID 保留用于核验。
- 文件操作遇到工作区代次变化会明确冲突，不能跨代次自动重放。过期且明确失败的暂存可结束原失败操作后重新编辑；未知结果不会擅自创建新操作。Workspace 引用固定 SHA，发送前或排队期间变化会拒绝，需重新选择。
- 首次只读最近页；跳转很早的引用会按需补齐中间连续页。未引入虚拟列表，未做超长历史或最大并发真实压力测试；真实并发证据限两个 Session，配额与公平性用隔离环境验证。
- 按要求未运行全部后端、全部 Playwright 或完整真实 DSH 回归；未验证独立 CLI 模型、视觉识别或外部发布。
- Git：Owner 于 2026-11-29 授权提交并推送，本轮代码、测试、契约、验收记录与合成截图通过 `codex/bot-chat-workspace-stability` 分支交付。交付范围为本项目，外部仓库保持原版本。

本地服务交接：重启前确认正式库聊天队列/运行轮次及运行中草稿测试均为 0，随后用 `scripts/dev.sh` 更新应用。Web 5173、API 8875、Task Worker 和默认并发 4 的 Chat Worker 就绪；心跳实时，pending_events/dead_letters 均为 0，实际 OpenAPI 为 167 条路径。18975/18976 临时验收服务已退出并清理。截图已逐张复核，窄屏关闭了遮挡输入框的上下文面板，来源、预览和发送控件均可见。

## 稳定性收尾（审查基线 12b7cd2）

分支 `codex/bot-chat-workspace-stability`，开始时 HEAD 与指定基线完全一致，工作区干净。静态审查确认 8 项缺陷均仍存在；先修三项 P1，再完成余下边界。沿用 Session 租约、原请求对账、sessionStorage/IndexedDB 及文件 stage/commit，没有新增数据库迁移、依赖或桥接协议。

| 项目 | 修复 | 定向证据 |
| --- | --- | --- |
| P1／聊天重试身份 | 重试发出前把原记录持久改为待确认，保留原 UUID、完整 body 与修订。按钮和同步事件处理均检查执行状态，后续编辑独立保留。 | Chrome 两个分支：rejected 后同一事件轮次连续点击重试和解除；分别等待成功、已接受后断开响应并刷新。每次 body/幂等键/client_message_id 完全相同，只产生一条消息。 |
| P1／Future 异常恢复 | Future 关联原 message/invocation/agent invocation/attempt；异常移入单项恢复队列。派发前失败可确认，已派发只查原结果；未知持久记录并持续核验，数据库失败时不移除恢复责任。生成和恢复均拒绝旧 attempt。sandbox 保存派发标记，未知时释放 running 配额并保留核验记录；重启可重新发现。 | 隔离 PostgreSQL + 原生接口桩：A 保存异常、B 正常完成；数据库一次异常；立即确认与先未知后确认两分支；派发前失败；旧 Future 不干预新 attempt；sandbox 非预期异常及原生超时都核验原请求。未自动再派发。 |
| P1／草稿换代防丢 | 返回后检查组件存活和界面 token；直接保存包含正文、路径、来源 SHA、代次和 editId 的新记录，成功后才删除旧 key。已有不同修订不覆盖。 | Chrome 延迟读取期间切概览、关闭 Studio，返回后重开原草稿完整；注入新 key 存储失败，原记录仍在；正常采用新代次时新记录完整、旧记录才移除。 |
| P2／跨代次未知文件操作 | 操作按代次隔离，兼容旧 operation key；历史记录始终可只读核验，新代次保存/上传不被旧记录阻塞。新增 GET `file-operations/{operation_id}`，按原 stage/upload 幂等键查数据库回执，当前 ACL、Binding、原代次、项目和 Session 均校验，不重放写入。 | Chrome：commit 已成功但丢响应，模拟迁移后查回版本 1，再保存新代次其他文件；旧文件写入次数不增加。隔离 API 真迁移后重复只读查询同一回执，越范围拒绝，并能提交新文件。 |
| P2／回滚后的历史回执 | 用迁移 apply/rollback 时间线还原代次所属根，同时检查复制到后续根的祖先版本；保持数据库回执 SHA、intent、previous、Binding marker、源封存及清单指纹检查。 | 隔离目录 A→B，B 提交后回滚 A，核验通过；分别篡改 B 新回执、B 中复制的祖先回执，均拒绝。既有复制/冲突/重试/回滚、Studio-only 与活跃树合法变更回归通过。 |
| P2／附件恢复删除竞态 | 图片只合并仍存在的 ID，移除记录阻止迟到上传；文本恢复在 Blob 读取前后检查是否仍在待发集合，不重新插回已删除附件。 | Chrome 暂停 availability，移除恢复中的图片和未解析文本附件，再释放响应；两者持续为空，刷新后仍为空，发送 body 只有文字。 |
| P2／权限同步等待调度 | 一次 claim 跳过暂不可执行的 Session，继续找可运行候选；保持该 Session 的排队顺序与原配额/权限校验。权限同步优先有排队工作的 Session，调度先填充可运行空位。 | 隔离库 A1/A2 等权限、B 就绪，先领取并完成 B；有更老的空闲 Session 待同步时，仍优先同步 A；确认后依次执行 A1、A2。临时同步错误不把 A 误判成终态失败。 |
| P3／空 Thread 根刷新 | thread.created 复用消息增量路径，使用事件根 sequence 精确标记已加载根消息，保留分页和 Map 去重。 | Chrome 创建 Thread 后不发回复，关闭分支立即出现“开始讨论”，点击可重开；断言触发根 sequence 的单条查询且主线只有一个根节点。 |

### 收尾验证结果

- **静态审查**：8 个报告问题均在基线上定位，代码修复与调用路径复核完成。Ruff、相关前端 ESLint、TypeScript、Vite 生产构建、`git diff --check` 通过。OpenAPI 新增一个只读路径，快照为 **168 条路径**。
- **隔离测试**：`tests/test_chat_stability_edges.py` 10 项，加既有恢复、并发/公平性、迁移/文件、附件撤权和契约用例，最终集合 **22 项通过**。使用临时 schema/目录和受控 native 接口，不读取真实业务消息正文。旧目录/模型沙盒测试补齐了合成 Session 的 resume 桩，原生权限传输没有放宽。
- **浏览器测试**：新增 9 项 + 相关草稿/原请求/文件回执 3 项，**12 项 Chrome 通过**。使用受控 HTTP、SSE、延迟和存储/网络故障；浏览器真实操作与截图，数据均为合成。
- **真实 DSH 验证**：本轮未新增原生推理；前轮 3 个真实轮次仍单列，不作为本轮异常边界的实测证据。未运行完整后端、完整 Playwright、真实崩溃/断电或最大并发压力测试。

后端最终集合：

```sh
.venv/bin/python -m pytest -q \
  tests/test_chat_stability_edges.py \
  tests/test_bwc8_recovery.py::test_worker_recovers_completed_result_before_pao_save \
  tests/test_chat_workspace_stability.py::test_bounded_worker_overlaps_independent_sessions_and_keeps_session_order \
  tests/test_chat_workspace_stability.py::test_sandbox_chat_fairness_and_bot_limits_share_the_existing_budget \
  tests/test_chat_workspace_stability.py::test_migrated_active_tree_can_evolve_but_sealed_source_and_receipts_cannot \
  tests/test_bwc7_migration.py::test_copy_conflict_retry_rollback_and_stale_source \
  tests/test_bwc7_migration.py::test_studio_only_installation_keeps_original_and_can_roll_back \
  tests/test_bwc7_files.py::test_owner_commit_inspect_replace_trash_restore \
  tests/test_dsh_agent.py::test_dsh_catalog_keeps_the_selected_model_through_publication_and_sandbox \
  tests/test_chat_attachment_recovery.py \
  tests/contracts/test_openapi.py::OpenAPIContractTests::test_current_api_matches_valid_openapi_snapshot --tb=short
```

浏览器最终集合（`apps/web` 目录）：

```sh
node_modules/.bin/playwright test tests/chat-attachments.spec.ts tests/chat-layout.spec.ts --workers=1 \
  -g '收尾：|稳定性：文件草稿|稳定性：完整图文|稳定性：响应丢失'
```

本机当前 shell 没有 npm/npx，使用现有 `node_modules/.bin` 运行相同工具；没有安装依赖。验收截图：[重试原身份与后续草稿](edge-retry-tracked.png) · [历史回执与新代次编辑](edge-history-receipt.png) · [零回复 Thread 主线入口](edge-empty-thread.png)。

恢复限制：无法确认的原生结果仍保持 unknown 并按原请求查询，不以新请求自动重发；数据库完全不可用时先保留进程内恢复责任，重启从持久 generating/unknown 或 sandbox 派发标记重新发现。历史文件查询未找到提交回执时不宣称成功，原记录继续保留；新代次工作独立进行。浏览器草稿仍限本标签页/本浏览器，实际存储不可写时继续保留旧记录并提示，不承诺跨设备恢复。

Git 交付：Owner 于 2026-11-30 授权提交并推送本轮代码、定向测试、Schema、文档和合成截图，交付分支为 `codex/bot-chat-workspace-stability`。外部仓库及既有桥接保持原版本。

收尾服务交接：在正式开发库确认 queued/generating、Session 活动租约和 sandbox running 均为 0 后，通过 `scripts/dev.sh` 重启本项目服务。Web 5173、API 8875 和两类 Worker 就绪，Chat Worker 并发 4、心跳实时；pending_events/dead_letters 为 0，4 名 Bot 可见，运行实例的 168 路径 OpenAPI 与快照一致。原有 1 条 failed/unknown 聊天记录仍保留待核验，没有以新请求重发。本轮三张新增截图均已逐张查看。

## 局部前端收尾（基线 d953e97）

2026-11-30，Asia/Shanghai。开始时分支为 `codex/bot-chat-workspace-stability`，HEAD 为 `d953e9732c8c69801b2b8798fd42bc4da6f49939`，工作区干净。按 Owner 缩减后的范围，只完成以下两处前端修复。

| 项目 | 实际改动 | 准确回归场景 |
| --- | --- | --- |
| Workspace 失败操作重试 | 派发前立即持久化 pending；按钮禁用与处理函数同时阻止解除执行中的原操作。后续暂存、提交、错误和只读核验更新都核对原操作 ID，丢失/更换身份时不覆盖存储。新文本和上传先按现有字段登记新操作，后续结果只更新已登记的原身份，完成后可继续保存下一项。 | 首次明确拒绝 → 重试并延迟 stage → 同事件轮次尝试解除；原 ID/body/修订保持且状态为 pending，完成后连续保存使用新 ID。另延迟 commit 回执，通过原草稿存储函数换入另一项操作，旧回执与其错误收尾均不能覆盖新记录。 |
| 引用恢复 | 使用当前引用 ID 约束恢复校验；取消、替换和确认后清理同步更新 ID。发起校验及应用迟到错误时均核对引用，旧校验不改变取消后的输入框或新的引用。 | 恢复引用 A、延迟返回 403，分别取消或更换成 B；结果返回后输入框可发送，实际请求分别不带引用或只引用 B。对照场景保留 A 时仍正确提示并阻止发送。 |

验证仅包含以上 **5 项受控 Chrome 用例，全部通过**，命令如下（`apps/web` 目录）：

```sh
node_modules/.bin/playwright test tests/chat-layout.spec.ts tests/chat-attachments.spec.ts --workers=1 -g '局部收尾：'
```

相关 4 个前端源文件/测试文件的 ESLint、TypeScript、Vite 生产构建、`git diff --check` 通过。浏览器使用受控 HTTP 延迟及合成数据，不调用真实 DSH、不修改正式库；本轮没有运行后端测试或全量浏览器回归，未扩展两项以外的故障组合。截图已逐张查看：[重试进入 pending](local-operation-pending.png) · [旧校验返回后保留新引用](local-quote-replaced.png)。

### 后置事项：领取事务 COMMIT 确认丢失

**触发条件**：`claim()` 的领取事务已在 PostgreSQL 提交，把任务改为 generating、调用改为 running 并取得 Session 租约；客户端在接收 COMMIT 成功确认时断连。此时 `claim()` 可能抛出数据库异常，尚未返回任务供 `dispatch()` 创建并登记 Future。现有 Future 异常恢复队列因而没有该项责任，Worker 心跳仍可能在线，同 Session 后续工作可能等待。

**现有恢复途径**：确认其他执行状态并安排重启现有聊天 Worker／开发服务；启动时的 `recover_native_jobs()` 从数据库扫描持久 generating/unknown 记录，依原 invocation/attempt 和派发标记处理。对本窗口尚未派发的调用明确失败后，可走既有显式重试；已派发调用只查原 request ID，无法确认则保持 unknown。不能把心跳在线当成已派发证明，也不能仅因确认丢失而另建消息重发。

该窗口本轮仅做静态定位和记录，未做数据库 COMMIT 断连注入，未修改调度或恢复责任登记机制。服务端接口、Worker、通用恢复框架、持久字段和依赖均保持现状。Owner 于 2026-11-30 授权提交并推送两项修复、对应测试、文档和合成截图，交付分支为 `codex/bot-chat-workspace-stability`；本轮到此结束。

## Git 合并交付

2026-11-30，Asia/Shanghai。Owner 授权合入 main、删除功能分支并推送。

- 合并前 main 与 origin/main 均为 `0e939bb1fde469a7261d0017170750423ee32b8f`，本地及远端功能分支均为 `168c71265ea53fa4ca3bbb388bf8ea4c1a87f1af`，工作区干净。
- main 通过 `--ff-only` 合入 `12b7cd2`、`d953e97`、`168c712`；合并后 `git diff 168c712 HEAD` 为空。本次只追加交付文档，沿用各轮已通过的定向验证，未重跑测试。
- 本地功能分支使用 `git branch -d` 删除；远端分支删除与 main 推送一起提交，并核对功能分支原版本，避免删除后来新增的提交。交付后读回远端 main 和分支清单核对。
- 功能实现、截图和已知限制完整保留于 main；外部仓库、开发数据库和运行服务未因 Git 交付而修改。
