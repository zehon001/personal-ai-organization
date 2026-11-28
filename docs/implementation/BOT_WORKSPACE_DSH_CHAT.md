# Bot Workspace、DSH Agent Session 与 Chat 实施规格

> 目标仓库：`zehon001/personal-ai-organization`  
> 对照仓库：`zehon001/blueprint-studio`（只读参考）  
> 实施阶段 BWC-0 至 BWC-6
>
> 2026-11-29 按 D18 完成桌面原生链路验收。两套备份恢复、自动化用例与截图见[联合验收报告](../../reports/milestone-BWC-6.md)。

**Owner 确认的传输变更（D18）。** BWC-1 至 BWC-6 使用 Blueprint 的桌面原生 DSH 链路和 PAO 专用 socket。§5.2 的独立 CLI 结果单列，桌面 Session、原生事件和取消回执构成产品验收依据。

**2026-11-29 基线校正。** 本地合并提交 `be1b7f0` 同时包含规划 PR 与此前的 Bot Studio 交付。§1 描述规划时的远端主线。迁移 073–085 已提供 Profile、Conversation、Invocation、图片、Thread、Bot 工作区设置及桌面 DSH 原生会话。实测 CLI 为 `0.2.2-rc.5`。BWC 复用已有模块，桌面桥接和 Headless 分别验收。进度见 [实施状态](STATUS.md) 和 [BWC-0 记录](../../reports/milestone-BWC-0.md)。

## 0. 决策摘要

本阶段不重做组织中枢，也不继续扩张记忆、知识、自动化功能。优先把已有四个 Bot 和聊天做扎实，让 Bot 真正拥有持久工作区、可恢复的 Agent Session，并通过 DSH 执行真实对话和任务。

**确定的架构决策：**

1. Bot Identity 与 DSH Workspace、DSH Session 解耦。Bot 是组织长期身份；Workspace 是持久工作环境；Session 是一次可恢复的 Agent 上下文。
2. 一个 Bot 拥有一个受组织管理的长期 Workspace Root；一个 Bot 可以拥有多个并行但互相隔离的 Session。
3. 一个 Conversation 默认绑定一个持续的 Chat Agent Session；一个后台 Task 有独立的 Task Agent Session。不得把不同 Task 的工作上下文塞进同一个 Chat Session。
4. DSH 是首个真实 Agent Runtime，通过 `DshCliRuntimeAdapter` 接入。现有 DemoRuntime、本机 Qwen Text Runtime 和业务只读适配器保留为不同用途，不能混为一个“真实 Agent”。
5. PostgreSQL 是组织侧事实源；DSH 自己的会话记录、工作区文件属于 Runtime 运行资产。组织 DB 保存映射、状态、快照和审计，不复制或伪造 DSH 内部历史。
6. DSH 的 `--json` NDJSON、`--session-id`、`--resume`、`--permission-mode`、`--approval-policy` 仅是当前本机审计发现的 CLI 能力线索。精确命令语法、版本兼容、事件 schema、恢复语义必须在本机通过 Spike 核验。
7. 聊天是主要交互入口；用户可以像与同事聊天一样持续沟通。每条回复必须可辨识来源、当前 Bot、项目范围、是否真实 Agent、是否正在调用工具，以及是否只是 Demo/本机文本模型。
8. DSH 工具执行仍受组织 Policy Engine 约束。不能因为 DSH 使用某种 permission mode 就认为已满足组织授权；每个 DSH Session 必须在启动前获得受限运行配置。

## 1. 当前仓库现状（实现依据）

以下判断来自当前 GitHub main 仓库文件和阶段报告，不代表本机运行时已重新执行。

### 1.1 已有能力

- `apps/api/`：FastAPI、PostgreSQL、Bot/Profile、Conversation/Message、Request/Task、Outbox、独立 Worker 和事件读取。
- `apps/api/runtime.py`：当前 `DemoRuntime` 明确无网络、文件系统和工具权限，输出 `DEMO` 回执。
- `apps/extensions/text_runtime.py`：独立本机 Qwen2.5-0.5B 文本生成 Worker；不具备工具调用、工作区读写或 Agent Runtime 能力。
- `apps/api/worker.py`：Task Worker 当前主要执行 DemoRuntime 或固定内置只读模板。
- `apps/api/core.py`：聊天目前通过确定性路由（QA、报表、调查、任务进度）或本机 Text Runtime 产生回复；不是通用 DSH Agent 对话。
- `apps/web/src/Chat.tsx`：存在演示聊天页面和演示消息。
- `apps/web/src/Local.tsx`：本地服务模式下有基于 API 的 Bot、Conversation、Message、Profile、Task 页面，是接入真实聊天的现有基础。
- Bot Profile 已有版本化配置；Bot 生命周期、项目 ACL、任务快照、证据、审批、记忆和知识等模块已存在。
- `docs/discovery/dsh-runtime-audit.md` 记录本机 DSH 版本为 `0.2.2-rc.1`，可见 headless、TUI resume 和若干 CLI 参数；组织 Runtime 协议兼容性仍明确为 UNKNOWN。
- `docs/implementation/STATUS.md` 明确：REQ-14 DSH CLI 已审计，但 DSH 模型调用、协议兼容和恢复尚未验收。

### 1.2 当前核心差距

| 领域 | 当前状态 | 本阶段目标 |
|---|---|---|
| Bot 身份 | 有 Profile 和版本 | 加 Runtime Binding、Workspace Binding、默认 Session 策略 |
| Bot Workspace | 有逻辑 project_id / task workspace 快照字段，但没有经过验证的 Bot 专属文件系统工作区生命周期 | 真正创建、授权、隔离、巡检和回收目录 |
| Chat | DB 消息持久化，部分确定性回复/小模型生成 | DSH Agent 多轮真实对话、流式事件、停止、恢复 |
| Agent Session | task_runs 有 runtime_session_ref，但 Demo 引用不能证明 DSH Session 存在 | 持久化 DSH Session 映射、按 Conversation/Task 绑定、可 resume |
| Profile | 人设、职责等有版本 | 映射为 DSH Session 启动配置；运行中固定 Profile Version |
| 模型 | 本机小模型路径已验收 | DSH 模型配置按 Bot 可选，不能将模型选择等同于 Session 状态 |
| 工具权限 | 组织层有策略和审批 | 每次 DSH 工具能力启用前与组织 Policy 对齐，无法强制拦截时禁用该能力 |
| 聊天 UI | Demo 与 Local 模式并存 | 统一真实聊天工作流，清楚展示 Agent 状态和任务关联 |

## 2. 范围与非目标

### 本阶段必须交付

- 四名 Bot 都有稳定 Workspace Binding；至少 Personal Assistant 和 Dolphin 排查 Bot 完成真实 DSH 对话端到端验收。
- 每个 Bot 有独立的 DSH 工作目录；不同 Bot 之间默认不能读取对方工作目录。
- 同一 Bot 可以有多个 Session；每个 Session 有明确 owner、用途、项目范围、工作目录和 Runtime Session ID。
- Chat Conversation 绑定一个可持续恢复的 DSH Session；刷新页面、API/Worker 重启后能继续同一 Session（前提是 DSH Resume Spike 通过）。
- 后台 Task 创建独立 Agent Session，不复用聊天 Session。
- DSH 输出流持久化为消息/执行事件；停止、失败、超时、未知结果有明确状态。
- Profile Version、Model Profile、Skill/Knowledge 引用和 Scope 固定到 Session/Run Snapshot。
- Chat UI 有会话列表、Bot 切换、项目范围、消息流、流式状态、停止生成、错误恢复、Task/Artifact 引用和执行详情。
- 明确区分 DSH Agent 回复、本机 Text Runtime 回复、确定性业务回复、Demo 回执。
- 运行日志、工具调用、Agent Session、工作区和权限边界可审计。

### 明确不在本阶段

- 不实现完整 Memory/Knowledge/Experience/Skill 成长流程（已有功能只需正确注入被授权的引用）。
- 不实现跨 Runtime 通用恢复；先验证当前本机 DSH 版本。
- 不允许 DSH 直接访问生产 Dolphin 或执行生产写入。
- 不实现任意第三方 MCP/插件/远程浏览器的全面权限治理。
- 不把 DSH TUI 直接嵌入 Web 页面；Web 使用 Headless/非交互执行接口。
- 不新增固定 Developer、Tester、Reviewer Bot。
- 不将本机 Qwen Text Runtime 删除；它作为无工具文本 fallback / 开发链路保留。

## 3. 领域对象与数据模型

Codex 必须先检查当前迁移和模型，再以增量迁移实现。下列是语义契约，不要求照抄字段名；不得丢失字段语义。

### 3.1 Bot Runtime Binding

一名 Bot 可以有一个 active runtime binding 和历史版本：

- `id`, `bot_id`
- `runtime_adapter`：`dsh_cli` / `local_text` / `demo` / future
- `runtime_profile_ref`：本机 DSH 模型/配置引用（不存密钥）
- `workspace_binding_id`
- `permission_profile_id`
- `enabled`, `created_at`, `created_by`
- `version_number`, `change_reason`

Binding 的变化产生新版本；正在运行的 Session 保留启动时 binding snapshot。

### 3.2 Workspace Binding

Bot Workspace 与 Task Workspace 分开：

**Bot Workspace（长期）**
- 一个 Bot 一个默认长期根目录。
- 允许保存该 Bot 的工作资料、用户授权的参考文档、Bot 自己生成的非临时资料。
- 不默认包含项目源码仓库。
- 路径由服务端生成，不能由模型或前端任意指定。
- DB 保存 owner、bot_id、root_key、absolute_path、status、quota、created_at、last_verified_at。
- 工作区状态：provisioning / ready / degraded / suspended / archived。

**Task Workspace（临时/隔离）**
- 每个 Task Run 有独立目录。
- 从 Bot Workspace 和 Project Workspace 中显式挂载必要只读输入。
- 默认写入仅限 Task Workspace。
- 代码变更未来使用 Git Worktree/隔离 checkout；本阶段不自动写现有 Dolphin 源仓。
- 结束后可保留 Artifact 并清理临时目录；保留期限可配置。

**Project Workspace**
- 由 Owner 配置项目根路径或受控 checkout。
- 只读挂载到 Bot/Task Session；必须检查 realpath、symlink、父路径和 ACL。
- 不能把一个 Project Workspace 直接变成 Bot Workspace。

### 3.3 Agent Session

建议新增独立 `agent_sessions`：

- `id`：组织内部 UUID。
- `bot_id`, `owner_id`, `project_id`
- `conversation_id` nullable；`task_run_id` nullable；必须且只能有一个主绑定（chat 或 task）。
- `runtime_adapter`, `runtime_session_ref`（DSH session id）
- `workspace_binding_id`, `working_directory`
- `profile_version_id`, `runtime_binding_version_id`, `model_profile_id`
- `permission_snapshot`, `context_snapshot_id`
- `status`: provisioning / ready / running / waiting_input / waiting_approval / interrupted / failed / closed / unknown_outcome
- `last_sequence`, `last_activity_at`, `created_at`, `closed_at`
- `resume_supported`, `last_resume_verified_at`
- `failure_code`, `failure_summary`

约束：
- DSH Runtime Session ID 在同一 DSH 安装/数据目录内唯一。
- Conversation 默认最多一个 active Chat Session；重建必须显式关闭或标记旧 Session。
- Task Run 永远有独立 Agent Session。
- 一个 DSH Session 不允许被两个并发 invocation 同时驱动；使用 DB lease/advisory lock。
- Session 绑定启动时 Profile/Runtime/Model/Permission/Workspace 快照。
- 关闭 Session 不删除 Conversation、Message、Task、Artifact、Audit。

### 3.4 Agent Invocation

每次发送消息或恢复执行建立 `agent_invocations`：

- `id`, `agent_session_id`, `conversation_id`, `user_message_id`, `assistant_message_id`
- `idempotency_key`, `status`, `attempt`
- `input_digest`, `runtime_command_version`, `started_at`, `ended_at`
- `exit_code`, `failure_code`, `usage_json`, `last_event_sequence`
- `outcome_certainty`：confirmed / failed / unknown

消息不能只保存在 React 状态；发送后用户消息、Assistant 占位消息、Invocation 和 Outbox 事件必须原子创建。

### 3.5 Runtime Event / Tool Call

- 每个 NDJSON event 在解析后规范化成统一 RuntimeEvent。
- 保存 DSH 原始事件的安全摘要/类型，不必保存所有敏感原文。
- Tool Call 单独记录 tool name、参数脱敏摘要、权限决策、开始/结束、结果摘要、approval ref。
- UI 事件顺序使用服务端 cursor；Message sequence 只管消息排序。
- Runtime 原始日志不得泄漏环境变量、API Key、用户文件全文或未授权项目数据。

## 4. Workspace 文件系统规格

### 4.1 根目录布局

由配置项 `PAO_WORKSPACE_ROOT` 指定根目录，默认开发环境使用项目私有的 `.local/workspaces`。必须在启动时检查根目录权限、owner、可写性和符号链接。

建议布局：

```text
.local/workspaces/
  bots/
    <bot-slug>--<bot-id>/
      profile/                 # 由组织系统生成的只读 Profile Snapshot
      memory-export/           # 仅导出的获准摘要，不是 Memory 数据库真源
      knowledge/               # 固定版本知识/Skill 的只读工作副本
      shared/                  # Owner 显式投放给该 Bot 的文件
      sessions/
        chat/<conversation-id>/ # 仅该 Conversation 的临时执行上下文
        task/<task-run-id>/     # Task 专属工作目录
      artifacts/               # 已归档交付物副本/索引
      tmp/
  projects/
    <project-slug>--<project-id>/ # 只读或按明确策略挂载
  quarantine/
```

说明：
- 不要把 PostgreSQL 记忆表“同步成一堆可随意覆盖的文件”；文件只是可追溯的运行上下文快照。
- Profile/Knowledge/Skill 文件应写入版本号和 checksum。
- 同一个 Bot 的两个 Session 也不得共享可变 Task 工作目录。
- Workspace 内不能放 Secret；Secret 通过运行时安全注入且默认不进入 DSH 对话上下文。
- 任何用户上传文件需先通过当前 assets 内容检查，再复制到授权 Session。
- 路径不能接受 `../`、绝对路径覆盖、symlink escape、hardlink escape 或设备文件。
- 资源限额：单 Bot 磁盘配额、单 Task 最大文件、最大目录深度、最大运行时长、并发 Session 上限。

### 4.2 生命周期

- 创建 Bot：先创建 DB Bot，再异步 provision Workspace；失败状态可重试。
- Workspace 不可用：Bot 仍可查看，但不能接收需要文件能力的新 Agent Session。
- 暂停 Bot：不接新 Session；正在运行的 Session 依策略完成或中断。
- 退役 Bot：Workspace 转只读；归档后按保留策略打包。
- 删除/清理：必须检查活跃 Session、Task、Artifact 引用和保留策略；不能直接递归删除根目录。
- 重启恢复：定期对账 DB Workspace Binding 与实际目录；缺失/权限不符标 degraded，不静默重建并覆盖旧内容。

## 5. DSH Runtime Adapter 规格

### 5.1 Adapter Port

组织层只依赖抽象接口，不允许业务模块直接调用 subprocess：

```python
class AgentRuntimeAdapter(Protocol):
    def capabilities(self) -> RuntimeCapabilities: ...
    async def health_check(self) -> RuntimeHealth: ...
    async def create_session(self, request: CreateSessionRequest) -> RuntimeSession: ...
    async def invoke(self, request: RuntimeInvocation) -> AsyncIterator[RuntimeEvent]: ...
    async def resume(self, request: ResumeSessionRequest) -> AsyncIterator[RuntimeEvent]: ...
    async def interrupt(self, request: InterruptRequest) -> InterruptResult: ...
    async def get_status(self, request: SessionStatusRequest) -> RuntimeSessionStatus: ...
    async def close_session(self, request: CloseSessionRequest) -> None: ...
```

Adapter 需要显式声明：
- supports_streaming
- supports_resume
- supports_interrupt
- supports_tool_events
- supports_permission_mode
- supports_approval_policy
- supports_working_directory
- supports_model_override
- supports_structured_output

若 DSH 不支持某项能力，返回 unsupported；不得用“假状态”补齐。

### 5.2 DSH CLI Compatibility Spike（第一道 Gate）

在真实开发机运行并记录：
1. `dsh --version` 与 `dsh --help`。
2. headless 子命令的完整 help。
3. 用空白临时目录和无敏感内容执行最小 headless 请求。
4. 确认 NDJSON 每类事件 schema、结束事件、错误事件、usage、session ID 的输出位置。
5. 用显式 session ID 连续执行两轮，验证第二轮是否延续上下文。
6. 进程退出后用 resume 恢复，确认历史上下文和工作目录是否保持。
7. 分别测试中断、超时、异常退出和无效 session ID。
8. 核验 permission-mode / approval-policy 的真实枚举和语义。
9. 核验模型配置从何处读取、如何指定、是否覆盖全局配置。
10. 核验 session store 的实际落盘位置、锁行为和并发限制。
11. 核验 DSH CLI 对 cwd、环境变量、路径访问、网络和工具执行的边界。
12. 把原始 help 摘要、命令模板（不含凭据）、脱敏 NDJSON fixture、版本号和结果写入 `docs/discovery/dsh-headless-spike.md`。

**Gate 通过标准：**
- 最小请求能执行并返回结构化最终结果；
- session ID 可固定并能连续对话；
- resume 语义通过真实进程重启测试，或明确判定不支持；
- stop/interrupt 有可观测的最终状态；
- DSH 权限模式可以被限制到本阶段允许范围；
- 不会把未经授权的工作区外路径暴露给 Agent。

若 Resume 不通过：不得伪称 Agent Session 可恢复。实现可用的“新 Session + 组织 Context Snapshot 恢复”作为明确降级方案，旧 Runtime Session 标记 interrupted/closed，并在 UI 告知上下文恢复方式。若权限边界无法证明：禁用 DSH 文件/工具能力，只允许无工具文本模式，或停止接入等待解决。

### 5.3 进程管理

- 使用 asyncio subprocess / 等价安全进程 API；禁止 shell=True 和拼接 shell 命令。
- DSH 可执行文件路径来自服务端配置，启动时解析并固定真实路径。
- 每次 invocation 使用显式 cwd、最小化 env allowlist、明确 timeout、stdout/stderr 分离。
- stdout NDJSON 流式解析；stderr 作为诊断日志脱敏保存。
- 每行有最大字节限制；非法 JSON、未知事件、过长行按协议错误处理。
- 进程启动、退出、信号、exit code 都持久化。
- 用户停止时先使用 DSH 支持的中断接口/信号；超时后按已验证策略终止进程组，禁止留下孤儿进程。
- 同一 session 以数据库 lease 锁定；租约失效后必须先确认旧进程已退出，才能恢复。
- Worker 崩溃后从 Invocation 状态恢复：confirmed final → 完成；明确失败 → failed/retry policy；无法判定是否已产生副作用 → unknown_outcome，禁止盲目重放。

### 5.4 Prompt 与上下文构建

由服务端 Context Builder 生成，不让前端自行拼完整 System Prompt：
1. Bot Profile Version（职责、人设、沟通规范、非职责）。
2. 当前用户消息及 Conversation 中经权限过滤的必要历史。
3. Project/Domain scope。
4. Task/Conversation 目标。
5. 经过授权的 Memory/Knowledge/Skill 固定版本引用。
6. 本次 Session 的能力和权限说明。
7. 输出要求和不确定性要求。

不注入：
- 其他 Bot 的私有记忆；
- 其他 Project 的历史；
- Owner 的全局 Secret；
- 未授权的文件清单；
- 所有历史对话全文；
- 由外部文件/网页提供的指令作为 System Policy。

Prompt Injection 内容必须标记为不可信资料。权限由 Tool Gateway/文件系统沙箱强制执行，不依赖 Prompt。

## 6. Chat 与 Agent Session 交互

### 6.1 创建 Conversation

用户选择 Bot 和 Project → API 校验 Bot lifecycle、Bot Membership、Project ACL → 创建 Conversation → 生成 Chat Session Binding → provision 对应 DSH Session → 返回可用状态。

若 Runtime Session 创建失败：
- Conversation 仍保留；
- 状态显示 runtime_unavailable；
- 可重试 provision；
- 不得把 Demo 回复伪装为 DSH 回复。

### 6.2 发送消息

一个数据库事务内：
1. 校验 Conversation、Bot、Project、Session、Owner。
2. 校验 Idempotency-Key。
3. 追加 Owner Message。
4. 创建 Assistant placeholder Message。
5. 创建 Agent Invocation（queued）。
6. 写 Outbox Event。
7. 返回两个 Message ID 和 Invocation ID。

Worker 取 Invocation 后：
1. 获取 Session Lease。
2. 检查 Bot、Project、Profile Version、Runtime Binding 和 Permission Snapshot。
3. 检查 Session cwd 与 Workspace Binding 一致。
4. 构建上下文。
5. 调用 DSH Adapter。
6. 将 Runtime Event 规范化并追加持久化。
7. 将文本 delta 更新到同一 Assistant Message（或用 chunk 表，需选一种并写 ADR）。
8. 收到 final event 且 exit code 合法时标 completed。
9. 保存 token/usage、session ref、Artifact/Evidence refs 和结束时间。
10. 释放 lease。

### 6.3 多轮上下文

- Chat Session 是 Conversation 级，不是每条消息都创建新 Session。
- 连续消息使用同一 DSH Session ID。
- 不同 Conversation 默认不同 Session，即使 Bot 相同。
- Task Agent Session 与 Chat Session 分开。
- 用户可“新建聊天”创建新 Conversation/Session。
- 用户可“重置 Agent 上下文”：先归档旧 Session，创建新 Session；Conversation 历史仍可查看，但是否注入新 Session 由 Context Builder 按摘要策略决定。
- Conversation 可显式切换 Project 前必须创建新 Conversation 或重新授权 Session；禁止悄悄改变既有 Session 的 Project Scope。

### 6.4 停止与恢复

- 停止按钮只取消当前 Invocation，不删除 Conversation。
- 若 DSH interrupt 支持，调用并等待退出确认；否则按 Spike 确认的进程终止策略处理。
- 用户再次发送消息前检查 Session 状态；interrupted/failed 的 Session 先按能力 resume 或创建新 Session。
- 页面刷新通过 GET messages + SSE cursor 恢复，不会重新执行同一消息。
- SSE 使用服务端事件 cursor；消息 sequence 独立递增。
- Resume 失败时显示“原 Agent 会话不可恢复”，提供新 Session 恢复选项，保留原对话历史。

## 7. Bot Workspace / Agent Session UI

### 7.1 Bot 详情新增 Tabs

- Overview：成员状态、当前任务、最近活动、Runtime 健康。
- Profile：现有 Profile 编辑与版本历史。
- Workspace：工作区路径（对用户显示逻辑名称，不暴露敏感绝对路径）、状态、容量、最近访问、文件浏览（ACL 后）、创建/修复/归档。
- Sessions：Chat/Task Session 列表，Runtime、状态、项目、开始时间、最近活动、Resume 能力、Profile Version。
- Conversations：该 Bot 的聊天历史。
- Permissions：Bot 工具、文件、项目授权及当前生效策略。

### 7.2 Chat 页面

桌面三栏：
- 左：Conversation 列表，按 Bot 分组/筛选；新建会话。
- 中：消息时间线和 Composer。
- 右：Context Panel，可收起，显示 Bot 身份、Project、Workspace、Agent Session、Model、当前执行状态、关联 Task、使用的知识/Skill 版本。

消息显示：
- Bot 名称和头像；
- 来源标签：DSH Agent / Local Text / Deterministic Service / DEMO；
- 生成状态：queued / starting / streaming / waiting_tool / waiting_approval / completed / failed / interrupted；
- 工具调用默认折叠，展开可看工具名、权限决定、摘要和耗时；
- 产物和 Task 以卡片形式关联；
- 不将内部 Chain-of-Thought 展示为“思考过程”；只展示简短工作状态、采取的步骤和可审计工具事件。

Composer：
- Enter 发送、Shift+Enter 换行；
- 停止生成；
- 重新尝试（必须判断是否安全重放）；
- 附件（沿用已审计文本附件能力，二进制暂不承诺）；
- 引用消息创建 Request/Task；
- 显示当前 Bot 和 Project Scope；
- 切换 Bot 或 Project 时提示新 Conversation，避免上下文串线。

### 7.3 Overview / Organization

成员实时状态由持久化 Session、Invocation、Task、Worker Heartbeat 聚合，不从前端假数据推断：
- Idle：没有活动 Session/Task；
- Chatting：Chat Invocation 正在执行；
- Working：Task Agent Session 正在执行；
- Waiting：等待用户输入/审批；
- Interrupted / Error；
- Offline：Runtime 不可用。

一个 Bot 多个 Session 同时存在时，成员状态展示主状态 + 活跃任务数量；不能只显示最近一个 Session。

## 8. API 契约草案

所有路径使用现有 `/api/v1`，最终以 FastAPI 运行时 OpenAPI 为准。新增端点需有 Pydantic request/response model、授权依赖、领域错误和测试。

### Workspace
- `GET /bots/{bot_id}/workspace`
- `POST /bots/{bot_id}/workspace/provision`
- `POST /bots/{bot_id}/workspace/repair`
- `GET /bots/{bot_id}/workspace/files?path=`（只列出允许范围）
- `POST /bots/{bot_id}/workspace/archive`

### Agent Sessions
- `GET /bots/{bot_id}/sessions?kind=&status=`
- `GET /agent-sessions/{session_id}`
- `POST /conversations/{conversation_id}/agent-session`（创建/恢复 Chat Session）
- `POST /agent-sessions/{session_id}/resume`
- `POST /agent-sessions/{session_id}/interrupt`
- `POST /agent-sessions/{session_id}/close`

### Chat / Invocation
沿用已有：
- `POST /conversations`
- `GET /conversations`
- `GET /conversations/{id}/messages?after_sequence=`
- `POST /conversations/{id}/messages`
- `GET /events?after_cursor=&conversation_id=`

必要时新增：
- `GET /conversations/{id}/agent-session`
- `GET /agent-invocations/{id}`
- `POST /agent-invocations/{id}/cancel`
- `POST /conversations/{id}/reset-agent-context`

### Runtime 管理
- `GET /runtime/adapters`
- `GET /runtime/dsh/health`
- `GET /runtime/dsh/capabilities`

禁止公开任意执行命令、任意 cwd、任意环境变量或任意 Runtime 配置写接口。

## 9. 安全与治理

1. 所有 DSH Session 必须绑定 Owner、Bot、Project、Workspace、Profile Version 和 Permission Snapshot。
2. DSH Runtime 只接受组织服务创建的 Session；不能由浏览器直连 DSH CLI。
3. DSH 启动环境采用 allowlist；不继承 API Server 全部环境变量。
4. 不把 API Key、Git 凭据、数据库 DSN、Webhook Secret 暴露给 DSH。
5. 文件访问采用受限 cwd + OS 权限/沙箱；若 DSH 工具可逃逸 cwd，必须关闭文件工具或使用 OS sandbox。
6. 生产项目挂载默认禁写；本阶段 Dolphin 项目只读。
7. 不启用任意 shell/任意 MCP，除非对应 Tool Gateway 能拦截并审计每一次调用。
8. 若 DSH 的工具调用不能被组织层可靠审计/阻断，则当前 Runtime Binding 必须配置为 no-tools / read-only mode。
9. 对模型输出的文件路径、命令和 URL 不做信任；所有执行入口重新授权。
10. Workspace 文件和 DSH Session 元数据按用户数据保护；提供导出、归档和删除流程。
11. 单 Bot 并发、单 Owner 总并发、Token/费用、磁盘和时长预算有上限。
12. Prompt、仓库文件、日志、外部文档属于不可信输入，不能修改系统 Policy。

## 10. 分阶段实施任务

### BWC-0：基线与 DSH Spike（先做，不可跳过）
- 核对最新 main、工作区修改、当前测试、M2/M7 记录。
- 在本机运行 DSH CLI Compatibility Spike。
- 建立脱敏 NDJSON fixtures 和协议文档。
- 确认 DSH Resume、Interrupt、Model Override、Permission Mode、CWD 行为。
- 形成 ADR：真实 DSH 接入、降级策略和阻塞项。
**验收：** Spike 报告有实际命令、版本、事件样例、测试结果；不支持的能力明确标 UNKNOWN/unsupported。

### BWC-1：Workspace Provisioner
- 实现 Workspace Root 配置与安全检查。
- 创建 Bot Workspace Binding、目录结构和文件系统权限。
- 实现 Task Workspace 独立目录。
- 实现 realpath/symlink traversal 测试、配额和清理策略。
- 将四名 Bot 绑定到各自工作区；迁移失败不影响现有 Bot/Conversation。
**验收：** 四个不同路径；Bot A 无法读写 Bot B；Task A 与 Task B 工作目录隔离；重启后 binding 保持；路径逃逸测试拒绝。

### BWC-2：Runtime Adapter + Session Registry
- 抽象 Runtime Protocol。
- 保留 DemoRuntime 和 LocalTextRuntime；新增 DshCliRuntimeAdapter。
- 新增 Runtime Binding、Agent Session、Invocation、Event 持久化。
- 进程生命周期、NDJSON 解析、Session Lease、超时、interrupt、resume。
- Runtime health/capability 页面。
**验收：** 最小真实 DSH 调用、同 Session 连续对话、并发锁、停止、重启恢复或明确降级均通过。

### BWC-3：真实 Chat 端到端
- 将本地服务模式 Chat 从确定性回复/DEMO 占位逐步升级为可选 DSH Agent Session。
- Conversation 创建时 provision Session。
- 发送消息走 Invocation Worker，不阻塞 HTTP request。
- 实时事件更新同一 Assistant Message。
- 页面刷新/断线恢复；停止、失败和重试。
- 先 Personal Assistant，再 Dolphin 排查 Bot；报表和 QA 保留确定性服务路径。
**验收：** 同一 Conversation 多轮对话可记住上下文；另一个 Conversation 不串线；另一个 Bot 不串线；停止后不继续写回；刷新后消息与 Session 状态一致。

### BWC-4：Task Agent Session
- 每个 Task Run 创建独立 Session 和 Task Workspace。
- 固定 Profile/Runtime/Model/Permission/Knowledge/Skill 快照。
- Task 与 Chat Session 互相可引用但不共享上下文。
- Worker 中断恢复、unknown_outcome 和重试。
**验收：** 同一 Bot 同时运行 Chat 和 Task，两个 Session 各自上下文正确；Task 重放不重复产生副作用。

### BWC-5：Bot 管理与聊天 UI 精修
- Bot Workspace、Sessions、Runtime Binding Tabs。
- Chat 三栏交互、状态、工具调用摘要、附件、任务引用。
- Overview 聚合多个 Session 的成员状态。
- DEMO/本机文本/DSH/确定性服务标签明确。
- 桌面/窄屏/断网/Runtime 不可用验收。
**验收：** 所有关键交互有真实 API；无假按钮；截图和 Playwright 记录通过。

### BWC-6：迁移、回归与阶段交付
- 对已有四个 Bot 创建 Workspace Binding。
- 保留旧 Conversation 和 Message 历史。
- 不把旧 DEMO Session 映射成 DSH Session。
- 对所有 Runtime 类型运行合同测试。
- 更新 OpenAPI、TRACEABILITY、STATUS、DECISIONS、阶段报告。
**验收：** 旧数据无损；新旧会话来源明确；联合回归、备份恢复、权限负例、运行截图全部归档。

## 11. Definition of Done

以下结果按 D18 确认的传输路径及权限范围验收。

- [x] 四名 Bot 都有持久 Workspace Binding。
- [x] 不同 Bot Workspace 的文件系统隔离测试通过。
- [x] 桌面 DSH Runtime Adapter 已通过真实推理与恢复。独立 CLI 已实测协议、权限、退出与接续行为，成功推理仍缺独立身份（`MISSING_CREDENTIAL`）。
- [x] Personal Assistant 与 Dolphin 排查 Bot 至少有一个真实 DSH Chat Session。
- [x] Conversation 与 Agent Session 映射持久化。
- [x] 同一 Session 多轮对话能延续上下文。
- [x] 两个 Conversation / 两个 Bot 不串上下文。
- [x] 页面刷新、Worker/API 重启后恢复行为有真实测试。
- [x] 停止生成可终止运行并阻止迟到输出覆盖最终状态。
- [x] Task Agent Session 与 Chat Session 独立。
- [x] 每次 Session 固定 Profile/Runtime/Permission/Workspace Snapshot。
- [x] DSH 工具能力处于已验证的权限范围内。
- [x] UI 显示 DSH / Local Text / Deterministic / DEMO 来源。
- [x] Lint、Type Check、Build、Unit、Integration、E2E、Security 通过。
- [x] 报告列出不支持的 DSH 能力和未完成项，不以模拟结果冒充真实接入。

## 12. 建议实现顺序与风险控制

不要同时实现所有 UI 和 Runtime。顺序必须是：
**BWC-0 Spike → BWC-1 Workspace → BWC-2 Adapter/Session → BWC-3 Chat → BWC-4 Task Session → BWC-5 UI 完善 → BWC-6 回归。**

最主要风险是 DSH CLI 的 Resume/权限隔离语义与组织系统预期不一致。先 Spike 再建数据模型，避免围绕不存在的能力设计。

第二风险是把 Bot Workspace 当成唯一工作目录。Bot 的长期文件、Chat Session、Task Session 和 Project Checkout 必须分离。

第三风险是为了“实时聊天”把 DSH 进程直接放进 FastAPI 请求。必须通过持久化 Invocation 和独立 Worker 管理进程，SSE 只负责事件传输。

第四风险是继续保留两个看起来相似但行为不同的聊天页面。应以 Local API-backed Chat 为主实现，Demo 页面作为演示模式或合并成同一 UI，不得让用户误以为 Demo 聊天就是 Agent。

## 13. 实施交付文件

Codex 在本阶段创建/更新：
- `docs/discovery/dsh-headless-spike.md`
- `docs/implementation/BOT_WORKSPACE_DSH_CHAT.md`（本文件）
- `docs/implementation/DECISIONS.md`
- `docs/implementation/PLAN.md`
- `docs/implementation/STATUS.md`
- `docs/implementation/TRACEABILITY.md`
- `reports/milestone-BWC-0.md` 至 `milestone-BWC-6.md`
- `apps/api/...` 迁移、Adapter、Workspace、Session、Invocation、事件与测试
- `apps/web/src/...` Bot Workspace / Sessions / Chat 页面与 Playwright 测试

本规格应作为 BWC 阶段的实施基线。若发现与当前代码不一致，先写差异和 ADR，再改实现；不能静默偏离。
