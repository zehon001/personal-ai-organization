# PAO 2.0 总体架构

- 状态：Draft for architecture review
- 对应产品规格：[product-spec.md](product-spec.md)
- 当前用途：目标架构与迁移边界，不代表现有实现已经具备这些能力。

## 1. 架构目标

PAO 2.0 是本机单 Owner 应用。架构优先保证：
- Bot 与 Conversation 的稳定身份不依赖 Agent。
- 聊天消息、附件和 Thread 由 PAO 持有。
- Agent 接入通过明确的 Adapter 契约隔离。
- 运行目录和数据目录有稳定根路径。
- Skills 保留完整目录语义。
- 删除和恢复是可追踪的生命周期操作。
- 核心代码只保留当前产品需要的领域，不提前建立任务、项目、审批和成长平台。

## 2. 目标组件边界

```text
┌──────────────────────────────────────────────────────┐
│ Presentation                                          │
│ Chat UI · Bot list/groups · Bot editor · Settings     │
└──────────────────────────┬───────────────────────────┘
                           │ local API / event stream
┌──────────────────────────▼───────────────────────────┐
│ PAO Application Core                                  │
│                                                      │
│ Bot Service      Conversation Service               │
│ Message/Thread   Attachment Service                  │
│ Skill Library    Workspace/Storage Settings          │
│ Execution Facade Agent Session Registry              │
└──────────────────────────┬───────────────────────────┘
                           │
┌──────────────────────────▼───────────────────────────┐
│ Agent Adapter Boundary                               │
│ DSH Adapter · Codex Adapter · future adapters        │
│ capability declaration · native session mapping      │
└──────────────────────────┬───────────────────────────┘
                           │
┌──────────────────────────▼───────────────────────────┐
│ Local Persistence                                     │
│ metadata DB · attachments · skills · runtime data    │
│ bot workspaces · logs · backup manifests             │
└──────────────────────────────────────────────────────┘
```

### 2.1 Presentation

- 以 Chat 为默认路由。
- Bot 编辑和全局设置是轻量辅助页面/抽屉。
- 不渲染 Project、Task Board、Approval Center、Knowledge Center 等独立领域入口。
- 消息活动状态由执行事件驱动，不单独维护一个任务管理产品。

### 2.2 Application Core

只包含第一阶段必需领域：
- Bot
- BotGroup（轻量分类）
- Conversation
- Message
- Thread
- Attachment
- Skill / BotSkillBinding
- AgentConnection / AgentBinding / AgentSessionMapping
- StorageSettings / WorkspaceSettings
- Execution / ExecutionEvent（服务运行生命周期，不等于业务 Task）

不应出现 Project、Project ACL、Task Board、Approval、Capability Marketplace、Growth Plan 等领域实体。

### 2.3 Agent Adapter

Adapter 是协议边界，不是将不同 Agent 强行包装成完全相同的产品。

公共能力以可选声明表达：
- connection discovery / health
- create native session
- resume native session
- send user input
- stream normalized events
- interrupt current turn
- inspect session
- close/delete native session（可选）
- image/file input（分别声明）
- skill discovery/load strategy
- working-directory support
- model/reasoning options discovery

不支持的操作返回明确的 UnsupportedCapability 错误。Adapter 不拥有 PAO Conversation 的权威历史。

## 3. 领域模型

### 3.1 Bot / BotGroup

```text
BotGroup
- id
- name
- sort_order
- created_at / updated_at

Bot
- id (stable UUID)
- name
- avatar_ref
- description
- persona_markdown
- behavior_markdown
- specialty
- group_id (nullable)
- workspace_override (nullable)
- lifecycle_state
- created_at / updated_at
```

BotGroup 是 Owner 可维护的轻量分类。Bot 不持有 Agent Binding；Agent 由当前 Conversation 的聊天输入区选择。Bot 不包含 project_id、task_queue、approval_policy 或 memory_center_id。

### 3.2 Conversation / Message / Thread

```text
Conversation
- id
- bot_id
- title
- state
- created_at / updated_at

Message
- id
- conversation_id
- thread_id (nullable)
- parent_message_id (nullable; quote/reply reference)
- role
- content_blocks
- delivery_state
- execution_id (nullable)
- created_at

Thread
- id
- conversation_id
- root_message_id
- title (nullable)
- state
- created_at / updated_at
```

消息内容采用有序 content blocks，至少支持 text、image、file、reference。工具活动作为受控事件投影，不把 Agent 私有原始 payload 当作用户消息。

### 3.3 Conversation Agent Selection / Session Mapping

```text
AgentConnection
- id
- adapter_type
- display_name
- endpoint_or_local_reference
- credential_reference (secret value outside ordinary DB)
- health_state

ConversationAgentSelection
- id
- conversation_id
- connection_id
- model_id
- thinking_level
- permission_profile
- capability_snapshot
- revision
- selected_at

AgentSessionMapping
- id
- conversation_id
- thread_id (nullable)
- agent_selection_id
- native_session_id (nullable)
- runtime_working_directory
- context_cursor
- resumable_state
- created_at / last_activity_at
```

Agent 选择属于当前 Conversation 的运行配置，不属于 Bot 人格/角色卡配置。用户在聊天输入区选择 Agent 后，Adapter 能力发现决定该 Agent 可选的模型、思考强度和权限。Conversation 可保留多条 Agent Selection 与 Session Mapping，以支持在不同 Agent 间切换；旧映射保留，直到用户清理或 Agent 原生会话策略到期。

### 3.4 Skill

```text
Skill
- id
- display_name
- source_type (agent_discovered | local_reference | git_import)
- source_uri
- managed_path (nullable)
- source_revision (nullable)
- content_digest
- availability_state

BotSkillBinding
- bot_id
- skill_id
- enabled
- created_at
```

Skill 的完整文件内容放在目录中，数据库只保存来源、索引和绑定。Agent Adapter 根据实际机制将 Skill 暴露给执行环境。

### 3.5 Attachment

```text
Attachment
- id
- storage_key
- original_name
- media_type
- byte_size
- sha256
- created_at

MessageAttachment
- message_id
- attachment_id
- display_order
```

附件通过引用计数或显式引用查询管理，不能随单条消息删除就误删共享文件。

## 4. 数据与文件系统布局

### 4.1 两个全局根目录

- PAO Data Root：应用配置和 PAO 拥有的数据。
- Bot Workspace Root：Bot 默认工作目录的父目录。

二者必须是独立设置项，可位于不同磁盘/目录。

默认路径：
- macOS：`~/Library/Application Support/PAO/`
- Windows：`%LOCALAPPDATA%/PAO/`
- Linux：`$XDG_DATA_HOME/pao/` 或 `~/.local/share/pao/`

Bot Workspace Root 默认建议 `~/PAO/workspaces/`，允许用户修改。

### 4.2 建议目录布局

```text
PAO Data Root/
├── config/
│   └── settings.json
├── database/
│   └── pao.sqlite                 # 仅在 SQLite ADR 通过后采用
├── bots/
│   └── <bot-id>/
│       ├── profile/
│       └── metadata.json
├── conversations/
│   └── <conversation-id>/
│       └── sessions/
│           └── <session-mapping-id>/
│               ├── runtime.json
│               └── events/
├── attachments/
│   └── <sha256-prefix>/<attachment-id>
├── skills/
│   └── <skill-id>/                # 仅 PAO 管理的导入副本
├── logs/
├── backups/
└── manifests/
    └── managed-files.json

Bot Workspace Root/
├── <bot-slug>-<bot-id>/
│   ├── AGENTS.md                  # 由 PAO 生成的 Bot 上下文/工作约定
│   ├── files/
│   └── .pao/
│       └── sessions/
└── ...
```

此布局是逻辑目标，不要求把所有文件都复制进一个大目录。Agent 原生状态仍由 Agent 自己管理；PAO 保存引用、运行元数据和可审计映射。

### 4.3 临时文件规则

- OS temp 仅用于短期中间文件、下载缓冲和可再生缓存。
- 任何需要跨重启恢复的内容必须在完成前原子移动到 Data Root 或明确的 Workspace。
- 每次测试运行设置独立 `PAO_TEST_DATA_ROOT` 与 `PAO_TEST_WORKSPACE_ROOT`。
- 测试启动生成 manifest，登记创建的目录、文件、进程和端口。
- 测试清理仅删除 manifest 中登记、无活动引用且位于测试根目录内的资源。
- 正式数据、用户工作区和凭据目录永远不能作为测试清理目标。

### 4.4 路径安全

- 目录路径必须绝对化并规范化。
- 对符号链接解析后验证真实路径仍处于允许根目录或用户明确授权范围。
- 拒绝路径穿越、危险根目录、应用自身数据根目录被选作 Bot 工作区（除非有明确的内部用途）。
- 目录移动采用 staging → copy → verify → switch → cleanup 的事务流程；失败时保留原路径并可回滚。
- 不允许因目录不存在就静默回退到系统 temp。

## 5. 数据库决策

当前 main 使用 PostgreSQL、FastAPI 和独立 Worker。PAO 2.0 不应在没有实测的情况下仅凭“单用户”就切换 SQLite。

必须完成一份数据库 ADR，比较：
- 本机安装和升级复杂度。
- 多进程并发写入与长事务行为。
- SSE 事件写入、聊天流式状态、执行队列一致性。
- 备份与崩溃恢复。
- schema migration 与离线恢复工具。
- 用户目录迁移和多实例运行约束。

建议候选：
- SQLite + WAL：更简单的本机分发，需约束写事务和单实例锁。
- PostgreSQL：已有实现复用程度高，并发能力更强，但需要管理服务与数据目录。

只有 ADR 和真实并发/恢复测试通过后，才能确定最终数据库。不要在产品规格阶段预先迁移。

## 6. 执行与事件流

执行是一段 Chat Turn，不是独立业务 Task。

```text
User Message
    │
    ▼
Conversation Service
    │ persist message + idempotency key
    ▼
Execution Facade
    │ validate Bot + Agent binding + attachment access
    ▼
Agent Adapter
    │ create/resume native session
    │ send input
    ▼
Normalized Event Stream
    ├── text_delta
    ├── tool_activity_summary
    ├── status
    ├── attachment_output
    ├── completed
    ├── interrupted
    └── failed
    │
    ▼
PAO Message / Execution Event persistence
    │
    ▼
SSE/WebSocket → Chat UI
```

事件必须有执行 ID、单调游标/序号、时间和去重键。客户端断线后按游标恢复。Adapter 将 Agent 原始事件规范化，但不得丢失排错所需的安全元数据。

## 7. Agent 上下文切换协议

### 7.1 Context Package

当目标 Agent 无法恢复原生 Session 时，PAO 生成可审查的 Context Package：
- Bot persona 与 behavior。
- Bot 已绑定 Skills 的名称、来源和可访问路径/加载说明。
- 当前 Conversation 的摘要。
- 最近 N 条相关主对话消息。
- Thread 根消息和该 Thread 完整或截断历史。
- 当前附件清单及可访问引用。
- 当前工作目录、关键文件索引（仅在权限允许且用户明确启用时）。
- 已完成/正在进行的执行摘要；不复制隐藏推理内容。

Context Package 必须带版本、生成时间、源消息游标、截断策略和摘要来源。用户可以预览切换摘要。

### 7.2 切换事务

1. 检查当前执行是否活动；默认先请求停止并等待终态。
2. 保留当前 Agent Session Mapping，不覆盖。
3. 检查目标 Agent 连接、模型和所需能力。
4. 生成 Context Package。
5. 创建或恢复目标 Native Session。
6. 将 Context Package 注入目标 Session；若 Agent 不支持结构化注入，使用其 Adapter 支持的安全方式。
7. 验证目标 Session 可接收下一轮消息。
8. 将 Conversation 默认 Agent Binding 指向目标绑定。
9. 失败则恢复旧绑定，旧 Session 不删除。

不保证内部思维状态、KV Cache、私有工具状态或未提交文件操作跨 Agent 迁移。

## 8. Skills 导入与加载

### 本地引用
- 选择技能目录，检查 `SKILL.md` 与目录结构。
- 保存 canonical path、权限状态和内容 digest。
- 不复制，不修改源目录。
- 每次执行前确认路径仍可访问；可选监测变更并提示刷新索引。

### Git 导入
- 拉取仓库/指定子目录到 staging。
- 校验来源、路径和大小限制。
- 保留完整目录结构与固定 commit SHA。
- 校验成功后原子移动到 Data Root/skills。
- 不执行导入脚本，不因导入而自动启用技能。

### Agent 已安装技能
- Adapter 只读发现宿主已安装技能。
- PAO 保存引用与发现来源，不接管宿主所有权。
- Agent 路径不可用时显示失效，不复制到 PAO。

## 9. 删除与数据生命周期

Bot 删除流程是有状态的可恢复操作：
- deleting → stop_active_execution → detach_session_mapping → remove_pao_records → cleanup_managed_files → completed/partial_failure

必须先产生删除预览。PAO 管理的 Bot 配置和关联记录按用户选择删除；外部工作目录默认保留；Agent 账号凭据和共享连接默认保留；Agent 原生 Session 仅在 Agent 提供删除能力且用户明确选择时删除。

所有文件删除使用 manifest 的 owner/type/path/digest 标识。删除失败要返回逐项清单，允许重试。不能以“已归档”代替用户要求的删除。

## 10. 安全边界

- Secret 存放在 OS Keychain/Credential Manager 或现有受保护凭据机制中；数据库只保存引用。
- 本机 API 默认 loopback；如需远程访问必须单独做威胁建模。
- Agent Adapter 连接和工具权限遵循 Agent 自身能力；PAO UI 不展示虚假的权限控制。
- 路径访问由服务端校验，不能只依赖前端文件选择器。
- 工具活动只显示安全摘要，过滤密钥、Token、个人文件内容和敏感参数。
- 外部 Skill/插件代码视为不可信内容；导入不等于执行，执行边界由 Agent/OS sandbox 决定。

## 11. 现有 PAO 的迁移策略

### 11.1 不直接在 main 上改造

2.0 在独立分支设计、评审和实施。当前 main 保持可回退基线，直到 2.0 明确达到切换条件。

### 11.2 先盘点，再重建

对当前 main 的模块逐项分类：
- Keep：真实聊天、附件、Agent Adapter 中经过验证的通用实现。
- Rebuild：Bot 配置、Workspace 目录管理、Skills 导入/绑定、Session 映射中与新模型不符的部分。
- Remove：Project、Task Board、Approval Center、Capability Center、Demo Packs、成长/自动化和示例业务特判。
- Defer：Memory、Knowledge、Growth、Bot Collaboration。

分类依据是产品规格和代码/测试证据，不以文件名猜测。禁止保留废弃 API 兼容别名、双轨模型和旧 UI 隐藏入口。

### 11.3 数据保全

- 先列出现有数据库、工作目录、附件、Bot、Conversation、凭据引用和审计数据。
- 真实 Owner 数据不得被测试清理脚本触碰。
- 迁移通过离线导出/转换/导入工具执行。
- 转换后校验 Bot 数、消息数、附件哈希、Session 映射、文件清单。
- 原始数据快照只读保留，只有用户明确决定清理时才删除。
- 新 schema 不应包含旧 Project/Task 等已删除领域；历史恢复格式可以存在于离线迁移工具，不进入正式运行时。

## 12. 实施前技术 ADR 清单

必须在进入实施前完成：
1. 数据库选型 ADR（SQLite vs PostgreSQL）。
2. Desktop 本机服务与多进程生命周期 ADR。
3. Agent Session 恢复/切换契约 ADR。
4. Thread 上下文隔离与主聊天摘要规则 ADR。
5. Data Root / Workspace Root 迁移与目录安全 ADR。
6. Skills 来源、更新与 Agent 加载 ADR。

## 13. 架构验收门槛

- Bot、Conversation、Message 不依赖 Project 或 Task 实体。
- PAO 能在无 Project、无 Demo 数据的空环境中启动并完成聊天。
- DSH 和 Codex 的公共契约不强迫二者支持相同私有能力。
- 正式数据不落入临时目录。
- Agent 切换失败不丢失旧会话或 PAO 聊天记录。
- Thread 上下文不混入不相关的主聊天后续消息。
- Skill 目录结构和脚本完整保留，加载由 Adapter 实施。
- 删除 Bot 不误删外部工作目录、Agent 凭据或共享连接。
- 测试清理严格受测试根目录与 manifest 限制。
- 产品原型、产品规格、架构 ADR 和验收标准评审通过后，才允许开始产品实施。
