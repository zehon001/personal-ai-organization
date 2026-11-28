# 模块规格：Governance & Approval

Policy Decision 输入：subject、action、resource、scope、risk、Task/Approval context、environment。输出 allow/deny/require_approval/step_up_auth + policy_id/reason/constraints。

R0 只读；R1 低影响可逆内部操作；R2 项目写入/配置/外部评论工单；R3 生产变更、发布、删除、支付、权限变更、对外承诺。每次 Tool Call 都执行 Policy；Approval 绑定动作、资源、参数摘要、风险和有效期；目标变化则失效。R3 强制人工审批。所有拒绝/批准写 append-only Audit。

Approval 页面展示申请者、动作、资源、风险、理由、证据、影响范围、回滚、建议时间、权限差异；支持批准、拒绝、暂缓、要求补充。
