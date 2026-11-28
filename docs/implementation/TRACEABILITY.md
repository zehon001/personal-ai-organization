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
|REQ-14 DSH 适配|02/02 Runtime Adapter；09 审计|M2.3 扩展|docs/discovery/dsh-runtime-audit.md|本机 CLI 存在，检查版本、headless --help、JSON 事件与权限参数说明|CLI 审计已验证；DSH 模型调用、协议兼容及恢复未验收。已验证运行器为本地文本、只读模板和 DEMO|
|REQ-15 跨仓库/日志根因调查|07/01-02|M3.2 外部接入|bizarch-issue-investigation 上游登记、docs/discovery|需要可调用固定版本及同范围日志/源码案例|阻塞在上游正式调查编排尚未上线；只读聚合与音频日志补证可独立使用|
|REQ-16 第三方高风险工具与生产部署|04/06、09-10；08/02|M4.2/M5.1 部署扩展|开发沙盒与声明式类型边界见报告|第三方执行器的隔离、授权、审计及真实发布需单独验收|明确延期。当前仅本地受控演练；远程认证、二进制附件扫描及生产压测未执行|
|REQ-17 真实成长效果|04/08 Growth|M6.1 持续观察|独立评估案例与运行记录|跨期可比较的真实标注集、失败复核与追踪|未开始长期业务观察；目前案例验证机制，不据此推断能力提升|
