# 06 — 控制台信息架构与原型说明

## 1. 一级导航

1. Overview（总览）
2. Chat（聊天）
3. Tasks（需求与任务）
4. Organization（组织）
5. Knowledge Evolution（知识进化）
6. Memory（记忆）
7. Growth（成长）
8. Approvals（审批中心）
9. Automations（自动化）
10. Activity（动态）
11. Settings（设置）

Knowledge Evolution 必须是一级入口，不能埋进设置。

## 2. 视觉与交互原则

- 聊天为主要交互入口，避免后台表格风格覆盖全部产品。
- 左侧组织/会话导航，中间主内容，右侧上下文面板可收起。
- Overview 显示“需要关注的事”，而不是堆积所有指标。
- Organization 视图展示稳定归属关系；运行视图展示实时任务流，两者分开。
- Task 与 Chat 关联但不混为一体。
- 每张经验卡片优先展示标题、结论、适用范围、验证状态、版本；证据和细节折叠。
- 状态标签统一：Queued、Running、Waiting、Blocked、Completed、Failed。
- 空状态必须解释模块用途和下一步，不放空白表格。
- 页面必须兼容桌面端；移动端先保证查看和审批，不承诺完整配置能力。

## 3. 主要页面要求

### Overview
- 组织成员状态；
- 正在运行/阻塞/等待审批任务；
- 最近交付；
- 需要 Owner 决策；
- 最近知识成长；
- 最近活动。

### Chat
- 总助手和 Bot 会话；
- 消息引用、文件附件、任务卡片；
- 执行过程可折叠；
- 可查看委派对象、子任务、Artifact；
- 右侧 Bot 简介、项目范围、当前任务、相关知识。

### Tasks
- Request 视图与 Task 视图；
- 看板/列表/时间线；
- 依赖、负责人、优先级、状态、截止时间；
- 交付物和证据；
- 等待输入/审批原因。

### Knowledge Evolution
- Tabs：Experience Cards / Skills / Sharing Inbox / Adoption & Feedback / Version History。
- 卡片列表必须可读、可筛选、可比较版本。
- 共享申请显示来源、验证证据、目标范围、风险和影响 Bot。
- 采用反馈支持成功/部分有效/失败/过期。

### Memory
- 按 Bot 查看；
- 分类、来源、作用域、可信状态、最后复核时间；
- 查看、纠正、标记过期、删除（受审计和策略约束）。

### Growth
- Bot 成长时间线；
- 技能版本变化；
- 任务质量趋势；
- 失败复盘；
- 样本量和评估集说明。

### Approvals
- 分类：Change Proposal、Tool Action、Knowledge Sharing、Skill Release、Permission Change。
- 显示具体操作、资源、风险、证据、回滚、执行时间。
- 支持批准、拒绝、暂缓、要求补充信息。

## 4. 原型
`prototype/index.html` 是可点击静态原型，含 Overview、Chat、Tasks、Knowledge Evolution、Organization、Memory、Growth、Approvals 等视图。数据全部为演示数据，不能作为业务逻辑实现依据。
