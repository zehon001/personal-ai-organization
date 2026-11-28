# 个人 AI 组织

中文、本机单 Owner 的组织控制台。包含总助手、Dolphin 问题排查和错误报表成员，以及一个跨项目 SDK 客服。左侧“知识进化”集中查看经验、Skill、采用与反馈。第一次打开为 DEMO，点右上角的数据模式，在设置中切换到本地服务。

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

## 本机文本模型

总助手可在本机进行开放式文字对话。使用 llama.cpp 与固定的 Qwen2.5-0.5B-Instruct Q4_K_M 量化权重，通过私有 Unix socket 推理。模型只接收当前授权会话的有限上下文和绑定的 Profile，文字生成结果在聊天中显示为候选。项目报表、客服、知识发布与审批继续走各自的确定性服务。该小模型用于本机开发和链路验收。

本机已有权重。新机器可安装 llama.cpp，将 Qwen 官方 GGUF 仓库 9217f5db79a29953eb74d5343926648285ec7e67 的 qwen2.5-0.5b-instruct-q4_k_m.gguf 放入 .local/models/。SHA-256 为 74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db，启动时校验。模型选择和来源也见 docs/implementation/DECISIONS.md。缺权重仍可启动核心与试点。健康状态在 /api/v1/runtime/local-text。

## 验证与备份

```sh
export PAO_DATABASE_URL="$(scripts/db.sh url)"
npm --prefix apps/web run lint
npm --prefix apps/web run build
PAO_UI_SMOKE=1 .venv/bin/python -m pytest apps/api/tests tests
PAO_E2E_LOCAL=1 npm --prefix apps/web test
.venv/bin/python -m scripts.backup --output .local/backups/organization-new.dump
```

后端集成测试新建隔离 PostgreSQL schema，结束后删除该测试 schema。浏览器测试需 Chrome 或 Playwright Chromium；带真实工作台的交互验收会在开发库创建可识别的联调数据。快照、负例和截图见 reports。备份工具用一致性快照导出 PostgreSQL 的 public schema，恢复到新建的临时数据库，对每张表核对行数和数据指纹。成功后才保存 0600 的新文件。恢复演练不会写入原数据库。
