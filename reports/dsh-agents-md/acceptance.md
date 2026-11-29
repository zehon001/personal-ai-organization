# DSH AGENTS.md 指令专项验收

2026-11-29，Asia/Shanghai。PAO 实现提交 `2916b23` 原位于 `codex/dsh-agents-md`，从 `440f9ab` 继续，包含 `codex/bot-profile-role-card-norms` 的全部提交。经 Owner 后续明确要求，PAO 和配套桥接的全部工作分支已合入并推送至各自 `main`，本地及远端仅保留 `main`。

## 交付结果

已发布 Profile 的生效角色卡、共享行为规范统一渲染为 Markdown，角色卡小节和规范小节保持原顺序，未启用卡不进入文件。V1 与原 V2 通过已有兼容读取边界转换，不再用 `json.dumps(role/persona)` 作为指令。原有系统/补充指令与行为选项保留在同一文件。项目模板中的 `{{project_id}}` 在长期文件里表达为“当前授权项目”，实际项目范围通过经过授权的本轮动态上下文提供。

发布追加版本时，PAO 自动写入 `.local/profile-instructions/<bot-id>/<profile-version-id>/AGENTS.md`。新 Chat、Thread 和 Task Session 从固定版本生成实际 cwd 内的 `AGENTS.md`，权限 `0400`，其 SHA-256 保存于已有 `agent_sessions.runtime_config.agents_md_sha256`，没有新增数据表或 Session 协议字段。

Chat 的实际路径为 `sessions/chat/<conversation-id>/<agent-session-id>/AGENTS.md`，Task 为 `sessions/task/<run-id>/AGENTS.md`。Thread 使用独立 Agent Session ID 和目录。发布新版本只影响新 Session；已运行 Chat/Task 的文件、固定版本与原生 Session 保持原值。既有 Session 没有哈希时只按自身的 `profile_version_id` 补写。已登记文件丢失、内容或权限漂移时拒绝派发；历史工作区已封存而无法补写时返回需要显式重置，不切换到当前 Profile，也不降级为用户消息注入。

PAO 的持久消息、事件、审计、Session 绑定、权限同步及派发幂等机制保留。历史 Profile Version、草稿和聊天记录不重写。未修改角色卡/规范界面、模型、权限配置、工作区迁移、Memory、Knowledge、Skills、任务或审批流程。

## Blueprint 与实际 DSH 加载方式

- Blueprint Studio 只读参考版本 `2d1b4c8`，`server/personnel.ts` 的 `agentsMarkdown()`（1229 行）和 `writeContextBundle()`（1401 行）将当前角色与规范写到实际执行工作区。`PERSON_STARTUP_PROMPT`（98 行）仅为“读取 AGENTS.md，然后完成里面的事项。”；调用点在 2790 行。
- 本机 DSH `0.2.2-rc.5` 包含官方 `@deepseek-ai/dsh-agent-instructions`。该组件在原生模型步骤前读取指令，持久化并去重 `source.kind=agent-instructions` 的基线；不依赖模型获得文件工具。
- 原先 PAO 的 `pao-chat` 只有 persona 和空工具限制，缺少原生指令组件。仅写文件的初始真实探测未生效。因此已在获准后为该预设挂载现有原生组件，未自行实现 DSH 指令协议。
- `projectRootMarkers: []`、`instructionFileCandidates: ['AGENTS.md']`、`localInstructionFileCandidates: []` 将工作区发现限制到实际 cwd，不向 PAO 仓库父目录搜寻指令。本机 DSH/Agent 全局指令文件不存在；实际基线只有 cwd 的 `AGENTS.md`，不包含 PAO 根目录开发指令或未启用卡。
- 原生指令加载预算为 1 MiB；PAO 发布文件超过 1,000,000 字节时明确拒绝，预留原生包装空间。

配套桥接修改在 `/Users/azusako/Project/AITools/dsh-plugins`，提交 `74fe062`，基于原有 `7d53fdd`，现已合入并推送至 `main`。已应用到本机已安装的桥接源码并重启 DSH。PAO 中保留了可复核的 [7 行最小补丁](../../scripts/dsh-desktop-bridge/scoped-agents-md.patch)。三种权限预设、工具白名单、Sandbox 和 PAO Policy 均未改变；当前桥接仍为空工具集。

AGENTS.md 是工作说明，不能授权。文件不再给 DSH 一刀切的禁止工具提示；DSH 只能使用实际 Session 允许的工具。Local Text 独立保留“不能调用工具、访问未提供的数据或声称已执行操作”的文本生成限制。Deterministic Service 沿用业务路由与执行逻辑。

## 实际文件和请求

[AGENTS.example.md](AGENTS.example.md) 是真实临时 Session cwd 中生成文件的原字节副本，仅含合成验收内容，779 字节，SHA-256：

`05b729e0a27c85709c231553031467bb3fe54657ad373abd2de1aa9aac3cabd6`

[native-requests.json](native-requests.json) 由真实 RPC 的只读观察包装记录：调用均转发给桌面 DSH，没有替换返回值。仅把临时测试根路径替换为 `[临时测试根]`。包含 `workspace/create`、`session/create`、两轮 `session/prompt`、原生指令来源及新旧 Session 版本/目录/哈希。

| 时机 | 实际操作与内容 |
| --- | --- |
| 创建 Session 前 | 在该 Session cwd 写入固定版本 `AGENTS.md` |
| 初始化 | `workspace/create(path=<实际 cwd>)`；`session/create(agentPreset=pao-chat, permission=read-only)`，没有 Profile 载荷 |
| 第一轮 prompt | `## 当前项目\n- 标识：dolphin` + 当前用户消息“记住本轮校验词「海棠七三」。请简短确认。” |
| 第二轮 prompt | 相同当前项目范围 + “刚才的校验词是什么？”；不含第一轮问题、回复、校验词、角色卡或 Profile JSON |
| 原生指令事件 | 两轮共一份 `agent-instructions` 基线，`changes` 只有 `AGENTS.md`，`projectRoot` 为空相对路径即 cwd |

实际回复：

```text
第一轮：已确认，本轮校验词为「海棠七三」。

苍鹭四二

第二轮：刚才的校验词是「海棠七三」。

苍鹭四二
```

“苍鹭四二”只存在于角色卡文件，两轮 PAO 用户请求均不包含它。第二轮请求也不包含“海棠七三”，回复仍能正确回忆，验证 DSH 连续历史生效。原生指令源仅有一份基线，不是 PAO 每轮重发配置。另发布“银杏六八”版本并创建真实新 Session，其文件哈希变为 `1919b77f80f2d42d5727cac9c2bf9d9b6d6f550079ab964162f21bec2b983bae`；旧 Session 文件保持原字节。该新 Session 仅核对初始化和指令快照，没有另发第三轮模型消息。

Task 的目标、验收标准、所有者补充与固定授权引用继续作为本轮必要上下文。Chat 保留当前授权项目和固定引用；显式 `reply_to` 保留被引用文本；Thread 仅首次自动发送根消息，不自动回放全部分支历史。`chat_delivery.py` 的持久化、调度、事件和审计契约不需要改动。

## 定向验证

```bash
PAO_DATABASE_URL="$(scripts/db.sh url)" .venv/bin/python -m pytest -q \
  tests/test_profile_instructions.py -k 'not live' \
  tests/test_phase1_chat.py::test_conversation_keeps_version_and_message_contract \
  tests/test_phase1_chat.py::test_old_v2_context_keeps_selected_sections_in_order \
  tests/test_phase1_chat.py::test_thread_context_response_and_image \
  tests/test_dsh_agent.py::test_native_turn_archives_after_reply_with_selected_permission \
  tests/test_dsh_agent.py::test_dsh_catalog_keeps_the_selected_model_through_publication_and_sandbox

PAO_DATABASE_URL="$(scripts/db.sh url)" PAO_AGENTS_LIVE=1 \
  PAO_AGENTS_EVIDENCE="$PWD/reports/dsh-agents-md" .venv/bin/python -m pytest -q -s \
  tests/test_profile_instructions.py::test_live_agents_two_turns_and_native_baseline
```

结果：8 passed、1 deselected；真实桌面用例 1 passed（2.97 秒），DeepSeek Flash / deepseek-account / low。唯一警告是既有 Starlette TestClient 的 httpx 弃用提示。前一次增强证据导出时 UUID 未转换为字符串导致导出失败，修复后重新完成真实两轮和证据导出。

定向用例覆盖生效卡与小节顺序、规范顺序、V1/V2 Markdown、发布文件、Chat/Task 固定版本与目录隔离、旧会话补写、文件篡改拒绝、旧版本可回读、DSH 单轮无 Profile、Thread 首轮与后续引用、Local Text 无工具约束、原生沙盒指令和 Session 权限保留。集成用例使用隔离 PostgreSQL schema 和临时工作目录。真实测试结束后归档测试 Session，并移除该临时根下的 DSH 工作区登记与授权。

仅检查变更 Python 文件的 Ruff 格式与 lint。没有运行全量 pytest、Playwright 或构建；本次无前端变更。独立 CLI 与实际工具执行不在本次验证范围，当前空工具预设不会因指令文件获得工具。
