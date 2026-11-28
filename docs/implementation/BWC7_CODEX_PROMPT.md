# Codex 开工提示词：BWC-7 Workspace 与 Agent 文件能力

请在 personal-ai-organization 仓库执行 BWC-7，严格依据 docs/implementation/BWC7_WORKSPACE_FILE_GATEWAY.md。

先读取 AGENTS.md、STATUS、PLAN、TRACEABILITY、DECISIONS、BWC-0～6 报告和本规格。核对当前 main SHA、git status、现有调用方、数据库迁移、四名 Bot 的 bot_workspaces 与 bot_workspace_bindings、两套真实目录、DSH workspace/session cwd 和 Artifact 引用。

本次目标是：
1. 统一 Studio 工作文件与组织工作区为一个 canonical Bot Workspace Binding/Root。
2. 安全盘点并可逆迁移已有数据。
3. 建立 Workspace File Gateway，提供受控文件浏览、读取、上传、下载、版本化写入和回收站。
4. 统一 Task/Chat 文件产物与 Artifact provenance。
5. 让聊天显示真实已提交的文件产物。

绝对约束：
- 不删除或覆盖旧目录；先 inventory、manifest、hash、dry-run。
- 不改变既有 Agent Session 的 cwd、native workspace ID 或 Session ID。
- 新 Session 才使用 canonical resolver。
- 不创建第三张竞争性的 Workspace Binding 表。
- Agent 不能默认读写其他 Session、其他 Bot、Task 或项目源码。
- identity、memory、knowledge、skills 不允许 Agent 文件工具写入。
- 文件系统操作必须经过 descriptor-relative/no-follow Gateway、capability、ACL、quota、内容检查和审计。
- 不启用 DSH workspace-write、Shell、任意 MCP、danger-full-access 或 file_access=true。
- 先实际核验 DSH 是否支持 per-session PAO scoped tool provider。任何关键能力无法证明，就保持 DSH 空工具集，把 Agent 文件工具标为 unsupported，先完成 Owner UI。
- Dolphin 生产资源只读。
- 保留 BWC-0～6 兼容性和现有历史数据。

按 BWC-7.0 至 BWC-7.6 推进。DSH tool gate 只阻塞 Agent 工具，不得阻塞 Workspace 统一、迁移、Gateway、Owner UI 和 Artifact。每个里程碑完成后执行验证、更新 STATUS/TRACEABILITY/DECISIONS 和阶段报告，再继续下一阶段，无需每个小任务询问。

必须有真实测试：路径穿越、symlink/hardlink/race、跨 Bot、跨 Session、Chat/Task 越权、配额、capability 撤销、Artifact hash、迁移中断/rollback、备份恢复。真实 DSH 测试使用 PAO_BWC7_LIVE=1 和独占临时目录；fixtures 不算 live pass。运行 Ruff、pytest、OpenAPI、ESLint、TypeScript、Vite build、Playwright。跳过测试不能标记通过。

首次执行动作：
1. 汇报当前 Git 基线和工作区状态。
2. 生成四名 Bot 的 workspace inventory，不输出文件正文、Secret 或绝对个人路径。
3. 运行现有回归基线。
4. 实测 DSH extension 的 per-session scoped tool 能力并写 capability matrix/ADR。
5. 然后实施 BWC-7.1，不要只写计划。

每次暂停前更新 STATUS，写清已完成、验证证据、未完成、阻塞和下一条可执行命令。最终报告区分 Owner UI 文件管理、真正启用的 DSH Agent tools、unsupported 能力和未完成项。现在开始。
