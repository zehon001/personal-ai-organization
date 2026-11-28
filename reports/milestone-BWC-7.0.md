# BWC-7.0 本机盘点与权限门槛

2026-11-29，本地 main 从 d97ce66 快进到 5afb093，变更仅为两份 BWC-7 规格。开发 API 与任务 Worker 就绪。升级前在隔离库和 Chrome 完整执行原回归，68 项后端测试、195 个子检查与 16 项 Playwright 全部通过，ESLint、TypeScript/Vite、Ruff 检查和格式通过。额外的真实按会话注册探测通过。升级前 PostgreSQL 83 表、当前组织目录 68 项恢复核验成功，Studio 旧根另有逐文件清单并原地保留。

[四 Bot 及历史原生引用盘点](../docs/discovery/bwc7-workspace-inventory.md) · [逐文件清单](../docs/discovery/bwc7-inventory.json) · [真实能力矩阵](../docs/discovery/bwc7-dsh-tool-capability.md)
