# BWC-4 · 独立 Task Agent Session

任务新增 dsh_agent 执行模式，复用 Request、Task Run、审批、Artifact、Evidence 与复盘。每个 Run 独享目录和原生会话，运行与轮询在 HTTP 事务外。

## 验收记录

真实桌面测试确认同一 Bot 的 Chat 和 Task 都获得原生 accepted。聊天返回专属随机口令，任务独立回答 EMPTY，生成一个 agent_response。再次运行 Worker 无重复交付。tests/test_bwc_recovery.py 验证已确认回执入库一次、无终态转 unknown_outcome 且拒绝重试。

## 实施决定

既有 DEMO 和固定只读任务保持原契约。新任务绑定实际模型、权限、工作区、知识和 Skill 版本，单次派发，停机后按原生请求对账。
