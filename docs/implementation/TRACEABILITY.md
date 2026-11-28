# 需求追踪

规格路径相对 Personal_AI_Organization_V2_Spec/。阶段报告位于 reports/。表中“已验证”限定于所列的适配器、数据与验收条件。生产执行权限与 DEMO 独立记录。

|编号|来源与章节|实施任务|实现位置|验收方法|证据与状态|
|---|---|---|---|---|---|
|REQ-01 独立仓库与只读审计|README；07/01 发现；09 主执行提示词|M0.1/2|docs/discovery、scripts/db.sh|定位版本/符号、远端只读、复算历史结果|milestone-M0，已验证|
|REQ-02 一致契约|03 字段、05 生命周期、schemas、openapi|M0.3|docs/implementation/CONTRACTS.md、schemas、openapi.yaml|正反例、OpenAPI 3.1 校验、逐字段比较运行时路由|tests/contracts，已验证|
|REQ-03 中文控制台与四名成员|01/01 首批成员；06/01-02|M1.1-3|apps/web/src|十一入口、三条主路径、详情、五种状态、移动无溢出|milestone-M1、m1-* 截图；DEMO 视觉与真实服务联调已分别验证|
|REQ-04 稳定身份与聊天|02/02 Profile；04/01-02|M2.1|apps/api/core.py、main.py；apps/extensions/text_runtime.py；apps/web/src/Local.tsx|Profile 版本、消息顺序、刷新/SSE、私有上下文、真实本机模型输出与停止|milestone-M2、M2-local-model.png、tests/test_text_runtime.py；已验证|
|REQ-05 可恢复任务与 Runtime|02/02-03；04/03；05/01|M2.2/3|apps/api/worker.py、gates.py、runtime.py|幂等、审批恢复、未知结果人工核对、两进程接力、死信和游标|apps/api/tests、milestone-M2；已验证。本地通用任务执行模式明确为 demo_receipt|
|REQ-06 范围一致的报表|07/02 Report Adapter|M3.1|apps/extensions/pilot.py；scripts/collect_report.py、replay_golden.py|重放、重复导入、错平台/窗口/应用、Android 和 iOS 各执行一个真实窗口|milestone-M3、测试指纹；历史及实时路径已验证|
|REQ-07 排查与跨项目客服|04/02；05/03；07/02 Troubleshooting、SDK QA|M3.2|apps/extensions/pilot.py、assistant.py、logs.py|确认及过期版本、缺口去重、跨项目拒绝、日志行号与时间窗、统计不推导根因|tests/test_pilot_changes.py、test_pilot_browser.py、M3-pilot.png；已验证。上游深度诊断见 REQ-15|
|REQ-08 私有记忆与知识版本|04/04-05、07；05/02|M4.1|apps/extensions/assets.py、sharing.py；apps/web/src/Assets.tsx|纠正/失效留痕、证据时效、不可变版本、跨项目脱敏审批、撤销成员权限|tests/test_assets.py、milestone-M4；本地 API/Chrome 已验证|
|REQ-09 Skill 生命周期|04/06-07；05/02|M4.2|apps/extensions/assets.py、sharing.py、growth.py|声明式权限/扫描、机器运行正反例、独立回归、固定采用、反馈、版本回滚|milestone-M4、M4-sharing.png；内置 R0 类型已验证|
|REQ-10 调查决策与变更治理|04/09-10；05/03|M5.1|apps/extensions/governance.py、release.py；apps/web/src/Modules.tsx|不改/观察/待证、票据参数/权限/时效、执行与回滚、R3 独立审批、重复记录|milestone-M5、M5-approval.png；真实本地 DB 写与模拟发布演练已验证|
|REQ-11 独立评估与反思|04/08；08/01 Evaluation|M6.1|apps/extensions/growth.py、growth.sql|固定预期和留出案例、样本门槛、失败与证据、重大事件及定时整合|tests/test_growth_automation.py、milestone-M6；机制已验证。长期效果见 REQ-17|
|REQ-12 自动化与第二领域|04/11；08/02 运维|M7.1|apps/extensions/automation.py；apps/web/src/GrowthAutomation.tsx|事件/定时/手动、幂等预算、撤权和全局停止、文档摘录实际交付|tests/test_growth_automation.py、milestone-M7；本地 R0 已验证|
|REQ-13 资产可迁移与恢复|02/03 部署；08/02 备份|M0.1/M7.1|scripts/backup.py、PostgreSQL 迁移|同一事务快照导出，独立新库恢复，比对全表行数及指纹|reports/acceptance.md；开发库已验证|
|REQ-14 DSH 适配|02/02 Runtime Adapter；09 审计|M2.3 扩展；Phase 1 补充|apps/api/dsh_agent.py；dsh-agent-bridge|在桌面 DSH 选择模型、创建项目会话并读回权限|见 [模型下拉与现有桥接插件](../../reports/blueprint-style/acceptance.md#模型下拉与现有桥接插件)。通用任务 Runtime 使用各自的验证路径|
|REQ-15 跨仓库/日志根因调查|07/01-02|M3.2 外部接入|bizarch-issue-investigation 上游登记、docs/discovery|需要可调用固定版本及同范围日志/源码案例|阻塞在上游正式调查编排尚未上线；只读聚合与音频日志补证可独立使用|
|REQ-16 第三方高风险工具与生产部署|04/06、09-10；08/02|M4.2/M5.1 部署扩展|开发沙盒与声明式类型边界见报告|第三方执行器的隔离、授权、审计及真实发布需单独验收|明确延期。当前仅本地受控演练；远程认证、二进制附件扫描及生产压测未执行|
|REQ-17 真实成长效果|04/08 Growth|M6.1 持续观察|独立评估案例与运行记录|跨期可比较的真实标注集、失败复核与追踪|未开始长期业务观察；目前案例验证机制，不据此推断能力提升|

## Bot & Chat Phase 1

REQ-03 和 REQ-04 的本地交互、配置、消息与会话能力在 [Phase 1 A–J 追踪](../phase-1-bot-chat/TRACEABILITY.md) 追加核验。既有项目试点、任务及知识的测试继续使用原需求 ID。

| 补充需求 | 契约与实现 | 验收 |
| --- | --- | --- |
| REQ-03 Bot Studio 视觉与双向文字编辑 | BotStudio.tsx、studio-text.ts；15 个分区与 Profile 草稿契约 | 浏览器双向编辑、独立保存并继续发布、Diff 与回滚。见 [Studio 截图](../../reports/dsh-agent-studio/studio-persona-whole.png) |
| REQ-04 DSH 原生聊天与项目权限 | 082、dsh_agent.py、chat_delivery.py；工作区及原生会话绑定 | ACL、幂等、权限漂移、实测 DSH 生成、图片、结构化提及及 Thread。见 [聊天截图](../../reports/dsh-agent-studio/chat-native-thread.png) |
| 插件来源、安装和模型设置 | 082、plugins.py、Plugins.tsx；GitHub 清单、固定版本及 DSH 真实安装状态 | 浏览器读取和刷新公开 GitHub 来源，真实 DSH 禁用安装、查询与卸载。见 [来源截图](../../reports/dsh-agent-studio/plugins-github-source.png) |

| 修订 | 浏览器验收 |
| --- | --- |
| REQ-03 全站深色与真实分组 | 控制台路由和 DEMO/本地模式共享根主题。Studio 3＋6＋6 分区、可选小节和整段往返。见 [分节](../../reports/blueprint-style/studio-persona.png) 和 [总览](../../reports/blueprint-style/overview-dark.png) |
| REQ-03 配色复核 | 截图像素核对一级菜单、分节开关和输入面。Playwright 断言菜单强调色、分节叠色与卡片色点。见 [配色取样](../../reports/blueprint-style/acceptance.md#配色复核) |
| REQ-04／REQ-14 直接选择 DSH 模型 | 在真实 DSH 连接下选择默认或指定模型，原生沙盒、发布和项目聊天使用绑定。见 [模型选择](../../reports/blueprint-style/studio-dsh-model.png) |
| REQ-03／REQ-14 控件与实例来源复核 | Chrome 核对按钮和下拉的尺寸、焦点及窄屏表现。对照桌面 DSH 与私有 DSH 目录，在现有联调实例跑通沙盒和原生项目聊天。见 [控件与模型来源](../../reports/blueprint-style/acceptance.md#控件与模型来源复核) |
| REQ-03／REQ-14 统一桌面 DSH | PAO 与 Blueprint Studio 实测模型和默认值一致。Chrome 核对只读配置、旧会话归档和新建项目会话。见 [统一桌面 DSH](../../reports/blueprint-style/acceptance.md#统一桌面-dsh) |
| REQ-03／REQ-14 模型下拉与插件合并 | Chrome 实测默认、Flash 和 Pro 可选。隔离测试库发布 Pro 后，原生 DSH 会话记录 Pro 且权限为只读。见 [模型下拉与现有桥接插件](../../reports/blueprint-style/acceptance.md#模型下拉与现有桥接插件) |
| REQ-03／REQ-04／REQ-14 模型设置与 Bot 工作区 | Chrome 核对思考强度和权限下拉、工作区二级入口、目录保存、构建、重置及窄屏。隔离库新建原生空会话，读回权限与工作目录。见 [模型设置与工作区](../../reports/blueprint-style/acceptance.md#模型设置与工作区) |
