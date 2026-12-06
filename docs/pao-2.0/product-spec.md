# PAO 2.0 产品规格

- 状态：Draft for product review
- 版本：2.0.0
- 产品形态：本机单 Owner 的私人 AI Bot 聊天工作站
- 当前阶段：产品与交互设计；未进入实施

## 1. 产品愿景

PAO 是一个由 Owner 自己管理的 AI Bot 团队。用户像与朋友、同事一样和不同 Bot 聊天。每个 Bot 有独立身份、表达方式、专业方向、技能和工作空间；Bot 背后的 Agent 是可替换的执行实现，而不是 Bot 身份本身。

PAO 的首要体验不是管理项目、任务和工作流，而是：

1. 找到合适的 Bot。
2. 自然地开始或继续一段聊天。
3. 发送文字、图片和文件，并针对任意消息继续讨论。
4. 清楚知道 Bot 正在使用哪个 Agent、是否正在执行、执行到了哪里。
5. 随时调整 Bot 的人格、技能、Agent 和工作目录。
6. 删除不再需要的 Bot，并能理解数据清理范围。

长期方向是 Bot 能积累记忆、知识与经验，逐渐成为专业伙伴。但成长能力不属于本阶段交付范围。

## 2. 产品原则

### 2.1 聊天是主界面

应用启动后直接进入聊天。用户不需要先选择 Project、Workspace、Task 或流程。Bot 列表、聊天记录和当前对话构成主要信息架构。

### 2.2 Bot 是产品主体

Bot 是用户认识和选择的 AI 伙伴。人格、技能、默认 Agent、工作目录、对话归属都围绕 Bot 组织。Agent 可更换，不应改变 Bot 的身份或 PAO 聊天历史。

### 2.3 PAO 拥有规范化聊天记录

PAO Conversation 和 Message 是长期可信的产品记录。Agent Native Session 是外部运行时的会话引用，不是聊天记录的唯一载体。

### 2.4 能力真实，不做假统一

不同 Agent 的能力不必相同。PAO 展示 Agent 的实际能力与限制，不把不支持的图片、文件、Session 恢复或权限能力伪装成支持。

### 2.5 数据可发现、可配置、可清理

正式数据不得依赖 OS 临时目录长期存放。全局数据根目录、Bot 工作区根目录、每个 Bot 的实际工作目录、每个 Session 的运行目录都必须可查看、可解释。测试目录必须独立。

### 2.6 现在不为未来造系统

记忆、知识、成长、自动化、审批和 Bot 协作只保留未来可能演进的边界，不在第一阶段创建空壳模块、通用注册中心或过度抽象。

## 3. 目标用户与使用场景

### 目标用户

- 单一 Owner，在自己的电脑上运行 PAO。
- 同时使用多个不同 Agent 或模型。
- 希望为不同专业方向配置独立 Bot。
- 希望聊天历史、附件和 Bot 身份长期留存，并能自行管理文件目录。

### 核心场景

1. **快速对话**：打开 PAO，选中 Bot，输入问题，收到流式回复。
2. **持续对话**：从历史列表恢复 Conversation，继续原来的话题。
3. **按消息讨论**：引用旧消息开 Thread，主对话和 Thread 的上下文边界清晰。
4. **多模态输入**：粘贴图片、拖入图片或文件、选择本地附件。
5. **Bot 个性化**：编辑角色卡、行为规范、头像和简介。
6. **技能配置**：发现已有技能、导入本地/GitHub 技能、为 Bot 绑定或解绑。
7. **Agent 配置**：选择 Agent、模型和实际支持的运行选项；查看连接状态与能力。
8. **Agent 切换**：保留 PAO Conversation，创建/恢复目标 Agent Session，并通过摘要与消息历史同步必要上下文。
9. **工作目录管理**：配置全局 Bot 工作区根目录，Bot 默认继承；单个 Bot 可覆盖。
10. **删除 Bot**：查看删除影响，停止执行，删除 PAO 管理数据和用户明确选择删除的工作目录。

## 4. 第一阶段范围

### 4.1 必须交付

| 领域 | 第一阶段能力 |
|---|---|
| Bot | 创建、编辑、分组、排序、启用/停用、真实删除 |
| 人格 | 名称、头像、简介、角色卡、行为规范、专业方向 |
| Chat | 一对一聊天、流式回复、历史 Conversation、搜索、重试、停止 |
| Message | 文本、图片、文件、状态、错误、工具活动摘要 |
| Thread | 从任意消息引用并继续讨论；Thread 历史可恢复 |
| Attachment | 粘贴、拖拽、文件选择、预览、下载、引用关系 |
| Agent | 连接、能力发现、创建 Session、恢复 Session、发送消息、中断、事件流 |
| Context | PAO 历史为规范记录；Agent 切换时生成上下文包 |
| Skills | 全局技能库、本地引用、GitHub 导入、Bot 绑定、可用性校验 |
| Workspace | 全局工作区根目录、Bot 目录继承/覆盖、目录选择和展示 |
| Storage | 全局数据目录配置、目录诊断、备份入口、测试数据隔离 |
| Lifecycle | Bot 删除预览、活动执行停止、数据清理结果 |

### 4.2 必须保持简单的基础设置

- Owner 本机身份与应用基本设置。
- Agent 连接与凭据引用。
- 数据目录和工作区根目录。
- 日志与诊断。
- 备份/恢复入口。

设置只服务于聊天工作站，不形成新的管理中心。

## 5. 明确非目标

第一阶段不实现以下独立领域：

- Project、项目成员、Project ACL、项目模板、项目知识范围。
- Task、需求看板、任务分派、任务依赖、任务调度、独立 Task Worker 领域。
- Approval Center、审批流、Capability Center、组织工具授权市场。
- Knowledge Base、向量数据库、知识引用、知识缺口管理。
- Memory Center、经验卡、反思计划、人格成长流水线。
- Automation、定时任务、主动消息、后台巡检。
- 团队负责人、调度员、Bot 组织工作流。
- 演示包、示例业务、领域业务插件。
- 多用户、远程组织协作、云端同步。

非目标不意味着永久禁止。它们必须在第一阶段稳定后，以独立产品决策重新评估。

## 6. 信息架构

主导航只保留：

- **聊天**：默认首页，左侧 Bot/分组与 Conversation 列表，中间消息流，右侧可折叠 Bot 信息面板。
- **技能**：全局 Skills Library，支持发现、导入、查看来源和状态。
- **设置**：数据目录、Bot 工作区根目录、Agent 连接、备份和诊断。

不建立 Project、Task、Knowledge、Memory、Approval 或 Capability 主导航。

### 6.1 聊天页面

桌面布局：

- 左栏：搜索、Bot 分组、Bot 列表、新建 Bot、Conversation 历史。
- 中栏：当前 Bot 标题、消息流、流式状态、输入框。
- 右栏：Bot 简介、人格摘要、Skills、Agent、工作目录；可折叠。
- 窄屏：左栏与右栏变为抽屉；聊天内容优先占满屏幕。

Bot 分组仅是轻量分类，不拥有权限、工作流或负责人。

### 6.2 Bot 创建与编辑

创建 Bot 的必填项只有名称；头像、简介、角色卡、行为规范、专业方向可在创建后完善。创建完成立即可以聊天。若未配置 Agent，界面引导连接一个可用 Agent，不创建虚假的示例会话。

编辑分区：
- 身份：名称、头像、简介。
- 行为：角色卡、行为规范、专业方向。
- 技能：从全局技能库绑定/解绑。
- Agent：Agent、模型、能力和 Session 策略。
- 工作目录：继承全局根目录或单独指定目录。

不把记忆、知识、成长、项目权限和 Capability 配置塞进 Bot 编辑器。

## 7. 聊天交互规则

### 7.1 主 Conversation

- 一个 Conversation 归属一个 Bot。
- PAO 保存完整用户消息、Agent 回复、附件引用、状态与时间。
- Agent 流式事件投影到消息状态，不将原始工具输出全部展示给用户。
- 支持停止当前生成、失败重试、继续发送。
- 新建 Conversation 不覆盖旧 Conversation。
- 用户可重命名、归档和删除 Conversation；删除前展示附件和原生 Session 的影响。

### 7.2 消息引用与 Thread

- 任意消息可发起 Thread。
- Thread 的根消息固定引用主 Conversation 中的原消息。
- Thread 有独立消息序列和 Agent Session 映射。
- 回复旧消息时，Agent 以根消息及该 Thread 历史为主要上下文，不把之后无关的主聊天消息混入。
- 主 Conversation 可显示 Thread 的简短活动摘要，但必须明确区分主对话与 Thread。
- 在 Thread 内继续回复默认留在当前 Thread，不无限嵌套。

### 7.3 图片和文件

- 支持剪贴板粘贴、拖拽和文件选择。
- 上传后生成 PAO Attachment 记录和内容哈希。
- UI 显示文件名、类型、大小、预览和失败状态。
- 原始文件存储于 PAO 管理的数据目录，不依赖临时浏览器缓存。
- Agent 仅通过自身声明并实现的附件输入能力读取文件。
- 不支持的 Agent 能力必须在发送前提示；不得静默丢图或伪造成功。
- 删除消息或 Conversation 时，只有无引用附件且用户确认后才清理物理文件。

### 7.4 执行状态

执行状态直接显示在消息或 Bot 头像旁：
- 正在连接
- 正在思考
- 正在使用工具（只显示安全摘要）
- 正在生成
- 已完成
- 已停止
- 需要重试/失败

第一阶段不建立独立任务看板。需要中断、重试和查看当前执行的操作在聊天上下文内完成。

## 8. Agent 与上下文切换

- Bot 选择一个默认 Agent Binding；不同 Conversation 可在明确操作后使用不同 Agent。
- PAO Conversation 不依赖 Agent Native Session 存活。
- 每次执行关联 Agent Session 映射：Agent 类型、连接、Native Session ID、工作目录、能力快照、创建/最后活动时间和可恢复状态。
- Adapter 必须声明 create/resume/send/stream/interrupt/close 等实际支持能力。
- 更换 Agent 时先停止或等待当前执行结束；保留原 Agent Session 映射；创建或恢复目标 Agent Session。
- 目标 Agent 不支持恢复时，使用 PAO Context Package 重建：Bot 行为配置、技能清单、工作目录说明、Conversation 摘要、最近相关消息、Thread 根消息及 Thread 历史、附件可访问引用。
- 切换前展示上下文范围和能力差异；切换失败不删除旧 Session，不改变 Conversation 归属。
- 不承诺迁移隐藏推理状态、模型 KV cache、内部工具栈或 Agent 私有状态。

## 9. Skills 产品规则

- Skill 是完整目录，不是 PAO 将 Markdown 压缩成固定字段的表单。
- 识别 Agent Skills 约定的 `SKILL.md`，保留脚本、references、assets 等目录。
- 来源分为：Agent 已安装技能发现、本地目录引用、Git 仓库导入。
- 本地引用不复制源文件，显示源路径与可访问状态。
- Git 导入保存到 PAO 管理的 Skills Library，记录仓库、提交/版本、导入时间和内容摘要。
- 一个 Skill 可被多个 Bot 绑定。
- Bot 绑定是轻量引用，不复制 Skill，不要求 Project Adoption。
- 运行时由 Adapter 按目标 Agent 的真实加载机制提供技能。PAO 不能假设所有 Agent 使用同一发现目录。
- 同名冲突、目录失效、缺少 SKILL.md、来源更新均显示可理解的诊断。
- 第一阶段不做技能市场、评分、审批、发布工作流和复杂版本分支。

## 10. 工作目录与数据目录

两个配置必须分开：

1. **PAO 数据根目录**：配置、数据库、附件、运行元数据、日志、导入技能等长期数据。
2. **Bot 工作区根目录**：Bot 默认工作目录的父目录。

平台默认数据根目录：
- macOS：`~/Library/Application Support/PAO/`
- Windows：`%LOCALAPPDATA%/PAO/`
- Linux：优先使用 `$XDG_DATA_HOME/pao/`，否则 `~/.local/share/pao/`

工作区根目录默认建议为数据根目录之外、用户容易发现的 `~/PAO/workspaces/`；用户可改为任意已授权目录。

Bot 工作目录规则：
- 未设置专属目录：`{workspace_root}/{bot_slug}-{stable_id}/`。
- 设置专属目录：使用用户明确选择的路径。
- 路径必须规范化，拒绝意外路径穿越和未经授权的符号链接逃逸。
- 创建 Bot 时只创建目录，不复制其他 Bot 文件。
- Bot 删除默认清理 PAO 创建且确认归属的目录；用户指定的外部目录默认保留，除非用户在删除确认中明确选择删除。

Session 运行目录：
- 由 PAO 在工作区内的受管隐藏目录或独立 runtime 子目录中创建。
- 必须可从 Bot/Conversation 详情定位。
- 运行数据与临时缓存分离。
- 临时目录可以使用系统 temp，但不能作为唯一数据存储。
- 每个测试运行使用独立测试根目录和 manifest；清理只能删除 manifest 明确登记且不再被活动进程引用的数据。

## 11. 删除与保留策略

### 删除 Bot

确认页列出：
- Bot 配置与人格。
- Bot 下的 Conversations、Threads、消息和附件。
- PAO 创建的工作目录。
- 用户指定的外部工作目录（默认保留）。
- Agent 原生 Session（仅在 Agent 支持且用户明确选择时删除）。
- Agent 账号、登录凭据和共享连接（默认保留）。

删除过程：
1. 标记 Bot 为删除中，拒绝新消息。
2. 中断该 Bot 的活动执行并等待进程退出。
3. 解除 Agent Session 映射。
4. 根据用户选择清理 PAO 记录与文件。
5. 记录删除结果和无法清理的项目。
6. 清理失败必须可重试，不得伪报成功。

### Conversation 与附件

- 删除 Conversation 前显示 Thread 和附件数量。
- 共享附件只在没有其他引用时物理删除。
- Agent Native Session 的删除与 PAO Conversation 删除分离。

## 12. 非功能要求

- 本机优先，单 Owner，不要求云端服务常驻。
- 应用重启后恢复 Bot、Conversation 和可恢复 Agent Session。
- 流式响应具备断线重连和事件游标。
- 文件操作有明确归属、权限检查、哈希和错误状态。
- 所有路径在设置中可查看；数据迁移有校验、回滚和明确结果。
- 删除操作可预览影响范围，不静默清理外部目录。
- 日志不得记录 API Key、访问令牌、完整私密消息或不必要的文件内容。
- 交互响应和长任务执行分离；但不为了抽象而预先建立多个独立 Worker 领域。

## 13. 验收标准

### 产品体验
- 首次启动进入聊天，能在无 Project 概念的情况下创建 Bot 并开始聊天。
- 新建 Bot 的最短路径不超过名称、Agent 选择（如已有连接）和确认。
- Bot 分组、切换和搜索可用。
- 右侧 Bot 信息面板可折叠，聊天区域不会被配置表单长期占据。
- 能创建和恢复主 Conversation 与 Thread。

### Chat
- 文本流式回复、停止、重试、历史恢复正确。
- 任意消息引用能进入正确 Thread；Thread 不混入后续无关主聊天消息。
- 图片粘贴、拖拽和文件选择至少在已声明支持的 Agent 上完成真实端到端验收。
- 附件失败有明确状态，不能静默丢失。

### Agent
- DSH 与 Codex 至少各完成一次真实连接、创建 Session、继续 Session、流式回复和中断验收。
- Agent 不支持的能力被正确标注。
- 从 Agent A 切换到 Agent B 后 PAO 历史不丢失；上下文包可审查；切换失败能恢复到原 Agent。

### Skills
- 可发现已安装技能、引用本地目录、导入 Git 仓库完整技能目录。
- 多个 Bot 可以绑定同一 Skill。
- 本地路径失效和 Agent 不支持加载时有诊断。

### 存储与删除
- 正式运行数据不落在系统临时目录。
- 数据根目录与工作区根目录可配置，重启后路径不变。
- Bot 默认工作目录继承全局根目录，单 Bot 可覆盖。
- 删除 Bot 能停止执行并清理 PAO 管理数据；外部工作目录和 Agent 凭据不会被误删。
- 测试目录有独立根目录和可验证清理 manifest。

## 14. 设计未决项

以下事项在原型评审时确认，不允许 Codex 自行猜测：
- 右侧 Bot 面板默认展开还是收起。
- Bot 分组是否允许嵌套（默认建议不允许）。
- Conversation 删除与归档的具体保留策略。
- Thread 是否允许从 Thread 内引用消息（默认建议只允许同一 Thread 内回复，不创建无限嵌套）。
- 默认数据根目录是否允许用户在首次启动时选择。
- 数据库是否由 PostgreSQL 改为 SQLite；需要结合当前服务部署、并发写入和恢复实现做 ADR，不凭偏好直接切换。
- 原生 Agent Session 删除能力的 UI 表述与保留周期。

## 15. 参考项目与借鉴边界

- [dsh-aurabot-qq](https://github.com/aureth-labs/dsh-aurabot-qq)：人格、情绪、记忆、模块化能力和本地数据目录理念。借鉴其 Bot 作为持续伙伴的设计，不照搬 QQ 场景和全部模块。
- [dsh-bots](https://github.com/kadaliao/dsh-bots)：Grok 风格聊天、Bot 分组、独立人格/技能/会话、消息引用和 Thread。其项目看板、任务分派和调度员体系不纳入 PAO 第一阶段。
- [dsh-superagent-prototype](https://github.com/deepseek-ai/dsh-superagent-prototype)：独立 Agent Session/工作目录、事件驱动执行、减少不必要人工打扰的理念。它明确是面向单一 GitHub 仓库的研究原型，不作为 PAO 产品结构。
- [Orca](https://github.com/stablyai/orca)：仅作为 Chat UI 与原生 CLI/Agent 交互衔接的补充研究方向；具体行为需基于当前版本实测，不能把上下文迁移能力当作已验证事实。

## 16. 设计决策记录

- D-001：PAO 2.0 的默认入口是聊天，不是组织仪表盘。
- D-002：Bot 是产品主体；Agent 是可替换执行后端。
- D-003：PAO Conversation/Message 是规范聊天记录；Native Session 是外部引用。
- D-004：第一阶段不实现 Project、独立 Task、Approval、Knowledge、Memory、Growth、Automation 和 Bot 调度。
- D-005：Skills 是完整文件夹资源，Bot 绑定引用；Agent Adapter 负责真实加载。
- D-006：全局数据根目录与 Bot 工作区根目录分开配置。
- D-007：默认 Bot 工作目录继承全局工作区根目录；单 Bot 可覆盖。
- D-008：删除 Bot 必须是可观察、可重试的真实删除流程；外部目录和共享凭据默认保留。
- D-009：不在产品规格阶段预先决定数据库迁移；必须先做技术 ADR。
- D-010：原型评审通过之前，不开始 2.0 产品实施。
