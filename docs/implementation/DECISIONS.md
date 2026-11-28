# 实施决策

- D01 采用 React、TypeScript、Vite、FastAPI、psycopg、PostgreSQL 与独立 Worker。开发库使用项目私有目录的 Unix socket，可复用外部 PostgreSQL DSN。组织事实及版本不依赖 DSH 插件存储。
- D02 桌面以单 Owner 环回服务开发，演示和服务模式显式切换。外部监听部署需要单独鉴权、TLS、隔离与备份验收。
- D03 报表先支持已核实格式的本地历史产物，读取白名单字段，重复归档用内容摘要去重。旧结果缺少 appname 不能严格证明范围，跳过并记录。真实采集单独验证。
- D04 采用基线中更严格的业务语义。版本、事件和字段差异见 CONTRACTS.md。原始文档中的“M0 后停下”等执行节奏以本次目标文件为准。
- D05 基础设施采用本机环回 API 8875 和前端 5173。默认端口 8787 被用户既有程序占用。Worker 与 API 共享 PostgreSQL，模型服务只使用私有 Unix socket。
- D06 自由文本对话选择可选的 Qwen2.5-0.5B-Instruct、固定量化文件和 llama.cpp。用于检验真实本地推理、流式事件、取消与恢复；模型不能使用文件、Shell、外部 URL 或业务工具。受验证的知识和统计由独立服务产生。源为 https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/9217f5db79a29953eb74d5343926648285ec7e67 。固定权重不纳入 Git。
