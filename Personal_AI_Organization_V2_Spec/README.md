# Personal AI Organization — V2 工程实施规格书

本包把产品愿景升级为工程规格：模块边界、实体关系、字段契约、状态机、API、权限、测试、Dolphin 验收和 Codex 阶段任务。它是新产品的新仓库，不是 Blueprint Studio 的改名版。

## 核心约束
1. 新建独立仓库；Blueprint Studio 只做实验参考。
2. 模块化单体 + Worker；不提前微服务化。
3. PostgreSQL 是业务事实源，pgvector 只是检索索引。
4. Bot Identity 不等于进程、模型或 Session。
5. Request、Task、Message、Activity、Artifact、Evidence 分离。
6. Memory、Knowledge、Experience Card、Skill 分离。
7. 所有 Agent 输出默认候选，必须有来源和验证门槛。
8. 调查与修复分离；QA 无记录只建 Knowledge Gap/Investigation。
9. SDK QA 是单 Bot 多 Project，检索前做项目 ACL。
10. Dolphin 首批成员：Personal Assistant、Dolphin 排查、Dolphin 错误报表、SDK 客服 QA。暂不创建固定开发/测试/Review Bot。
11. 工具调用由服务端 Policy Engine + Tool Gateway 强制授权。
12. M0-M3 Dolphin 只读。真实字段、路径、命令和 Skill 必须由本机 Codex 审计，禁止猜测。

## 目录
- `01_product/` 产品愿景、术语、原则
- `02_architecture/` 架构、Runtime、事件、部署
- `03_data_model/` 实体关系、字段契约
- `04_modules/` 模块工程规格
- `05_workflows/` 状态机和业务闭环
- `06_ui/` 页面信息架构和交互
- `07_dolphin_pilot/` Dolphin 发现、适配器和验收
- `08_quality_security_ops/` 测试、安全、运维
- `09_codex/` 主执行提示词和阶段模板
- `schemas/` JSON Schema；`openapi/` API 草案；`prototype/` 可点击原型；`diagrams/` Mermaid 图

先读产品、架构、数据模型，再读模块规格。Codex 只执行 M0，完成审计后再进入 M1。
