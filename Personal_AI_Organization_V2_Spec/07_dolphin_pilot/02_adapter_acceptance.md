# Dolphin Adapter 与验收

Report Adapter：真实审计后确定参数，逻辑上覆盖 Project/Application/Platform/Time Window、查询参数、Artifact、来源元数据、过滤回显和数据质量校验。

Troubleshooting Adapter：输入问题上下文、项目/应用/平台/时间范围、授权数据源、Skill Version；输出排查步骤、Evidence、Findings、排除假设、未知项和建议。

SDK QA：输入问题、项目范围、平台/版本/时间和请求者授权；输出答案、Evidence、certainty、记录状态或 Knowledge Gap。项目不明确先澄清。

验收：已知问题可引用确认记录；无记录明确未知且只创建调查；项目歧义不跨项目猜测；相似问题只返回授权数据；平台过滤在计划/查询/聚合/报告一致；时间边界时区遵循真实 Skill；报表异常不宣称根因；证据不足标 hypothesis；Runtime 中断恢复不重复副作用；越权检索拒绝并审计。

报表模板：Scope/Applied Filters、Data Source/Collection Time、Summary、Distribution、Anomalies、Data Quality、Limitations、Evidence。排查模板：Issue、Scope、Symptoms、Evidence、Steps、Findings、Certainty、Ruled Out、Unknowns、Recommendation、Repair Needed。
