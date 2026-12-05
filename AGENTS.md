# Personal AI Organization

从根目录工作。开始或恢复前先读 docs/implementation/STATUS.md、PLAN.md、TRACEABILITY.md，对照 Git、当前阶段报告与实际服务。契约差异查 CONTRACTS.md 与 DECISIONS.md。当前按 Personal_AI_Organization_V2_Spec/ 中的 V2 只读设计基线实施和验收，docs/references/v1/ 的 V1 规划书作为产品场景与交互设计的补充参考。

- apps/web 是中文控制台，apps/api 是 FastAPI 与独立 Worker，apps/extensions 承载组织服务与可选系统集成。PostgreSQL 是事实源，Runtime 不能更改组织权限。
- Dolphin 报表、Dolphin 问题调查和 SDK QA 是演示包中的可选普通成员。成员通过 Profile、Skill、Tool、Capability 和项目授权开展工作。项目 ACL 先于检索。项目问答未命中时登记知识缺口。报表、根因、修复决策、执行窗口和发布各自留存证据。
- 本项目允许本地修改和 dev 数据库操作。Dolphin 及已有仓库只读。授权范围不包括外部发送、写入、发布、推送。严禁提交原始业务报告、设备标识或凭据。
- scripts/db.sh start 管理私有开发数据库，scripts/dev.sh 启动应用。验证命令见 README.md。每个单元验证后更新状态、需求追踪和阶段报告。区分 DEMO、真实本地资产、实时服务。每次界面交付实际操作并截图。
