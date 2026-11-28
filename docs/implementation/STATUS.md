# 实施状态

2026-11-28，main，本地开发。M0.1、M0.2 已核实环境与来源，M0.3 / M1 / M2 开发中。
开发 PostgreSQL 17 位于 .local/postgres，使用 scripts/db.sh start / url。Node 24、Python 3.12 虚拟环境已可用。本项目独立 Git，原始规格保留。
已复算 31 个历史报表的汇总和时间窗，20 个含完整应用代码，11 个无法严格匹配应用来源。实时服务与 DSH 协议未验收。
接下来完成契约、UI/Worker 实际运行、项目过滤和回放验收。项目运行方式见根目录 README，凭据不入库。

M3.1 增量：已启动 PostgreSQL 并运行核心与试点迁移。20 份历史报表投影已进入私有开发库，11 份按缺字段跳过。脚本 scripts/import_reports.py 支持摘要去重。独立只读采集正在验证。
