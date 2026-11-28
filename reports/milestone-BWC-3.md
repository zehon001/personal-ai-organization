# BWC-3 · 真实多轮聊天

总助手、Dolphin 排查和 Dolphin 报表 Bot 的普通聊天使用桌面 DSH。项目报表、带编号的证据调查和 SDK 知识查询继续使用组织服务。消息、占位回复、Invocation 与事件原子提交。

## Dolphin 报表 Bot 普通提问与来源 · 2026-11-29

开发库中「你是谁」的原调用使用 v1 的 `deterministic_service`，没有关联 Agent Invocation。页面顶部曾根据原生会话 ID 显示 `DSH Agent`。修正后，每条消息显示自身来源。报表 Bot 的 v2 将普通提问交给桌面模型，「最近报表」「最新报表」继续查询已授权项目的数据。

迁移 092 已应用到开发库。一个开放的原生报表会话此前只用过固定服务，现已切换到 v2，下一次模型调用按需建立上下文。升级前后核对了该会话全部四条消息的行指纹。原消息和消息来源一致，旧工作区和会话引用保存在迁移事件中。已归档的会话、已用过模型的会话以及自定义发布配置继续使用其原绑定。旧会话还可通过「重置 Agent 上下文」显式选择当前发布版本。

Chrome 在独立验收库中向报表 Bot 发送「你是谁」，`deepseek-flash` 回复「我是 **Dolphin 错误报表 Bot**」，并说明了统计职责和证据范围。测试将回复关联到同一原生 Session，核验 `turn.started`、`invocation.completed` 和实际报告的 94 个输出 token。随后发送「最近报表」，业务服务准确返回「当前项目还没有已导入的报表。」刷新后两个回复仍分别显示 `DSH Agent` 和 `Deterministic Service`。API 回归验证了离线普通提问返回失败，以及离线报表查询仍可访问组织数据。 [原生轮次与模型回执](bwc/reporter-turn.json) · [实测截图](bwc/reporter-dsh.png) · [浏览器操作](../apps/web/tests/bwc.spec.ts) · [迁移与离线回归](../tests/test_bwc_recovery.py)

## 验收记录

tests/test_bwc_live.py 的 chat_context 验收实际启动多个独立 Python Worker。在两个 Bot 中分别记住并取回不同合成书签编号；同一 Bot 的另一 Conversation 和重置后的会话均返回 EMPTY。实际开始生成后调用停止，重新读消息只得到已停止终态。

## 实施决定

同一会话保留固定模型及原生上下文。重置显式归档并更换原生 ID，历史消息仍存。Worker 重启仅对账已派发请求，未知结果阻止重放。原生事件和最终文本分开持久化。
