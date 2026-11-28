# 实施决策

- D01 采用 React、TypeScript、Vite、FastAPI、psycopg、PostgreSQL 与独立 Worker。开发库使用项目私有目录的 Unix socket，可复用外部 PostgreSQL DSN。组织事实及版本不依赖 DSH 插件存储。
- D02 桌面以单 Owner 环回服务开发，演示和服务模式显式切换。外部监听部署需要单独鉴权、TLS、隔离与备份验收。
- D03 报表先支持已核实格式的本地历史产物，读取白名单字段，重复归档用内容摘要去重。旧结果缺少 appname 不能严格证明范围，跳过并记录。真实采集单独验证。
- D04 采用基线中更严格的业务语义。版本、事件和字段差异见 CONTRACTS.md。原始文档中的“M0 后停下”等执行节奏以本次目标文件为准。
