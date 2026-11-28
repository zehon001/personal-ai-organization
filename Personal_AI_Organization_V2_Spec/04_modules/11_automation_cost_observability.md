# 模块规格：Automation / Cost / Observability

Automation 字段：trigger(schedule/event/manual)、filters、target_bot/task_template、scope、permission_profile、budget、concurrency、retry、enabled、owner、stop_switch。每次运行重新 Policy Check，事件去重，保留 Run Record。

Cost 预算层级：Owner/Bot/Project/Task；限制 max_tokens、max_tool_calls、max_runtime_seconds、max_cost；超限 warning/pause/hard stop。

Trace：correlation_id 贯穿 Request、Task、Session、Tool Call、Evidence、Artifact、Knowledge Candidate。记录模型、Runtime、Profile/Skill Version、耗时、Token、工具错误和审批。敏感内容脱敏。
