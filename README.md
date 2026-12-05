# 个人 AI 组织

中文、本机单 Owner 的组织控制台。首次启动创建空白组织。总助手、Dolphin 报表与排查、跨项目 SDK 客服由 Owner 显式安装示例包。左侧「知识进化」集中查看经验、Skill、采用与反馈。右上角的数据模式可切换到独立的 DEMO 展示。

## 规划版本

项目当前按 V2 工程规格书实施和验收。V1 规划书作为补充参考，用于理解产品愿景、成员协作场景和控制台交互。两版有差异时，以 V2 为准。

[V2 工程规格书](Personal_AI_Organization_V2_Spec/README.md) · [当前实施计划](docs/implementation/PLAN.md) · [V1 规划书](docs/references/v1/README.md)

## 运行

本机已安装 Node 24、Python 3.12 虚拟环境及 PostgreSQL 17。根目录执行：

```sh
./scripts/dev.sh
```

浏览器打开 http://127.0.0.1:5173。API 文档在 http://127.0.0.1:8875/docs。脚本启动开发库、API、Task Worker、Web 和独立的 Chat Worker。Ctrl-C 结束该次启动的应用进程。数据库单独使用 `scripts/db.sh stop` 关闭。只绑定本机，PostgreSQL socket 位于权限为 0700 的 .local 目录。

以下准备命令适用于独立开发实例。新 checkout 使用 Python 3.12+ 和 Node 22.12+。macOS 可通过 Homebrew 安装 postgresql@17，其他环境可指定 PAO_PG_BIN 为 PostgreSQL 17 的 bin 目录。已有专用 PostgreSQL dev 库可设 PAO_DATABASE_URL 跳过本地集群初始化。空白数据库直接启动。API 和 Worker 仅准备组织基础。旧开发库需要将一致快照显式离线导入独立目标库。开发数据和 Workspace 的恢复验证见 [A5 验收](reports/agent-agnostic/A5-acceptance.md)。

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
npm --prefix apps/web ci
./scripts/dev.sh
```

## 空白组织与历史数据

在「项目」创建项目及授予成员，在 Studio 的「组织权限」发布 Profile 的项目范围上限。运行目录提供实例登记和启停，Bot 的运行绑定独立发布。设置中的演示包可以预览、安装和升级，其资源来源可通过安装记录回查。

用 `scripts.backup --workspace-output` 为历史库或基线 111 生成数据库和文件归档，包含产物原代次及各 Profile 版本和草稿引用的自定义头像。将 `PAO_DATABASE_URL` 指向新的本机数据库，使用 `.venv/bin/python -m scripts.import_history --help` 查看备份、文件清单及 SHA-256 参数。导入提交前复核约束和指纹。启动恢复后的组织时，把 `PAO_WORKSPACE_ROOT` 和 `PAO_AVATAR_ROOT` 都设为导入时的 `--workspace-root`，头像从该目录下的 `bot-avatars` 读取。旧组织自定义过头像目录时，备份进程使用原组织的 `PAO_AVATAR_ROOT`。 [数据保留与切换标准](docs/implementation/A3_A6_FINAL_ROADMAP.md#a5-空白安装与-demo-pack)

## Bot Studio 与聊天

### 本机 Codex

使用已经通过 ChatGPT 登录的本机 Codex CLI `0.173.0-alpha.4.1`。在同一项目根目录的两个终端采用相同的私有状态目录。先启动 Codex App Server。

```sh
export PAO_CODEX_STATE_DIR="$PWD/.local/codex"
mkdir -p -m 700 "$PAO_CODEX_STATE_DIR"
.venv/bin/python -m scripts.codex_app_server --transport unix
```

第二个终端设置相同的 `PAO_CODEX_STATE_DIR`，执行 `./scripts/dev.sh`。需要认证回环连接时，将启动参数切换为 `--transport ws --port 45368`。可通过 `PAO_CODEX_BINARY` 指定已验收的本机可执行文件。跨重启使用同一状态目录和账号，原生 Thread 由本机 Codex 保存。

在「运行目录」登记 Codex App Server，检测连接，再在 Bot Studio 的「运行绑定」选择该实例与模型。允许文件读取时，同时发布 Profile 的工作区读取权限并勾选「读取本会话文本」。该工具可读取授权会话的文本。Task 交付由 PAO 写入 Workspace。设置 `PAO_CODEX_MAX_COST` 后 PAO 会阻止缺少硬费用保障的派发。 [A6 能力与证据](reports/agent-agnostic/A6-acceptance.md)

- 聊天搜索框右侧「+」可选择「新建 Bot」或「新建会话」。新建 Bot 按向导保存草稿，或从 Bot 更多操作复制配置。首次发布后进入默认组织会话。按需为 Bot 授权项目。
- Bot 更多操作中的编辑、Profile 和版本历史均在大弹窗打开。Studio 的 Profile 分区共享一个草稿修订，「保存本分区」保存当前分区；发布后关闭弹窗才刷新底下的聊天数据，保留当前会话和输入。Bot 成员默认展开，可点击标题折叠，搜索时自动展开。最近会话位于成员之后，默认收起，搜索时自动展示匹配会话。
- 新建会话可选择组织全局或已授权的项目。每个会话固定建立时的 Profile 与运行绑定版本。DSH 原生会话归档后，PAO 保留历史，用户显式重置上下文后可继续发送。
- 选择、粘贴或拖入 PNG、JPEG、WebP。图片经清理后保存在私有 PostgreSQL。每条最多 10 张，单张默认 10 MiB，可用 `PAO_MAX_IMAGE_BYTES` 调低。文本 Bot 会在发送前提示保存图片的选择。
- 同一标签页内切换聊天、关闭/重开 Thread 或刷新，会恢复完整草稿；本地图片 Blob 使用 IndexedDB，已上传图片复用原标识。存储、接收者或附件失效会明确提示。发送结果未知时使用“核验／重试原消息”，沿不可变原请求确认，后续编辑单独保留。
- 聊天先显示最近 50 条消息，上滚或点击可加载更早记录。等待回复时跟随长文和图片尺寸变化，上翻时保留阅读位置，可点击“有新回复／回到底部”。Thread 可按 Bot 单独重置上下文，主会话与分支显示持久的 Profile 版本分界。
- 输入 `@` 后从当前会话范围内可用的 Bot 中选择接收者，一条消息最多选择三个。引用卡片可跳回原消息。Thread 有独立上下文和图文回复，窄屏按独立视图打开。
- 在 Dolphin 错误报表 Bot 中发送「你是谁」或继续追问，由桌面 DSH 回复。发送「最近报表」或「最新报表」可查询当前项目已导入的数据。每条回复下方显示实际来源。SDK 客服使用项目已核验的知识记录。

Phase 1 的 [实施记录](docs/phase-1-bot-chat/STATUS.md) 和 [浏览器验收](reports/phase-1-bot-chat/acceptance.md) 有具体操作。迁移 084 统一模型配置，追加当前 Profile 版本并归档旧运行器的会话。历史版本、消息和附件保留。

## 可复核的操作

- 聊天输入框左侧回形针可多选 UTF-8 `.txt` / `.md`，预览和移除后随消息提交；提交失败保留草稿和文件。单文件最多 64 KiB、文本合计 256 KiB、与图片合计最多 10 个。DSH 使用 Session 只读临时文件与原生附件卡片按需读取，用户消息不附加内部 JSON 或工具说明。完成后清理 PAO 临时副本，历史附件仍可查看和下载；不自动导入长期 Workspace 或 Artifact。已发送消息不能再追加附件。
- 演示总览的任务、待决策和知识候选可下钻。聊天的上下文可收起。经验卡首屏给出结论和适用条件，可展开证据和版本。
- 本地模式选择项目会话，再向总助手发送“最近报表”或“任务进度”。向 SDK 客服查询已核验的问题，缺失记录进入项目知识缺口。可在知识进化的“项目问答”登记带来源和期限的 Owner 确认记录。
- 启用 Dolphin 数据集成后，在“报表与调查”按应用、平台、起止时间筛选。选报表并填写症状，生成带 Evidence 的调查。可补充同范围的脱敏日志节选，提取固定版本解析器支持的音频/播放事件，保留源行号。默认与相邻 dolphin-behavior-analysis checkout 对接，也可设置 PAO_DOLPHIN_BEHAVIOR_REPO。
- 调查详情可发起开发沙盒变更。Owner 选择批准、拒绝、暂缓或补资料。批准后的本地标签写入、验证及回滚各自留痕，执行须在票据窗口内。
- 工作台的真实能力、尚缺验收的子项及原规格来源逐项见 docs/implementation/TRACEABILITY.md 与 reports。任务详情记录固定 Agent 运行或能力调用、Evidence 和产物。

## 只读采集与回放

先启动 API 完成迁移，在根目录执行。业务统计与底层原始行仅在本机处理。历史产物路径和固定依赖版本见 docs/discovery。报表范围选择与项目授权由服务端校验。

```sh
export PAO_DATABASE_URL="$(scripts/db.sh url)"
.venv/bin/python -m scripts.import_reports ~/.bizarch/reports/dolphin
.venv/bin/python -m scripts.replay_golden ~/.bizarch/reports/dolphin ../bizarch-skills/bizarch-dolphin-skills
.venv/bin/python -m scripts.collect_report --skill-root ../bizarch-skills --appname ppyw --platform android --begin '2026-11-26 23:59:00' --end '2026-11-26 23:59:59'
```

采集程序从固定 Git 对象取出分析器及 RDS 依赖，只调用上游内置只读模板。应用标签取自已核验的历史映射。来源不可用时保留错误，不合成数据。缺 appname 的旧归档会跳过。业务数据和开发库在 .local 或外部既有工作区中，不进入 Git。

## DSHAgent 和插件

本次原生消息附件依赖 `dsh-plugins` 的 `main`，功能提交 `81ad92f` 已通过合并提交 `c42740a` 推送。已安装的桥接指向该本地包，桌面 DSH 与 PAO 已重启并完成真实读取；旧桥接缺少原生句柄读取能力时会明确拒绝附件发送。[验收、合并记录与协议](reports/chat-attachments/native-file-acceptance.md)

在现有 `dsh-agent-bridge` 中启用专用会话的 Unix socket。使用支持 DSH 权限预设、工作区登记和原生指令文件加载的版本，本地联调使用已合入并推送至桥接仓库 `main` 的提交 `74fe062`。基于 `7d53fdd` 的安装可应用仓库中的 [最小补丁](scripts/dsh-desktop-bridge/scoped-agents-md.patch)，使 `pao-chat` 挂载 DSH 原生 `agent-instructions`。桌面 profile 的 `cordis.patch.yml` 需要四个设置，路径使用本项目的绝对路径。保存后重启桌面 DSH。桥接的源码和配置说明见 [dsh-plugins](https://github.com/zehon001/dsh-plugins)。

```yaml
- id: dsh-agent-bridge
  config:
    scopedSocketPath: '/absolute/pao/.local/dsh-desktop.sock'
    scopedWorkspaceRoot: '/absolute/pao/.local/dsh-workspaces'
    scopedAgentPreset: pao-chat
    scopedSessionPrefix: session-pao-
```

在 Bot Studio 的「能力 → 运行绑定」选择实例并发布模型、思考强度和原生权限。Provider、Model 和权限选项来自当前实例的配置 Schema。Profile 可独立发布并管理组织权限上限。原生完全访问需要组织上限与 Owner 明确确认。权限收窄后，旧会话须重置才能继续。R0 Task 和 Profile 预览使用只读权限。

「能力 → 工作区」统一展示 Studio 和组织使用的 Binding、父目录、实际根、容量和迁移状态。默认父目录为 `.local/workspaces/bots`，可用 `PAO_WORKSPACE_ROOT` 配置私有存储。更换父目录先生成迁移计划，核对清单后应用。源目录原地只读保留，回滚恢复原指针和权限。重置偏好保留文件。新 Chat 使用 `sessions/chat/<conversation-id>/<session-id>`，新 Task 使用 `sessions/task/<run-id>`。历史原生会话继续使用登记时的 cwd，目录丢失时须显式重置上下文。

文件未提交草稿按 Bot、范围、Session、工作区代次和路径保存，切页或关闭 Studio 后可从列表恢复；原 SHA 保留，冲突需显式重新读取并处理，支持丢弃。保存及上传沿原 stage 核验未知结果。迁移后的历史操作可只读查询原回执，独立保留，不阻塞新代次工作；不会跨代次重放写入。历史附件卡片可引用到输入框；Workspace 的 UTF-8 `.txt` / `.md` 预览可选择目标聊天，将固定版本加入同一待发送流程，发送前可预览、移除并重查权限。

Owner 在工作区的「文件」上传至隔离区，显式导入后可预览、下载、提交新版本、移动或恢复。「会话文件」要求选择具体会话。「产物」显示来源和 SHA-256，历史任务产物保留原 Task 与 Run。聊天中点击「保存回复为文件」可将一条已确认的原生回复登记为产物。通用 Workspace File Gateway 的 Agent provider 仍为 `agent_file_tools=unsupported`；消息附件使用独立的局部受限读取工具，全局工具仍关闭。[工作区原有能力矩阵](docs/discovery/bwc7-dsh-tool-capability.md) · [消息附件原生验收](reports/chat-attachments/native-file-acceptance.md)

「Agent 会话」显示 PAO Session 和可用的原生映射。「运行绑定」管理版本。聊天可重置上下文或显式换绑，并从消息引用创建独立 Agent 任务。正式 Agent Task 使用 `execution_mode: "agent_runtime"`，可提供已获授权的 `binding_id`。结果待核验沿原请求对账，已确认结果的产物交付失败时可从原 Run 重新交付。

Profile 发布时在 PostgreSQL 固定组织指令。DSH Adapter 将固定指令写到实际授权目录的 `AGENTS.md`，按 SHA-256 核验。DSH 原生组件维护连续对话历史。选择已发布的运行版本后可异步提交沙盒或润色，Studio 展示固定两版及候选。[真实两轮验证、生成样例与实际请求](reports/dsh-agents-md/acceptance.md)

聊天 Worker 默认并发 4，可设置 `PAO_CHAT_CONCURRENCY` 为 1–12。同一 Agent Session 保持顺序，不同 Session 并行，正式聊天和草稿测试交替领取；Bot 4、Owner 12 的现有并发上限同时约束草稿测试，心跳独立于模型等待。执行异常后按原调用和 attempt 对账，未知结果持续核验，数据库短暂不可用时保留恢复责任；等待权限同步的 Session 不阻塞其他已就绪 Session。

桌面协议提供轮次状态、完成文本和输出 token 使用量。每轮最多接受 12,000 个字符及 12,000 个已报告输出 token。用量在原生轮次结束时结算，超限回执计入使用量。组织限制每个 Bot 同时 4 个原生调用、每位 Owner 同时 12 个，单次等待最多 120 秒。最近 24 小时达到 240 次派发或累计报告 240,000 个输出 token 后停止接收新派发。桌面账户未向桥接公开货币计价与单次费用限制。如环境设置了 `PAO_DSH_MAX_COST`，系统会阻止 DSH 派发。独立 CLI 的身份状态见 [BWC-0 实测](reports/milestone-BWC-0.md)。

## 验证与备份

```sh
export PAO_DATABASE_URL="$(scripts/db.sh url)"
npm --prefix apps/web run lint
npm --prefix apps/web run build
PAO_UI_SMOKE=1 PAO_STUDIO_LIVE_DSH=1 PAO_BWC_LIVE=1 PAO_BWC7_LIVE=1 .venv/bin/python -m pytest apps/api/tests tests
PAO_E2E_LOCAL=1 npm --prefix apps/web test
PAO_E2E_LOCAL=1 PAO_E2E_DSH=1 PAO_E2E_BWC=1 PAO_BWC7_LIVE=1 npm --prefix apps/web test -- --workers=1
.venv/bin/python -m scripts.backup --output .local/backups/organization-new.dump --workspace-output .local/backups/bot-files-new.tar.gz
```

后端集成测试新建隔离 PostgreSQL schema，结束后删除该测试 schema。浏览器测试需 Chrome 或 Playwright Chromium。开启真实联调开关时，Playwright 自动启动临时数据库、API 和独立 Worker。快照、负例和截图见 reports。备份工具用一致性快照导出 PostgreSQL 的 public schema，恢复到新建的临时数据库，对每张表核对行数和数据指纹。指定 `--workspace-output` 时，工具在锁定工作区写入后导出同一快照，打包当前根、迁移保留根和独立的 `.manifest.json`。向空目录恢复并核对路径、权限、纳秒修改时间与 SHA-256 后才保存 0600 的备份文件。重验已有归档可运行 `.venv/bin/python -m scripts.workspace_backup --archive ARCHIVE --manifest MANIFEST --manifest-sha256 HASH --output NEW_DIRECTORY`，其中 HASH 来自原备份回执。桌面账户及 DSH 内部会话存储由 DSH 自身管理。恢复演练不会写入原数据库。

真实浏览器验收默认使用回环端口 18975 和 18976，前者连接桌面 DSH，后者验证断连。可用 `PAO_E2E_TEST_PORT` 修改起始端口。真实测试在独占临时目录下运行，结束时通过桌面管理接口归档测试会话、移除本次新增的工作区登记并撤销路径授权。启用管理认证的桌面实例可为测试进程设置 `PAO_TEST_DSH_TOKEN`。可用 `PAO_E2E_SCREENSHOTS_DIR` 另存截图。[BWC-6 联合验收](reports/milestone-BWC-6.md) · [BWC-7 验收与截图](reports/milestone-BWC-7.6.md)
