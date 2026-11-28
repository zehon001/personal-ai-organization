# Personal AI Organization — V1 实施方案包

本仓库是一份可交给 Codex 执行的独立产品实施任务书。它不是 Blueprint Studio 的改名版，也不要求沿用 DSH 的内部数据模型。

## 产品目标

建设一个长期运行的个人 AI 组织：用户通过自然聊天提出目标，专业 Bot 负责研究、分析、排查、整理和执行；组织中枢负责任务、权限、状态、记忆与知识治理；每次工作尽可能沉淀为可验证、可复用、可追踪的组织资产。

## 本包内容

- `docs/01-product-vision-and-scope.md`：产品定位、边界、最终形态
- `docs/02-architecture.md`：系统架构、核心实体、运行机制
- `docs/03-memory-knowledge-growth.md`：记忆、经验卡片、Skill 生命周期与成长机制
- `docs/04-workflows-and-governance.md`：Dolphin 验收流程、修复决策、审批和权限
- `docs/05-roadmap-and-milestones.md`：里程碑、交付物、验收标准
- `docs/06-ui-information-architecture.md`：控制台信息架构和页面要求
- `docs/07-codex-execution-brief.md`：给 Codex 的执行提示词和仓库工作规则
- `prototype/index.html`：可点击的控制台交互骨架（静态演示数据）
- `schemas/`：关键实体 JSON Schema 示例
- `references.md`：参考资料与工程原则

## 重要约束

1. 新产品必须在**新仓库**中创建。不得直接把 `blueprint-studio` 改名或作为新产品仓库继续开发。
2. Blueprint Studio 仅作为实验性参考。先审计其可复用代码，再决定是否复制少量模块；不得继承其未经验证的架构。
3. 三个 DSH 项目仅是用户参考来源，不是技术选型边界。可研究其他成熟架构、标准和产品。
4. 第一阶段真实验收只使用 Dolphin 项目：问题排查 Bot、错误报表 Bot、一个跨多个 SDK 项目的 SDK 客服 QA Bot。
5. 第一阶段不创建固定的开发、测试、Review Bot。只有进入代码修改任务时，才动态调用对应能力或外部 Agent Runtime。
6. QA 找不到记录时，只能发起调查/知识缺口流程，不得默认创建修复任务，更不得直接修改生产系统。
7. 所有示例数据均为演示，不代表 Dolphin 的真实结构、指标、路径或 GitLab 内容。
8. 私有 GitLab 源码和真实 Skill 必须由用户本机 Codex 在有权限的环境中检查。不能假设云端已经读取。
9. UI 必须先交付完整可导航骨架，后续里程碑逐步接入真实数据和操作。
10. 模块化单体优先；不要为了架构图把系统过早拆成微服务。

## 建议执行顺序

先让 Codex 阅读 `docs/07-codex-execution-brief.md`，再审计本地环境和 Dolphin Skill，然后按里程碑实现。不要让 Codex 一次性实现全部路线图。
