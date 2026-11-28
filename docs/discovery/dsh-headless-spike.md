# DSH Headless 本机兼容性实测

2026-11-29，macOS arm64，DSH `0.2.2-rc.5`。**独立 CLI 待真实推理验收。桌面原生路径已通过，作为 Owner 选定的产品后端。** 真实 CLI 可以创建和接续持久 Session。向官方模型提交合成短句时，Headless 在凭据解析阶段以 `MISSING_CREDENTIAL` 退出。当前缺少成功的首轮回答和重启后回答随机口令的证据。[阶段记录](../../reports/milestone-BWC-0.md)

## 复现

在仓库根目录运行。探针使用项目虚拟环境、当前安装的 `dsh` 和 `zstd`。每次运行创建私有的空白 cwd 与独立 `DSH_HOME`，退出时清理。归档选项仅写入脱敏后的事件。

```sh
dsh --version
dsh --help
dsh headless --help
.venv/bin/python -m scripts.probe_dsh_headless --fixtures .local/bwc-0/fixtures
```

受限配置由探针从此版本的出厂配置生成。以下命令模板中的 `policy` 指向该配置，`sid` 取自第一次调用的开场事件。两条命令使用同一物理 cwd 和私有数据目录，输入由 stdin 提供。

```sh
dsh headless --patch "$policy" --json --permission-mode read-only --approval-policy never -
dsh headless --patch "$policy" --json --permission-mode read-only --approval-policy never --session-id "$sid" -
```

**帮助输出要点。** 顶层提供 profile 选择、附加 patch、配置与 schema 导出，示例中的 `--resume` 属于 TUI。Headless 的 task 可以使用位置参数或 stdin。其选项为 `--json`、`--session-id`、`--permission-mode`、`--approval-policy`、可重复的 `--add-dir` 和 `--help`。未知 ID 会报错。指定模型通过配置层实现。探针始终使用空的附加目录授权。[复现脚本](../../scripts/probe_dsh_headless.py)

## 运行观测

|项目|实测结果|验收含义|
|---|---|---|
|最小请求|CLI 发出 `session`、`turn_start`、`step_start`、`step_end`、`turn_end`、`final`。官方路由的错误码是 `MISSING_CREDENTIAL`，最终文本为空，DSH 退出 1|真实错误流已验证。成功推理待验。[官方路由实测](../../tests/fixtures/dsh-headless/live-error.ndjson) · [强制无凭据对照](../../tests/fixtures/dsh-headless/missing-credential.ndjson)|
|Session ID 和接续|首轮由 DSH 分配 `session-<uuid>`。进程退出后，使用原 ID 和 cwd 再次启动，返回相同 ID，turn 递增|在新进程实际发往回环传输探针的推理请求中还能找到第一轮的随机标记。后续 prompt 没有携带该标记。模型对历史的回答仍待验|
|无效接续|未知 ID、不同物理 cwd、Headless 使用 `--resume` 均在开始 turn 前退出 1，stdout 为 `error`|拒绝时保留错误并停止派发。[未知 ID](../../tests/fixtures/dsh-headless/unknown-id.ndjson) · [cwd](../../tests/fixtures/dsh-headless/wrong-cwd.ndjson) · [选项](../../tests/fixtures/dsh-headless/unsupported-resume.ndjson)|
|存储与并发|私有目录内实际存在 `sessions/<cwd-key>/<session-id>/session.v4.jsonl.zstd` 和 `session.lock`。第一个进程已进入传输等待时，第二个进程接续同一 ID 得到 active write handle 错误|原生写锁跨进程生效。组织 Worker 仍需在派发前持有数据库租约。[竞争样本](../../tests/fixtures/dsh-headless/locked.ndjson)|
|停止|SIGINT 发给正在等待模型响应的独立进程组，观测退出 130，无 `final`|可验证进程组退出。组织侧需要持久化取消意图与退出确认。[事件样本](../../tests/fixtures/dsh-headless/interrupt.ndjson)|
|超时|请求到达本机监听端后让 200 ms 的监督期限届满，发送 SIGTERM，观测退出 **0**，无 `final`|退出码 0 单独不能确认完成。[事件样本](../../tests/fixtures/dsh-headless/timeout.ndjson)|
|异常退出|SIGKILL 后子进程返回 `-9`，无 `final`。信号用例均确认进程组消失|Worker 崩溃时须核对终态证据。成功派发且结果不明的执行进入 `unknown_outcome`。[事件样本](../../tests/fixtures/dsh-headless/abnormal-exit.ndjson)|
|权限与审批|CLI 能解析 `read-only / workspace-write / danger-full-access` 与 `ask / never` 的六种组合。枚举检查使用不存在的 ID，均在模型调用前结束。非法预设和审批值分别被拒绝|实际 turn 只允许 `read-only + never`。从本次私有 Session 日志回读，首个 turn 前有效 preset、sandbox、approval 为 `read-only / read-only / never`。[预设负例](../../tests/fixtures/dsh-headless/invalid-permission.ndjson) · [审批负例](../../tests/fixtures/dsh-headless/invalid-approval.ndjson)|
|模型配置|默认路由是 `deepseek-official / deepseek-flash`。调用级 `agent-default-model` patch 指定 `deepseek-v4-pro` 后，实际回环请求中的 model 随之变化。去掉 patch 的下一进程恢复 Flash|已经验证配置作用域与请求型号。两种型号在官方服务成功生成仍待验|

## 权限和认证边界

模型请求接收端仅绑定临时回环端口。它检查请求体的几个字段，并保持连接以复现中断，从未返回可用作回答的模型内容。三次请求的工具定义数均为 0。父目录的合成 `AGENTS.md`、另一个工作目录的标记、私有 Session store 路径、用户主目录路径与合成传输凭据均未出现在请求体。回环探针只接收一次性合成凭据。这些观测验证当前允许列表中的无工具模式。

子进程环境只包含固定系统 PATH、语言、私有 `DSH_HOME` 和只读模式。DSH 模型路由按测试条件获得自己的鉴权输入。数据库、Git、代理、第三方模型配置和 API Server 其余环境均留在父进程。配置从固定版本的内置组件选择。模型端没有文件、Shell、Web、MCP 或子 Agent 工具。OS 对日后新增工具的文件和网络隔离尚待单独验收。

桌面私有 socket 可以列出 `deepseek-account` 的 Flash 与 Pro。现场核对的 Headless 有效配置使用 `deepseek-official`，其 `credentials`、`authorization`、`deepseek-account` 三项均关闭。当前启动环境没有专用模型凭据。原生桌面会话 RPC 与 CLI 的模型身份分别管理。Owner 已选择让产品通过受限桌面服务使用已登录身份。独立 Headless 保持自己的认证状态。PAO 只保存运行配置引用和结果状态。

## NDJSON 契约与降级

|事件|字段与处理|证据|
|---|---|---|
|`session`|`sessionId, cwd`。绑定服务端生成的 cwd，已有 Session 还需核对原 ID|实测|
|`status`|`phase, turn`，步骤事件另有 `step`。结束原因在 `reason.kind`。上游在用量完整时提供 `step_end.usage`|阶段及错误原因实测，真实计费用量 UNKNOWN|
|`error`|`message`。参数解析、接续失败或退出时可能只有该事件，没有最终事件。诊断须脱敏|实测|
|`final`|`sessionId, reason, text`。验收完成要求同一 Session、`reason.kind=completed`、进程成功退出和符合目标的回复|错误 final 实测，成功 final 待验|
|`text / thinking`|此版本在 assistant 消息提交时投影文本块。聊天可按提交事件更新消息。内部推理正文直接丢弃|固定版本源码。真实文本和逐 token 推送均未验收|
|`tool_call / tool_result`|上游分别定义 `callId, tool, input` 及 `callId, status, result`。当前只允许无工具配置|固定版本源码，无工具请求实测|

协议定义核对自本地只读 Git 对象 `dsh-v0.2.2-rc.5`（`9c2670d`）。[Headless 驱动](https://github.com/deepseek-ai/deepseek-harness/blob/9c2670d3bce5275e0d1610272958121af87787bb/packages/bundle/headless/src/index.ts) · [NDJSON 投影](https://github.com/deepseek-ai/deepseek-harness/blob/9c2670d3bce5275e0d1610272958121af87787bb/packages/bundle/headless/src/json-stream.ts) · [原生认证说明](https://github.com/deepseek-ai/deepseek-harness/blob/9c2670d3bce5275e0d1610272958121af87787bb/packages/bundle/headless/README.md#credentials)

独立 CLI 恢复依赖它自己的模型身份。产品按 Owner 的决定使用桌面受限桥接。原生会话经原 ID 和工作目录校验后可以继续，显式重置会分配新 ID。PostgreSQL 保存原始 Conversation 与消息。 [桌面验收](../../reports/milestone-BWC-0.md)
