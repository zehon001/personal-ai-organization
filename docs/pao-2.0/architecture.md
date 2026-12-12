# PAO 2.0 总体架构

**设计评审稿 R2 · 2026-12-12**　[产品规格](product-spec.md) · [切换协议](agent-switching.md) · [数据生命周期](data-lifecycle.md) · [技术决策](architecture-decisions.md)

2.0 只面向单机单 Owner，数据从空白 SQLite 开始。以下模型表达业务关系和一致性要求，相关字段可以合并保存在同一条记录中。所有真实能力仍需单独验证。

## 1. 架构目标

一台电脑、一个 Owner、多个独立 Bot。一个 Bot 可以有零个或多个会话。主线和讨论串都可以独立选择执行环境。PAO 的本地记录在原生会话消失后仍能解释谁说了什么、使用了哪版配置、是否实际发送、哪些文件可以继续使用。

### 1.1 不变量

1. Bot 可以尚未发布，也可以没有会话。所有会话都能关闭、恢复和单独删除。关闭只改变可见性。
2. 每个讨论串只属于一个会话的一条主线根消息。每条根消息最多拥有一个讨论串。每次聊天执行只属于一个运行范围。
3. 草稿、发布版、范围固定版、执行快照是不同对象。修改草稿不能改变已发布内容，修改默认值不能解释历史执行。
4. 每个范围最多一个生效原生映射和一个未决执行。允许存在候选映射与多个历史映射，只有被核准的处理者可以写入运行结果。
5. 目标接收方、上下文来源和授权范围在发送前确定。预览改变、账号改变、权限收窄、文件指纹改变均可使原确认失效。
6. PAO 可以对本地记录和展示去重。跨外部进程的执行结果依靠回执核验。没有可核验证据时不承诺恰好执行一次。
7. 可读历史不依赖原生会话存活。数据保全、权限撤销、共享资源保护和可恢复删除同属核心行为。
8. 第一阶段核心不引入 Project、独立业务 Task、审批中心、知识、长期记忆、调度或示例业务特判。

## 2. 组件与信任边界

```mermaid
flowchart TB
    UI["本机中文控制台<br/>聊天、Bot 编辑、设置"]
    Core["本地应用服务<br/>身份、命令校验、查询、已提交事件"]
    Store[("本机 SQLite · PAO 记录与执行账本")]
    Run["聊天执行进程<br/>领取、核验、停止、恢复"]
    IO["受管文件与工作区<br/>路径授权、清单、引用、校验"]
    Adapter["受控适配器<br/>连接、参数、原生会话、回执"]
    A["Codex App Server"]
    B["DSH Desktop 桥接"]
    C["官方 DSH CLI · ACP 标准输入输出"]
    UI -->|命令与查询| Core
    Core -->|事件与快照| UI
    Core <-->|短事务| Store
    Core -->|文件意图| IO
    Run <-->|租约与回执| Store
    Run -->|本轮授权| IO
    Run -->|固定输入| Adapter
    Core -->|只读检查| Adapter
    Adapter <--> A
    Adapter <--> B
    Adapter <--> C
```

应用服务和执行进程通过持久记录交换工作。它们可以共享同一套领域代码。数据库与受管文件由 PAO 维护。Agent 的权限来自被核验的连接与允许的运行范围，不能修改 PAO 的授权、版本或事实记录。图表示职责，不要求把每个方框部署成一个进程。

| 组件 | 它决定什么 | 它不能决定什么 |
|---|---|---|
| 界面 | 展示、焦点、当前选择、输入缓冲、预览反馈 | 权限、是否送达、是否已永久删除 |
| Bot 与版本管理 | 身份、分组、草稿校验、发布版、技能引用、目录偏好 | 替某个会话永久指定执行者 |
| 聊天服务 | 会话、标签、消息、讨论串、引用、输入和搜索可见性 | 以原生日志覆盖用户历史 |
| 运行协调 | 有效目标、上下文范围、执行领取、切换提交、停止与核验 | 越过 Owner 限制、伪造原生能力 |
| 资源管理 | 根目录、附件、技能、工作区、产物、清理与备份 | 根据字符串前缀猜文件归属 |
| Agent 适配器 | 宿主发现、能力差异、原生会话操作、受限输入和事件规范化 | 修改 Bot 发布内容、自动跨账号派发 |
| 本机启动与恢复 | 实例独占、数据定位、依赖诊断、关闭顺序 | 在数据目录不可用时自动创建另一套空库 |

本地界面可重新加载，执行不依赖标签存活。进程数量与桌面宿主的选择见 [ADR-02](architecture-decisions.md#adr-02)。业务能力通过直接的领域调用组合，不新增动态服务注册系统。

## 3. 领域模型和约束

### 3.1 实体关系

```mermaid
erDiagram
    BotGroup o|--o{ Bot : classifies
    Bot ||--o| BotDraft : edits
    Bot ||--o{ BotProfileVersion : publishes
    Bot ||--o{ Conversation : owns
    Bot ||--o{ BotSkillBinding : binds
    Skill ||--o{ BotSkillBinding : supplies
    Conversation ||--o{ Thread : contains
    Conversation ||--|{ ChatScope : separates
    Thread o|--|| ChatScope : identifies
    BotProfileVersion ||--o{ ChatScope : pins
    ChatScope ||--o| ComposerDraft : retains
    ChatScope ||--o{ Message : orders
    Message ||--o| Thread : roots
    Message ||--o{ MessageAttachment : references
    Attachment ||--o{ MessageAttachment : joins
    ChatScope ||--o{ AgentSelection : chooses
    AgentConnection ||--o{ AgentSelection : offers
    ChatScope ||--o{ AgentSessionMapping : tracks
    ChatScope ||--o{ Execution : runs
    AgentSelection ||--o{ Execution : configures
    AgentSessionMapping o|--o{ Execution : receives
    Execution ||--|{ ExecutionAttempt : records
    ExecutionAttempt ||--o| AgentSwitch : changes
    Execution ||--o{ ExecutionEvent : emits
    Execution ||--o{ Artifact : produces
```

关系图展示完成创建后的常态，停用、临时草稿与删除过渡由生命周期控制。`ChatScope` 表示主线或讨论串的运行范围，建议使用稳定的范围 ID 并对自然键加唯一约束。也可以用等价字段实现，不要求专设同名服务。`BotProfileVersion` 表示发布配置版本，包含身份、人设、行为规范和工作区偏好。技能绑定直属 Bot，每次提交固定当时的绑定修订与允许使用的内容。

### 3.2 Bot、编辑、发布

| 逻辑对象 | 主要字段 | 一致性要求 |
|---|---|---|
| BotGroup | id, name, sort_order, revision | 同一 Owner 内名称规范化后不重复，未分组允许空引用 |
| Bot | id, stable_slug, display_name, avatar_ref, specialty, group_id, sort_order, lifecycle, published_version_id, revision | 稳定 ID 永不复用。首版发布前发布指针为空，以创建信息显示。发布后由当前发布版投影，分组与排序用于组织展示 |
| BotDraft | bot_id, base_version_id, revision, document, section_revisions, content_digest | 每 Bot 一个已保存编辑草稿。打开窗口的未保存副本另存，保存必须带已知修订 |
| DraftValidation | bot_id, draft_revision, content_digest, dependency_digest, errors, checked_at | 保存新内容或依赖变化使校验过期。错误须能定位到具体卡、节或路径 |
| BotProfileVersion | id, bot_id, number, schema_version, document, instructions_digest, validated_revision, published_at | 同 Bot 内版本号唯一，内容不可变。历史显示名、头像引用、专业方向和运行指令来源可追溯 |
| RoleCard | card_id, name, tags, lead, sections | 归属版本文档。卡 ID 独立于 Bot 稳定标识。active_card_id 指向同版唯一生效卡 |
| Behavior | lead, sections | 版本文档中的单份行为规范，lead 为前言，无角色卡元数据 |
| Section | id, title, body, position | 顺序在所属卡或规范内确定，固定开场与前言不参与排序 |
| BotSkillBinding | bot_id, skill_id, content_digest, enabled, binding_revision | 按 Bot 独立保存，整组变更递增绑定修订。校验来源和权限。发布与回滚不修改绑定，执行按当轮取值 |

简介从生效角色卡的开场派生。禁止维护可独立修改的第二份 description。序列化时角色卡用 `【标题】`，行为规范用 `## 标题`。规范的分节格式分别处理，预览与运行从同一份结构化文档产生指令。角色切换不能直接改写运行中的指令文件。

**创建。** 创建命令校验稳定标识唯一并固定，只登记身份、未发布草稿与必要的目录归属。发布指针为空，角色卡开场和行为前言待填写。不生成首版、Conversation、ChatScope 或原生映射。允许没有连接时编辑。重复创建命令返回已有结果。

**分区保存。** 只合并当前分区允许的字段。角色卡分区含卡列表、生效卡、标签和开场。行为规范分区只改自身。头像与名称另属整份草稿。技能在独立命令中保存，不使人设草稿变脏。旧修订冲突返回最新摘要，不自动覆盖。已保存状态比较最近落盘修订，待发布状态比较基础发布版，二者可以同时成立。

**发布。** 首版由用户校验、手动发布。短事务内复核草稿、内容与目录依赖，保存新版本、当前指针、展示投影与发布事件。失败保留原指针。重复提交同一修订只返回一次结果。既有会话及讨论串的版本与目录引用保持不变，无升级命令。发布不覆盖技能绑定。

### 3.3 会话、讨论串与草稿

| 逻辑对象 | 主要字段 | 一致性要求 |
|---|---|---|
| Conversation | id, bot_id, title, directory_name, created_at, last_activity_at | 每条会话只有一个所属 Bot，主线与关联讨论串共享其生命周期。活动时间由可见消息推进 |
| ConversationView | conversation_id, tab_visible, tab_order, scroll_anchor, last_thread_id, updated_at | 关闭标签保留记录，不更新最近消息时间。每个 Bot 记住最后可见会话 |
| Thread | id, conversation_id, root_message_id, state, last_activity_at | 根必须是同一 Conversation 非讨论串消息。按根唯一，重复打开返回原串 |
| ChatScope | id, conversation_id, thread_id, profile_version_id, workspace_generation_id, active_selection_id, active_mapping_id, scope_revision, visibility_revision | 主线 thread_id 为空，主线单独唯一约束。讨论串一串一范围。不依赖不同数据库对空值唯一性的默认处理 |
| ComposerDraft | bot_id, conversation_id, root_message_id, scope_id, revision, text, quote_id, block_order, pending_attachment_ids, proposed_selection, updated_at | 草稿按三种互斥位置保存。未建会话按 Bot，未建讨论串按会话和根消息，已建主线或讨论串按 scope_id。每处一份，只清除已接单的修订 |
| Message | id, scope_id, conversation_seq, role, content_blocks, reply_to_id, client_message_id, delivery_state, execution_id, created_at | 全会话单调序号用于时间线。正文按 scope_id 过滤。引用只允许同范围或讨论串根，提及不改变收件人 |
| ContextSource | scope_id, source_ids, visibility_revision, policy_version, digest, coverage | 记录交接摘录与摘要来源。任何被删除或不可访问的依赖都能反查到其衍生材料 |

**讨论串首发。** 打开面板不创建空串。按所属 Bot、会话和根消息定位草稿，切换面板或重启仍可找回。首发接单时复核根消息归属、可见性、固定版本、工作区与草稿修订，在同一事务内建立讨论串和独立运行范围，承接输入、附件引用和预选目标，写入首条消息与执行。接单失败保留草稿。同一根并发首发按唯一约束复用同一串，重复命令回读原结果，已有新消息时重新预览。

消息内容由有序文本、图片、文件、引用和身份提及块构成。正文只保存用户实际发送的输入和 Agent 可见回复。切换分隔行、工具进度、界面指引、生成中的片段属于事件投影。

会话历史按稳定序号向前分页，跳转引用按原消息 ID 取窗口。查询先限制 Owner、Bot、会话与范围，再取正文和文件信息。主线查询可以附讨论串计数和最后活动摘要，组装 Agent 输入时排除这些投影。搜索索引由消息重建，命中结果需二次检查可见性。关闭、停用与永久删除有不同的可检索性。

### 3.4 连接、选择、原生映射与执行

| 逻辑对象 | 核心字段 | 语义 |
|---|---|---|
| AgentConnection | id, adapter_type, display_name, local_endpoint_ref, credential_ref, identity_revision, health, checked_at | 注册的本机连接。账号身份变化递增修订，数据库不存明文凭据 |
| CapabilitySnapshot | id, connection_id, identity_revision, host_version, features, model_catalog_digest, observed_at, expires_at | 连接级能力记录，区分支持、不支持、未知、暂不可用。静态声明与实测能力取可验证范围 |
| AgentSelection | id, scope_id, connection_id, identity_revision, model, effort, permission_constraints, capability_snapshot_id, revision | 显式选择的不可变快照。作用域在运行范围，不在 Bot 上。允许还没有生效选择 |
| AgentSessionMapping | id, scope_id, connection_id, identity_revision, generation, directory_name, native_ref, launch_selection_id, profile_version_id, workspace_generation_id, instruction_digest, context_cursor, state | 原生会话的身份边界。可逐轮调整的参数通过执行快照关联，不能直接改旧映射的建立条件 |
| AgentSwitch | id, execution_id, attempt, from_mapping_id, to_mapping_id, target_selection_id, expected_scope_revision, context_package_id, state, committed_at | 每次尝试至多一个切换，整次执行最多提交一次切换。候选可在准备后回填。切换前旧映射保留。确认接收后提交或凭未送达证据放弃 |
| ContextPackage | id, scope_id, source_watermark, visibility_revision, source_manifest, budget, omissions, digest, state, expires_at | 精确范围、来源与消费事实。不得把上一轮交接全文再次当作消息 |
| Execution | id, scope_id, input_message_id, reply_message_id, selection_id, mapping_id, profile_version_id, workspace_generation_id, binding_revision, skill_manifest, state, attempt, request_digest | 用户一次逻辑提交。准备前可无候选映射，派发时需有可还原的完整快照 |
| ExecutionAttempt | execution_id, number, mapping_id, lease_epoch, dispatch_key, dispatch_state, native_turn_ref, receipt_digest, confirmed_options, last_event_seq | 接单时建立首次尝试，每次可能外发独立留痕。映射在准备后回填。未知或已送达禁止按未送达重试 |
| DispatchRecord | execution_id, attempt, channel, ordinal, destination_ref, format_version, approved_digest, content_manifest, final_digest, write_state, evidence_ref | 每次尝试每个交付渠道分别登记。最终有序内容按不可变块和必要实文留存，指令文件与正文分别核验。查看时检查来源权限与完整性 |
| ExecutionEvent | execution_id, attempt, event_seq, source_event_key, kind, safe_payload, timestamp | 事件序号与来源去重键唯一。只存恢复和展示需要的信息 |
| CommandReceipt | owner, command_key, scope, request_digest, resource_ref, status | 相同命令返回原结果。摘要不同拒绝复用。删除时清除可恢复消息正文的内容 |

**首条消息。** 输入区未选中会话时保留 Bot 级待发草稿。点击「＋」可显式建立会话。也可在首次有效接单时，按 Owner、Bot 与消息唯一键一次创建会话、主线与首条消息。两个入口都固定当前发布版和目录代次，并承接原待发输入。首次发送前尚未创建范围时，用 Bot、草稿修订及预计版本校验预览，版本有变化需重新确认。断连或校验失败不因发送产生会话。重试先按原键回查，避免创建第二个会话。

**原生身份的唯一性。** 使用连接、账号身份修订、原生引用的组合识别目标，不能只比较字符串形式的 Session ID。一个真实会话不能同时归属两个运行范围。连接别名指向同一宿主时还需要以适配器可核验的宿主标识去重。原生端无法证明身份时不能把旧映射当作新映射续用。

**调整参数。** 只有能证明参数仅对本轮有效时，才随请求传入当前映射。若改模型、强度或权限会改变原生会话状态，或无法证明只影响本轮，先预览交接，再为独立原生会话建立候选映射，在候选上设置并核验。无法隔离时禁止发送。配置成功不提交切换，原映射保留到新请求确认接收。

**固定配置与当前授权。** 发送前同时使用会话固定发布版、提交时的技能绑定、当前允许的资源范围、目标能力和本次明确授权。可用范围取交集。当前授权可以收窄旧运行，历史快照不能反向扩大当前权限。不可通过修改数据库中的历史记录强行让实际权限看起来与请求一致。

### 3.5 受管资源

| 对象 | 核心字段 | 归属与生命周期 |
|---|---|---|
| StorageSettings | data_root_ref, workspace_root_ref, revision, active_manifest | 当前生效的两个根位置，和平台默认 Agent 分开存储 |
| WorkspaceGeneration | id, bot_id, ownership, canonical_ref, identity_digest | 会话固定已核验的工作目录和归属，修改偏好只影响新建会话 |
| Skill | id, name, display_name, source_type, imported_at, managed_path, content_digest, availability_state | 本地导入 local_import 或 Agent 安装 agent_install。相对路径指向受管副本，按内容固定 |
| Attachment | id, storage_key, original_name, media_type, byte_size, sha256, state | 元数据与受管字节分开。相同摘要不能自动共享授权 |
| MessageAttachment | message_id, attachment_id, display_order, role | 属于当前消息，引用关系可多对多。还需计入草稿、执行和产物所持引用 |
| Artifact | id, scope_id, execution_id, workspace_generation_id, version, relative_path, digest, state | 记录产出来源，文件与登记摘要不一致时提示已变化，不展示假历史 |
| ManagedFile | root_id, owner_kind, owner_id, relative_path, type, digest, identity, state | 文件清理依据，来源目录、外部用户文件不能因路径位于某个根下自动变成受管文件 |
| Deletion | id, scope_ref, prior_state, stage, items | 记录冻结前状态、已确认清单与进度。取消与进入首个不可撤销步骤互斥 |

跨对象引用由服务端校验同一 Owner 和可见范围。涉及文件系统的动作采用登记意图、完成受限操作、验证结果、提交引用的顺序。无法用单一数据库事务覆盖的部分，以可重试的操作清单记录。

### 3.6 平台默认 Agent 的调用

润色和写作关联 Bot、编辑分区与编辑修订，只提交选中文本和已确认的背景。结果供用户对照后应用，不能覆盖后来修改。通过 Agent 安装技能关联导入批次，只授权指定来源和独立暂存区。两者均无需发布版，不创建聊天、消息或通用任务，也不复用聊天原生会话。

原操作保存调用标识、目标身份、权限、交付与结果凭据，复用连接检查、授权校验、分渠道回执和停止规则。取消后不应用结果或入库。结果未知时保留核验凭据，不重复调用，确认释放后清理临时材料。

## 4. 一条消息如何被处理

### 4.1 从点击到回复

1. 输入区提交逻辑消息标识、范围、草稿修订、有序输入块、目标与预览确认引用。前端展示本地待提交状态，不能直接标已送达。
2. 连接失败时禁止提交，保留输入，不转发、不排队。恢复后等待手动发送。应用层校验 Owner、Bot 可用性、会话与讨论串归属、引用可见性、当前固定版、目标身份、附件和技能可用性。必要时返回预览，不创建原生轮次。
3. 接单短事务先查重，再检查并发修订，将用户消息、回复占位、选择快照、本轮技能清单、待切换意图、执行记录一起保存。绑定在预览后变化时先更新预览。接单后不追加新技能，派发时仍核验撤权。客户端能够用原命令键找回已提交结果。
4. 聊天执行进程领取租约，核对能力与权限，检查目录占用，准备指令和输入副本。耗时工作在数据库事务外完成。每次产生外部影响前都需要仍然拥有有效处理权。
5. 指令、附件和本轮请求分别在首次交付前固定输入，复核确认范围，保存原文清单与派发意图，再用同一份输入交付。准备时即披露资料的渠道提前登记。逐渠道核验写出与接收。仅文件已交付时如实显示，不能据此切换或整单重发。目标确认接收本轮请求后才提交生效选择和交接消费。替换的映射转为历史，不自动归档。
6. 按原执行收集可展示状态、正文、工具摘要与产物引用。写入事件成功后才向界面广播。最终回复和执行终态一次提交，后续重连可读取。
7. 清理本轮临时输入、撤销临时读取权限，按结果释放占用。已送达但未完成的执行先核验。文件清理失败单独记录，不篡改已确认的回复。

完整时序、标识、请求摘要、事务边界、可回切条件和崩溃处理见[切换协议](agent-switching.md)。普通发送、跨 Agent、技能刷新和原生会话重建走同一条交付链。

### 4.2 逻辑命令与读模型

下表约定调用方可以依赖的语义，不指定 HTTP 路由、数据库方言或已有 API 改动。

| 动作 | 请求关键内容 | 成功后可观察结果 | 冲突与失败 |
|---|---|---|---|
| 创建 Bot | 命令键、名称、唯一稳定标识、可选分组和专业方向 | 未发布的 Bot 和草稿，无默认会话 | 同键同内容复用原结果，准备失败给恢复入口 |
| 更新技能绑定 | Bot、绑定修订与选定的受管副本 | 保存新绑定修订，下一次接单使用 | 冲突时重新读取，失败保留旧绑定，不影响发布指针 |
| 保存分区或草稿 | Bot、基础修订、变更范围、内容 | 新草稿修订、仍未保存的分区提示 | 旧修订拒绝覆盖，保留编辑副本 |
| 校验与发布 | 草稿修订、依赖摘要、发布确认 | 校验问题或新发布版与影响范围 | 依赖变化重新校验 |
| 创建或恢复会话 | Bot、会话 ID、视图偏好 | 主线、固定版本、最近消息窗口、草稿和活动执行 | 删除中只读受限，原生不可用仍可查看历史 |
| 回复或开启讨论串 | 来源范围、消息 ID、引用方式 | 回复添加同范围引用。讨论打开已有串，尚未建串时打开对应根消息的草稿 | 根已不可见则阻止提交 |
| 预览交接 | 运行范围、选择、草稿修订、能力与内容引用 | 资料清单、差异、遗漏、截止点、确认摘要与期限 | 目标不支持则给出受影响项，不启动轮次 |
| 提交发送 | 稳定消息标识、预览确认、范围修订、输入快照 | 已保存消息、执行标识、读游标 | 范围忙、预览过期、附件无效或权限变化分别处理 |
| 查看发送详情 | 会话范围、用户消息、尝试号 | 当时的原文与来源、独立指令、交付渠道和接收证据 | 无权查看则拒绝。记录不全、受限、损坏或未发送时逐项标明，禁止按当前配置重造 |
| 重试明确未送达的消息 | 重试命令键、原执行、失败尝试号、原确认指纹 | 同一逻辑消息的新尝试，原尝试和放弃的切换原样保留 | 请求已接收、任一渠道待核验或已交付材料无法安全处理时禁用。历史、预览或授权已变化则返回草稿重新确认 |
| 停止与核验 | 原执行、原尝试、已知版本 | 已请求、已结束、可否重试 | 重复停止回读原结果，不能停止后续轮次 |
| 批准资源变更 | 预览编号、当前清单摘要、确认范围 | 操作 ID、阶段与逐项结果 | 过期、并发写入、身份变化或共享引用出现时重新预览 |

读取详情返回聊天事实、运行事实、可执行动作和原因。界面依据返回状态控制按钮，服务端仍独立验证动作。跨多个对象的读模型带快照修订。页面恢复时先读快照，再订阅该修订之后的事件，避免查询和订阅之间丢失更新。

### 4.3 事件和故障语义

| 事件类别 | 可持久化的最小信息 | 界面处理 |
|---|---|---|
| 接单与准备 | 执行、消息、范围、尝试、待选目标 | 显示准备状态，保留目标来源 |
| 接收与切换 | 原始请求关联、确认配置、切换 ID、锚点、交接摘要 | 更新本范围选择，按 ID 生成唯一切换行 |
| 进度与工具 | 实际报告的阶段、可公开工具名、简短结论、起止 | 合并连续进度，不把工具输出当回复 |
| 正文增量 | 回复标识、段 ID、顺序或偏移、可见文本 | 去重追加。发现缺口请求补齐，不能无条件拼接 |
| 文件或产物 | 受管 ID、来源、摘要、访问状态 | 完成校验后才显示为可打开 |
| 终态与核验 | 是否送达、完成结果、失败分类、恢复动作、最终消息修订 | 用最终快照校正局部内容，禁止迟到进度覆盖终态 |

建议本机使用现有事件流思路。单次执行的 `event_seq` 用于合并该执行的事件，多范围订阅使用本地服务的持久事件游标。两者都不作为历史交接截止点。事件推送允许重复，由读取端按标识去重。断线恢复找不到旧游标时重读快照，已删除内容的旧事件不得再投递。

正文可在本地合并小片段再持久化，不能每个字符提交一次长事务。持久记录有界保留中间片段，完整终态和关键凭据保留到相应记录删除。压缩前确保从快照加后续事件可恢复。日志只记录阶段、耗时、错误类别和最小关联标识，排查不依赖完整聊天内容。

### 4.4 多进程与资源占用

- 执行领取、停止和回执更新均检查当前租约代次。旧进程失联时先判断是否已经派发。新进程可以接手核验，不能凭租约过期自动再执行。
- 每个运行范围单独排他。共享目录另按真实目录身份和访问模式约束，不能使用字符串不同的两个路径绕开同一目录的占用。
- 跨范围获取资源要按固定顺序申请，失败释放已取得的临时占用。等待外部连接期间不持有元数据写事务。
- 用户退出时先停止接单，说明仍在运行或未确认的操作，保全当前证据。不能为了清空界面而直接关闭其他 Bot 共用的 Agent 服务。

## 5. 适配器是能力边界

以下能力逐项独立声明。
- connection discovery / health
- create native session
- resume native session
- send user input
- stream normalized events
- interrupt current turn
- inspect session
- close / archive / permanently delete native session（分别可选）
- image/file input（分别声明）
- skill discovery/load strategy
- working-directory support
- model/reasoning options discovery

不支持的操作返回明确的 UnsupportedCapability 错误。Adapter 不拥有 PAO Conversation 的权威历史。

### 5.1 从发现到兑现

1. **声明。** 适配器说明版本、运行前提、可用操作、原生身份表示、错误分类和证据强度。声明支持并不保证当前账号可用。
2. **发现。** 查询目标连接的实际模型和权限目录，区分模型、强度、原生权限、文件读取方式、视觉输入、技能机制、上下文窗口和占用来源。
3. **准备。** 在任何有副作用的调用前计算允许的目标参数和目录。权限差异、摘要缺失、配置被撤销需要明确返回原因。
4. **执行。** 为逻辑消息分配可追溯的外部请求标识。适配器不自行换账号、换 Agent 或重试可能已经送达的请求。
5. **回读。** 记录请求值、实际确认值和无法确认的部分，映射原生轮次、工具事件与终态。仅报告“已提交”的强度不可显示成“实际采用”。
6. **结束。** 停止当轮、释放临时材料、解除 PAO 映射、归档原生会话、物理删除分别处理。复用连接不能因为单个 Bot 停用而退出登录。

当前 [Runtime 契约](../../apps/api/runtime_contract.py#L252)有连接、准备、创建、恢复、中断和核验入口。新方案需额外明确“只准备不发送”、目标接收证据、账号身份一致性、已授权文件类型、上下文测量、完整技能加载与删除回执。对照表见[切换协议第 8 节](agent-switching.md)。

### 5.2 DSH 的两种接入方式

保留现行 Desktop 桥接。新增官方 CLI 的 ACP 接入设计，独立登记来源、版本、配置身份、宿主能力和持久化范围。不同接入的模型目录、原生 ID、目录权限、工具许可和交付回执不能互换。选择器以连接区分，执行账本按一次尝试一个目标约束。切换仍经过同一份 PAO 历史预览。

PAO 负责保留每次实际提供的内容。宿主额外组装的模型请求只有获得可信记录才能单列。ACP 可能在响应报错后保留待执行输入，失去确定性时暂停原会话的继续派发。能力、回执、发送详情和 Desktop 退出条件见[双接入设计](dsh-access.md)。

## 6. 数据与文件系统

### 6.1 两个全局根目录

- PAO Data Root 存放应用配置和 PAO 拥有的数据。
- Bot Workspace Root 是 Bot 默认工作目录的父目录。

二者必须是独立设置项，可位于不同磁盘/目录。

PAO Data Root 默认 `~/.pao`。首次持久写入前确认空目录并启用，之后只读展示。详见[目录设置](data-lifecycle.md#2-目录设置)。

Bot Workspace Root 默认为 `~/.pao/workspaces`，允许用户单独配置。

### 6.2 人能读懂的目录

以稳定标识为 `dev-helper` 的“研发专家”为例。会话与原生映射使用可读且不随改名变化的目录。下图给出文件存在时的布局，纯文本聊天无需生成空目录。

```text
~/.pao/
├── pao.sqlite                         # 聊天、版本、绑定、发送详情、执行状态和文件引用
├── bots/
│   └── dev-helper/                    # 此 Bot 的私有资料
│       ├── avatar.png
│       └── conversations/
│           └── 架构评审-a3f7c2/
│               ├── attachments/
│               │   └── 接口说明.md
│               └── sessions/
│                   ├── codex-main-f2b810/
│                   └── dsh-acp-main-8b31de/
├── skills/                            # 全局技能库
│   └── code-review/
│       ├── SKILL.md
│       ├── references/
│       └── scripts/
├── workspaces/
│   └── dev-helper/                    # Agent 的默认工作目录
│       ├── AGENTS.md                  # 可选的共享工作约定
│       ├── dsh-v3/                    # 按固定发布版隔离的 DSH 实际工作目录
│       │   ├── AGENTS.md              # 身份、生效角色卡、行为规范
│       │   └── .agents/skills         # 有绑定时引用本 Bot 的受管技能目录
│       ├── .agents/
│       │   └── skills/
│       │       └── code-review/       # 实际绑定的完整副本
│       ├── reference/                 # 示例资料，可自行整理
│       └── output/                    # 示例产物，按自然文件名保存
├── logs/
└── backups/
```

| 对象 | 文件夹规则 | 创建和变更 |
|---|---|---|
| Bot 与默认工作区 | 两处直接使用相同的 Bot 稳定标识 | 建 Bot 时展示并确认，首次保存检查唯一，保存后只读。改显示名、改分组或切换角色卡都不改路径 |
| 会话 | `conversations/<会话稳定标识>-<短ID>/` | 标识取创建时的可读标题，如 `架构评审`，没有明确题名用 `新对话-1`。不从私密消息正文提取。自动生成标题或后续重命名不搬目录 |
| 原生映射 | `sessions/<接入方式与范围>-<短ID>/` | 如 `dsh-desktop-main-a63e82`、`codex-thread-bd7310`。续接同一映射复用，换接入或新代次分配新名。原生账号和原生 Session ID 留在私有记录里 |
| 技能 | `skills/<技能名>/` 和 `.agents/skills/<技能名>/` | 使用技能声明的 `name`，不加 ID、版本或哈希。中文展示名另存。脚本和附属资源保持相对位置 |
| 其他文件 | 保留可读原名，重名加可读序号 | 例如 `接口说明 (2).md`。文件摘要用于校验，不以散列分桶，也不在工作区外再复制相同产物 |

**写入时的约束。** Bot 稳定标识沿用[现有格式](../../apps/api/profile_schema.py#L16)，最长 64 位，使用小写英文字母、数字和分隔用的单连字符。自动建议可读名字，无法从显示名给出合适建议时由用户填写。保存时在当前 PAO 数据实例内唯一，还需确认目标目录没有被其他对象占用。冲突时保留表单，不能自动加随机后缀、不接管旧目录。角色卡页只读展示同一个 Bot 标识。内部主键只用于关联。

会话和 Session 的前缀可用中文，清理路径分隔符、控制字符和尾部点空格。短 ID 默认取六位十六进制，冲突时延长或重选。只在创建时确定并保存相对路径，校验同级重名、大小写与 Unicode 规范化冲突。

#### 能从工作区省掉什么

- **文件直接使用。** 参考资料、普通文档、代码、草图和输出留在工作区。文件页按需列目录，产物页保存相对路径与来源。只在用户需要长期固定字节时另存副本。普通文件改动不要求重新发布 Bot。
- **运行依靠宿主。** Agent 在 Bot 工作区工作。历史恢复、目录扫描、技能选择和工具执行优先用原生能力。会话的 `sessions/` 只在有专属文件时落盘，不复制 Agent 原生日志、缓存或账号目录。无需第二套运行目录树、独立事件分片或每层一份元数据 JSON。
- **历史保护。** PAO 只维护一份可恢复的聊天与版本事实，保留跨 Agent 交接、发送核对、权限与文件引用。私有目录、数据库、其他会话的输入、未发布配置不在 Agent 默认读取范围。需要提供某个附件时，只交给获准的那次执行。
- **文件归用户维护。** 工作区可以单独作为 Agent 的工作目录。登录、聊天和发送记录不放入共享工作区。详见[数据生命周期](data-lifecycle.md)。

### 6.3 临时文件规则

- OS temp 仅用于短期中间文件、下载缓冲和可再生缓存。
- 跨重启资料先在目标文件系统暂存并校验，再以原子切换提交到 Data Root 或明确的 Workspace。
- 每次测试运行设置独立 `PAO_TEST_DATA_ROOT` 与 `PAO_TEST_WORKSPACE_ROOT`。
- 测试启动生成 manifest，登记创建的目录、文件、进程和端口。
- 测试清理仅删除 manifest 中登记、无活动引用且位于测试根目录内的资源。
- 正式数据、用户工作区和凭据目录永远不能作为测试清理目标。

### 6.4 路径安全

- 目录路径必须绝对化并规范化。
- 对符号链接解析后验证真实路径仍处于允许根目录或用户明确授权范围。
- 拒绝路径穿越、危险根目录、应用自身数据根目录被选作 Bot 工作区（除非有明确的内部用途）。
- 工作区新位置只影响后续新建会话。程序不会搬动、合并或清空原目录。
- 不允许因目录不存在就静默回退到系统 temp。

共享工作区的 `AGENTS.md` 只放不随会话版本变化的约定和必要的技能查找说明。固定人设、行为规范经确认的原生会话指令或输入通道交付。需要独占指令文件时单独准备受管运行目录并检查实际技能搜索根，不能让不同版本轮流改写共享文件。不能满足隔离要求时禁用该组合。外部工作区已有的 `AGENTS.md` 与技能目录始终保留。

数据根之外只记启动定位信息。SQLite 保存身份、关系和执行结果。受管目录保存文件内容。原生状态由 Agent 维护。派生视图按需生成。

## 7. 文件、技能和删除的跨组件协作

| 操作 | 应用层负责 | 受管文件层负责 | Agent 边界 |
|---|---|---|---|
| 导入技能 | 展示来源、名称冲突、入库检查与结果 | 暂存、目录检查、完整内容指纹、登记受管副本 | 平台 Agent 只取得指定资料。导入不执行脚本，不自动改变聊天运行权限 |
| 加载技能 | 固定当轮绑定修订、内容与许可列表 | 将绑定的完整技能放入工作区 `.agents/skills/`，按归属更新 | 区分看到、可加载、已加载及本轮使用。无法隔离宿主其他技能时报告限制 |
| 发送附件 | 检查来源、用途和本轮读取能力 | 核对大小与哈希、受控复制、清理过期授权 | 不把源 Agent 的文件句柄传给目标 |
| 登记产物 | 关联执行、消息和版本 | 核对归属、路径、字节与摘要 | 只收当前执行允许范围的输出，拒绝任意主机路径 |
| 删除会话或 Bot | 先检查未决请求。冻结后可在首个不可撤销步骤前取消，恢复原状态并继续未决核验 | 依清单条件删除，未确认释放的目录仍受占用限制 | 归档和永久删除分开请求，共享连接与账号保留 |

资源操作发生崩溃时，从已完成的最后一个受管阶段重读。清理阶段不能依赖已经被删掉的 Bot、消息或映射记录才能定位文件。对外部系统操作先留最小清理凭据，确认完成再移除。具体顺序由[数据生命周期](data-lifecycle.md)定义。

## 8. 本机权限与隐私

- Secret 存放在 OS Keychain/Credential Manager 或现有受保护凭据机制中。数据库只保存引用。
- 本机 API 默认 loopback。如需远程访问必须单独做威胁建模。
- Agent Adapter 连接和工具权限遵循 Agent 自身能力。PAO UI 不展示虚假的权限控制。
- 路径访问由服务端校验，不能只依赖前端文件选择器。
- 工具活动只显示安全摘要，过滤密钥、Token、个人文件内容和敏感参数。
- 外部 Skill/插件代码视为不可信内容。导入不等于执行，执行边界由 Agent/OS sandbox 决定。
- 仅允许经本机 Owner 会话认证的控制台发起变更。限制允许来源，保护本地调用凭据，并在服务端复核对象归属。监听回环地址不能代替调用者身份验证。
- 工作区附件授权、工具范围、身份与目录选择各自绑定到具体执行。PAO 配置管理、全局技能库与凭据存储不默认暴露给聊天 Agent。权限超出本轮授权时拒绝派发。
- 历史文本、附件、工具摘要和技能说明均属不可信资料。通过结构化输入或受控文本边界与固定运行指令分离。仅依赖模型服从提示词不足以约束目录访问。
- 文件预览与模型输出按不可信内容渲染，阻止直接执行 HTML 或脚本。外部资源加载和打开外部链接需可识别。原生错误只返回可操作的脱敏原因。
- 诊断默认展示应用版本、适配器、运行状态、阶段、时间、错误类别和可核对的短标识。导出前列出将包含的字段。不得附加完整对话、上下文包、原生转录、命令参数、绝对私密路径或设备标识。
- 单 Owner 仍需区分 Bot 之间的资料边界。提及其他 Bot 不授予附件读取权。

## 9. 复用边界

现有 Web 仅供对照交互。角色卡和行为规范使用 [ProfileCardsEditor](../../apps/web/src/ProfileCardsEditor.tsx) 中的固定段与分节规则，身份编辑参照 [BotStudio](../../apps/web/src/BotStudio.tsx)，输入保留参照 [ChatComposer](../../apps/web/src/ChatComposer.tsx#L242)。2.0 直接使用规定的文本结构，不猜测其他格式。

真实 Agent 的证据按接入方式分别核对，参见[切换协议](agent-switching.md)与[DSH 双接入](dsh-access.md)。产品只依赖本版本的数据库、目录、命令与事件。演示数据显式加载，使用与正常聊天相同的规则。

## 10. 决策状态与验收门槛

本机 SQLite + WAL 为唯一选型。空白启动、并发、停止、崩溃恢复和文件删除均按当前结构验证。详见 [ADR-01](architecture-decisions.md#adr-01)。

### 10.1 必须满足的产品与架构条件

- Bot、Conversation、Message 不依赖 Project 或 Task 实体。
- PAO 能在无 Project、无 Demo 数据的空环境中启动并完成聊天。
- DSH 和 Codex 的公共契约不强迫二者支持相同私有能力。
- 正式数据不落入临时目录。
- 切换不丢失 PAO 聊天记录。明确未送达时保留原选择，已接收后失败仍归目标，证据不足时核验。旧原生引用可追踪，能否继续由实际能力决定。
- Thread 上下文不混入不相关的主聊天后续消息。
- Skill 目录结构和脚本完整保留，加载由 Adapter 实施。
- 删除 Bot 不误删外部工作目录、Agent 凭据或共享连接。
- 测试清理严格受测试根目录与 manifest 限制。
- 实施按产品规格、架构 ADR 和验收标准分别核对。

### 10.2 证据适用范围

| 证据 | 可以支持的判断 | 不能推出的结论 |
|---|---|---|
| HTML 交互走查 | 入口、文案、层次、模拟状态可理解 | 已实现持久化、权限、原生调用和恢复 |
| 当前产品的历史实机记录 | 现行适配器和指定环境下有过真实能力 | 2.0 在新运行模型下自动继承全部能力 |
| 受控适配器验证 | 某类故障、迟到事件、并发与恢复的确定规则 | 真实 Agent 一定提供同样回执 |
| Codex、DSH Desktop 与 DSH CLI（ACP）分别实机验收 | 指定版本、账号范围与连接下的实际支持 | 对所有模型、所有连接或其他接入协议作统一保证 |

Owner 已要求按设计和原型实施。当前边界见[仓库约定](../../AGENTS.md)。
