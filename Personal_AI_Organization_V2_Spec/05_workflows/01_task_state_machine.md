# Request / Task 状态机

Request：draft→submitted→active→waiting_owner/completed/cancelled。Request 包含多个 Task。

Task：draft→queued→assigned→running；running 可转 waiting_for_input、waiting_approval、blocked、retrying、completed、failed、cancelled。终态 completed/failed/cancelled。重开必须记录原因和新 attempt。

转换规则：assigned→running 需 Runtime Session；waiting_approval 需 Approval Request；批准后重新检查授权有效性；completed 必须 Output Contract 验证和 Artifact 保存；retrying 仅允许 retryable error 且未超次数；终态不可由 Agent 直接覆盖。
