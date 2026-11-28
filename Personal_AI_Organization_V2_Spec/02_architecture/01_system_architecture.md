# 总体架构

## 部署形态
模块化单体 API + Web 前端 + 独立 Worker + PostgreSQL + 对象存储。开发环境可 Docker Compose。初期不拆微服务。

```mermaid
flowchart TB
 UI[Console] --> API[API/BFF] --> CORE[Organization Core]
 CORE --> DB[(PostgreSQL)]
 CORE --> OUTBOX[Transactional Outbox] --> WORKER[Workers]
 WORKER --> ORCH[Task Orchestrator] --> POLICY[Policy Engine / Tool Gateway]
 POLICY --> RUNTIME[Runtime Adapter] --> AGENT[DSH / CLI / Remote Agent]
 WORKER --> MEM[Memory Engine]
 WORKER --> KNOW[Knowledge & Skill Registry]
 WORKER --> REF[Reflection & Evaluation]
 POLICY --> EXT[GitLab / Dolphin / MCP / APIs]
 CORE --> OBJ[(Object Storage)]
```

## 模块边界
- Presentation：展示和输入，不做最终权限判定。
- Organization Core：Bot、Team、Domain、Project、Conversation、Request、Task、Artifact、Activity。
- Orchestration：路由、依赖、重试、取消、审批等待和恢复。
- Runtime Adapter：适配 DSH/CLI/远程 Agent，不持有组织主数据。
- Memory：候选提取、召回、冲突、整理和失效。
- Knowledge：知识、经验卡片、Skill、版本、审批、采用和反馈。
- Reflection/Evaluation：复盘、评估、回归测试。
- Governance：Policy、Approval、Audit、预算和 Secret Reference。
- Integration：GitLab、Dolphin、日志、报表、MCP 等。

## 技术选型原则
React + TypeScript；API 选 FastAPI 或 NestJS（M0 ADR 决定，不双栈）；PostgreSQL；按需 pgvector；S3-compatible/MinIO/本地对象存储；SSE 优先；Worker 独立进程；数据库状态机先行，复杂长流程再评估 Temporal；OpenTelemetry 兼容 Trace。不得为“先进”引入无需求的 Kafka/Kubernetes/Neo4j/微服务。

## 依赖规则
Domain 不依赖 DSH/模型 SDK；所有工具调用经 Tool Gateway；检索先 ACL 后全文/向量排序；业务状态只由服务端状态机修改。

## 可靠性
Transactional Outbox：业务数据和事件同事务写入；消费者按 event_id 幂等；失败退避；超限进入 Dead Letter。Task、Approval、Session 状态持久化，服务重启后可恢复。
