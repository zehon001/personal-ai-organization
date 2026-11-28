# 个人 AI 组织

中文、本机单 Owner 的组织控制台。包含总助手、Dolphin 问题排查和错误报表成员，以及一个跨项目 SDK 客服。左侧“知识进化”集中查看经验、Skill、采用与反馈。首次打开使用本地服务。右上角的数据模式可切换到独立的 DEMO 演示。

## 规划版本

项目当前按 V2 工程规格书实施和验收。V1 规划书作为补充参考，用于理解产品愿景、成员协作场景和控制台交互。两版有差异时，以 V2 为准。

[V2 工程规格书](Personal_AI_Organization_V2_Spec/README.md) · [当前实施计划](docs/implementation/PLAN.md) · [V1 规划书](docs/references/v1/README.md)

## 运行

本机已安装 Node 24、Python 3.12 虚拟环境及 PostgreSQL 17。根目录执行：

```sh
./scripts/dev.sh
```

浏览器打开 http://127.0.0.1:5173。API 文档在 http://127.0.0.1:8875/docs。脚本启动开发库、API、任务 Worker、Web，存在已校验的模型权重时同时启动文本 Worker。Ctrl-C 结束该次启动的应用进程。数据库单独使用 `scripts/db.sh stop` 关闭。只绑定本机，PostgreSQL socket 位于权限为 0700 的 .local 目录。

新 checkout 使用 Python 3.12+ 和 Node 22.12+。macOS 可通过 Homebrew 安装 postgresql@17，其他环境可指定 PAO_PG_BIN 为 PostgreSQL 17 的 bin 目录。已有专用 PostgreSQL dev 库可设 PAO_DATABASE_URL 跳过本地集群初始化。API 和 Worker 在启动事务中迁移数据库。

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
npm --prefix apps/web ci
./scripts/dev.sh
```

## Bot Studio 与聊天

- 在聊天的「新建 Bot」按向导保存草稿，或从 Bot 更多操作复制配置。Studio 的 Profile 分区共享一个草稿修订，「保存本分区」保存当前分区。明确授权项目，然后校验、运行沙盒和发布。
- 在聊天选择 Bot 和项目创建 DSH 会话。每个会话使用建立时的 Profile，模型可跟随桌面 DSH 默认，也可固定为从目录选择的型号。版本历史可比较字段和回滚，归档会话可查看。
- 选择、粘贴或拖入 PNG、JPEG、WebP。图片经清理后保存在私有 PostgreSQL。每条最多 10 张，单张默认 10 MiB，可用 `PAO_MAX_IMAGE_BYTES` 调低。文本 Bot 会在发送前提示保存图片的选择。
- 输入 `@` 后从项目内可用的 Bot 中选择接收者，一条消息最多选择三个。引用卡片可跳回原消息。Thread 有独立上下文和图文回复，窄屏按独立视图打开。
- 项目报表、客服和其他固定业务回复由对应的业务服务生成。需要模型推理时使用 DSH。

Phase 1 的 [实施记录](docs/phase-1-bot-chat/STATUS.md) 和 [浏览器验收](reports/phase-1-bot-chat/acceptance.md) 有具体操作。迁移 084 统一模型配置，追加当前 Profile 版本并归档旧运行器的会话。历史版本、消息和附件保留。

## 可复核的操作

- 演示总览的任务、待决策和知识候选可下钻。聊天的上下文可收起。经验卡首屏给出结论和适用条件，可展开证据和版本。
- 本地模式新建会话并选择项目。向总助手发送“最近报表”或“任务进度”。向 SDK 客服查询已核验的问题；缺失记录进入项目知识缺口。可在知识进化的“SDK 客服记录”登记带来源和期限的 Owner 确认记录。
- 在“Dolphin 报表与调查”按应用、平台、起止时间筛选。选报表并填写症状，生成带 Evidence 的调查。可补充同范围的脱敏日志节选，提取固定版本解析器支持的音频/播放事件，保留源行号。默认与相邻 dolphin-behavior-analysis checkout 对接，也可设置 PAO_DOLPHIN_BEHAVIOR_REPO。
- 调查详情可发起开发沙盒变更。Owner 选择批准、拒绝、暂缓或补资料。批准后的本地标签写入、验证及回滚各自留痕，执行须在票据窗口内。
- 工作台的真实能力、尚缺验收的子项及原规格来源逐项见 docs/implementation/TRACEABILITY.md 与 reports。任务详情会注明 DEMO 回执或真实只读适配器产物。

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

在现有 `dsh-agent-bridge` 中启用专用会话的 Unix socket。使用支持 DSH 权限预设和工作区登记的版本，本地联调使用提交 `7d53fdd`。桌面 profile 的 `cordis.patch.yml` 需要四个设置，路径使用本项目的绝对路径。保存后重启桌面 DSH。桥接的源码和配置说明见 [dsh-plugins](https://github.com/zehon001/dsh-plugins)。

```yaml
- id: dsh-agent-bridge
  config:
    scopedSocketPath: '/absolute/pao/.local/dsh-desktop.sock'
    scopedWorkspaceRoot: '/absolute/pao/.local/dsh-workspaces'
    scopedAgentPreset: pao-chat
    scopedSessionPrefix: session-pao-
```

在 Bot Studio 的「能力 → 模型」从桌面 DSH 目录选择模型、思考强度和权限。草稿沙盒使用草稿配置，新会话使用已发布的配置。旧 Profile 默认使用只读权限。

「能力 → 工作区」可选择目录、设置会话标题、切换复用和执行后归档，并手动构建或重置。自选目录下使用 Bot 专用子目录，按项目隔离。

## 验证与备份

```sh
export PAO_DATABASE_URL="$(scripts/db.sh url)"
npm --prefix apps/web run lint
npm --prefix apps/web run build
PAO_UI_SMOKE=1 .venv/bin/python -m pytest apps/api/tests tests
PAO_E2E_LOCAL=1 npm --prefix apps/web test
PAO_E2E_LOCAL=1 PAO_E2E_DSH=1 npm --prefix apps/web test
.venv/bin/python -m scripts.backup --output .local/backups/organization-new.dump
```

后端集成测试新建隔离 PostgreSQL schema，结束后删除该测试 schema。浏览器测试需 Chrome 或 Playwright Chromium；带真实工作台的交互验收会在开发库创建可识别的联调数据。快照、负例和截图见 reports。备份工具用一致性快照导出 PostgreSQL 的 public schema，恢复到新建的临时数据库，对每张表核对行数和数据指纹。成功后才保存 0600 的新文件。恢复演练不会写入原数据库。
