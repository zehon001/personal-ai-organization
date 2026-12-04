# A3 · Profile 与 Binding 分离验收

2026-12-05，Asia/Shanghai。从远端 `main@cc5d40e68054d8810a62b5f04b1f921795182b92` 实施。真实运行使用本机 DSH Desktop 和合成文本，受控执行使用固定逐轮 Adapter。两种 Chrome 环境均连接真实 FastAPI、隔离 PostgreSQL、独立 Chat Worker 和 Task Worker。

## 配置和执行

- Profile 只有五组组织配置，Bot 稳定标识来自成员目录。无运行版本时可发布 Profile 和建立组织会话。Profile 拒绝厂商字段。Binding 使用实例 Schema 独立发布、比较和回滚，并审计原生完全访问确认。两个命令的版本、预期修订和幂等键分别生效。 [Profile Schema](../../apps/api/profile_schema.py) · [Binding 测试](../../tests/test_a3_configuration.py)
- 显式换绑沿用固定且仍获授权的 Profile。独立重置可固定最新发布版。现有代次使用固定原生配置，Binding 或组织权限收窄时在派发前阻断。真实 DSH 测试核验只读和工作区可写、两轮复用原生 Session、拒绝后重置及缓存用量来源。 [实机用例](../../tests/test_a2_dsh_live.py)
- 沙盒和润色固定草稿和所选 Binding Version，通过统一 PAO Session、Invocation、事件及 Worker 执行。只读预览可以在组织范围内用于未发布的 Bot。正式发布列表排除预览版本。撤权在实例探测前拒绝。待核验沿原调用读取。真实润色将原文作为编辑数据，候选保留了原文中的合成编号。 [Chrome 操作](../../apps/web/tests/a3-configuration.spec.ts)
- Profile 配置投影、老命令签名序列化、Binding 来源列、直接润色调用和旧目录入口已退出在线链路。目录和 Adapter Schema 由 Runtime Registry 提供，DSH 插件操作位于 Adapter 管理入口。旧 Profile 转换只在历史迁移脚本中引用旧类型。

## 数据保全

- 开发主库为迁移 101。数据库一致性备份在独立库恢复并核对 94 张表。最终迁移在隔离恢复库验证 101→107→108 和重复启动。
- 107→108 有 85 张表的行数和数据指纹一致。保留 68 个正式 Profile 版本及指令原文和 SHA-256、24 份草稿、22 条预览。两份历史草稿留下待核准的 Binding 原生设置。运行版本按当时生效配置和历史 Session 的实际配置差异登记。
- 15 条原 Invocation 的身份、请求键、输入摘要、派发时间、原生映射和状态一致，其中 1 条仍待核验。现有工作目录与指令摘要保留。注入无效历史草稿时迁移事务完整回滚。
- 联合工作区备份因现有路径权限检查被拒绝。A3 使用数据库恢复副本和测试工作区，开发主库复读仍为 101。工作区归档和文件指纹随 A5 离线导入继续核验。

## 验收记录

|环境|结果与证据|
|---|---|
|定向后端及契约|联合定向 89 项通过，真实 DSH 专项 2 项通过。目录和 Workspace 调整后再跑 12 项，历史上下文和润色 3 项通过。OpenAPI 195 个契约子检查通过。保留 Starlette TestClient 弃用提示。|
|真实 DSH Chrome|正式 Chat 经 Worker 重启和 Chrome 刷新后续聊，R0 Task 交付及原生高权限发布确认通过。Studio 独立发布和回滚、沙盒和润色通过。 [发布与回滚](a3-binding-desktop.png) · [沙盒](a3-preview-desktop.png) · [润色候选](a3-polish-desktop.png) · [完全访问确认](a3-permission-confirmation.png)|
|受控逐轮 Chrome|断开 DSH 后完成正式 Chat 和 Task。Studio 发布、回滚、沙盒和润色通过。 [发布与回滚](a3-binding-turn.png) · [沙盒](a3-preview-turn.png) · [候选](a3-polish-turn.png)|
|静态检查|生产构建、关联 ESLint、Ruff 和 Git Diff 检查通过。Adapter 接收 Binding 配置和有效策略，组织 Profile Schema 无厂商依赖。|

早期复测暴露了 104 迁移依赖在线 Binding 写入、108 草稿约束、未发布预览的策略版本字段及快速重新进入 Studio 的问题。修复后按原范围复测。初次真实润色将原文误判为缺失，随后用独立只读编辑指令和结构化原文重测，并断言候选保留原文中的合成编号。
