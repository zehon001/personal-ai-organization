# Personal AI Organization

从仓库根目录工作。用 [README](README.md) 定位启动入口，按改动范围查看 [架构](docs/architecture.md)、[API 契约](docs/contracts/openapi.yaml)、[测试](docs/testing.md) 或 [离线恢复](docs/recovery.md)。

- `apps/web` 是中文控制台，`apps/api` 提供 FastAPI 和独立 Worker，`apps/extensions` 装配组织服务。PostgreSQL 保存组织状态和审计事实。项目 ACL 先于检索与执行。Runtime 无权变更组织授权。
- 使用当前空白基线开发，按测试场景创建合成项目和普通 Bot。演示包显式安装。真实本地 Agent、受控 Adapter 和静态 DEMO 的验收证据分别记录。
- 本仓库允许本地改动和专用开发库操作。现有业务仓库和 Owner 正在使用的数据库、Workspace 均只读。外部写入、发送、发布和推送需要本次用户授权。业务原始材料、设备标识和凭据留在私有存储。
- 运行受影响的测试。界面改动用 Chrome 实操，截图保存在已忽略的 `test-results/`。产品用法或契约变化时更新对应的现行文档，阶段验收集中在 [验收记录](docs/verification.md)。
