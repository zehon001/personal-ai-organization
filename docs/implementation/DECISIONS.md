# 实施决策

**Foundation Cleanup 1.0 · 必需上下文** Local Text 系统消息和 DSH 指令文件共用生效角色卡与行为规范。补充指令按展开后的完整正文去重，DSH 已固化的历史指令按原文恢复。`context_sections` 选择可选来源，执行所需的授权范围仍由服务端提供。[最终复核](../../reports/foundation-cleanup/acceptance.md#最终复核--必需上下文)

**Foundation Cleanup 1.0 · C6** 旧 090/092 的原始数据和历史指令渲染封存在迁移路径。新上下文按完整正文去重，共享内容保留在行为规范下。后续能力使用项目 ACL、版本引用和 Session 快照。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C5** 主线与 Thread 共享消息行、分页与 Composer。成员展示和 Profile 模型选择跨页复用，保留独立的文件回执、Artifact 和迁移界面。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C4** 路由保留幂等和授权入口。Worker 复用当前/固定 Profile 读取。不同版本须分别核验。原生对账后重新查询开放 Session 有独立职责。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C3** Binding 与物理根定位归 workspace_domain。Task 规划只传递同一事务中已固定的版本和 Binding，执行目录统一由 Workspace 服务验证与分配。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C2** DEMO 只读历史演示记录。主线最近活动只取主线消息，Thread 活动由根消息摘要承载，两处均使用持久化数据。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C1** 正式输入只接受卡片和共享规范。历史版本用原 ID 的只读投影，存在重复正文的旧指令按原文固化，Session 仍按固定 SHA 恢复。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C0** 采用逐版本的只读投影保存历史版本 ID 与不可变原文。以转换前的有效配置、指令及业务数据指纹核验迁移。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**D39 · 稳定性收尾的异步身份与历史归属** 聊天重试前先持久标记待确认，执行期间 UI 与处理函数均不能解除原请求；附件恢复按仍存在的 ID 合并，尊重用户删除。文件草稿换代先核验界面存活与代次，再直接保存完整新记录，成功后删除旧记录。文件操作按代次独立保存，历史记录经当前 ACL 查询原数据库回执，不跨代次重放。文件版本核验依据迁移与回滚时间线定位原代次根，同时检查迁移复制的祖先回执。Future 保存原调用与 attempt，异常执行单独对账；未知结果持久标记并持续只读查询，数据库异常时保留恢复责任，不影响其他 Future。sandbox 以原请求与派发标记核验，未知时释放 running 配额并保留 `outcome_uncertain`。领取跳过等待权限同步的 Session，同步优先有排队工作的 Session；Thread 创建事件按根 sequence 刷新已加载记录。[收尾验收](../../reports/bot-chat-stability/acceptance.md#稳定性收尾审查基线-12b7cd2)

**D38 · 聊天与文件草稿、原请求恢复及连续使用** 本浏览器草稿元数据按会话/分支或 Bot/范围/Session/代次/路径隔离，Blob 使用 IndexedDB，不把图片 Base64 写入 sessionStorage。已提交请求与后续草稿分离，原 UUID、完整 body、文件操作键和 stage 保留到确认；异步回执只清理匹配修订。Thread 重置只针对指定 Bot/原 Session，采用当前发布版本；unknown_outcome 先核验原请求，不能重置绕过。上下文分界取持久创建事件的 sequence 和 Profile 版本。暂停的 finish_running 仅允许持当前运行租约的固定策略轮次完成，当前 ACL 继续有效。Worker 使用可配置小执行池与交替领取，原 Session 独占、配额和 Task Worker 保留。历史/Workspace 附件通过新消息的来源引用重新校验、投影和授予局部读取；Workspace 固定代次/SHA，不改原消息，不追加长期资产。日常迁移核验分别检查封存源/回执与活跃树/版本历史。主线与 Thread 首次读取最近页，旧引用按需补页，滚动按可见消息锚点保位。[本轮验收](../../reports/bot-chat-stability/acceptance.md)

**D37 · 日常成员候选由服务端过滤** `GET /bots` 默认排除 archived，历史身份解析显式使用 `include_archived=true` 或按 ID 查询；项目候选 `sharing/membership-options` 同样排除 archived，同时保持 Owner/Project ACL。此决策更新 D36 中完整名单的默认读取约定，不删除旧数据或授权历史。Assets、成长和自动化复用公共读取 Hook，在路径/修订变化及窗口恢复焦点或可见时重读；失效的已选成员不能作为新操作目标。自动化目标和成员预算从实际可选 Bot 推导，不继续显示已归档角色的固定标签。[回归与实测](../../reports/bot-directory/acceptance.md)

**D36 · 归档成员退出日常目录** Owner 清理额外 Bot 时使用既有生命周期归档，不绕过不可变历史约束做物理清空。聊天成员、最近会话、组织目录、总览和复制来源过滤 archived，默认聊天优先选择未归档成员；完整注册表用于解析历史作者和直达详情，既有 API 契约保持不变。本次开发库保留四名指定成员，其余 23 名归档，备份与核对见 [清理记录](../../reports/bot-cleanup/acceptance.md)。

**D35 · Bot 编辑保留当前页面** 按本轮界面需求，聊天和成员详情中的编辑、Profile 与版本历史在大模态弹窗复用 Studio，更新 Phase 1 §8 原全屏编辑入口约定。发布成功只登记刷新需求，关闭编辑弹窗时重读底页数据；嵌套发布/沙盒/权限弹窗关闭不关闭编辑器。原生 dialog 负责模态与焦点隔离，未保存修改仍需确认，执行中的保存或发布阻止关闭。新建、复制向导与既有 Studio 直达路由保持兼容；API、Profile 固定版本及权限契约不变。[验收](../../reports/chat-layout/acceptance.md)

**D34 · 聊天附件走原生文件句柄** 消息数据库仍是事实源，Composer 发送接口与历史下载保持原契约。仅投影当前消息的文件到所属 Session 的只读临时 input；原生 file receipt 随消息传递，附件正文、内部 JSON 清单和工具说明均不拼入 DSH 用户消息。原生句柄只能通过对应 Agent 的专用读取工具解析为本轮已核验的输入副本，不能变成任意路径读取。确认终态撤销授权并清理 PAO 副本，未知结果留待对账；DSH 自有附件存储由 DSH 管理。保持全局工具关闭，原生权限、角色卡与长期 Workspace 导入边界不变。Owner 在本次聊天已授权修改配套桥接。[接口核对](../../reports/chat-attachments/native-file-investigation.md)

**D33 · 组织会话与默认聊天** Bot 身份和工作区归组织所有。Conversation 的 `scope` 由 `project_id` 派生，组织范围以 `NULL` 存储。项目会话校验 Owner 授权、Bot Membership 和 Profile。全局聊天使用 Bot 私有目录，报表、排查、QA 查询及任务引用保留项目边界。Profile 首次发布并激活时按 Owner 与 Bot 唯一约束创建默认会话，提交后尝试建立原生 Session。运行器暂不可用时可在同一 Conversation 重试。

**D34 · 原生会话对账与补建** 桌面原生投影核对 cwd、Agent 预设和权限，桌面归档登记提供归档证据。已确认归档或缺失时关闭旧映射并保存事件，下一条消息或显式重试创建独立原生 Session 及执行目录。自动补建继续使用本次调用的固定 Profile，采用当前发布的权限。已派发且无法确认终态的调用保持 `unknown_outcome`，按原 request ID 对账。未派发的排队调用可安全换绑。[阶段报告](../../reports/milestone-BWC-8.md)

**D32 · DSH 的长期角色指令只来自 AGENTS.md** 参考 Blueprint Studio `2d1b4c8` 在实际执行工作目录写入指令文件的方式。PAO 在发布时按 Profile Version 生成不可变 Markdown，Session 按固定版本复制到自己的 cwd，现有 `runtime_config` 保存 SHA-256。兼容读取 V1/V2，不重写历史版本。旧 Session 缺文件时只补写自身固定版本；已有文件缺失、被改动或封存目录不可写则要求显式重置，不静默换角色。`pao-chat` 挂载 DSH 原生 `agent-instructions`，只发现实际 cwd 的 `AGENTS.md`，不依赖父目录搜索；原生组件维护并去重基线。原生 Session 管理连续历史，PAO 每轮只发送当前消息与必要的项目、授权引用和显式引用；Thread 仅首轮自动带根消息，此处替代 D31 的 DSH 历史补入方式。AGENTS.md 只提供工作指令，不授予权限；DSH 使用实际授权工具，Local Text 保持无工具限制，固定服务沿用业务逻辑。工具白名单与三种权限配置不变。桥接依赖、实际两轮与兼容边界见 [专项验收](../../reports/dsh-agents-md/acceptance.md)。

**D31 · Chat Thread 对话分支** 保留迁移 080 的分支表和引用字段。`thread_id` 决定时间线，`reply_to_message_id` 表达显式消息引用。`scope=main` 与分支分页分别读取，组合视图继续兼容旧客户端。根消息摘要从已持久化的分支回复计算。DSH 按分支与接收 Bot 固定 Session、工作目录及 Profile，既有 Bot 工作区的单轮归档与复用偏好继续适用于主会话。Thread 延续原生轮次，按预算补入同分支尚未由该 Session 处理的历史。链接、面板开关和刷新只读，失败重试复用原消息，结果待核验时保留原 Session 并禁止重放。[专项验收](../../reports/phase-1-bot-chat/thread-acceptance.md)

**D30 · Bot Studio 资料入口** 显示名和头像从页头写入 Profile 草稿，发布后用于已发布 Bot。简介和标签以生效角色卡的开场与标签为源，兼容字段从卡片投影。稳定标识在创建或复制 Bot 时设置，各张角色卡自动显示同一个禁用值。头像引用随 Profile Version 固定，图片按 Bot 隔离存储于本地。[验收记录](../../reports/bot-profile/acceptance.md#bot-资料入口)

**D29 · Bot Profile 的角色卡与行为规范** `role_card` 保存卡片列表与生效卡 ID，`behavior_norms` 保存共享规范。开场、前言与有序的小节正文使用自由文本，常用标题是添加模板。V1 和原 V2 内容在读取时投影到新结构，已有版本的存储原文保留。草稿保存卡片和生效标记，发布追加版本，新会话读取当版的生效卡和规范，已有会话继续使用固定版本。润色使用独立只读 DSH 会话生成候选，采用后才修改编辑器正文。[验收记录](../../reports/bot-profile/acceptance.md)

**D28 · 开放 Chat 权限实时同步** 已发布的 Bot 权限应用到开放、仍授权且具备可核验原生登记的 Chat，正在执行的 PAO 轮次结束后同步。同步调用现有 `session/permission`，先持久化同步目标，回读原生投影后登记生效权限和事件，并更新未派发的调用。创建快照、原生 ID 和工作目录保留。完全访问须由 Owner 在现代发布或回滚中明确确认后才向现有会话应用。R0 Task 保留独立快照，迁移封存目录仍受操作系统写权限保护。此决策更新 D27 对已建立 Chat 的权限应用方式。[实测](../../reports/milestone-DSH-permissions.md#已有会话原地同步)

**D27 · DSH 原生权限** `BotProfile.model.dsh_permission` 保存已发布的 Bot 默认模式，并随模型进入版本化运行绑定。缺省及历史空值为 `read-only`。启用 `danger-full-access` 复用当前本机 Owner 入口，保存启用草稿及发布或回滚启用分别要求确认，草稿试运行按次确认。新 Chat 把自己的执行目录登记为 DSH 工作区，当前 R0 Task 在独立 Run 目录固定只读模式。Session 恢复仅核对目录和原生权限投影，发生漂移须显式重置。此决策替代 D18、D20 和 D24 中对所有新 Session 固定只读的约定。工具白名单、项目 ACL 和 Artifact 权限继续按各自原有策略处理。[定向验收](../../reports/milestone-DSH-permissions.md)

**BWC-7.6** D26 新根绑定目录归属，旧根按原权限清单可逆封存。备份同时锁定组织写入和各 Binding，保存独立 SHA-256 清单并校验恢复后的纳秒修改时间。 [验收记录](../../reports/milestone-BWC-7.6.md)

**BWC-7.5** D25 只有 Gateway 成功提交的输出可 promotion。新文件默认 Bot 私有，项目可见集合只收录 Owner 显式共享的产物。 [验收记录](../../reports/milestone-BWC-7.5.md)

**BWC-7.4** D24 发起 Session 与发送旧队列前均检查 read-only。Owner 与组织 Worker 通过 Gateway 提交文件，DSH 使用空工具集。 [验收记录](../../reports/milestone-BWC-7.4.md)

**BWC-7.3** D23 Owner 文件操作使用项目和可选 Session 范围、短期暂存、哈希校验及追加审计。按目录描述符操作，在 macOS 使用排他原子发布。 [验收记录](../../reports/milestone-BWC-7.3.md)

**BWC-7.2** D22 迁移使用独立目标、内容验证和单事务指针切换。旧根在 PAO 内只读，保留历史 DSH cwd。7.6 的 D26 在核验原权限后补上可逆的文件系统只读封存。 [验收记录](../../reports/milestone-BWC-7.2.md)

**BWC-7.1** D21 085 作为偏好和旧路径证据，086 为唯一根。重置递增偏好代次，保留文件和已有 Session 快照。 [验收记录](../../reports/milestone-BWC-7.1.md)

**BWC-7.0** D20 当前安装的受限桥拒绝按 Session 注册与撤销文件 provider。采用 Owner Gateway 路径，原生预设保持只读空工具集。 [验收记录](../../reports/milestone-BWC-7.0.md)

- D19（BWC-3）内置 Dolphin 报表 Bot 使用混合策略。「最近报表」「最新报表」交给项目报表服务，普通提问交给桌面 DSH。每条回复按实际调用显示来源。迁移 092 只自动升级已启用原生聊天且仅使用过固定服务的开放旧版会话。显式重置上下文时重新校验项目授权，并采用当前发布的 Profile。 [报表聊天验收](../../reports/milestone-BWC-3.md)

**BWC-6 桌面测试清理。** 会话归档与工作区登记分开处理。真实联调使用临时目录与独立组织数据。测试进程用桌面管理接口移除本轮新登记且属于测试目录的条目，产品 Runtime 仍使用 PAO 专用 socket。[联合验收](../../reports/milestone-BWC-6.md)

**BWC-6 · 迁移与联合回归。** 旧会话显式重置后才创建原生绑定。恢复已派发的调用时只核对原请求 ID，无法确认终态则保存 unknown_outcome。独立 CLI 单列。 [验收记录](../../reports/milestone-BWC-6.md)

**BWC-5 · Bot 管理与聊天控制台。** 组织目录只展示逻辑名称。来源标签区分 DSH Agent、Local Text、Deterministic Service 和 DEMO；实时进度取自已提交的原生事件。 [验收记录](../../reports/milestone-BWC-5.md)

**BWC-4 · 独立 Task Agent Session。** 既有 DEMO 和固定只读任务保持原契约。新任务绑定实际模型、权限、工作区、知识和 Skill 版本，单次派发，停机后按原生请求对账。 [验收记录](../../reports/milestone-BWC-4.md)

**BWC-3 · 真实多轮聊天。** 同一会话保留固定模型及原生上下文。重置显式归档并更换原生 ID，历史消息仍存。Worker 重启仅对账已派发请求，未知结果阻止重放。原生事件和最终文本分开持久化。 [验收记录](../../reports/milestone-BWC-3.md)

**BWC-2 · 桌面 Adapter 与 Session Registry。** 采用 pao-chat、read-only、空工具集，固定具体模型及推理强度。桌面只提供轮次事件和最终文本，不合成 token 流。恢复按原 requestId 查找已确认的结束记录，未知结果禁止自动重发。 [验收记录](../../reports/milestone-BWC-2.md)

**BWC-1 · 四名成员的持久工作区。** 组织根目录由 PAO_WORKSPACE_ROOT 指定，085 的 Studio 文件配置和已有文件保留。归档逻辑只读，保留产物和历史；不提供递归删除入口。Profile 副本按版本和 SHA-256 验证。 [验收记录](../../reports/milestone-BWC-1.md)

- D16（BWC-0）本地 `296fa1c` 和远端 `88aebf9` 在 `be1b7f0` 合并。保留已有桌面桥接、Studio、消息与 Invocation、业务服务和 Task Run。桌面模型目录、原生 RPC 以及历史本机 Qwen 验收只证明各自链路。Headless 的首次调用从其 `session` 事件取得 ID，接续使用相同物理 cwd 与 `--session-id`。组织侧成功还须校验同一 ID、结构化完成原因、退出码与真实回复。运行证据见 [DSH Headless Spike](../discovery/dsh-headless-spike.md)。
- D17（BWC-0）Headless 采用独立数据目录、服务端固定的组件允许列表、只读 preset、审批策略 never 和零模型工具。桌面登录与 Headless 官方 API 路由的认证边界分别处理。缺少模型身份时记录不可用。原生 resume 失败时保留旧记录并显式建立新 Session，以授权 Context Snapshot 恢复。SIGTERM 可退出 0 且没有 final，监督者须联合取消意图、结构化终态和进程组退出证据作判断。后续 Worker 对已派发且无法确认结果的执行使用 `unknown_outcome`。

- D01 采用 React、TypeScript、Vite、FastAPI、psycopg、PostgreSQL 与独立 Worker。开发库使用项目私有目录的 Unix socket，可复用外部 PostgreSQL DSN。组织事实及版本不依赖 DSH 插件存储。
- D02 桌面以单 Owner 环回服务开发，演示和服务模式显式切换。外部监听部署需要单独鉴权、TLS、隔离与备份验收。
- D03 报表先支持已核实格式的本地历史产物，读取白名单字段，重复归档用内容摘要去重。旧结果缺少 appname 不能严格证明范围，跳过并记录。真实采集单独验证。
- D04 采用基线中更严格的业务语义。版本、事件和字段差异见 CONTRACTS.md。原始文档中的“M0 后停下”等执行节奏以本次目标文件为准。
- D05 基础设施采用本机环回 API 8875 和前端 5173。默认端口 8787 被用户既有程序占用。Worker 与 API 共享 PostgreSQL，模型服务只使用私有 Unix socket。
- D06 自由文本对话选择可选的 Qwen2.5-0.5B-Instruct、固定量化文件和 llama.cpp。用于检验真实本地推理、流式事件、取消与恢复；模型不能使用文件、Shell、外部 URL 或业务工具。受验证的知识和统计由独立服务产生。源为 https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/9217f5db79a29953eb74d5343926648285ec7e67 。固定权重不纳入 Git。

- D07 Bot & Chat Phase 1 的契约差异、旧版本读取、图片存储和本机 Provider 见 [Phase 1 技术决策](../phase-1-bot-chat/DECISIONS.md)。
- D08 Studio 两层标签用于在原 15 个分区间定位，职责、人设和上下文的整段编辑映射到原有结构化字段。整段格式错误时暂停保存与切换，修正或在模式切换时确认丢弃。
- D09 使用私有 DSH Web 的原生 Workspace 和 Session RPC。Blueprint Studio 的编排示例可创建会话，其接口未在创建时应用预设权限。PAO 在组织 ACL 后创建以项目隔离的工作区，通过专用 Agent 预设和原生投影读回只读权限与工作目录。授权在队列执行和完成时重新检查，DSH 生成接入既有消息状态和 SSE。
- D10 DSHAgent 模型目录、启用状态和默认选择在插件页管理，建聊时固定模型选择并沿用发布的 Profile。PAO 的业务服务按原回复策略执行。DSH 延续自身会话历史，PAO 负责本轮指令与引用的预算，在关闭历史、显式提及及 Thread 等范围生成独立 DSH 会话。DSH 支持文字推理，图片由 PAO 保存和展示。
- D11 支持公开 GitHub 仓库或 DSH format 1 索引。保存来源只读取清单，安装固定名称、版本和提交，使用 DSH 原生管理器。安装默认停用，启用和卸载由所有者确认。
- D12 全站采用一套深色语义变量，DEMO 和本地共享。三个一级类别各自拥有二级分区并记住当前访问的分区。正文和列表在同一张卡内直接编辑，空的可选节通过添加按钮打开。
- D13 DSHAgent Provider 由 PAO 私有 DSH 的可路由模型目录提供。Bot 可选择跟随 DSH 默认或保留具体模型引用。迁移 083 注册原生 Runtime。沙盒快照保存实际 DSH 模型，发布后的会话创建时固定该选择并核对项目与只读权限。`pao-local` 是开发联调 Provider，使用 `PAO_DSH_LOCAL_MODEL=1` 显式启动。DeepSeek 账号和 API Key 由私有 DSH 自己管理。
- D14 迁移 084 将当前模型配置切换到桌面 DSH 默认，历史 Profile、消息和附件可继续查看。PAO 通过本机用户专用 Unix socket 访问同一个桌面 DSH 的真实目录、项目工作区及只读会话。模型管理在桌面 DSH 中完成。项目报表和其他确定性业务回复使用各自的业务服务。
- D15 Bot Studio 保留「跟随 DSH 默认」并允许从实时目录选择具体模型。已发布 Profile 和沙盒使用所选模型，具体型号只写入目标会话。现有 `dsh-agent-bridge` 提供私有 Unix socket，源码在 [dsh-plugins](https://github.com/zehon001/dsh-plugins)。

- D18 由 Owner 确认使用 Blueprint 桌面原生路径完成 BWC-1 至 BWC-6，保留独立 CLI 的验证结果。PAO 通过专用 socket 使用 pao-chat 预设和只读权限。Blueprint 的归档台账在 PAO 归入 PostgreSQL。归档旧 ID 仍可能出现在原生目录，后继会话分配新 ID。
