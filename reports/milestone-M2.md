# M2 · 身份、聊天和可恢复的任务

2026-11-28。本地实现对应 M2.1–M2.3、REQ-04、REQ-05。在根目录运行 `scripts/dev.sh`，切换控制台到「本地服务」。API 默认端口 8875，数据库通过私有 Unix socket 访问。

| 工作单元 | 已验证的路径 | 证据 |
|---|---|---|
| M2.1 身份与会话 | 四名初始成员。会话按 Owner、项目和 Bot 授权，消息序号递增。同一消息命令并发重放只新增一对消息。Profile 修订保留旧版本，已启动的 Run 固定原版本。 | `apps/api/tests/test_core.py`；数据库迁移 `001_core.sql` |
| M2.1 只读输入与审计 | TXT/Markdown 经文件名、MIME、UTF-8 字节数、控制字符与内容检查后按惰性文本保存。撤权后拒绝读取，拒绝记录只含路由模板、动作和策略，数据库触发器禁止改写。 | `test_text_attachments_and_permission_audit`；`002_access.sql`、`003_task_constraints.sql` |
| M2.2 编排 | 原消息关联 Request 至 Task；命令签名检查、依赖环拒绝、取消/重开、已知超时限次退避。Owner 可报告带证据的未知结果，人工核对前禁止派发/重试。本地只读 Runtime 可用原回执校验和核对同一 Run，摘要不符则继续挂起。 | `test_reopen_bounded_retry_and_operator_unknown`、`test_rollback_dag_cancel_unknown_and_cursor` |
| M2.2 等待与恢复 | 创建 Task 可声明输入问题与前置审批。Worker 保存同一 Run 的等待原因。补充输入、绑定审批通过且参数/窗口/权限有效后才恢复；核验失败进入阻塞。恢复的是原任务的只读步骤。R2 执行由 M5 单独判断。 | `test_approval_input_resume_rechecks_grant_and_parameters` |
| M2.3 可靠性 | 业务状态与 Outbox 同事务，独立消费者以 event_id 幂等；投递失败退避，连续五次失败进入死信。独立 Worker 在第一次派发进程退出后恢复，同一 attempt 仅保存一份交付。真实 TCP 客户端断开 SSE 后以 Last-Event-ID 续传。 | `apps/api/tests/test_transport.py` |
| M2.3 Runtime | 通用任务产生明确标注 DEMO 的回执。本地只读文档摘录与报表快照使用 M7 固定来源适配器。运行快照保存 Bot/版本、项目和域、记忆与知识引用、固定 Skill、预算和输出契约。 | `apps/api/runtime.py`、`apps/api/worker.py`、M7 报告 |

验证命令：

```sh
export PAO_DATABASE_URL="$(scripts/db.sh url)"
.venv/bin/python -m pytest -q apps/api/tests
```

补充验收覆盖配置回滚产生新版本、草稿默认零项目授权、拆解的原子性、固定回执校验和对账、以及 /health 的独立 Worker 心跳与任务计数。定向测试使用临时 PostgreSQL schema，SSE 用临时回环端口。快照与旧版本在恢复、结束、重新开启后均可查。未执行生产负载测试。附件当前仅接受 64 KiB 以内的文本，二进制解析与防病毒引擎未接入。DSH 和远程 Runtime 协议仍需真实适配器验收。

## 本机文本模型验收

总助手的常规文本输入已接入经哈希校验的 Qwen2.5-0.5B-Instruct。模型 Worker 经私有 Unix socket 访问 llama.cpp，每次回复绑定 Profile、会话与项目。消息逐步更新同一序号，通过 SSE 通知读取者。撤权或停止会阻止后续写回。模型响应不自动转为可发布知识。
实际运行 python -m scripts.check_local_model：Chrome 发送合成中文问题，观察到 queued → generating → completed 并持久化候选回复；第二次真实生成通过停止按钮取消。另在隔离数据库测试命令重放、私有会话隔离、取消后写回和生成中授权失效。证据见 screenshots/M2-local-model.png 及 tests/test_text_runtime.py。

最终定向运行共 11 项通过。Worker 在同一事务保存运行证据、交付物及完成事件；原回执摘要和固定输入快照由数据库触发器保护。迁移 032 对早期交付重新计算内容摘要，区分核验通过与摘要不一致。
