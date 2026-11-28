# 桌面 DSH 文件工具能力

本机已安装的 dsh-agent-bridge 与源码 7d53fdd 的 scoped-socket.js 及 restrict-tools.js 指纹逐一相同。在独占的空临时目录创建真实 PAO Session，读取投影，并通过专用 socket 对空工具清单发起注册与撤销请求。两次均收到 bridge/unsupported-operation。结束后按测试登记清理。主机 SDK 的 AgentToolRegistry 可按 Agent 配置可见工具，当前安装的 PAO preset 使用 restrict({allow: []})，专用协议没有对应的 provider 生命周期。

|必要能力|当前 PAO 传输实测或证据|
|---|---|
|仅为目标 Session 注入文件 provider|专用 socket 方法表封闭，注册操作被拒绝|
|可信 Session 与 request 标识|原生投影能核验 cwd、preset 和权限；未获得文件调用的身份回执|
|逐调用短期 capability|当前桥没有文件调用入口|
|参数摘要、决定、结果与 tool call ID|无可核验的 PAO 文件工具事件|
|运行中撤销|撤销方法返回 unsupported-operation|
|排除其他 Session|空工具集隔离可验证。授权后的隔离没有运行证据|
|关闭高权限工具|真实投影 pao-chat / read-only，安装的预设固定空允许列表|

结论限定于本机已安装的 PAO 桥。Agent 文件工具状态为 **unsupported**。Owner 经组织 Gateway 管理文件，任务 Worker 可登记实际提交的模型回复。验证命令为 `PAO_BWC7_LIVE=1 .venv/bin/python -m pytest -q tests/test_bwc7_live.py`。
