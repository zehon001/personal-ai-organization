# PAO 架构

PAO 在本机保存一个由 Owner 管理的组织。Bot 的身份、角色卡、行为规范、项目权限上限、记忆与知识引用形成发布版 Profile。Owner 单独授予项目访问、Capability 和工具。分享、撤权、审批和交付均保留可回查的记录。

## 代码和数据

| 位置 | 职责 |
| --- | --- |
| [apps/web](../apps/web/) | React 中文控制台，包括聊天、Bot Studio、任务、知识、审批与运行连接 |
| [apps/api](../apps/api/) | FastAPI、组织状态和独立 Task Worker，Chat Worker 由 `scripts/model_service.py` 启动 |
| [apps/extensions](../apps/extensions/) | 项目问答、文档、知识、Skill、成长、自动化及演示包 |
| [基线 SQL](../apps/api/schema/001_baseline.sql) | PostgreSQL 组织、版本、执行、交付和审计数据 |
| [OpenAPI](contracts/openapi.yaml) | `/api/v1` 的请求、响应和错误契约 |

空白基线只引导 Owner、组织控制和静态目录。演示包由 Owner 显式安装，提供角色卡、默认行为规范与合成文档。包成员的项目授权、运行绑定和执行许可由 Owner 按正常流程配置。

## 授权、执行和恢复

- 项目访问以 Owner ACL、成员 ACL 和已发布 Profile 的范围交集为准。`project.qa.lookup` 和 `project.qa.confirm` 的当前版本均为 v2。能力目录、界面表单和新调用记录统一使用 `target_version`。`platform` 可省略，也可填写 `web` 等项目使用的平台。已确认记录按项目、问题、平台、适用版本和有效期匹配，优先使用指定范围的答案，允许使用仍有效的通用答案。每个范围单独保留修订，查询未命中时在同一范围内登记并复用知识缺口。
- 能力绑定固定版本。通过 `GET /api/v1/capabilities/{capability_id}/versions/{version}` 可回读该版本契约。调用与审批记录其版本、参数及摘要。
- 运行实例、Agent Binding 和 Bot Profile 各自版本化。主聊天与 Thread 有自己的 PAO Session。它们固定 Profile、运行版本、上下文和原生映射。任务每个 Run 使用独立会话和受管目录。
- Chat Worker 和 Task Worker 共用 [执行服务](../apps/api/agent_execution.py) 与持久调用账本。选择 Adapter 前先校验授权，运行前复核工具、项目、权限和审批。正式 Agent Task 只运行 R0。在有审批门槛时，执行主体、项目、绑定或能力版本、参数和执行窗口都需吻合。
- Command 通过 `Idempotency-Key` 去重。状态和事件提交到 PostgreSQL，SSE 按游标读取。派发结果不确定时，Worker 沿原 Invocation、attempt 和原生引用对账。重新投递产物沿原 Run，交付保存来源引用和 SHA-256。
- 文件写入由 PAO 工作区入口授权。完成的聊天回复可由 Owner 保存到该次调用绑定的工作区，正式任务登记 Artifact 与 Evidence。Profile 头像和受管 Workspace 随一致备份恢复。Agent 的原生会话和账号状态由本机 Agent 服务保存。 [备份与离线恢复](recovery.md)

## 本机 Agent 接入

**Codex。** 使用已登录的本机 Codex CLI。A6 验收使用 `0.173.0-alpha.4.1`。两个终端使用同一私有目录，在第一个终端启动 App Server。

```sh
export PAO_CODEX_STATE_DIR="$PWD/.local/codex"
mkdir -p -m 700 "$PAO_CODEX_STATE_DIR"
.venv/bin/python -m scripts.codex_app_server --transport unix
```

第二个终端设置同一个变量，从仓库根目录运行 `./scripts/dev.sh`。在「运行连接」登记并检测 Codex，再在「编辑 Bot → 能力 → 运行配置 → 运行绑定与版本」发布绑定。授权读取本会话文件时，Profile 需允许工作区读取，运行绑定需选择「读取本会话文本」。如需指定本机二进制，可设置 `PAO_CODEX_BINARY`。 [A6 真实双 Agent 验收](https://github.com/zehon001/personal-ai-organization/blob/8272c3d5aa0b7b1794d76f37a21ead202d65da1a/reports/agent-agnostic/A6-acceptance.md)

### DSH Desktop

在 DSH Desktop 的官方市场安装或更新 `dsh-agent-bridge`，在插件配置中开启并保存「启用本机会话桥接」。从「编辑 Bot → 能力 → 运行配置」选择 DSH Desktop。首次发现一个可用 Profile 时自动连接，多个 Profile 时由 Owner 选择。登记从另一标签页移除后，返回编辑页重新检测即可看到「连接」按钮。设置模型、推理强度和原生会话权限，再点「保存运行配置」。模型和推理强度可以跟随 DSH 默认。权限列表来自当前 Profile 的目录和 Bot 发布版的组织权限。保存时沿用默认绑定的用途和授权范围，包括仅执行项目任务的绑定。切换到另一连接时，保存会优先复用范围一致的绑定。 [DSH 正式市场索引](https://raw.githubusercontent.com/zehon001/dsh-plugins/main/marketplace.json) · [桥接协议](https://github.com/zehon001/dsh-plugins/tree/main/plugins/dsh-agent-bridge#本机发现与握手)

PAO API 和 Worker 应与 DSH Desktop 由同一系统用户运行。PAO 校验 `~/.dsh-session-bridge/*/bridge.json`、Unix socket 与协议 v1 握手。连接以 `instanceId` 登记，桥接重启后继续识别同一 Profile。检测、模型目录、工作区授权、会话和调用都使用所选 Profile 的握手数据。多个 Bot 可共享连接，各自固定绑定版本、工作区与原生会话。新会话将发布版角色卡和行为规范写入工作区的 `AGENTS.md`，附件由原生受限工具读取。失去授权后撤销原生附件访问，执行结果待核验期间保留原输入。结果确认后独立清理临时文件，原生撤销失败时继续重试。已开始的会话继续使用会话详情显示的值，重置 Agent 上下文即可采用新配置。 [原生附件验收](https://github.com/zehon001/personal-ai-organization/blob/8272c3d5aa0b7b1794d76f37a21ead202d65da1a/reports/chat-attachments/native-file-acceptance.md)

在「运行连接」检测或移除已登记的 Profile。握手和目录读取在组织写事务前完成。保存时重新检查授权、登记和绑定版本，重放已完成的命令返回原回执。

移除前会列出仍在使用的 Bot、获准查看的任务和待核验会话。任务依赖也包含尚未领取、可能使用 Bot 默认或备用绑定的排队任务。当前尝试已选定运行绑定时，依赖按这次选择计算。项目撤权后，依赖页通过 `has_hidden_tasks` 提示存在不可查看的任务，移除和解绑继续检查这些依赖。切换绑定或处理活动执行后，有历史的登记退出日常列表，无引用的登记可删除。DSH 的插件管理、Profile、工作区和原生会话由 DSH 保管。
