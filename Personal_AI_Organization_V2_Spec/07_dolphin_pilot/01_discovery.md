# Dolphin Pilot：发现与审计

## 历史线索（必须核验，不是当前事实）
此前讨论提及 SDK 平台维护体系有安装/分发、编排、通用 Skill、Dolphin、Seal 等职责；Dolphin 做组件错误分析；分析维度可能涉及应用×平台×时间窗口；平台过滤需贯穿计划、汇总和报告；Watchdog 曾负责任务派发、聚合、报告和通知。Codex 必须在当前仓库、分支、commit 和文件中核实。

## M0 步骤
1. 定位用户提供的 SDK 平台维护 Skill、版本和依赖。
2. 读取 Dolphin Skill、引用 Skill、脚本、配置、fixtures、测试。
3. 定位 Watchdog/编排调用链。
4. 定位安装/分发和 Skill 同步机制。
5. 检查 GitLab 权限，不输出凭据。
6. 绘制 As-Is 数据流和调用链。
7. 提取真实参数、默认值、过滤规则、时区、窗口和报表字段。
8. 建立脱敏 Golden Dataset 与历史结果对照。
9. 列出可复用/需 Adapter 化/不允许自动化的部分。
10. 无法访问则明确 UNKNOWN，Mock 继续，不猜接口。
