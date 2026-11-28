# M0 审计

M0.1、M0.2 已核验。docs/discovery 下十项审计记录含版本/符号和范围，STATUS、PLAN、DECISIONS、TRACEABILITY 已建立。运行 git rev-parse/ls-remote、dsh --version/--help、scripts/db.sh start，以及历史 analyze(counts) 对照。PostgreSQL 17.12 私有集群启动成功；31/31 历史汇总可复算，20 份有应用代码。M0.3 的契约验证结果随后补入。
未核验 DSH 模型/工具协议及业务数据库时区，正式问题调查编排缺失。各自影响见 unknowns-and-risks。下一项为 M1 交互截图、M2 持久任务和 M3 可审计的只读报表。
