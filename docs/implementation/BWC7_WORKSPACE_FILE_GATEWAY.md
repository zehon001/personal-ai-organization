# BWC-7 统一 Bot Workspace 与受控文件能力

基线：main，BWC-6 已完成。目标：消除 Studio 工作文件与组织工作区的双重根目录，建立唯一权威 Bot Workspace，并让 Owner 和（仅在安全能力得到证明后）Agent 能在明确授权范围内读写文件、产生可追溯 Artifact。

## 0. 核心决策

1. 每个 Bot 只有一个 canonical logical Workspace Binding 和一个根目录。Studio 配置、组织工作区管理、DSH Session、备份和文件浏览必须引用同一个 Binding。
2. 现有 bot_workspaces 与 bot_workspace_bindings 的数据都必须保留。先审计调用方，决定 bot_workspaces 是设置扩展还是兼容视图；不得再让两张表各自决定生效路径。
3. 现有两套物理目录均视为用户数据。不得直接合并覆盖、移动删除或改变既有 DSH Session 的 cwd。必须先清点、manifest、哈希、冲突归档、可回滚迁移。
4. Bot 长期资料与 Chat/Task 执行目录分离。每个 Conversation 和 Task Run 有独立目录；默认不能读取其他 Session 的内容。
5. PostgreSQL 是 Workspace Binding、授权、Artifact、记忆、知识和 Skill 的事实源。文件系统是受控工作资料和产物存储，不得复制出第二套可任意编辑的记忆/知识真源。
6. 当前 DSH 使用 pao-chat、read-only、空工具集。不得打开 workspace-write、Shell、任意 MCP、danger-full-access 或 file_access=true 来图省事。
7. 只有证明 DSH 支持按 Session 注入、绑定、审计、撤销的 PAO 文件工具后，才允许 Agent 直接调用。否则保持 DSH 无工具，先完成 Owner 文件管理和 Artifact 流程，并明确标记 Agent 文件工具 unsupported。
8. 文件成为 Artifact 必须经过 Gateway 提交、内容检查、哈希和来源登记；模型说“已创建”不算证据。
9. Dolphin 生产项目及业务资源保持只读。

## 1. 当前实现基线与问题

需要审计的模块：
- apps/api/bot_workspaces.py：Studio 目录选择、bot 专属子目录、AGENTS/PERSON/TASK/STATE/memory 文件、项目沙盒、工作区构建。
- apps/api/managed_workspaces.py：bot_workspace_bindings、组织根目录、profile/memory-export/knowledge/shared/sessions/artifacts/tmp、descriptor-relative 路径检查、配额和归档。
- apps/api/agent_sessions.py：当前 Session allocate 使用 managed_workspaces.execution_directory 生成 DSH cwd。
- apps/api/dsh_agent.py：桌面 DSH 私有 socket、workspace/session RPC、权限和 cwd 校验。
- apps/api/task_agent.py：Task Session 与 agent-result.md 交付。
- apps/web/src/WorkspacePanel.tsx、AgentPanels.tsx、LocalChat.tsx：当前工作区和 Agent UI。

已知问题：
A. Studio 的 bot_workspaces 设置目录与 managed_workspaces 的 canonical binding 根目录不是同一个权威来源。用户选择 Studio 目录后，Agent Session 实际 cwd 仍由 managed_workspaces 决定。
B. UI 同时出现 Studio 工作文件和组织工作区，容易误认为是同一个根目录。
C. managed_workspaces 仅允许浏览 profile/shared，缺少安全的 Agent 文件读写 Gateway。
D. DSH 当前空工具集，拥有 cwd 不代表 Agent 能读写文件。
E. Task 的 agent-result.md 是专用交付路径，还没有统一的文件提交与 Artifact provenance 流程。

## 2. BWC-7 范围与非目标

范围：Workspace 统一模型、根目录解析、可逆迁移、文件安全网关、Owner 文件浏览/上传/下载/回收站、按 Session 的文件授权、Artifact 统一登记、聊天产物卡片、备份恢复、审计与回归。

非目标：重做 Memory/Knowledge/Skill、自动反思、跨 Bot 直接共享、远程多用户、云同步、Dolphin 源码写入、任意 Shell/MCP、全盘文件访问。

## 3. 统一 Workspace 逻辑结构

建议 canonical root：

    <bot-root>/
      .pao/
        workspace.json
        manifests/
        trash/
        migration-conflicts/
      identity/
        AGENTS.md
        PERSON.md
        profile-vN.json
        profile-vN.sha256
      memory/
        README.md
        exports/
      knowledge/
        README.md
      skills/
        README.md
      shared/
        inbox/
        reference/
      sessions/
        chat/<conversation-id>/<epoch>/
          input/
          output/
          tmp/
          STATE.md
        task/<task-run-id>/
          input/
          output/
          tmp/
          STATE.md
      artifacts/<artifact-id>/
        content
        manifest.json
      reports/

规则：
- identity 由系统生成，Agent 不可修改。
- memory/knowledge/skills 的真源仍在数据库/Registry，文件只允许只读导出和固定版本副本。
- shared/reference 对 Agent 只读；inbox 的内容须 Owner 显式导入和授权。
- Session input 只读；output 通过 Gateway 写入；tmp 可写但有配额和清理策略。
- Chat 与 Task 子目录互相隔离；不同 Chat Session 也互相隔离。
- Artifact 提交后不可变，修改生成新版本。
- STATE.md 是工作进度辅助文件，不是任务状态或长期记忆的真源。

## 4. Canonical Binding 与 Resolver

优先演进现有 bot_workspace_bindings，不新增第三张根目录绑定表。增加必要字段：configured_parent、canonical_root_path/root locator、generation、schema_version、migration_state、migration_id、manifest_hash、storage_policy。

bot_workspaces 经过调用方审计后只保留会话标题、reuse_session、archive_after_run 等偏好，目录字段改为兼容输入/展示，不能独立决定执行根目录。

新增唯一 Workspace Resolver，例如 workspace_domain.resolve_binding(conn, bot_id)，统一供：
- bot_workspaces view/save/build/prepare
- managed_workspaces binding/execution_directory/files/archive/cleanup
- DSH create/resume
- Studio UI
- Artifact、备份和恢复

Resolver 返回 binding id、generation、canonical root、configured parent、状态、legacy paths 和 migration state。所有新 Chat/Task Session cwd 必须由它产生。既有 Session 保留旧 cwd 和原生 ID；若旧路径丢失则标记 needs_reset，禁止悄悄换目录。

## 5. 旧目录盘点与可逆迁移

对四名 Bot 分别清点：
- bot_workspace_bindings 与 bot_workspaces 数据；
- configured parent、active/default/built path；
- DSH workspace ID、Session cwd projection；
- 目录是否存在、owner/mode、symlink/hardlink、文件类型、大小、mtime、SHA-256；
- Chat/Task Session、Artifact 引用；
- 备份状态。

只输出相对路径、分类、大小和 hash；不得把文件正文、凭据、绝对个人路径写进 Git。

迁移步骤：
1. dry-run 生成 manifest。
2. 分类 identity、用户资料、Session 文件、Task 输出、Artifact、memory export、unknown。
3. 同路径同 hash 可去重并记录来源；同路径不同 hash 必须进入 migration-conflicts，不覆盖。
4. 先复制，再核验 SHA-256、mode、owner。
5. 原子更新 canonical binding 与 generation。
6. 旧目录转只读保留，不删除。
7. 提供 apply、verify、rollback；rollback 恢复 DB pointer 并保留两边数据。
8. 同 migration id 与相同 source hash 重试必须幂等；源 hash 改变则要求新 plan。
9. BWC-7 不提供物理删除旧根目录的操作。

Studio 目录选择的是 parent，系统在其中创建 bot 专属子目录。UI 必须分别显示 parent 和实际 canonical root，不能把 parent 误标为 DSH cwd。

## 6. Workspace File Gateway

新增唯一文件服务，例如 apps/api/workspace_files.py。其他业务模块禁止自行拼接用户路径读写 Bot Workspace。

必须使用 descriptor-relative 文件操作：
- root fd + O_DIRECTORY + O_NOFOLLOW；
- 每一级通过 dir_fd 打开；
- 拒绝 dot/dotdot、绝对路径、反斜杠、NUL、路径归一化冲突；
- 拒绝 symlink、hardlink、FIFO、socket、device；
- 校验 owner、mode、nlink、文件大小、目录深度、条目数和总配额；
- 写入采用同目录临时文件、fsync、原子 rename；
- 文件打开后基于 fstat 再校验，避免 TOCTOU；
- macOS 上验证具体 flag 行为，不能为了通过测试删除 no-follow 检查。

### 操作契约

|操作|Owner UI|Agent|
|---|---|---|
|list/stat|允许|授权范围内允许|
|read_text|允许，默认最大 1 MiB|授权范围内允许|
|read_binary|下载|默认禁止|
|create_text|允许|仅通过 scoped capability|
|replace_text|创建新版本|仅通过版本化操作|
|move|同根目录且无冲突|初期禁止|
|delete|移入 trash|禁止|
|restore|Owner only|禁止|
|upload|Owner 显式上传至 quarantine|禁止|
|download|重新校验 ACL|禁止任意路径下载|

拒绝通用任意路径 write API。Agent 写入协议必须先 staging，再检查内容、配额、hash、授权，最后原子提交并写审计。文件内容不能写入日志。

### Capability

每次 Agent 文件操作都需要服务端签发的短期 capability，绑定 Owner、Bot、Project、Workspace Binding ID/generation、Session、Invocation、Task/Conversation、允许的逻辑根、操作集合和过期时间。

前端传来的 bot_id/session_id/path 不能单独构成授权。每次操作都重新检查 Bot lifecycle、项目 ACL、Binding generation、Invocation 状态和 capability 撤销状态。

### 审计

新增 append-only workspace_file_operations，字段包括 operation id、owner/bot/project、binding/generation、session/invocation/task/conversation、actor、operation、logical path、byte count、hash、policy decision、status、timestamp、runtime tool call id。不得记录文件正文、Secret、绝对路径。

## 7. DSH 文件工具能力 Gate

先审计当前安装 DSH Desktop 的受支持扩展协议：
- 是否可仅为当前 Session 注册 PAO tool provider？
- tool call 是否携带可验证的 session/request identity？
- 每次调用是否可检查短期 capability？
- 能否审计参数摘要、授权决定、结果和 tool call id？
- Session 运行中能否撤销工具授权？
- 能否保证该工具不能被其他 DSH Session 调用？
- 是否无需启用 Shell、通用 MCP、浏览器或任意文件工具？

全部通过才注册最小工具：
- pao_workspace_list
- pao_workspace_read_text
- pao_workspace_create_text
- pao_workspace_replace_text
- pao_artifact_promote

若任一必要条件不通过：
- 保持 pao-chat 空工具集和 read-only。
- Agent file tools 标记 unsupported。
- 完成 Owner-mediated 文件 UI、上传下载和 Artifact 管理。
- 不得通过 shell 命令、任意本地 HTTP endpoint 或通用 MCP 伪装 Gateway。
- 该 Gate 只阻塞 Agent 工具，不阻塞其余 BWC-7 工作。

## 8. Artifact 统一生命周期

复用现有 artifacts，不建第二套 Artifact Registry。必要时新增 artifact_sources：
- artifact id/version
- bot/owner/project
- workspace binding + generation
- logical source path
- source file operation id
- Agent Session/Invocation/Task Run/Conversation/message
- SHA-256、size、MIME、created_at
- validation status、visibility、promotion actor/reason
- supersedes_artifact_id

只有当前 Session 的 output 文件可以由该 Session promote。Promotion 时再次核验文件仍存在、hash 相同、regular file、single link、size 合规。Artifact immutable，编辑生成新版本。Bot private 默认不公开到 Project，Owner 显式分享后才改变可见范围。

将 task-agent 现有 agent-result.md 适配为公共 Artifact promotion 路径，保持旧 API 返回兼容。

## 9. API 草案

按当前 /api/v1 风格调整命名，但保留语义：
- GET /bots/{bot_id}/workspace：唯一 canonical binding、root 状态、容量、迁移状态。
- PATCH /bots/{bot_id}/workspace：修改 parent/preferences；换根只能创建 migration plan。
- POST /bots/{bot_id}/workspace/migrations/plan
- POST /bots/{bot_id}/workspace/migrations/{id}/apply
- GET /bots/{bot_id}/workspace/migrations/{id}
- POST /bots/{bot_id}/workspace/migrations/{id}/rollback
- POST /bots/{bot_id}/workspace/verify
- GET /bots/{bot_id}/workspace/files?path=
- GET /bots/{bot_id}/workspace/files/content?path=
- POST /bots/{bot_id}/workspace/files (typed create)
- POST /bots/{bot_id}/workspace/files/{operation_id}/commit
- POST /bots/{bot_id}/workspace/files/{operation_id}/cancel
- POST /bots/{bot_id}/workspace/upload (Owner quarantine)
- GET /bots/{bot_id}/workspace/download
- POST /bots/{bot_id}/workspace/trash
- POST /bots/{bot_id}/workspace/trash/{id}/restore
- GET /bots/{bot_id}/workspace/activity

所有写接口要求 Idempotency-Key。拒绝公开任意命令、cwd、环境变量和路径执行接口。OpenAPI 快照必须同步更新。

## 10. UI

Bot Studio 只保留一个 Bot Workspace 入口：
- Overview：Ready/Degraded/Migration Required、parent、effective root、used/quota、last verified。
- Files：breadcrumb、逻辑路径、类型、大小、修改时间、预览、上传、下载、trash/restore。
- Sessions：Chat/Task 目录只读浏览或按权限下载，不得默认跨 Session 查看。
- Artifacts：版本、来源、hash、验证状态。
- Activity：文件操作和迁移事件。
- Access：Agent/Owner 可访问的逻辑范围和权限。

不再并列展示“Studio 工作文件”和“组织工作区”作为两个 Bot 根目录。原有 Studio 文件配置可作为同一 Workspace 的偏好区或兼容迁移入口。

Chat 中只有 Gateway 已提交且 Artifact promotion 成功的文件才显示 Artifact Card。显示文件名、MIME、大小、版本、来源 Bot、Task/Session 和验证状态。Markdown 预览禁止执行 HTML/脚本。区分 Agent 文字声明与真实文件提交回执。

## 11. 里程碑

### BWC-7.0 Inventory + DSH tool capability
检查当前 main、测试基线、四 Bot 两套目录、DB、DSH cwd、Artifact 引用。实测 DSH extension tool registration 能力，输出能力矩阵和 ADR。未通过 Gate 不写 Agent tool integration。

### BWC-7.1 Canonical workspace
建立唯一 resolver 和 canonical binding。Studio 与 organization API 返回同一 binding id/root。新 Chat/Task Session 使用 resolver 路径；旧 Session 不变。

### BWC-7.2 Reversible migration
dry-run manifest、hash、冲突处理、apply/verify/rollback。旧目录只读保留，不删除。

### BWC-7.3 File Gateway
安全 descriptor-relative list/stat/read/create/versioned replace/upload/download/trash/restore。Capability 与 audit。Owner UI 可操作。

### BWC-7.4 DSH file tools or explicit fallback
Gate 通过才注册最小工具并做真实 DSH E2E；否则 DSH 保持空工具集，Agent file tools 标 unsupported，Owner UI 继续交付。

### BWC-7.5 Artifact + UI
统一 Artifact promotion，Task agent-result.md 走公共路径；Chat Artifact Card、预览下载、Workspace UI、Activity。

### BWC-7.6 Backup/restore + regression
空目录恢复 manifest/hash；运行完整 BWC-0～6 回归；更新 OpenAPI、STATUS、PLAN、TRACEABILITY、DECISIONS 和报告。

## 12. 必须测试的安全负例

路径穿越、绝对路径、反斜杠、NUL、Unicode 归一化冲突、symlink、hardlink、symlink race、FIFO/socket/device、owner/mode 错误、深度/条目/文件/总配额、stale generation、capability revoked、Bot paused/archived、Session A 访问 Session B、Chat 访问 Task、Bot A 访问 Bot B、写 identity/memory/knowledge/skills、读取 Secret/绝对路径、越权 Artifact promotion、hash 被替换、幂等 key payload 冲突、迁移中断/rollback、备份缺失/多余/篡改、恶意 Markdown/HTML、文件中的 prompt injection。

## 13. Definition of Done

- 四名试点 Bot 各自只有一个 canonical binding/root resolver。
- Studio 与 Organization Workspace 展示同一 Binding。
- 两套旧目录有 inventory manifest，迁移可 dry-run/apply/verify/rollback，旧目录仍完整保留。
- 新 Chat/Task Session 使用 canonical root 下的隔离目录。
- File Gateway 采用 descriptor-relative/no-follow，具备配额、内容检查、原子提交和审计。
- Owner 可以浏览、读文本、上传、下载、trash/restore。
- DSH 文件工具要么真实 per-session capability E2E 通过，要么明确 unsupported 且仍禁用。
- Artifact 具有来源、hash、版本、不可变性和 ACL。
- Chat 只显示真实提交的 Artifact。
- 跨 Bot、跨 Session、Chat/Task 隔离负例通过。
- Workspace 备份恢复 hash 一致。
- BWC-0～6 回归通过，历史消息、Profile、Session、Artifact 不丢失。
- Dolphin 生产资源全程只读。

## 14. 交付文件

docs/discovery/bwc7-workspace-inventory.md  
docs/discovery/bwc7-dsh-tool-capability.md  
docs/implementation/BWC7_WORKSPACE_FILE_GATEWAY.md  
docs/implementation/DECISIONS.md  
docs/implementation/PLAN.md  
docs/implementation/STATUS.md  
docs/implementation/TRACEABILITY.md  
reports/milestone-BWC-7.0.md 至 milestone-BWC-7.6.md  
SQL migrations、Workspace Resolver、Migration、File Gateway、Audit、Artifact integration、OpenAPI、UI、tests、screenshots。

本规格不推翻 BWC-0～6。任何偏离必须记录 ADR，且不得降低数据保留和安全要求。
