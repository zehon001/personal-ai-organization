# PAO 架构

PAO 在本机保存一个由 Owner 管理的组织。Bot 的身份、角色卡、行为规范、项目权限上限、记忆与知识引用形成发布版 Profile。Owner 单独授予项目访问、Capability 和工具。分享、撤权、审批和交付均保留可回查的记录。

## 代码和数据

| 位置 | 职责 |
| --- | --- |
| [apps/web](../apps/web/) | React 中文控制台，包括聊天、Bot Studio、任务、知识、审批与运行目录 |
| [apps/api](../apps/api/) | FastAPI、组织状态和独立 Task Worker，Chat Worker 由 `scripts/model_service.py` 启动 |
| [apps/extensions](../apps/extensions/) | 项目问答、文档、知识、Skill、成长、自动化及演示包 |
| [基线 SQL](../apps/api/schema/001_baseline.sql) | PostgreSQL 组织、版本、执行、交付和审计数据 |
| [OpenAPI](contracts/openapi.yaml) | `/api/v1` 的请求、响应和错误契约 |

空白基线只引导 Owner、组织控制和静态目录。演示包由 Owner 显式安装，提供角色卡、默认行为规范与合成文档。包成员的项目授权、运行绑定和执行许可由 Owner 按正常流程配置。

## 授权、执行和恢复

- 项目访问以 Owner ACL、成员 ACL 和已发布 Profile 的范围交集为准。`project.qa.lookup` 和 `project.qa.confirm` 的当前版本均为 v2。能力目录、界面表单和新调用记录统一使用 `target_version`。`platform` 可省略，也可填写 `web` 等项目使用的平台。已确认记录按项目、问题、平台、适用版本和有效期匹配，优先使用指定范围的答案，允许使用仍有效的通用答案。每个范围单独保留修订，查询未命中时在同一范围内登记并复用知识缺口。
- 能力绑定固定版本。Owner 需要撤销项目问答 v1 的旧绑定，再按所需项目范围授予 v2 及对应工具。`GET /api/v1/capabilities/{capability_id}/versions/{version}` 回读原版本契约。历史调用与审批保留原版本、参数及摘要。
- 运行实例、Agent Binding 和 Bot Profile 各自版本化。主聊天与 Thread 有自己的 PAO Session。它们固定 Profile、运行版本、上下文和原生映射。任务每个 Run 使用独立会话和受管目录。
- Chat Worker 和 Task Worker 共用 [执行服务](../apps/api/agent_execution.py) 与持久调用账本。选择 Adapter 前先校验授权，运行前复核工具、项目、权限和审批。正式 Agent Task 只运行 R0。在有审批门槛时，执行主体、项目、绑定或能力版本、参数和执行窗口都需吻合。
- Command 通过 `Idempotency-Key` 去重。状态和事件提交到 PostgreSQL，SSE 按游标读取。派发结果不确定时，Worker 沿原 Invocation、attempt 和原生引用对账。重新投递产物沿原 Run，交付保存来源引用和 SHA-256。
- 文件写入由 PAO 工作区入口授权，正式任务登记 Artifact 与 Evidence。Profile 头像和受管 Workspace 随一致备份恢复。Agent 的原生会话和账号状态由本机 Agent 服务保存。 [备份与离线恢复](recovery.md)

## 本机 Agent 接入

**Codex。** 使用已登录的本机 Codex CLI。A6 验收使用 `0.173.0-alpha.4.1`。两个终端使用同一私有目录，在第一个终端启动 App Server。

```sh
export PAO_CODEX_STATE_DIR="$PWD/.local/codex"
mkdir -p -m 700 "$PAO_CODEX_STATE_DIR"
.venv/bin/python -m scripts.codex_app_server --transport unix
```

第二个终端设置同一个变量，从仓库根目录运行 `./scripts/dev.sh`。在「运行目录」登记并检测 Codex，再在 Bot Studio 发布 Binding。授权读取本会话文件时，Profile 需允许工作区读取，运行绑定需选择「读取本会话文本」。如需指定本机二进制，可设置 `PAO_CODEX_BINARY`。 [A6 真实双 Agent 验收](https://github.com/zehon001/personal-ai-organization/blob/8272c3d5aa0b7b1794d76f37a21ead202d65da1a/reports/agent-agnostic/A6-acceptance.md)

**DSH Desktop。** 启用支持专用会话、工作区登记、原生指令及附件读取的 `dsh-agent-bridge`。桌面 Profile 的 `cordis.patch.yml` 使用本机绝对路径。重启桌面服务后在「运行目录」登记并检测 DSH。

```yaml
- id: dsh-agent-bridge
  config:
    scopedSocketPath: '/absolute/pao/.local/dsh-desktop.sock'
    scopedWorkspaceRoot: '/absolute/pao/.local/dsh-workspaces'
    scopedAgentPreset: pao-chat
    scopedSessionPrefix: session-pao-
```

原生权限和模型随 Binding 发布。权限收窄后，可显式重置旧会话以采用当前配置。新会话把已发布的角色卡和行为规范写入运行目录的 `AGENTS.md`，连接器通过受限的原生附件读取工具访问当前会话已授权的文本。 [DSH 桥接源码](https://github.com/zehon001/dsh-plugins) · [原生附件验收](https://github.com/zehon001/personal-ai-organization/blob/8272c3d5aa0b7b1794d76f37a21ead202d65da1a/reports/chat-attachments/native-file-acceptance.md)
