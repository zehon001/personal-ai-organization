# PAO 2.0 设计包

**设计评审稿 R2 · 2026-12-12**　私人 AI Bot 聊天工作站，本机单 Owner。已进入产品实施阶段。见[运行入口](../../README.md)及[验收记录](../verification.md)。

[打开空白原型](prototype/index.html) · [打开合成示例](prototype/index.html#demo) · [产品规格](product-spec.md) · [总体架构](architecture.md)

## 从空白开始

现有 PAO 数据全部是测试数据，没有线上或实际使用数据。**不保留、不兼容、不迁移。** 2.0 从全新的本机 SQLite 库和空目录开始。长期约束见 [AGENTS.md](../../AGENTS.md)。

1. 在第一次保存设置、创建 Bot 或导入技能时确认空数据目录。创建 Bot，确认显示名与唯一稳定标识。填写开场和行为前言，校验并手动发布。
2. 选择可用连接，第一次发送或点击「＋」建立会话。没有连接时保留输入，恢复后手动发送。
3. 每个会话固定创建时的发布版和工作区，技能独立保存，下一轮按最新绑定核验。各会话均可关闭、恢复、重命名和永久删除。
4. 主线和讨论串分别选 Agent。跨接入发送前核对资料，接收后生效。结果不明先核验。用户消息旁的「发送详情」保留当时的输入和来源。

## 同一个 Bot 下的三段对话

```text
同一个 Bot「研发专家」                                      已发布 v4
│
├─ 架构评审 · 主线 v3      Codex A1 ──→ DSH B1 ──→ Codex A2
│  └─ 第 8 条的讨论串    Codex T1 · v3，独立原生会话和输入草稿
├─ 接口讨论 · 主线 v3    DSH B2，关闭标签后仍可从最近会话恢复
└─ 评审 · 主线 v4        新会话使用 v4 人设，技能与旧会话同步
```

A1 与 A2 是同一条 PAO 聊天中使用过的两个 Codex 原生会话。若用户还没发给 DSH 就选回 Codex，A1 经核验后仍可续用。若 DSH 已确认接收，A2 从主线受限摘录继续，讨论串内容不会自动混入。保有全部历史不代表目标模型掌握全部历史。

在[合成示例](prototype/index.html#demo)选择「门店导出 · 第 31 轮」，点击「发送预览」，可调整历史摘录、核对待提交原文，也可在预览底部选择「送达待核验」，查看未收到回执时能做什么。原型仅使用合成片段。设计依据见[第 31 轮的实际输入示意](agent-switching.md#12-第-31-轮到底交给-codex-什么)。它逐条对照哪些话应该带给 Codex、哪些资料需要排除，以及为什么保留 DSH 的结论并不需要恢复 DSH 的运行状态。

## 数据怎么放

数据默认保存在本机。工作文件与私有记录分开。

| 想找什么 | 示例位置 |
|---|---|
| 聊天记录、发送详情、版本、运行状态 | `~/.pao/pao.sqlite` |
| 某个 Bot 的会话文件 | `~/.pao/bots/dev-helper/conversations/架构评审-a3f7c2/` |
| 这次对话的原生映射资料 | 会话目录内的 `sessions/codex-main-f2b810/`，按需建立 |
| 全局技能 | `~/.pao/skills/code-review/SKILL.md` |
| 日常维护的文件和产物 | `~/.pao/workspaces/dev-helper/` |
| 交给原生 Agent 的技能副本 | 工作区内的 `.agents/skills/code-review/` |

工作区可用普通文件工具维护。历史与配置使用当前格式的一致备份。[完整目录](architecture.md#62-人能读懂的目录) · [目录设置](data-lifecycle.md#2-目录设置) · [原生技能](architecture-decisions.md#adr-06)

## 按问题阅读

| 想确认的问题 | 看哪里 |
|---|---|
| 首次启动、创建 Bot、编辑发布和持续聊天是什么体验 | [产品规格](product-spec.md) |
| 目前能直接操作什么，哪些仍是模拟或下一轮建议 | [原型说明与差异](prototype/README.md) · [单文件 HTML](prototype/index.html) |
| 首阶段能力如何排序，三种接入分别有哪些证据 | [交付范围与评审优先级](product-spec.md#41-必须交付) · [接入能力矩阵](agent-switching.md#8-适配器能力与接入判断) |
| 如何接入官方 DSH CLI，能否在 PAO 核对实际发送内容，何时可以不用 Desktop | [DSH 双接入与发送详情](dsh-access.md) |
| Orca 的实际源码做了什么，哪些可借鉴 | [Orca 源码研究与固定提交](orca-reference.md) |
| 如何预选、交接、回切、停止、去重、处理回执丢失 | [Agent 切换与上下文交接协议](agent-switching.md) |
| 各对象如何关联，哪些现行代码可以复用 | [总体架构及数据模型](architecture.md) |
| 文件、技能、附件、删除和原样备份 | [数据生命周期](data-lifecycle.md) |
| 为什么只用 SQLite | [数据库决策 ADR-01](architecture-decisions.md#adr-01) |
| 产品范围与默认行为 | [产品取舍](product-spec.md#14-产品取舍) · [决策记录](product-spec.md#16-设计决策记录) |

## 产品实现与接入限制

运行方式见[项目说明](../../README.md)。Web 与服务使用[本机接口](openapi.yaml)。当前 DSH Desktop 的专用桥接没有通用 Git 工具，仓库安装由用户单次授权 PAO 获取，默认 Agent 只核对来源、提交号和技能名。实际能力和验证状态见[适配器说明](../../apps/pao/adapters/README.md)与[验收记录](../verification.md)。

## 评审边界

HTML 只模拟交互，不连接数据库或真实 Agent。真实接入、受控故障和设计原型分别核验。产品范围集中于 Bot 聊天，暂不扩展项目、任务、审批、知识库、长期记忆或自动化。

当前工作边界以[仓库约定](../../AGENTS.md)为准。原型中的模拟能力与产品实测分别记录。
