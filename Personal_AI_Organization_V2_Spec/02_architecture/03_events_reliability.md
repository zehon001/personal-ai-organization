# 事件、工作流和可靠性

Event Envelope 必须有 event_id、event_type、schema_version、aggregate_type/id、occurred_at、actor、scope、correlation_id、payload。核心事件覆盖 bot.profile.updated、request.created、task.*、artifact.created、evidence.created、approval.*、memory.*、knowledge.*、skill.*、adoption.feedback.created、evaluation.completed、automation.*。

Task 状态：draft → queued → assigned → running；running 可到 waiting_for_input / waiting_approval / blocked / retrying / completed / failed / cancelled。终态不可被 Agent 直接覆盖。

每次 Dispatch 和非幂等工具写操作必须有 idempotency_key。无法确认外部操作是否成功时进入 unknown_outcome，人工核验后再决定，不盲目重试。

部署基线：web、api、worker、postgres、object storage（可选）、runtime adapter。提供 health check、迁移、日志轮转、备份恢复和安全更新说明。
