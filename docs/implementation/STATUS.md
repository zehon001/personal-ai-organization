# 实施状态

**仓库整理 · Dolphin 业务已退役。** 基线 112 从空库启动，正式目录只登记通用项目问答、文档摘录和项目进度。111 快照可离线转换。22 份真实历史报表在独立副本逐条核对，合成案例通过关联审批和证据复验。见 [整理验收](../../reports/repository-cleanup.md)。

**仓库整理 · 现行开发基线。** 普通测试从 112 生成合成组织。现行备份回读原代次 Artifact 与引用头像，101、107、110 快照从固定提交离线转换至 112。 [恢复手册](../recovery.md)

**A6 · 真实双 Agent 联合验收完成。** Codex 接入后，真实 DSH 和 Codex 用同一 Core 完成 Chat、Thread、Task 和 Artifact。Chrome 验证同一 Bot 换绑、固定 Profile、组织资产和原运行记录，定向核验 Worker 重启续接、原轮次中断及结果待核验。当前开发基线为 111。 [A6 阶段报告](../../reports/agent-agnostic/A6-acceptance.md)

**A6 合并前复验。** 真实 Codex 在回包丢失和本地映射写入前退出两个窗口均找回原轮次并续聊。跨页歧义保持待核验。通用投递按固定 Session 写入模型标签。 [原轮次与模型证据](../../reports/agent-agnostic/A6-acceptance.md#合并前原轮次与模型复验)

**A6 长 Thread 分页收尾。** 缺少 Turn ID 时沿原 Thread 游标读到末页后核验唯一归属。201 轮合成历史覆盖唯一匹配、末页重复匹配和循环游标。DSH 测试使用独立的原生登记夹具及当前 Adapter 路由。 [分页与 DSH 回归](../../reports/agent-agnostic/A6-acceptance.md#长-thread-分页收尾)

**A5 · 空白组织、演示包和离线导入验收完成。** 基线 111、独立 Project ACL、本机实例登记、演示包生命周期均完成。101、107、110 快照通过 98 张表和 300 个 Workspace 条目指纹核对。原开发源库与 Workspace 保留。 [A5 阶段报告](../../reports/agent-agnostic/A5-acceptance.md) · [A4 成员与能力报告](../../reports/agent-agnostic/A4-acceptance.md) · [A3 双版本报告](../../reports/agent-agnostic/A3-acceptance.md)

**A5 合并前复验。** 基线 111 备份恢复到独立库。移走源工作区和头像目录后，正式 API 回读了两个原代次的产物及三个 Profile 头像，并重新发布现行 Profile。 [跨机器恢复用例](../../reports/agent-agnostic/A5-acceptance.md#合并前跨机器恢复复验)

**A4 合并前复验。** 同一请求的文档 A 与 B 通过正式 API 和 Worker 核验审批范围。任意命名的 hybrid 成员按普通聊天和显式问答使用各自路径。真实 Chrome 验证总览与决策前审批卡。 [任务审批及成员证据](../../reports/agent-agnostic/A4-acceptance.md#合并前任务审批与普通成员复验)

**A2.6 · 联合验收完成。** 13 项均通过。真实 DSH 和受控逐轮经同一 Chat、Task、执行服务和 Worker 验证。118 项后端定向用例、237 个契约子检查、4 项真实 DSH 专项及 5 项 Chrome 实操通过。开发数据隔离副本升至 107，原开发主库读回 101，历史待核验调用保留原身份。在 A2 验收出口停留，分支待 Owner 合并决策。 [联合验收与证据](../../reports/agent-agnostic/A2.6-acceptance.md)

**A2.6 · 最终收尾完成。** 正式 Agent Runtime Task 仅执行 R0 只读任务。已绑定审批的 R0 须满足审批及执行窗口，已获批的 R1 及以上任务在创建 Run 前阻塞。4 项 Task Worker 定向用例通过。 [收尾核验](../../reports/agent-agnostic/A2.6-acceptance.md#task-风险与审批收尾)

**A2.5 · 统一运行事件已通过定向验收。** 迁移 107 固定事件归属及去重身份。Chat、Thread 和 Task 通过现有 Outbox、SSE 和当前 ACL 读取事件。52 项后端用例、237 个契约子检查及两种模式的 Chrome 验证通过。真实 DSH 附件工具通过事件归一核验。下一阶段完成 13 项联合验收。 [验收与实拍](../../reports/agent-agnostic/A2.5-acceptance.md)

**A2.4 · 正式 Task 已通过双模式验收。** 迁移 106 保存显式 Binding。审批、补充信息和工作区验证进入现有任务链路，结果恢复沿原 Run 和 Invocation。37 项后端用例、236 个契约子检查及真实 DSH、受控逐轮 Chrome 交付通过。下一阶段收敛统一事件和状态。 [验收与实拍](../../reports/agent-agnostic/A2.4-acceptance.md)

**A2.3 · 正式 Chat 已通过双模式验收。** 真实 DSH 经 Chrome 三轮、Worker 重启和普通刷新后持续复用原生会话，另通过 @Bot、独立 Thread 和原生文本附件。断开 DSH 的受控逐轮流程通过正式 API、Worker 和界面完成多轮及显式换绑。38 项定向用例通过。下一阶段补全 Task 显式 Binding、Gate 与产物恢复。 [验收与实拍](../../reports/agent-agnostic/A2.3-acceptance.md)

**A2.2 · Session Registry 已通过定向验收。** 显式换绑固定 Binding 和 Profile 版本，失败保留原代次。覆盖 Thread 分界、固定原生映射、Worker 续接、原生失效、未知结果与关闭。51 项用例和 236 个契约子检查通过。真实 DSH 已连接，多轮实测进入 A2.3。 [验收报告](../../reports/agent-agnostic/A2.2-acceptance.md)

**A2.1 · 统一执行核心与基础接入已交付。** 当前分支 `codex/a2-1-execution-service`，执行基线 `9bf1825`，收尾提交 `7bf997e`。迁移 105 让正式 Chat 和 Task 共用 PAO Invocation 账本及 Session Registry。开发库隔离副本已验证数据保全，原库仍为 101。受控原生和逐轮完成基础验收。 [验收报告](../../reports/agent-agnostic/A2.1-acceptance.md) · [架构整理](../../reports/agent-agnostic/A2.1-architecture-cleanup.md)

**A2.0 · 执行链路基线与详细规格主体已通过 Owner 审查。** 2026-12-04 开工时核对远端和本地 `main@1fcbbb16dad1a4ef3f2a4f9553cd6a770ea39742`，建立 `codex/a2-0-execution-baseline`。开发库 101 到隔离副本 104 的升级与重复启动已验证，原库仍为 101，有一条历史调用待核验。89 项定向用例和 202 个子检查通过。修正后的历史用例进入 A2.1 的 99→105 定向验证。 [详细规格与四张时序图](A2_AGENT_EXECUTION_INTEGRATION.md) · [验收报告](../../reports/agent-agnostic/A2.0-acceptance.md)

**A1.3 · Adapter 契约与逐轮执行已合入 main。** 合并提交 `1fcbbb1`。通用预检通过静态注册表委托 Adapter 准备。只在隔离测试注册的逐轮 Adapter 在 DSH Socket 缺席时完成两轮调用。63 项定向用例、真实 DSH 只读准备与 Chrome 界面验证通过。 [A1.3 验收、能力矩阵与实拍](../../reports/agent-agnostic/A1.3-acceptance.md)

**A1.2 · Runtime Binding 已合入 main。** 合并提交 `7220744`。迁移 104 保留 95 张既有表的数据，在隔离副本登记 3 条兼容 Binding 和首版，默认与备用由 Owner 选择。五个管理操作和只读授权预检通过 19 项定向用例及 Chrome 实操。正式 Chat、Task 与存量 Session 使用原派发及快照。 [A1.2 验收、迁移指纹与截图](../../reports/agent-agnostic/A1.2-acceptance.md)

**A1.1 · 已验收并合入 main。** 合并提交 `3c912b8`。迁移 103 用组合外键引用静态注册记录，隔离升级保留 94 张已有表的数据及 DSH 实例 UUID。目录独立展示权限配置能力和观测到的模式，只有 `read-only` 时仍显示支持配置。26 项定向用例、Chrome 操作和真实 Desktop 只读权限目录核对通过。 [A1.1 验收](../../reports/agent-agnostic/A1.1-acceptance.md) · [PR #3](https://github.com/zehon001/personal-ai-organization/pull/3)

**A0 · Owner 已审阅架构决策并批准 A1 开工。** 2026-12-04，审计基线为 `f87269d`。正式决策纳入可配置 Agent Binding、Profile 与原生配置分离、静态 Capability、空白安装及可选 Demo Pack。逐轮 Adapter 的隔离集成和端到端验收分别归 A1.3 与 A2，空白库验收归 A5，A6 接入 Codex。 [A0 阶段报告](../architecture/AGENT_AGNOSTIC_AUDIT.md) · [架构决策](DECISIONS.md#a0-架构决策) · [正式路线](PLAN.md#a1a6-正式实施路线) · [需求追踪](TRACEABILITY.md#a0-架构决策与验收追踪)

**Foundation Cleanup 1.0 · 必需上下文复核** 角色卡和行为规范固定加载。Studio 可将所有可选来源关闭并保存。后端定向 24 项、相关 Chrome 4 项通过。远端分支已回读确认，本次复核在同一分支本地提交。[最终复核](../../reports/foundation-cleanup/acceptance.md#最终复核--必需上下文)

**Foundation Cleanup 1.0 · C6** 开发库迁移 101，68 份版本、24 份草稿和 15 张业务表指纹核对通过。真实本地 API 浏览器 2 项通过，C6 后端两组 25 项和 20 项通过。[阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C5** 正式 Chat 页面、主线及分支消息、成员菜单各有入口。13 项浏览器定向、TypeScript 与 ESLint 通过。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C4** 会话授权、重置与 Diff 已回到服务层，同版本重复读取已清理。16 项定向测试和 192 个契约子检查通过。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C3** 根解析、旧目录与代次目标统一。Chat/Task 共用安全分配。25 项 Workspace、Artifact、权限及恢复用例通过。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C2** 正式 Chat 保留 API 路径，演示变为只读。14 项后端和 8 项 Chrome 通过。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C1** 100/101 已应用，68 个版本与 24 份草稿逐项核对通过。Profile 定向 26 项、契约 192 个子检查和 Chrome 3 项通过。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Foundation Cleanup 1.0 · C0** 已核对 68 个版本、24 份草稿、两条聊天路径及 Workspace/Session 调用。3 项基线测试通过。 [阶段验收](../../reports/foundation-cleanup/acceptance.md)

**Bot／聊天／Workspace 稳定性修复已合入 main。** `12b7cd2`、`d953e97`、`168c712` 已快进合并，功能树与已验收分支一致；功能分支的本地和远端清理随本次 main 交付完成。沿用各轮定向验证与已知限制。[Git 交付记录](../../reports/bot-chat-stability/acceptance.md#git-合并交付)

**局部前端收尾两项已完成。** 基线 `d953e97`，仅修改 Workspace 失败重试的 pending/身份保护与引用恢复的 ID 校验。5 项受控 Chrome、相关 ESLint、TypeScript 和生产构建通过；领取事务 COMMIT 确认丢失按要求列为已知限制，保留现有启动恢复途径，本轮不改调度。[改动、验证与后置事项](../../reports/bot-chat-stability/acceptance.md#局部前端收尾基线-d953e97)

**稳定性收尾 8 项已定向验收。** 审查基线 `12b7cd2`，三项 P1 优先完成；覆盖重试身份保护、异常 Future 原请求恢复、草稿换代防丢、跨代次只读回执、回滚目录归属、附件恢复删除竞态、权限等待调度和空 Thread 根消息刷新。22 项后端/契约定向检查与 12 项受控 Chrome 通过，静态检查和生产构建通过；本轮未运行真实 DSH 推理或全量回归。[逐项修复与证据](../../reports/bot-chat-stability/acceptance.md#稳定性收尾审查基线-12b7cd2)

**Bot／聊天／Workspace 三批稳定性修复已本地验收。** 12 项覆盖完整草稿、原请求与文件回执恢复、迁移核验、分支重置和持久分界、暂停策略、有界并发、附件复用、活动排序、滚动及历史分页。18 项后端定向集合、11 项受控 Chrome 和 1 项真实本地 API Chrome 通过；最小真实 DSH 3 轮验证双 Session 并行与附件重新授权。未运行全量回归，桥接仓库未改动，Git 交付分支为 `codex/bot-chat-workspace-stability`。详见 [实施清单、限制与截图](../../reports/bot-chat-stability/acceptance.md)。

**归档 Bot 在选择器中残留的问题已修复。** 上轮遗漏了私有记忆/知识进化的项目成员来源，以及成长和自动化入口。现在日常 Bot API 与项目成员候选在服务端排除 archived，历史读取显式请求完整名单。页面恢复可见或焦点时重读，失效选择切换到可用成员或空态。真实服务的记忆、知识和成长候选均为指定四名；35 项后端测试、225 个子检查、29 项浏览器回归及 5 项隔离环境定向用例通过。[根因、覆盖范围与实拍](../../reports/bot-directory/acceptance.md)

**本地日常成员名单已精简为四名。** 保留 Dolphin 错误报表、Dolphin 问题排查、Personal Assistant 与 SDK 客服 QA。23 名额外成员全部归档，其中 10 名原已归档、本次新增 13 名；聊天、组织目录、总览计数及复制来源不再展示归档成员。四名保留成员及关联历史的数据指纹、全库 Profile/会话/消息/任务数量不变。清理前备份通过 90 张表恢复核对，6 项浏览器用例、Lint 与构建通过。[清理记录与实拍](../../reports/bot-cleanup/acceptance.md)

**聊天界面改造已合入 main 并推送。** 功能提交 `abe1279`，合并提交 `fb64508`；临时分支 `codex/chat-layout-modal` 已删除。已读回远端 main 核对合并结果。[交付记录](../../reports/chat-layout/acceptance.md#git-交付)

**Bot 成员列表支持折叠。** 默认展开，点击标题或按 Enter/Space 可收起、展开，搜索自动打开成员列表。桌面和 390 px 窄屏已操作并截图；3 项定向浏览器用例、Lint 与构建通过。本轮未重跑后端及真实发布用例。[补充验收](../../reports/chat-layout/acceptance.md#bot-成员折叠补充验收)

**聊天布局与 Bot 编辑弹窗已本地验收。** 移除聊天页标题和说明，新建入口合并到搜索框右侧「+」。Bot 成员在前，最近会话在后且默认收起。聊天和成员详情中的编辑、查看与版本历史使用大弹窗；发布成功后关闭弹窗刷新数据，保留原会话、消息和输入。24 项浏览器回归、5 项隔离库定向验收、Lint 与生产构建通过。[验收与截图](../../reports/chat-layout/acceptance.md)

**原生文件附件已本地验收并合入 main。** 文件投影到所属 Session 的只读临时 input，通过 DSH 原生回执附带，再按需读取；用户正文不包含附件内容、内部 JSON 清单或工具说明。真实 DSH 使用两个原生文件路径调用专用读取工具，正确返回文件中的随机编号。确认终态清理 PAO 副本，保留历史附件；32 项 PAO、8 项桥接定向检查和 1 项浏览器用例通过。两仓库均已合并、推送至各自 `main`，功能分支已清理。[原生读取、合并记录与证据](../../reports/chat-attachments/native-file-acceptance.md)

**聊天附件随消息发送初版已验收。** 删除历史追加入口和 POST API；Composer 多选、预览、移除、失败保留和幂等重试保留。初版正文内联路径已由原生文件传递替代。初版 17 项后端和 7 项浏览器验收及前后截图作为历史基线保留。[初版报告](../../reports/chat-attachments/acceptance.md)

**BWC-8 已本地验收。** 无项目 Bot 首次发布后进入默认组织会话。桌面 DSH 手动归档后，PAO 保留草稿和聊天历史，在下一次发送时补建原生 Session。结果待核验的调用仍按原请求 ID 核对。迁移 098–099 已应用于私有开发库。34 项后端定向用例、192 个 OpenAPI 子检查和 3 项定向浏览器用例通过。[阶段报告与截图](../../reports/milestone-BWC-8.md)

**DSH Profile 指令文件** 发布时生成按版本保存的 Markdown `AGENTS.md`，创建 Chat、Thread 与 Task Session 时复制到实际 cwd，并保存 SHA-256。角色卡只取生效卡，V1/V2 兼容读取后统一渲染；旧会话保持原版本。每轮只发当前消息、当前项目及授权引用，连续历史交给 DSH。8 项定向测试及真实桌面 DSH 两轮通过，原生指令基线仅加载一次。PAO 实现与配套桌面桥接已合入并推送至各自 `main`。[样例、实际请求与验收](../../reports/dsh-agents-md/acceptance.md)

**Chat Thread 对话分支** 主消息新增讨论卡片，桌面右侧面板和手机独立页从 URL 恢复历史。隔离库验证并发建分支、作用域拒绝和失败重试。真实桌面 DSH 验证三轮接续，主会话及两个分支各有自己的 Session 和工作目录。[专项验收与截图](../../reports/phase-1-bot-chat/thread-acceptance.md)

**Bot Studio 资料入口** 点击页头头像选图，点名字旁的铅笔在原位改名。角色卡标签下方自动显示所属 Bot 的稳定标识，输入框禁用并屏蔽鼠标选取。简介和标签取自生效角色卡。[定向验收与实拍](../../reports/bot-profile/acceptance.md#bot-资料入口)

**Bot Profile 角色卡与行为规范** Studio「资料」采用 Blueprint 的左侧角色卡列表、右侧分节编辑器和规范页。小节可自定义标题、排序、删除和比较润色候选。发布追加 Profile Version，新会话读取当版生效角色卡和行为规范。[定向验收与截图](../../reports/bot-profile/acceptance.md)

**角色卡按钮对齐** 生效标记显示「正在用」，编辑栏使用 Blueprint 的「删除」弱化按钮。[实拍](../../reports/bot-profile/role-card-controls.png)

**DSH 已有 Chat 权限同步** 发布的模式实时同步到开放 Chat，PAO 执行中的轮次结束后同步。2026-11-29 已核对 Dolphin 报表原会话的 DSH 权限为工作区可写，目录及会话标识保持原值。[实测与限制](../../reports/milestone-DSH-permissions.md#已有会话原地同步)

**DSH 原生权限** Bot Studio 按成员配置三种权限，新 Chat 使用已发布的默认值，既有 Session 按原权限和目录恢复。R0 Task 使用独立的只读快照。完全访问须由本机 Owner 明确确认。隔离库已在真实桌面 DSH 验证只读和工作区可写的会话创建及恢复。[定向验收](../../reports/milestone-DSH-permissions.md)

**BWC-7 工作区界面** 项目和会话复用模型页的下拉组件。待迁移的 Bot 在概览和工作区偏好均可生成计划，文件页也能直接进入迁移流程。已在真实开发库为「复制Dolphin Bot」保存预览，5 个文件、0 项冲突，仍使用第 1 代绑定。[迁移入口与清单](../../reports/milestone-BWC-7.6.md#旧工作区迁移入口与清单) · [选择器](../../reports/milestone-BWC-7.6.md#工作区选择器样式修订)

**BWC-7.6** BWC-7 本地验收完成。四名 Bot 均使用第 2 代 Binding，5 个旧根只读封存，90 张表及 217 个文件系统条目已恢复。83 项后端测试、221 个子检查和 18 项浏览器用例通过。 [验收记录](../../reports/milestone-BWC-7.6.md)

**BWC-7.5** Task 和 Chat 文件产物统一登记，真实 DSH 与 Chrome 验证了提交来源、哈希、预览及刷新。 [验收记录](../../reports/milestone-BWC-7.5.md)

**BWC-7.4** 当前桌面传输标记 Agent 文件工具 unsupported，受限 socket 实测与权限页已验收。 [验收记录](../../reports/milestone-BWC-7.4.md)

**BWC-7.3** Owner 浏览、上传、版本化提交、下载、回收恢复和窄屏活动已通过真实 Chrome 操作。 [验收记录](../../reports/milestone-BWC-7.3.md)

**BWC-7.2** 四个试点已完成清单复制与切换，26 个文件核验成功，旧根与全部既有原生映射保留。 [验收记录](../../reports/milestone-BWC-7.2.md)

**BWC-7.1** 统一 Resolver、旧绑定只读和新 Chat epoch 隔离已通过 PostgreSQL 测试。 [验收记录](../../reports/milestone-BWC-7.1.md)

**BWC-7.0** 开发库四个 Binding、两套目录和 DSH 投影已盘点，68 项后端与 16 项浏览器基线通过。 [验收记录](../../reports/milestone-BWC-7.0.md)

**BWC-6 已验收 · 迁移与联合回归。** 四名试点成员工作区已就绪。迁移前后五张历史业务表原字段指纹相同。桌面 DSH 通过多轮、独立任务、取消和进程重启实测。开发库和含原生会话的验收库均完成备份恢复。桌面登记清理已复核。移除 114 个本轮测试工作区，完整重跑后额外登记为零。 [验收记录](../../reports/milestone-BWC-6.md)

**BWC-5 已验收 · Bot 管理与聊天控制台。** Studio 提供组织工作区、文件浏览、Agent 会话与版本化运行绑定。聊天显示运行来源、固定上下文、原生事件、停止/重置和关联任务。总览按服务端数据统计成员活动。 [验收记录](../../reports/milestone-BWC-5.md)

**BWC-4 已验收 · 独立 Task Agent Session。** 任务新增 dsh_agent 执行模式，复用 Request、Task Run、审批、Artifact、Evidence 与复盘。每个 Run 独享目录和原生会话，运行与轮询在 HTTP 事务外。 [验收记录](../../reports/milestone-BWC-4.md)

**BWC-3 已验收 · 真实多轮聊天。** 总助手、Dolphin 排查和报表 Bot 的普通对话使用桌面 DSH。报表 Bot 的「最近报表」「最新报表」查询当前项目，带编号的证据调查和 SDK 客服继续使用各自的业务服务。迁移 092 已升级开发库中一条仅收到过固定回复的开放报表会话，四条原消息的内容和来源核对一致。 [验收记录](../../reports/milestone-BWC-3.md)

**BWC-2 已验收 · 桌面 Adapter 与 Session Registry。** 迁移 087 保存版本化 Runtime Binding、主绑定、模型与权限快照、独占租约、调用摘要与顺序事件。仅 PAO 受限 socket 接收操作。 [验收记录](../../reports/milestone-BWC-2.md)

**BWC-1 已验收 · 四名成员的持久工作区。** 迁移 086 为四名试点成员绑定独立根目录。Worker 对账目录、所有者、权限、完整性、深度和配额。按 Conversation 或 Task Run 分配执行目录。 [验收记录](../../reports/milestone-BWC-1.md)

## BWC · 2026-11-29

**BWC-0 桌面原生路径已通过。** Owner 选择 Blueprint 的桌面 DSH 路径作为 BWC-1 至 BWC-6 的验收后端，CLI 单列。已同步到本地合并提交 `be1b7f0`。DSH `0.2.2-rc.5` 实测完成建 Session、跨进程接续、并发拒绝、模型配置、无工具请求和三种停止场景。独立 CLI 模型路径返回 `MISSING_CREDENTIAL`，独立 CLI 的成功推理待验。桌面 DeepSeek Flash 跨客户端回忆成功，归档后新 ID 独立。[阶段报告](../../reports/milestone-BWC-0.md) · [可复现实测](../discovery/dsh-headless-spike.md)

更新时间 2026-11-29 Asia/Shanghai。本地单 Owner 应用已升级到 Bot & Chat Phase 1。新阶段的单元状态、验证和已知能力边界见 [Phase 1 状态](../phase-1-bot-chat/STATUS.md) 与 [阶段验收](../../reports/phase-1-bot-chat/acceptance.md)。原 M0–M7 的交接记录如下。

## Bot Studio、插件与 DSH 会话

- 样式修订统一了本地和 DEMO 的近黑主题。资料、能力、管理各自显示 3、6、6 个二级分区。文字卡片使用带色条的编辑面，空的可选节可按需打开。
- 配色复核后，一级菜单和分节开关使用独立底面与 20% 蓝色叠层，选中蓝和分节色条按 Blueprint Studio 源码校准。已在 Chrome 核对取样与跨页渲染。见 [配色记录](../../reports/blueprint-style/acceptance.md#配色复核)。
- 控件复核后，Bot Studio 的普通、主操作和图标按钮及模型表单按 Blueprint Studio 的源码尺寸调整。原生系统下拉改为深色列表，支持键盘和窄屏操作。见 [控件与模型来源复核](../../reports/blueprint-style/acceptance.md#控件与模型来源复核)。
- 迁移 084 将活动 Bot 和草稿统一为桌面 DSH 默认模型，归档切换前的会话并保留历史记录。PAO 读取与 Blueprint Studio 同一桌面 DSH 的真实目录。旧的本机模型与私有 DSH 联调启动入口已删除。见 [统一桌面 DSH](../../reports/blueprint-style/acceptance.md#统一桌面-dsh)。
- 模型设置恢复桌面 DSH 下拉，默认和具体型号均可选。`dsh-agent-bridge` 接管 PAO 的模型目录和只读工作区接口，桌面 profile 已移除独立适配器。见 [模型下拉与现有桥接插件](../../reports/blueprint-style/acceptance.md#模型下拉与现有桥接插件)。
- 模型页使用桌面 DSH 的思考强度和权限预设。迁移 085 新增 Bot 工作区，提供系统目录选择、会话标题、复用、完成归档、构建和重置。见 [模型设置与工作区](../../reports/blueprint-style/acceptance.md#模型设置与工作区)。

首次交付记录如下。

- Studio 的 15 个分区改为两层标签呈现。职责、人设、上下文的文字卡片可切换分节和整段，并写入同一份 Profile 草稿。
- 本地导航增加插件页。DSHAgent 模型可配置，公开 GitHub 来源可读取、刷新和管理。DSH 列表已读回一次真实插件的安装和禁用状态，验收后卸载该测试插件。
- 原生会话适配器和迁移 082 已在私有开发服务运行。聊天默认选用已启用的 DSHAgent，创建时读取原生工作区和只读权限。全程使用本机 Qwen 生成；既有业务服务与 PAO 会话继续可用。详见 [补充验收](../../reports/dsh-agent-studio/acceptance.md)。

## 运行中

- 控制台 http://127.0.0.1:5173，首次使用本地服务，右上角可切换至独立 DEMO。API http://127.0.0.1:8875/docs，应用 Worker 和模型 Worker 已启动。使用 scripts/dev.sh 重新启动已实际验证。已有同一实例运行时脚本会提示端口占用。
- PostgreSQL 17 私有开发集群在 .local/postgres。源 DSN 通过 scripts/db.sh url 输出。DSH 对话 Worker 使用 `dsh-agent-bridge` 的 `.local/dsh-desktop.sock`。
- 本地数据库有四名初始成员、20 份历史聚合和 2 份真实采集聚合。浏览器联调留下带“联调/验收”字样的会话、任务和测试附件。DB、模型和备份均在 Git 外。

## 最近验收

M0.1–3、M1.1–3 及 M2–M7 已在 TRACEABILITY 标出的本地范围内实际运行。完整记录见 reports/acceptance.md，逐项结果在 reports/milestone-M0.md 至 milestone-M7.md。
联合回归 36 项测试和 135 个参数化子检查通过、无跳过。9 项 Playwright 全通过。真实本机模型另经 Chrome 验证生成与停止。类型检查、生产构建、Python/前端 lint 通过。备份恢复核对 62 张表。OpenAPI 快照 83 条路径、101 个操作与运行实例完全一致。

## 当前缺口与续做

1. **M3.2 / REQ-15** 正式 bizarch-issue-investigation 在上游注册表注明尚未上线。现有报表筛选、带行号的日志语义证据、调查记录及人工修复决策可用。正式版本可用后先锁定 commit，选择一个经过脱敏且已有确认结论的故障样例，比对调用链、平台/时间窗和 Evidence，再接入。
2. **M6.1 / REQ-17** 真实长期效果需要独立标注案例。为 SDK 客服添加带项目、版本、预期与来源的代表性案例，在固定版本下运行评估，再决定升级。
3. **REQ-14/16** 桌面 DSH 的重启恢复已通过 BWC-6。独立 CLI 成功推理、跨 Runtime 恢复、第三方脚本、高风险生产工具与远程身份服务尚未完成独立验收。通用任务的 DEMO 回执、真实本机文本回复、只读业务产物和开发沙盒发布演练分别标识。

恢复工作先读 AGENTS.md、PLAN.md 和本文件，核对 git status、API/Worker 健康与对应阶段测试。Phase 1 的实现和报告位于本地工作区。
