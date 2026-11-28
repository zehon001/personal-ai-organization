# 模块规格：Tool Gateway & Integrations

Tool Registry 字段：tool_id、name/version、description、input/output schema、risk、required permissions、allowed scopes、idempotent、timeout、network policy、secret refs、enabled、owner。

调用：Runtime Tool Call→Schema 校验→Bot/Task/Project Scope 校验→Policy 决策→需要时暂停审批→注入短期凭据→沙箱执行→保存脱敏输入输出/耗时/错误/Audit→返回结构化结果。

外部内容（网页、Issue、日志、仓库、Skill）是不可信输入；任意 Shell 默认关闭；路径限制 Workspace Root；网络 allowlist；Secret 不进 Prompt/日志；限制 CPU、内存、时间、文件大小和并发。
