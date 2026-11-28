# 安全、隐私与运维

威胁：Prompt Injection、越权检索/工具、恶意 Skill、凭据泄漏、重放、路径逃逸、跨项目泄漏、错误知识推广、自动化失控。

防护：Policy + Tool Gateway；ACL 先于检索；Workspace 沙箱；网络 allowlist；Secret Manager 短期凭据；schema validation；外部内容标记不可信；Skill 静态扫描和依赖锁定；审批票据绑定动作/资源/参数摘要/有效期；R3 人工审批；append-only Audit；限制时间、内存、并发、Token、费用。

数据分类：Public/Internal/Project Confidential/Sensitive Personal/Secret。Secret 不进 Memory、Knowledge、Experience、普通日志和模型上下文。

运维：trace_id/correlation_id 贯穿全链路；面板显示 API/Worker/DB/Runtime、Active/Blocked/Dead Letter、Tool 失败、成本、Skill 反馈、审批积压。备份 DB、对象存储和 Skill Git；定期恢复演练；提供组织导出/导入和迁移校验。
