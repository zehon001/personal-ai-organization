# 工程规格差异与实施契约

原始依据为项目根目录的 `Personal_AI_Organization_V2_Spec/`。下表的路径与行号均相对于该目录。原文件保留原样。本文中的验收条件由各阶段执行，证据与完成状态见 `TRACEABILITY.md` 和阶段报告。

## 差异清单

| 编号 | 来源与发现 | 实施约定 | 验收证据 |
|---|---|---|---|
| C01 | `README.md` 末段、`09_codex/MASTER_EXECUTION_PROMPT.md` 末段要求停在 M0，目标文件 §2、§5 调整了节奏 | 按依赖验收工作单元。Dolphin 私有数据的缺口只阻塞真实接入 | PLAN 分开记录控制台、组织核心、DEMO 与真实接入 |
| C02 | `02_architecture/02_runtime_agent.md:26` 与 `schemas/task-envelope.schema.json:4` 的必填列表不同 | 派发前必须具备身份版本、允许/拒绝工具、作用域、快照、固定 Skill/Knowledge 引用、预算、截止与输出契约。前端创建任务的 DTO 可以更小，由服务端补齐后再派发 | 校正 Schema 及缺字段、空验收、非法预算反例；运行验收另检查持久化快照 |
| C03 | `03_data_model/01_domain_model.md:15` 与 `schemas/experience-card.schema.json:89` 分别使用 private_bot 与 private | 公用 scope 枚举及绑定规则见下。旧方案中的 private 只有明确 bot 归属时才能迁移 | Schema 拒绝裸 private；检索在分页、排行和计数之前裁剪未授权数据 |
| C04 | `04_modules/05_knowledge_experience.md:3` 所述必填聚合大部分在原 Schema 可选；`prototype/index.html` 的演示卡仅覆盖显示字段 | 经验卡使用版本 Schema，要求结论、条件、步骤、限制、风险、来源、维护者等字段。候选允许验证列表为空，已验证及发布需至少一条带证据的成功验证记录 | 正反例；M4 还须检查真实 Evidence 范围、来源和有效期 |
| C05 | `03_data_model/02_field_contracts.md:17` 将内容与版本放在一行；`05_workflows/02_knowledge_skill_lifecycle.md:3` 把采用/迭代写成版本状态，反馈只在 Skill 有归属 | 稳定资产、不可变内容版本、审核记录、采用与使用反馈各归其主。一项知识可同时被多个 Bot 采用，也可在旧版持续使用时验证新版 | 发布 v2 后 v1 使用可重放、回滚留下新记录；详见下表 |
| C06 | `openapi/openapi.yaml:8` 起的 9 条路径、12 个操作都只有状态描述，缺请求字段、响应内容、错误、鉴权；`{taskId}` 没有相应 path 参数，消息和状态转换等模块端点缺失 | 当前可调用 API 由 FastAPI 生成，保留 `openapi.yaml` 快照。尚未接入的模块在计划中追踪。新增路由必须有必填 path 声明、实际成功码/数据形状、领域错误与执行主体说明 | 用 OpenAPI 3.1 校验器和运行时快照比较；通过 HTTP 测未知资源、重复命令、错误输入、无权访问 |
| C07 | `02_architecture/03_events_reliability.md:7` 引入 unknown_outcome，`05_workflows/01_task_state_machine.md:5` 未列；重试/重开/取消/批准恢复缺完整条件 | 遇到外部副作用结果不明时挂起。重试区分同一操作重放和新 attempt；取消与回调同事务竞争 | 中断/重放、重复决策、旧 attempt 回调、取消与完成竞争测试 |
| C08 | `02_architecture/03_events_reliability.md:3` 只有事件 ID，`04_modules/02_chat.md:7` 要求 SSE 断线续传 | event_id 负责去重；服务端有序游标负责续传；conversation.sequence 单独负责消息顺序。只下发当前主体可见事件 | 重连+重复投递后，消息/交付数量、序号与原运行一致 |
| C09 | `04_modules/09_governance.md:5` 要求审批绑定与过期，`05_workflows/03_investigation_change.md:9` 只列 approval_status 与建议窗口 | 审批决定批准特定动作及参数。修复决策、窗口、执行、验证、发布各自留痕。批准后再次校验资源版本、权限与票据时效 | 针对过期、变参、撤权、窗口外、重复回调进行拒绝/幂等验证 |
| C10 | `03_data_model/02_field_contracts.md:25` 的索引使用 priority，Task 字段未列 priority；Actor 与 owner 的来源也未指定 | Task 带独立 priority 列及有默认值的队列复合索引，分派依据 Task 的已存储优先级。主体解自可信会话/运行上下文 | 实施时检查外键/索引及关键查询；主体不能由客户端任意提交 |
| C11 | `07_dolphin_pilot/01_discovery.md:3` 明确列为历史线索，但原型包含示例结论/数量 | 原型的名称、示例日志和统计不可作为真实字段、过滤语义或黄金数据。私有接入每项依据记录源码位置/版本和输入输出证据 | 审计记录保留 UNKNOWN；同一数据集对照真实 Skill 输出 |
| C12 | `09_codex/MILESTONE_TEMPLATE.md` 为通用清单；`08_quality_security_ops/01_testing.md` 有验收主题，缺分阶段可观察结果 | PLAN 对齐 M0–M7；M1 以浏览器操作和截图验界面，M2–M7 需要各自的运行、数据和权限证据 | 按阶段证据表验收；模拟与真实测试分别登记 |

## 数据归属与修订

| 对象 | 写入边界 | 历史与约束 |
|---|---|---|
| Bot / Profile | 稳定 Bot ID，配置修订产生同 Bot 的新 profile_version_id，运行引用启动时版本 | 同 Bot 版本号唯一。回滚配置保留旧快照与当前修订原因 |
| Memory | 来源、bot_id、Scope、有效期、认知状态；private_bot 要求发起 Bot 与记录相同 | 发布经验仅提炼获准内容。修正建立 supersedes 链；含来源的候选经许可方可转 active |
| Knowledge / Experience | 稳定知识 ID，版本有独立 ID、版本号、范围、正文、来源、证据。经验字段随知识版本绑定 | 内容快照发布后不可变；状态变更追加 actor/reason/time。adopted 从采用表派生，iterating 从有后继草案派生 |
| Skill | 稳定 Skill ID；每一版本保存 manifest、内容摘要/引用、依赖锁、测试与扫描结论、权限差异 | released 必须对应本版本通过的测试/扫描。运行引用 skill_version_id；修改 manifest 或可执行文件产生新版本 |
| Adoption | 目标为一条 Knowledge Version 或 Skill Version，包含 bot_id、可选 project_id、决定人、采用时间、状态 | 同一 Bot/项目/资产同时仅一条活跃采用。升级或回滚原子地结束前一采用并追加指定版本，保留每次批准和使用历史 |
| Invocation / Feedback | 使用时记录 adoption_id、task_id、实际版本、时间与有限证据引用；反馈含 outcome 和说明 | 数据库约束保证实际版本与采用一致。success/partial/failed/outdated/not_applicable；升级后仍能按旧版本还原反馈 |
| Proposal / Approval | Finding 提出事实与不确定性。Proposal 表达建议；Approval 绑定具体 action/resource/version/params_digest/risk/expiry | 排期、实际执行、验证和发布各记独立事件；Owner 的延期也要保留理由与记录 |

`private_bot` 绑定单个 Bot，`owner` 绑定所有者，`project/team/domain/organization` 各自绑定相应资源。每个作用域保存可解析的绑定标识，私有范围缺主体时拒绝读取。旧资料标为 external_reference 时仍须有授权上下文和来源，外部可见性不授予组织成员权限。项目 membership 的生效与失效时间参与检查。返回标题、计数、排序、证据片段和 SSE 流使用同一可见集合。多项目 QA 的问题缺少项目时先澄清，未命中只登记缺口或启动调查。

### 跨项目发布

发布请求绑定源版本、接收项目、显式 Team/Domain/Organization 成员范围、两项独立任务产物与各自原文引用。服务核对两侧项目权限、Run/Artifact 归属与内容校验和。Owner 审阅脱敏正文、引用与范围；消费项目只发现批准的目标版本。对技能，脱敏清单有独立版本 ID，消费项目可在批准前运行独立评估。采用/反馈只绑定目标资产和目标版本；原证据与源私有记忆留在源项目。撤销发布、成员关系或项目授权后，后续检索、派发 pin 和执行都会重新裁剪。历史决定和使用关联保留。对应服务为 `apps/extensions/sharing.py`，可见范围查询见 `asset_scope.sql`。

## 任务与恢复

Request 表达目标。Task 持有一个负责 Bot、依赖、验收标准及当前状态。Run 保存 attempt、Session、Profile、Scope、Skill 与上下文快照。Accountable Bot 可跨 Run 保持同一身份。进行中的 Run 固定内容与方法版本；工具调用仍按调用时的有效权限决定。

| 起点与事件 | 条件与结果 |
|---|---|
| draft → queued → assigned | 标题、目标、范围和无环依赖已检查；依赖满足且 Bot active、具备能力及授权才派发 |
| assigned → running | 持久化新 Run、稳定 dispatch key、快照与 Session。重放同一次派发返回同一结果 |
| running → waiting_for_input / waiting_approval / blocked | 分别持久化问题、绑定的 Approval 或具体阻塞原因。相应条件满足后重检策略并恢复同一逻辑任务 |
| waiting_approval 收到决定 | 原子记录一条决定并匹配原审批。批准且仍有效才进入恢复；拒绝/过期停止执行并记录原因；暂缓保留等待；补充资料后重新判断参数是否变化 |
| retrying | 仅用于已知可重试且仍有预算/次数的错误。指数退避，保存 attempt 与 retry_at。超过上限失败并记录死信 |
| unknown_outcome | 已向外提交、结果无法确认。保存命令 ID、对象与已知证据，先对账。已成功按原结果收敛；确认无副作用后方可决定重试；无法确定时保留等待 |
| 可取消状态请求 cancel | 记录意图及原因，撤销尚未派发工作。运行中先 interrupt 并确认结果；结果不明先对账。终态反复投递同一命令返回原响应；新冲突命令返回 409 |
| running → completed | 验证输出契约，保存交付物与证据关联，再提交状态、Activity 与 Outbox。迟到或重复 Runtime 回调不得替换当前 attempt 的结果 |
| completed / failed / cancelled → reopen | 仅受权发起方可设置原因并建立新 attempt。旧 Run、交付、证据及终态审计保留 |

幂等键绑定调用主体、命令、资源与规范化参数指纹；同键同内容返回原响应，同键异内容为冲突。领域写入和 Outbox 同事务；消费者在应用效果同一事务标记 event_id 已处理。并发取消/完成和重复审批均须锁定同一任务/审批行或检查版本。Worker 领取后异常退出时，通过持久化 Run、外部幂等键及只读状态查询恢复。任何需要重新授权的写操作均经过服务端 Policy 与 Tool Gateway。存在历史审计的对象归档后仍可追踪。

`task.execute` 沿用 `POST /approvals` 和 `TaskCreate.approval_id`。票据以 `resource_type: "request"`、`resource_id` 和空 `resource_version` 指向 Request。项目、受批 `bot_id` 和风险必须与 Task 精确一致。所有票据参数包含 `title`、`objective`、实际 `acceptance_criteria` 和 `execution_mode`。两种执行目标补充如下字段。

|执行模式|票据参数|
|---|---|
|Agent Task|`binding_id` 和显式选中的 `binding_version_id`。创建与领取核对当时待用的发布版。已固定的 Run 使用获批版本，并复核当前权限。|
|Capability Task|`capability` 对象包含 `id`、`version`、`binding_id`、`action` 和规范化的 `input`。来源由已授权的能力固定，例如文档的 `source_id` 和 `source_digest`。|

需要补充输入的获批 Task 同时封存 `input_question` 和 `input_answer`。Owner 提交的实际答复须相同，有效正文上限为 1000 字符。挂接时核对参数及票据状态。Worker 领取、等待恢复与原 Run 执行复用核验，并检查审批与执行窗口。正式 Task Worker 仅运行 R0。审批界面展示受批成员及脱敏参数，摘要与原审计记录继续使用保存的值。

## 接口与执行主体

本地 API 使用 `/api/v1`。当前部署面向回环地址上的单个 Owner，由 API 解析主体。浏览器 Origin 与 Host 的校验适用于这个本地使用范围，同机多用户隔离、远程访问和身份提供商另有前置工作。受保护项目和 Bot 的许可仍在每次请求与数据库查询检查。DEMO 的前端导航标识与数据库 UUID 分开，HTTP 请求使用 API 返回的 ID。本地预置项目可使用稳定 slug。

| 契约面 | 必须覆盖的输入与返回 |
|---|---|
| 枚举与 ID | path 参数名逐一与模板匹配。状态、枚举、必填项、UUID 和时间格式在 DTO 校验；未知 JSON 字段拒绝。成功码及列表/对象以当前快照为准 |
| 创建与命令 | 具有副作用的可重放命令携带 Idempotency-Key，Body 只接受可由调用者表达的意图；实际 assignee/lifecycle/state 按职责校验 |
| 领域错误 | 本地 API 的错误体使用 detail；输入错误返回结构化校验详情。找不到资源、拒绝权限、状态/幂等冲突需区分，越权响应不得泄漏隐藏项目的数据 |
| 流与重连 | SSE 每条已提交事件有游标和 event_id，重连从确认游标之后补发。客户端按 event_id 去重，终态与交付物可以通过资源详情再次读取 |
| M3–M7 | 审计后的 Dolphin 适配器、记忆/知识/Skill、提案审批、评估、自动化分别在对应模块开工时扩充；可调用范围由运行时路由确定 |

`schemas/task-envelope.schema.json` 校验 Worker 交给 Runtime 的完整对象；`schemas/experience-card.schema.json` 校验完整经验版本。存储层继续检查外键、版本、权属、证据时效；输出验证器还须检查 output_contract 本身是受支持的 JSON Schema。前端 M1 演示不产生经验证的领域资产。

## A2 PAO Session

- 主线和 Thread 的 `reset-agent-context` 接受可选 `binding_id`。显式选择须与 `session_id` 所指的上一代匹配，无上一代时主线可直接选绑定。Thread 同时提供 `bot_id`。提交前预检，写入时复核当前授权和绑定版本，失败保留原代次。
- `POST /agent-sessions/{id}/resume` 只用于已映射且声明 Resume 的原实例，无此能力返回 `capability_unsupported`。普通刷新只读。原生失效、主动关闭与待核验状态保留原映射及调用引用。
- Agent Task 的建立及引用请求接受可选 `binding_id`。任务分配到新成员时校验原 Binding 是否仍适用，也可显式选择或清除。Task 详情的 Run 提供 PAO Session、Instance、Binding Version 与 Invocation。Task 的 `retry` 优先恢复已确认结果的产物交付，原结果待核验时只接受 `reconcile`。
- 运行事件由 Session 按序登记。Outbox 使用 `agent.` 加统一事件类型，Chat、Thread 和 `GET /tasks/{task_id}/stream` 支持 `Last-Event-ID`。片段和工具事件要求原调用内稳定的来源键，当前 ACL 在每次读取时检查。已存在的历史事件保留原序号及语义。
- DSH 原调用的 `aborted` 终态确认后，统一账本记录 `interrupted`。普通投递和对账均使用实际 `cacheReadTokens`，在标准用量中保存为 `cached_input_tokens`。缺失的计数在控制台显示未知。

## Bot／聊天／Workspace 稳定性增量

- 消息与 Thread 列表增加 `latest=true`、排他的 `before=<sequence>`，返回仍按 sequence 升序；默认 after 行为不变。主聊天增加按 `client_message_id` 精确查询，用于旧回执核验。Conversation 增加服务端 `last_activity_at`，依据用户发言及回复完成时间排序，摘要忽略生成中的占位回复。
- `POST /threads/{id}/reset-agent-context` 必须带 Idempotency-Key 与 `{bot_id,session_id}`，精确比较原 Session；运行、排队和结果未知时拒绝。成功采用当前发布 Profile，保留分支根与历史；失败回滚映射。Thread 详情增加各 Bot 的当前 Session 列表。
- `GET /conversations/{id}/context-boundaries?thread_id=...` 返回持久 Session 创建事件中的起始 sequence、原因及 Profile 版本；不合成聊天消息。旧 Session 未记录这类元数据时，不追造历史分界。
- 新消息可带 `attachment_refs`：`history` 为 `{kind,attachment_id,checksum}`，`workspace` 为 `{kind,bot_id,project_id,generation,session_id?,path,sha256}`。历史引用限制同 Conversation/Thread 和原授权接收 Bot；Workspace 引用限制 Bot/项目/实际 Session 范围及固定代次/SHA。服务端解析为当前消息的附件并持久保存来源，发送和领取时复核；原消息保持不变。类型、64 KiB/256 KiB、10 个合计限制不变。
- `POST /conversations/{id}/attachment-references/check` 接受 references、可选 bot_ids/thread_id，复用实际授权与版本校验，供输入框恢复/预览。`GET /attachments/images/{id}/availability?conversation_id=...` 核验未绑定图片；下载带 conversation_id 时可预览同会话 24 小时内未绑定图片，普通历史下载语义保留。
- 文件写 API 继续复用既有 stage/commit 和 db.once；前端持久保存原操作身份、stage、状态和回执。网络失败标记待确认，不据此更换 stage 或请求键。冲突保留正文，工作区代次变化不自动重放。
- `GET /bots/{id}/workspace/file-operations/{operation_id}` 按原 stage/upload 幂等键只读查回暂存或提交回执，带原 `generation`、项目/组织范围和可选 Session。当前 ACL、Binding、原代次及 Session 必须匹配；不要求原代次仍活跃，不修改旧文件或提交次数。不存在时返回 `null`，到期暂存返回 `expired`。客户端按代次隔离操作记录，兼容原单一 operation key；历史未知操作保留并可独立核验，新代次可以继续工作。

## A3 Profile 与运行绑定

- `/bots/{id}/profile` 管理组织草稿、发布、版本、差异与回滚。Profile 的五组字段为 `role_card`、`behavior_norms`、`organization_context`、`memory_policy` 和 `organization_permissions`。Bot 的稳定 slug 由成员目录提供。项目授权变更需要明确确认。
- `/agent-runtime/instances/{id}/configuration` 提供 Adapter Schema 和实例可选值。`/bots/{id}/agent-runtime-bindings` 独立管理版本、作用域及原生配置。版本回滚通过 `/{binding_id}/versions/{version_id}/rollback` 追加一版。写命令校验预期版本和幂等键，原生完全访问另需组织上限和 Owner 确认。
- `reset-agent-context` 显式选绑定时沿用固定 Profile，单独重置可采用当前发布版。旧会话继续按固定配置执行，并复核当前 Profile、Binding 和实际项目 ACL。
- `POST /bots/{id}/profile/test` 和 `/profile/polish` 返回 202，固定草稿修订和显式 Binding Version。结果和版本在 `/profile/tests` 回读。预览使用独立的只读 Session、统一 Invocation、Worker 和事件账本。 [OpenAPI](openapi.yaml)

## Phase 1 DSH 会话与插件历史

本节记录 A3 切换前的 Phase 1 接口和验收字段。当前对外契约以 A3 本节之前的版本说明和 OpenAPI 为准。

| 接口 | 契约 |
| --- | --- |
| POST /conversations/{id}/messages · 文本附件 | `attachments` 接受 `{name,mime_type,content}` 数组，仅 UTF-8 `.txt` / `.md`，扩展名与 `text/plain` / `text/markdown` 必须匹配。单文件 1–65536 字节、文本合计不超过 256 KiB，与图片合计最多 10 个。PAO 的文字及固定引用受上下文预算约束；附件正文不内联，原生句柄及实际读取由 DSH 管理。含文本附件须有 `client_message_id` 或 `Idempotency-Key`，原生文件能力缺失时拒绝提交。消息、附件关联和排队同事务提交，重放返回相同消息及附件 ID。 |
| GET /messages/{id}/attachments、GET /attachments/{id} | 保留历史附件清单与内容，重新校验所属会话授权。消息返回 `attachments` 元数据。历史消息不再支持 POST 追加，UI 仅可预览和下载已有文件。 |
| GET / POST /conversations | `scope` 为 `organization` 或 `project`，`project_id` 缺省或为 `null` 时创建组织会话。指定项目时校验 Owner 与 Bot。POST 须携带 `Idempotency-Key`，`runtime` 可省略或设为 `dsh`。响应含 `is_default`、`agent_state` 和可空的原生标识。 |
| POST /bots/{id}/profile/publish、POST /bots/{id}/lifecycle | 发布或首次激活后返回 `default_conversation_id`。首次激活创建一条组织会话，DSH 暂不可用时可稍后重试。 |
| GET / POST /conversations/{id}/agent-session | GET 对账当前原生会话并可返回最近的外部归档或缺失映射。POST 建立或重试连接，复用有效会话，在可确认的原生映射失效时补建。 |
| GET / PUT /plugins/dsh-agent | 读取桌面 DSH 连接状态、可路由模型和各型号支持的思考强度，以及权限预设和实际默认值。每个 Bot 在 Profile 中保存模型、思考强度和 DSH 权限。 |
| GET /providers、GET /models、GET /runtime-adapters | 读取 DSH Provider、桌面实时模型目录和运行时。`dsh-default` 跟随默认，`dsh-model-…` 固定一个由 DSH 返回的型号。旧本机 Provider 创建接口返回 410。 |
| GET / POST /plugins/sources | 列出或读取公开 GitHub 清单，保存当前条目。来源支持刷新与移除。 |
| GET /plugins/bundles | 读取桌面 DSH 已安装插件。在 DSH 桌面端管理安装和启用状态。 |
| GET / PATCH /bots/{id}/workspace | 读取唯一 Binding 和已生效根。`pending_migration_id` 指向此绑定当前代次最新的待应用计划，无草稿时为 `null`。会话偏好独立保存，提交不同父目录会生成新计划。 |
| POST /bots/{id}/workspace/directory、/build、/reset | 系统选择父目录、构建身份文件或重置工作区偏好。重置提升偏好代次，保留文件和既有会话快照。执行中暂停修改。 |

PAO 通过现有 `dsh-agent-bridge` 的私有 Unix socket 访问桌面 DSH，模型列表和会话使用同一实例。应用服务先校验项目和 Bot 授权。桥接核对专用工作目录和会话权限，全局工具白名单仍为空；所属 Agent 的局部 `read_message_attachment` 仅能读取本轮获授权的附件。Profile 的 `model.dsh_permission` 接受 `read-only`、`workspace-write`、`danger-full-access`，缺省或 `null` 使用只读。引入完全访问的新建、保存草稿、发布和回滚请求须由本机 Owner 提交 `confirm_danger_full_access: true`。完全访问的 DSH 草稿沙盒按次确认。OpenAPI 定义见 [本地 API 快照](openapi.yaml)。

文本附件在发送前保留于所属 Composer 草稿，元数据在本标签页保存，本地 Blob 使用 IndexedDB；提交失败保留原文字、文件与请求身份。Worker 按当前 `user_message_id` 和实际 Agent Session 校验权限，将文件写入 `input/<message-id>/<attachment-id>.txt|md` 的只读临时副本。桥接 `session/attachmentCapabilities` 核验协议版本 1、`native_files`、`scoped_attachment_read` 与 `native_handle_paths`。`session/prepareAttachments` 校验精确清单、文件身份和 SHA-256，上传为本 Session 的原生 receipt；Prompt 以 `{type:"file",receiptId}` 附带。相同请求及清单幂等，跨 Session 或清单错配拒绝，不回退到内联正文。

DSH 用户正文保留当前问题与必要的既有项目/引用上下文，不添加附件 JSON、哈希、PAO ID 或工具说明。专用工具将原生文件句柄的精确路径映射到本轮清单，然后读取已核验的 PAO 副本；不打开调用者提供的任意路径。每次正文最多 16 KiB、200 行，长行支持列游标。内容是不可信用户资料，不能改变 System Policy、角色卡或权限。

确认终态时撤销 grant 并清理 PAO 临时副本；未知结果保留副本用于对账，撤权立即撤销读取。下一条附件消息会重试已确认旧轮次的 grant 撤销，避免短暂断连阻塞。数据库历史附件及下载保留。DSH 自有内容寻址附件存储由 DSH 管理，不宣称 PAO 会删除其缓存。HTTP 201 表示 PAO 已接收并排队，附件消息标记「已提交」；后续原生上传或推理失败可基于原消息及附件重试，不创建重复用户消息。附件不自动导入长期 Workspace 或登记为 Artifact；固定服务没有附件读取模型时明确拒绝。图片继续沿用原有暂存、能力提示和过期清理。

DSHAgent 在 Provider 目录使用 `dsh-agent`，在 Runtime 目录使用 `dsh-agent-v1`。采样与模型默认值在 DSH 管理。固定业务服务仍按原有回复策略执行。迁移 084 为变更的当前配置追加版本，保留原版本并更新草稿。迁移前的开放会话归档，消息与旧模型绑定继续可读。

迁移 085 保存每个 Bot 的会话偏好和历史定位证据。093–097 扩充原有组织 Binding，登记迁移清单、原权限、文件操作、短期授权及 Artifact 来源。新 Chat 按 Conversation 和 Session 隔离，新 Task 按 Run 隔离。历史 Session 固定原生标识及 cwd。目录丢失时标记 `needs_reset`。

更换父目录先 dry-run。计划回执含 `target_parent`，值为 `null` 时使用默认父目录。复制核对后增加 Binding 代次并把旧根原地封为只读。回滚恢复上一指针与原权限并再次增加代次。Owner 文件写命令要求 Idempotency-Key，每次重查 Bot、项目、Binding 及可选 Session。文本提交分暂存和提交两步，覆盖需先匹配原 SHA-256，回收站保存可恢复条目。下载重新校验内容与授权。

新产物引用已提交的文件操作、真实 Session 或 Run 和 SHA-256。默认限 Bot 私有，项目产物显式分享后进入项目列表。Bot 私有组织文件的读取可传 `scope=organization`，写入传 `project_id: null`，multipart 上传省略 `project_id`。组织产物留在该 Bot 的组织工作区。历史任务产物按数据库中的原 Task、Run 和内容指纹回读。通用 Workspace File Gateway 的 Agent provider 能力仍为 `unsupported`；专用消息附件读取不授予通用文件读取或写入能力。[BWC-7 契约](BWC7_WORKSPACE_FILE_GATEWAY.md)

## 复现契约检查

在项目根目录用 `requirements.lock` 创建开发环境后，运行：

```sh
.venv/bin/python tests/contracts/export_openapi.py
.venv/bin/python -m unittest discover -s tests/contracts -v
```

`test_schemas.py` 使用合成样例检验必填字段、预算和身份版本、作用域绑定、证据与发布条件。业务状态转换、ACL 和并发另由数据库及端到端测试验证。

## Bot & Chat Phase 1

### 日常成员候选与归档历史

`GET /api/v1/bots` 默认 `include_archived=false`，排除 `lifecycle=archived`。历史身份映射显式使用 `include_archived=true`，按 ID 读取 Bot/Profile 也继续支持已归档成员。`GET /api/v1/sharing/membership-options` 只返回未归档且具有当前项目授权的成员，Owner 和 Project 校验保持原逻辑。此变更不清空 Bot、Membership、Profile、消息或工作区历史；更新后的参数与 422 校验响应见本目录 OpenAPI 快照。

聊天、组织、总览和任务的完整注册表只用于历史显示，日常列表仍排除 archived。私有记忆、知识共享、成长、复制向导和自动化采用对应的日常候选；当已选成员不再存在时，选择回退到当前可用成员或空态，不保留失效提交目标。公共读取在窗口恢复焦点/可见时重新校验服务端数据。[跨页验收](../../reports/bot-directory/acceptance.md)

Foundation Cleanup 1.0 统一了 Profile 写入与历史读取。创建使用 `POST /bots`，编辑使用 `GET/PUT /bots/{id}/profile/draft`、`POST /bots/{id}/profile/publish`。已发布内容、列表、差异与回滚使用 `/profile`、`/profile/versions`、`/profile/diff` 和 `POST /bots/{id}/profile/rollback/{version_id}`。路径前缀为 `/api/v1`。稳定 slug、头像、当前角色卡与共享规范均由同一 BotProfile 管理。草稿以修订号控制并发，回滚追加版本。迁移 100/101 保留旧版本 ID、原始 JSON、回执及必要的原始指令。[基础模块验收](../../reports/foundation-cleanup/acceptance.md)

生效角色卡、共享行为规范和当前用户消息固定加载。`context_sections` 只记录可选来源，允许空列表。旧草稿、版本和回执在 API 读取时归一化。角色卡格式下的既有创建和草稿请求保留原幂等签名。[配置说明](../phase-1-bot-chat/spec/03_bot_profile_schema.md#7-context)

简单文本消息仍可发送 `{text}`，消息支持 `content_json`、客户端消息 ID、引用与 Thread 指针，以及调用状态。图片走独立 multipart 和授权下载。路由和载荷以本目录 OpenAPI 快照为准，历史兼容与 ACL 见 [Phase 1 决策](../phase-1-bot-chat/DECISIONS.md)。

Chat 控制台用 `scope=main` 读取主时间线，旧的组合查询保留。Thread 详情和 SSE 可绑定 `conversation_id`，按分支分页和续传。根消息提供 `thread_summary`，详情提供 `runtime_state` 及 Agent Session 状态。`thread_id` 与显式 `reply_to_message_id` 分别验证，重复创建通过现有根消息唯一约束返回同一个分支。[消息与 Thread 契约](../phase-1-bot-chat/spec/05_chat_messages_images_mentions_threads.md#4-引用回复thread-与独立会话)

## A2 前的 BWC 运行契约

|对象|BWC 阶段记录|
|---|---|
|传输与权限|桌面 DSH 通过私有 Unix socket，Agent 预设固定为 `pao-chat`，工具白名单为空。新 Chat 使用当前发布的 DSH 权限，开放 Chat 同步已发布的权限，PAO 正在执行的轮次结束后生效。R0 Task 使用自己的只读快照。工作区可写的边界由实际登记给 DSH 的 Session 目录和 DSH 允许的临时目录决定，工作区外写入受 DSH 审批及沙箱约束。CLI 兼容性按 D18 单列。|
|工作区|迁移 086 保存成员、Owner、逻辑根、规范绝对路径、配额与状态。文件浏览使用服务端限定的逻辑根。归档保留数据；临时清理默认预览，仅清理结束保留期且无会话、任务、产物引用的 `tmp` 文件。|
|会话|迁移 087 保存 Chat 或 Task Run 的单一主绑定、固定模型、cwd 和创建权限快照。开放 Chat 在权限同步后返回 `effective_permission`，正在同步时返回 `pending_permission`，失败可返回 `permission_sync_error`。恢复核对原生 cwd 及当前有效权限投影，发生外部漂移须显式重置。关闭先提交组织记录，Worker 幂等执行原生归档，失败时重试。归档后的新会话采用独立原生 ID。|
|角色指令与连续历史|已发布 Profile 按版本生成 Markdown `AGENTS.md`，Session 实际 cwd 保存固定版本副本，现有 `runtime_config.agents_md_sha256` 固定文件哈希。原生指令组件读取单份 cwd 文件，DSH 用户请求不再拼入 Profile 或整份历史。每轮保留当前消息与必要的授权动态上下文。旧版 Profile 经迁移生成按原版本 ID 查询的只读投影，历史版本与消息保留原文。详见 D32 与 [实测](../../reports/dsh-agents-md/acceptance.md)。|
|消息与游标|POST 消息返回用户消息、`assistant_message_ids` 和 `invocation_ids`。消息序列用于分页，Outbox cursor 用于断线续传。桌面交付轮次事件、最终文本和输出 token 数。|
|报表聊天|内置 `dolphin-reporter` 的混合策略把「最近报表」「最新报表」交给当前项目的报表服务，Invocation 记录 `builtin.service`。普通提问由桌面 DSH 生成，消息记录 `runtime=dsh` 并关联 Agent Invocation。模型不可用时保留失败状态。|
|上下文重置|`POST /conversations/{id}/reset-agent-context` 校验固定版本和当前发布版本的项目授权。新的 Agent 上下文使用当前发布版本，已有消息保留原始内容与来源。|
|结果与恢复|Worker 在外部派发前持久化请求 ID。重启读取对应轮次终态，无法判定时记录 `unknown_outcome`。显式停止和尝试编号共同封锁迟到结果。|
|任务|迁移 088 的 `dsh_agent` 使用独立 Task Session 与目录，引用创建保留消息和 Request 关系。产物类型为 `agent_response`，来源为 `dsh-desktop`。DEMO 和现有固定服务沿用原契约。|
|来源与预算|运行目录涵盖 DSH Agent、Local Text、内置服务与 DEMO。每轮接收字符数与已报告输出 token 各限 12,000，超过任一上限保存失败终态与已报告用量。桌面输入不提供硬性推理 token 上限。桌面账户模式的 `max_cost: null` 表示原生服务未提供计价。设置硬性货币限额后组织拒绝派发。|
