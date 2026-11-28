# 模块规格：Task Orchestration

Request 是目标；Task 是执行单元。简单问答不必创建 Request；异步、多步骤或协作才创建。一个 Task 一个 accountable assignee，可有协作者。依赖图必须无环。

调度根据任务类型、Domain、Project Scope、Bot Lifecycle、Capability 和负载筛选；无合适成员时不得强行派发。派发前 Policy Check；启动时固定 Profile/Skill/Context Snapshot；完成时验证 Output Contract。

API：POST/GET requests、POST requests/{id}/decompose、POST tasks、POST tasks/{id}/assign|cancel|retry|reopen、GET tasks/{id}/timeline。验收：幂等、防重复、依赖无环、Worker 重启恢复、终态由服务端控制。
