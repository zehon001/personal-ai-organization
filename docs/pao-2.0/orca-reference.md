# Orca 如何在同一聊天里切换 Agent

**结论。可以借鉴它选择目标、交接历史和确认送达的做法。PAO 首版建议在实际跨 Agent 后建立新的原生会话，以 PAO 记录构造可检查的上下文。** 原生续接只用于仍有连续性证据的同一运行环境。这样能同时保住聊天历史、权限边界和对故障的解释能力。

本页说明证据和取舍。PAO 的规则以[切换协议](agent-switching.md)为准。研究日期为 2026-12-12，固定阅读 [Orca 提交 e5cd47644142](https://github.com/stablyai/orca/commit/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800)。下文的代码链接均指向这个提交。公开文档随项目更新。这里阅读了源码与上游断言，没有运行 Orca、安装依赖或调用真实 Agent，不能据此认定某一发行版、某两个账号或 PAO 的 DSH 桥接已通过联调。

## 1. 先区分四种用户动作

| 用户动作 | 哪一层改变 | 对 PAO 的价值 |
|---|---|---|
| 同一终端会话在聊天视图和终端之间切换 | 展示方式 | 说明界面状态可以独立于执行进程。PAO 首期不增加终端 |
| 从历史在另一种界面继续、从回答处分叉 | 视具体入口创建副本或新会话 | 可以借鉴来源追踪。PAO 讨论串只继承根消息及明确引用 |
| 同一 Agent 调模型、强度、账号 | 模型参数或身份边界 | 重新检查实际支持的参数。账号变化按新的数据接收方处理 |
| 同一结构化聊天下一条消息选另一 Agent | 聊天身份不变，执行者变化 | 本次重点。需要准备上下文、独立运行身份和可靠的交接记录 |

[Orca 的 Chat UI 说明](https://orca.dev/docs/agents/native-chat)分开描述了终端视图、历史副本、跨 Agent 交接和发送结果核验。其 DSH 接入使用官方 CLI 的 ACP 模式。PAO 当前使用 [DSH Desktop 桥接](../../apps/api/dsh_runtime_adapter.py#L118)。协议、会话生命周期、模型列表和附件权限需要逐个核对。不能把两者的能力表互相套用。

## 2. 从选择到第一条回复的源码路径

| 步骤 | 在该提交中能确认的行为 | PAO 采用方式 |
|---|---|---|
| 入口 | [发布开关](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/shared/agent-session/lifecycle/provider-switch/agent-session-provider-switch-release.ts#L1-L6)打开，[输入区逻辑](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/renderer/src/components/native-chat/session/options/structured/use-native-chat-harness-switch.ts#L69-L111)还检查宿主支持情况并读取当前草稿 | 连接健康、能力和当前范围都符合条件才允许发送 |
| 选择 | [目标选择](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/renderer/src/components/native-chat/session/options/structured/use-native-chat-harness-switch.ts#L113-L184)与当前执行者分开，选择原 Agent 可清除待切换状态，提交带上目标 | 输入栏显示“下次使用”，正在生成的回复保留原标记 |
| 等待 | [切换前检查](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/main/native-chat/agent-session-wire/operations/structured-agent-session-provider-switch-commit.ts#L40-L86)覆盖启动、停止、在途输入、活动轮次和仍由运行进程持有的工作 | 不能仅凭前端停止动画认为原轮次结束。首期等待时保留草稿，用户再次发送 |
| 提交 | [切换操作](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/main/native-chat/agent-session-wire/operations/structured-agent-session-provider-switch-commit.ts#L88-L157)先处理上一次待补的分隔行，依据历史和可恢复性构造交接，提交记录后补齐展示 | PAO 分开记录“准备目标”和“目标已接收”。确认接收才改变生效选择 |
| 运行身份 | [记录更新](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/main/runtime/agent-session/records/agent-session-record-provider-switch.ts#L72-L139)要求旧租约已释放，剔除旧运行配置，推进运行代次，恢复旧引用链或建立新边界 | 旧进程的迟到事件只能用于核对旧执行，不能改写当前选择 |
| 参数 | [选项与权限处理](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/main/native-chat/agent-session-wire/operations/structured-agent-session-provider-handoff.ts#L88-L173)过滤不适用字段、核对权限差异，限制排队切换时的权限扩大 | PAO 按可读范围、写入范围、联网和高风险操作分别比较，不假设不同 Agent 的同名权限等价 |
| 展示 | [分隔行写入](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/main/native-chat/agent-session-wire/operations/structured-agent-session-provider-handoff.ts#L175-L224)可根据切换记录补写。重启重复处理时能识别已有条目 | PAO 直接用已提交的切换事件生成分隔行。空白会话首次选择不用分隔行 |
| 历史 | [交接内容生成](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/main/native-chat/agent-session-wire/operations/structured-agent-session-provider-handoff.ts#L239-L321)从聊天日志取历史，排除当前提交和切换行，组装状态与摘录 | 只从当前范围读取可交接的内容。原始消息和交接资料分开 |
| 交付 | [首次请求准备](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/main/native-chat/agent-session-wire/delivery/structured-agent-session-handover.ts#L76-L113)检查交接是否已消费，[结果处理](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/main/native-chat/agent-session-wire/delivery/structured-agent-session-handover.ts#L270-L300)在明确接收后清理待交接标记 | 本地入队、发出调用、对端接收和生成完成分别记录 |
| 不确定性 | [派发错误处理](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/main/native-chat/agent-session-wire/delivery/structured-agent-session-handover-dispatch.ts#L18-L73)区分明确拒绝与结果不明。异常不自动等同于“从未发送” | 延续 PAO 的[原调用核验机制](../../apps/api/agent_execution.py#L475)。禁止看到超时就换 Agent 重发 |

## 3. 切回原 Agent 时到底发生什么

最容易误读的是“还能看到历史”。它只证明聊天应用保存了显示内容。判断能否继续原生上下文，还要看旧引用、账号、上下文边界，以及目标是否已经接收过请求。

| 过程 | Orca 的证据 | 对 PAO 的启发 |
|---|---|---|
| 空白聊天首次选 B | [上游空会话断言](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/main/native-chat/agent-session-wire/host/testing/structured-agent-session-provider-switch.test.ts#L78-L90)不要求交接文本或切换行 | 首次发送无需解释一次不存在的历史切换 |
| 选 B，未发，改回 A | [输入区选择](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/renderer/src/components/native-chat/session/options/structured/use-native-chat-harness-switch.ts#L113-L138)允许取消 | 不启动 B，不更改 A 的运行引用 |
| 已提交切换，B 启动失败，回 A | [回切条件](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/main/runtime/agent-session/records/agent-session-record-provider-switch.ts#L33-L70)检查旧引用链、目标身份、当前链是否为空和边界。[失败场景断言](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/main/native-chat/agent-session-wire/host/testing/structured-agent-session-switch-handover.test.ts#L320-L368)保留已写的历史行 | PAO 在已证明未送达时保持原选择。原引用可否继续仍要独立检查 |
| A → B，B 确认接收一轮，回 A | [Claude → Codex → Claude 的断言](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/main/native-chat/agent-session-wire/host/testing/structured-agent-session-provider-switch.test.ts#L92-L117)要求新上下文边界。[记录逻辑](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/main/runtime/agent-session/records/agent-session-record-provider-switch.ts#L120-L139)在普通切换时清空当前原生引用链 | 不能把“回到 A”解释成继续跑旧 A 并自动补齐差异。PAO 为新的 A 准备受限历史 |
| B 成功后继续使用 B | [首轮交接与第二轮断言](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/main/native-chat/agent-session-wire/host/testing/structured-agent-session-switch-handover.test.ts#L101-L138)首轮带入历史，后续不重复拼入同一份摘录 | 同一已确认的运行代次只消费一次交接 |
| 提交前后崩溃 | [恢复断言](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/main/native-chat/agent-session-wire/host/testing/structured-agent-session-switch-handover.test.ts#L444-L529)区分切换记录是否已提交 | PAO 还要核对 Agent 端是否已收。需要通知用户当前能安全做什么 |

上游断言主要使用受控运行环境。它们能解释设计意图，不能证明 DSH Desktop 和 Codex 的真实切换效果。

## 4. 有限上下文的取舍

Orca 将读取成本和模型输入成本分开限制。[历史读取上限](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/main/native-chat/agent-session-wire/operations/structured-agent-session-provider-handoff.ts#L40-L48)为 128 KiB 与 256 行。[摘录总预算](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/shared/agent-session/requests/agent-session-context-budget.ts#L1-L4)为 36,000 个字符计量单位。[摘录选择逻辑](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/shared/native-chat/transcript/agent-session-handoff-context.ts#L33-L111)将对话和工具证据分开考虑，优先照顾首个请求、最近请求和最近答复，最后恢复原顺序，并明确有无省略。推理内容被排除。[状态提取](https://github.com/stablyai/orca/blob/e5cd47644142d9a4b3e6e441cbdc5c5aa6552800/src/shared/native-chat/transcript/agent-session-handoff-state.ts#L27-L72)还能保留进行中的目标信息。

这些数值依赖上游日志、文本表示和使用场景。PAO 的预算还要考虑中文、图片、人格、技能声明和目标模型的输出预留。首版采用确定性摘录，允许使用有来源且范围仍合法的已有摘要。默认不额外发起一次模型调用。保留可查看的原消息定位，不引入上游的任务列表、编排、远端主机和自动换号机制。

## 5. 关键差异与成本

1. **提交时刻。** Orca 将执行者写入会话记录后仍可能启动失败。PAO 仅在目标明确未接收时保留原选择，已接收后的执行失败仍归目标。建议先持久化待发送和切换意图，等目标明确接收才提交生效选择。代价是需要“送达待核验”状态、原始派发凭据与可恢复的中间记录。
2. **旧会话。** PAO 留存历史映射用于解释与清理，切走后已经落后的原生会话不自动复用。用户会看到历史仍在、模型掌握的内容可能有省略。成本是额外输入与首次响应延时，收益是可以明确解释每次交接。
3. **权限。** 工具证据仅传可展示的结论。历史文件由当前连接重新授权，不沿用源 Agent 的路径、登录信息、访问句柄或命令。旧权限不可作为新授权。
4. **并发。** Orca 支持排队和更复杂的发送策略。PAO 首期每条主线或讨论串只允许一个未决轮次，不引入后台自动切换。不同范围共享可写目录时再检查占用。
5. **改造范围。** 可借鉴状态转换和故障语义。PAO 保留自己的 FastAPI、执行账本、消息与适配接口设计。不会引入 Orca 的进程管理栈、SQLite 日志格式或 UI 依赖。

返回[设计包首页](README.md) · 阅读[产品规则](product-spec.md) · 阅读[交接协议](agent-switching.md)
