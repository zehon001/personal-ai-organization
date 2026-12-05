# A6 真实双 Agent 验收

2026-12-05。A6 从 A5 检查点 `6f8dab05e456aa39faf774c8eb0f06507911dbdf` 开工。联合验收使用独立 PostgreSQL 17 的基线 111、空 Workspace 根和合成组织资料，分别运行 FastAPI、Chat Worker 和 Task Worker。真实 Agent 使用本机 DSH Desktop 和本机已登录的 Codex App Server。获准的推理输入为合成内容。

## 本机协议

- macOS arm64 上的 CLI 实测为 `0.173.0-alpha.4.1`。用已安装二进制生成正式 v2 schema 及其扩展字段。初始化验证版本，账号用本机 ChatGPT 登录，账号与工作区引用用私有状态键固定。标准 `stdio://` 及其协议入口、Unix 和认证回环选项均从安装版 CLI 核验。实际执行用两种独立连接传输。 [App Server 协议](https://developers.openai.com/codex/app-server/)
- 默认验收走私有 Unix Socket 上的 WebSocket。入口目录为 0700，实际 Socket 为 0600。也使用 `127.0.0.1` capability token WebSocket 完成模型调用、流式输出、原轮次查询和归档。匿名和错误 token 均返回 401。两种传输共享一个 Adapter 协议客户端。
- `thread/start`、`thread/name/set`、`thread/read`、`thread/resume` 与 `thread/archive` 通过真实协议验证。Name 写入使新 Thread 在第一轮前持久化并可重新连接。重试归档时核对受控范围内同一个已归档 Thread。原生 Thread 由本机 Codex 账号的存储管理，PAO 状态目录保存关联和用量参考值。
- `turn/start` 受理回执保存原 Thread、Turn、PAO Invocation、attempt 和授权范围。API 停止先返回 `requested`，原轮次随后返回 `interrupted`，再用 `thread/turns/list` 只读核对。回执缺失时禁止再领原调用，最后以同一原生轮次结算。工具开始、结束、消息增量和用量通知均按 Thread 和 Turn 匹配。

## 工作区与能力

|能力|确认结果|
|---|---|
|工作目录和权限|PAO 管理会话目录，App Server 回读固定 cwd、权限档案、`readOnly`、关闭网络以及 `approvalPolicy: never`。Profile 指令按 SHA-256 固定。独立 Chat、Thread 和 Task Run 使用独立 Session。|
|文件工具|Binding 明确采用 `pao_read_workspace_text` 后，Profile 与项目 ACL 及调用租约通过方可读取。真实模型读到 `input/a6.txt`，`input/../outside.txt` 被拒绝。两次调用都留下原生工具事件，Gateway 只为实际读取写入允许记录。|
|原生工具边界|关闭 shell、外部 MCP、插件、浏览器、图像工具和 hooks。目录探针验证原生配置和默认模型目录。当前实例开放文本与受权的只读文件工具。原生附件、结构化输出、原地提权及原生审批标为不支持。|
|流式与用量|保留原轮次归属的消息增量及工具事件。按已核验的累计与增量计算输出和缓存输入 Token。在认证回环的合成单轮回执中读到输出 9、缓存输入 0。中断通知复用上一轮累计值时用量保留未知。硬费用配置启用时拒绝新增派发。|
|Artifact 和 Evidence|两种 Agent 的 Chat 回复均能经同一 UI 保存为 Workspace Artifact。Task Worker 用同一 PAO Run 交付 `agent-result.md`，在 API、Gateway 和 Chrome 页面回读，校验内容、SHA-256、Invocation 与 `evidence.created`。|

## 同组织 Chrome 实操

真实 Chrome 158.0.8127.108 联合用例通过。实际操作登记 Codex 实例、检测能力、发布独立 Binding、发送消息、两轮 Thread、引用并查看 Task、从聊天保存文件，以及显式换绑。DSH 运行模型为 `group/glm-5.3`，Codex 为 `gpt-6.2-sol`。完成 Codex 第一轮后重启独立 Chat Worker，再通过原生 Resume 继续合成上下文。页面刷新后回读同一原生 Thread。发布新版 Profile 后，主线三代仍固定原 Profile。新建 Task 使用自身的固定版本。

下表截取最终联验的合成运行标识，SHA-256 来自 API 回读和浏览器现场计算。实拍来自同一联合用例。

|运行|Session 短标识|原生标识短前缀|Profile／Binding 或证据|
|---|---|---|---|
|DSH 主线第 1 代|`ffec3ead`|`session-pao-ffec3ead`|`44ac2e14`／`7601e86c`|
|Codex 主线第 2 代|`a2cadb86`|`01a243da-08c1`|`44ac2e14`／`89c9cac2`|
|DSH 主线第 3 代|`08596687`|`session-pao-08596687`|`44ac2e14`／`7601e86c`|
|DSH Thread|`f4b8002f`|`session-pao-f4b8002f`|独立于 DSH 主线|
|Codex Thread|`f2bfc958`|`01a243da-2b48`|独立于 Codex 主线与 Task|
|DSH Task|`e108123f`|`session-pao-e108123f`|Invocation `9bf9d3f4`，Evidence `02907349`|
|Codex Task|`c486b6d4`|`01a243da-5374`|Invocation `644cf650`，Evidence `06068b16`|

- DSH Task Artifact 为 `22e653cbbd93fcf9883e353642e9ea01753dc250ad97286c3d7047552c0badee`，Codex Task Artifact 为 `a13f32d0e732caa5b2ac28c7a97848682758ffbabf02a1891e93b94ba9f6621b`。换绑回 DSH 后仍可回读第一份产物。
- 换绑前后回读完整的私有 Memory 和显式发布的 Knowledge。两次结果一致。旧对话正文、独立 Thread、产物来源和原调用关联保持可见。

[运行目录实拍](a6-runtime-directory.png) · [绑定工具实拍](a6-binding-tools.png) · [DSH Thread 实拍](a6-dsh-thread.png) · [DSH 任务与产物实拍](a6-dsh-task.png) · [Codex 聊天与执行事件实拍](a6-codex-chat.png) · [Codex Thread 实拍](a6-codex-thread.png) · [Codex 任务与产物实拍](a6-codex-task.png) · [换绑回 DSH 实拍](a6-switch-back.png)

## 约束、原请求和数据复验

- 60 项定向后端检查通过，覆盖运行目录、A2 执行、A3 双版本、A4 Capability、A5 空白组织与 A6 实机。包含跨项目拒绝、任务撤权、重复事件、过期审批、已审批 R1 阻塞、缺失能力、数据库外键与不可变约束。前端构建与变更文件 ESLint 通过。
- 真实 Codex 的一次受控配送中断已接受并完成原轮次。PAO 进入 `unknown_outcome`，重领被拦截，重放命令键仍查到同一 Invocation。核验取回同一 Turn、真实文本与用量，实际派发次数为 1。真实停止测试对照相同的原生 Thread 和 Turn。另一 attempt 不能取得该回执。
- 重新用迁移 101 的受控归档离线导入独立库。核对 98 张表、300 个 Workspace 条目和 5 个重定位根。连续启动两次后，15 条原 Invocation 的状态、原请求键及回执一致，1 条保留未知。新登记的 Codex 类型只增加静态元数据，实例仍待 Owner 登记。 [A5 三种源快照验收](A5-acceptance.md)
- 对比 A5 的 Core 执行服务、Session、Invocation Ledger、Gate、Worker、Workspace Gateway、Adapter Contract 源码与数据库基线。检查 Profile Schema 和通用运行入口的厂商及领域符号。前端聊天归档提示和已确认回复的文件操作按通用会话与回执显示。

## 最终架构核对

|目标|证据|
|---|---|
|1. Profile 独立于 Agent 厂商|A3 的独立发布、回滚、预览和历史转换。A6 同一固定 Profile 跨三个 Agent 代次。 [A3 验收](A3-acceptance.md)|
|2. Domain Capability 独立于试点 Bot 和项目|普通成员创建、Skill 共用、Tool／Capability 授权与撤销走通用入口，领域接口在授权后查询。 [A4 验收](A4-acceptance.md)|
|3. 空白安装独立于 Demo|空 PostgreSQL、空 Workspace 的启动、组织创建与可选演示包分别实操。 [A5 验收](A5-acceptance.md)|
|4. 两个真实 Agent|同一组织的两种运行器、Chat、Thread、Task Worker、Artifact 与 Evidence 均有实拍和可复读回执。|
|5. 同一个 Bot 显式换绑|同一 Conversation 的 DSH → Codex → DSH。固定 Profile、两种 Binding、原消息与组织资产可回读。|
|6. 统一执行核心|A6 的执行服务、Invocation Ledger、Session Registry、Gate、Chat／Task Worker、Schema 和 Workspace Gateway 沿用 A5 检查点。新增运行器通过既有 API。|
|7. 第三种 Agent 的接入范围|运行目录定向用例通过静态测试登记验证新 Type 和 Instance，无须改数据库基线。Codex 实际接入只增加 Adapter、传输、配置及登记。|
|8. 新专业领域的接入范围|普通 Bot 通过组织配置建立身份与专业能力。新增可复用服务通过既有 Capability 登记，依赖方向从装配到实现。 [A4 Owner 修正](A4-acceptance.md)|
|9. 单一在线模型|当前 Profile、Binding Version、通用运行账本和 111 基线是在线路径。旧字段、执行队列及原始信息在离线迁移和审计归档中保留。 [A3 配置与历史](A3-acceptance.md) · [A5 确定性导入](A5-acceptance.md)|

## 失败与修正

- 将 Unix 代理按逐行 JSON 使用时握手超时。以 CLI 和官方实现核对后使用 Unix WebSocket 帧，另外验证认证回环。CLI 所发套接字入口为私有 rendezvous，实际 Socket 和父目录权限单独验证。
- 首次沙箱探针中，原生只读 shell 拒绝写入，仍能读取相邻合成文件。空 MCP 配置会与本机既有设置合并。最终启动器明确关闭已发现的 MCP，持续核对生效配置，关闭 shell 和外部工具。动态工具保留 App Server 所需的工具主机，工作区读取由 Gateway 执行。
- 初次新建 Thread 后另开连接无法 Resume。使用官方 `thread/name/set` 持久化后，首轮及后续恢复均通过。二次归档以原线程的归档列表记录确认。
- 首轮验收遇到失效的旧测试契约和 Chrome 选择器。补核对不可变更新与无效注册插入，区分 Thread 摘要和完整 Session，按实际链接角色关闭 Thread，分别核对通用 Task Run 协议及真实运行来源。验证业务断言与真实产物后重跑。
- 一次 DSH 回切后，模型在合成编号前加上了说明文字，一次首轮 Thread 返回了不同的词。合成请求明确要求输出代码块中唯一的一行。浏览器在完成状态后对 Bot 回复做精确文本断言。
- 101 归档从独立 CLI 复跑时，离线子进程缺少 A4 Capability 装配，事务退出。归档入口补齐明确的装配依赖后，独立目标库完整通过。原备份、原开发库和原文件保留。
- 编译有既有的 Vite 单 chunk 大小提醒。Python 测试有既有的 Starlette 与 HTTPX 弃用提醒。

## 合并前原轮次与模型复验

- 实机使用 macOS 上已登录的 Codex `0.173.0-alpha.4.1`。同一个正式 Chat Worker 执行正常首轮和续聊。原生完整轮次历史回读到首次派发的 `clientUserMessageId`（`userMessage.clientId`），并确认两条回复共用一个原生 Thread。每条消息和投递记录使用固定 Session 的 `model_label`。DSH 嵌套配置使用受控适配器专项核对。
- 对真实 App Server 分别在接收 `turn/start` 后丢弃受理回包，以及在写入本地 Turn 映射前退出 Worker。两次各只受理一次。重启模型服务后，通过固定账号及 Thread 的完整轮次与原派发输入补回对应 Turn，再结算正文及同 Thread 续聊。此故障窗口内未留存的用量遥测仍为空。Turn ID 已落盘、最终回执丢失的真实用例也通过。
- 分页核验注入第二个符合关联标记的 Turn，派发计数和真实线程历史未增加，状态保持 `unknown_outcome`。用安装版协议形状定向核对单条非空无阶段正文、仅 commentary、后续还有工具及多个候选回复。只有明确的最终正文可结算。
- `pytest -q tests/test_a6_codex.py` 在启用真实 Codex 的独立库通过 15 项。加入跨页歧义断言后，受理回包丢失用例单独复跑通过。关联的 A2 Worker 重启、同一原请求、共享账本及事件定向用例通过 6 项。首次同时运行两套测试时有一次共享数据库迁移锁冲突，串行复跑通过。

## 长 Thread 分页收尾

以 `b9684b3` 为基线。缺少受理回执时，Adapter 在固定账号和原 Thread 中沿 `nextCursor` 逐页查询，末页确认后才结算唯一匹配。重复游标使原调用继续保持 `unknown_outcome`。

|合成场景|正式核验 API 与执行账本|
|---|---|
|201 轮，唯一匹配在第一页|读取第 21 页至末页，补回原 Turn 映射并保存确认结果。|
|201 轮，另一匹配在末页|读取末页后拒绝结算，保留待核验状态。|
|201 轮，最后一页返回已访问游标|检测到循环并退出，保留待核验状态。|

三个场景均在独立 PostgreSQL 测试作用域内核对持久状态和私有 Turn 记录。记录的 RPC 只有账号、Thread 与轮次历史查询，`turn/start` 为零。三个用例在基线均因第 21 页缺失而失败。

完整 DSH 文件先在空 `DSH_HOME` 复现五个失败。三档权限夹具现在在临时目录写入原生会话登记并检查权限漂移拒绝。归档用例验证 `turn_result` 当前调用参数、原生回执及显式关闭。插件管理用例走当前 DSH Adapter 路由。三档权限与插件使用合成数据和受控响应。

```sh
.venv/bin/python -m pytest -q tests/test_a6_codex.py::test_codex_recovers_missing_turn_id_in_a_long_thread
DSH_HOME="$PWD/.local/final-pass/dsh-empty" .venv/bin/python -m pytest -q tests/test_dsh_agent.py
PAO_CODEX_LIVE=1 .venv/bin/python -m pytest -q tests/test_a6_codex.py
```

分页专项 3 项、完整 DSH 文件 15 项、A6 套件 18 项全部通过。A6 套件包含三项合成分页及启用本机 Codex 的正常聊天、续聊、故障注入和中断用例。Python 仍报告既有 Starlette／HTTPX 弃用提示。
