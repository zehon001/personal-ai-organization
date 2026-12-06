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

从项目创建 Bot 时，`initial_project_id` 可把一个获 Owner 授权的项目加入角色草稿。发布仍需 Owner 确认。项目访问由独立命令授予，保留自己的修订和审计。配置进度通过 `GET /bots/{bot_id}/agent-runtime-preflight` 复用下一次新执行的授权、选路与运行准备，读取经过投影的模型、档位、权限及绑定版本。预检可返回失败原因，不创建会话或调用记录。

## 授权、执行和恢复

- 项目访问以 Owner ACL、成员 ACL 和已发布 Profile 的范围交集为准。`project.qa.lookup` 和 `project.qa.confirm` 的当前版本均为 v2。能力目录、界面表单和新调用记录统一使用 `target_version`。`platform` 可省略，也可填写 `web` 等项目使用的平台。已确认记录按项目、问题、平台、适用版本和有效期匹配，优先使用指定范围的答案，允许使用仍有效的通用答案。每个范围单独保留修订，查询未命中时在同一范围内登记并复用知识缺口。
- 能力绑定固定版本。Owner 需要撤销项目问答 v1 的旧绑定，再按所需项目范围授予 v2 及对应工具。`GET /api/v1/capabilities/{capability_id}/versions/{version}` 回读原版本契约。历史调用与审批保留原版本、参数及摘要。
- 运行实例、Agent Binding 和 Bot Profile 各自版本化。主聊天与 Thread 有自己的 PAO Session。它们固定 Profile、运行版本、上下文和原生映射。任务每个 Run 使用独立会话和受管目录。
- 聊天和任务分别保存默认、备用和选择修订号。DSH 快捷表单只应用到聊天，混合用途绑定由「运行绑定与版本」单独编辑。作用域、原生权限或审批拒绝会在派发前终止选路。运行暂不可用或能力不足时，预检可尝试同用途的备用。
- Chat Worker 和 Task Worker 共用 [执行服务](../apps/api/agent_execution.py) 与持久调用账本。选择 Adapter 前先校验授权，运行前复核工具、项目、权限和审批。正式 Agent Task 只运行 R0。在有审批门槛时，执行主体、项目、绑定或能力版本、参数和执行窗口都需吻合。
- 会话读接口投影已登记连接、绑定版本、角色版本、模型、供应方和推理档。原生会话建立后以 Adapter 验证的模型和权限为准。推理档标为原生轮次提交值，接收与否来自该轮调用事件。任务运行和回复使用原 PAO 会话回查，预检使用当前权限核对下一次新执行。
- Command 通过 `Idempotency-Key` 去重。状态和事件提交到 PostgreSQL，SSE 按游标读取。派发结果不确定时，Worker 沿原 Invocation、attempt 和原生引用对账。重新投递产物沿原 Run，交付保存来源引用和 SHA-256。
- 文件写入由 PAO 工作区入口授权，正式任务登记 Artifact 与 Evidence。Profile 头像和受管 Workspace 随一致备份恢复。Agent 的原生会话和账号状态由本机 Agent 服务保存。 [备份与离线恢复](recovery.md)

## 本机 Agent 接入

**Codex。** 使用已登录的本机 Codex CLI。A6 验收使用 `0.173.0-alpha.4.1`。两个终端使用同一私有目录，在第一个终端启动 App Server。

```sh
export PAO_CODEX_STATE_DIR="$PWD/.local/codex"
mkdir -p -m 700 "$PAO_CODEX_STATE_DIR"
.venv/bin/python -m scripts.codex_app_server --transport unix
```

第二个终端设置同一个变量，从仓库根目录运行 `./scripts/dev.sh`。在「运行连接」登记并检测 Codex，再在「编辑 Bot → 运行与会话 → 运行配置 → 运行绑定与版本」发布绑定。授权读取本会话文件时，Profile 需允许工作区读取，运行绑定需选择「读取本会话文本」。如需指定本机二进制，可设置 `PAO_CODEX_BINARY`。 [A6 真实双 Agent 验收](https://github.com/zehon001/personal-ai-organization/blob/8272c3d5aa0b7b1794d76f37a21ead202d65da1a/reports/agent-agnostic/A6-acceptance.md)

### DSH Desktop

在 DSH Desktop 的官方市场安装或更新 `dsh-agent-bridge`，在插件配置中开启并保存「启用本机会话桥接」。从「编辑 Bot → 运行与会话 → 运行配置」选择 DSH Desktop。一个可用 Profile 会直接连接，多个 Profile 时由 Owner 选择。设置模型、推理强度和原生会话权限，再点「保存运行配置」。模型可跟随连接 Profile 的默认模型或固定选择。推理档可沿用 Profile 或选中模型的默认值，也可单独固定。默认模型切换或档位移除时，无法满足固定值的新执行在派发前拒绝，并列出当前可选档位。权限列表来自当前 Profile 的目录和 Bot 发布版的组织权限。 [DSH 正式市场索引](https://raw.githubusercontent.com/zehon001/dsh-plugins/main/marketplace.json) · [桥接协议](https://github.com/zehon001/dsh-plugins/tree/main/plugins/dsh-agent-bridge#本机发现与握手)

PAO API 和 Worker 应与 DSH Desktop 由同一系统用户运行。PAO 校验 `~/.dsh-session-bridge/*/bridge.json`、Unix socket 与协议 v1 握手。连接以 `instanceId` 登记，桥接重启后继续识别同一 Profile。检测、模型目录、工作区授权、会话和调用都使用所选 Profile 的握手数据。多个 Bot 可共享连接，各自固定绑定版本、工作区与原生会话。新会话将发布版角色卡和行为规范写入工作区的 `AGENTS.md`，附件由原生受限工具读取。已开始的会话继续使用会话详情显示的值，重置 Agent 上下文即可采用新配置。 [原生附件验收](https://github.com/zehon001/personal-ai-organization/blob/8272c3d5aa0b7b1794d76f37a21ead202d65da1a/reports/chat-attachments/native-file-acceptance.md)

知识页的项目链接在目录核验后才读取或写入该范围。失效链接会显示项目选择器，恢复操作需要明确选择有权访问的项目。Workspace、任务创建和会话创建也核验链接中的项目。服务端在读取和每次提交时校验当前 ACL。

## Skills 与能力中心

- Skill 是按项目发布并由 Bot 单独采用的 R0 字段投影。导入预检读取 Markdown 的标题、说明与可识别章节，显示缺项和超出内置投影范围的声明。确认后的草稿保存可编辑字段和原文件摘要。原文供导入时核对，执行只读取项目授权下的固定版本和声明式字段映射。
- 项目聊天可提交一个已采用的 Skill 版本。服务端校验成员、项目、采用与会话快照后保存投影回执。Chat Worker 使用回执资料组装本轮输入，再按原有运行权限派发。回执可区分字段投影、Agent 派发及已完成回复，关联同一条聊天消息或任务。更新、撤销或停用后，历史仍可回查，继续运行需要符合当前授权和固定会话校验。
- Capability 定义版本化组织动作，Tool Grant 是该动作在具体成员和项目范围内的工具授权。PAO 的可选集成来自已注册域扩展。DSH 插件由 DSH Desktop 管理，PAO 的运行连接负责发现、登记和核验。

在「运行连接」检测或移除旧登记。PAO 能明确对应到 Profile 时保留原登记 ID，归属仍待确定时可在旧连接中选一次 Profile。移除会列出仍在使用的 Bot、任务和待核验会话。换绑或解绑并处理活动执行后，有历史的登记退出日常列表，无引用的登记可删除。DSH 的插件管理、Profile、工作区和原生会话由 DSH 保管。
