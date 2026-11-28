# 实施状态

更新时间 2026-11-29 Asia/Shanghai。本地单 Owner 应用已升级到 Bot & Chat Phase 1。新阶段的单元状态、验证和已知能力边界见 [Phase 1 状态](../phase-1-bot-chat/STATUS.md) 与 [阶段验收](../../reports/phase-1-bot-chat/acceptance.md)。原 M0–M7 的交接记录如下。

## Bot Studio、插件与 DSH 会话

- 样式修订统一了本地和 DEMO 的近黑主题。资料、能力、管理各自显示 3、6、6 个二级分区。文字卡片使用带色条的编辑面，空的可选节可按需打开。
- 配色复核后，一级菜单和分节开关使用独立底面与 20% 蓝色叠层，选中蓝和分节色条按 Blueprint Studio 源码校准。已在 Chrome 核对取样与跨页渲染。见 [配色记录](../../reports/blueprint-style/acceptance.md#配色复核)。
- 控件复核后，Bot Studio 的普通、主操作和图标按钮及模型表单按 Blueprint Studio 的源码尺寸调整。原生系统下拉改为深色列表，支持键盘和窄屏操作。见 [控件与模型来源复核](../../reports/blueprint-style/acceptance.md#控件与模型来源复核)。
- 迁移 084 将活动 Bot 和草稿统一为桌面 DSH 默认模型，归档切换前的会话并保留历史记录。PAO 读取与 Blueprint Studio 同一桌面 DSH 的真实目录。旧的本机模型与私有 DSH 联调启动入口已删除。见 [统一桌面 DSH](../../reports/blueprint-style/acceptance.md#统一桌面-dsh)。
- 模型设置恢复桌面 DSH 下拉，默认和具体型号均可选。`dsh-agent-bridge` 接管 PAO 的模型目录和只读工作区接口，桌面 profile 已移除独立适配器。见 [模型下拉与现有桥接插件](../../reports/blueprint-style/acceptance.md#模型下拉与现有桥接插件)。
- 模型页使用桌面 DSH 的思考强度和权限预设。迁移 085 新增 Bot 工作区，提供系统目录选择、会话标题、复用、完成归档、构建和重置。见 [模型设置与工作区](../../reports/blueprint-style/acceptance.md#模型设置与工作区)。

首次交付记录如下。

- Studio 的 15 个分区改为两层标签呈现。职责、人设、上下文的文字卡片可切换分节和整段，并写入同一份 Profile 草稿。
- 本地导航增加插件页。DSHAgent 模型可配置，公开 GitHub 来源可读取、刷新和管理。DSH 列表已读回一次真实插件的安装和禁用状态，验收后卸载该测试插件。
- 原生会话适配器和迁移 082 已在私有开发服务运行。聊天默认选用已启用的 DSHAgent，创建时读取原生工作区和只读权限。全程使用本机 Qwen 生成；既有业务服务与 PAO 会话继续可用。详见 [补充验收](../../reports/dsh-agent-studio/acceptance.md)。

## 运行中

- 控制台 http://127.0.0.1:5173，首次使用本地服务，右上角可切换至独立 DEMO。API http://127.0.0.1:8875/docs，应用 Worker 和模型 Worker 已启动。使用 scripts/dev.sh 重新启动已实际验证。已有同一实例运行时脚本会提示端口占用。
- PostgreSQL 17 私有开发集群在 .local/postgres。源 DSN 通过 scripts/db.sh url 输出。DSH 对话 Worker 使用 `dsh-agent-bridge` 的 `.local/dsh-desktop.sock`。
- 本地数据库有四名初始成员、20 份历史聚合和 2 份真实采集聚合。浏览器联调留下带“联调/验收”字样的会话、任务和测试附件。DB、模型和备份均在 Git 外。

## 最近验收

M0.1–3、M1.1–3 及 M2–M7 已在 TRACEABILITY 标出的本地范围内实际运行。完整记录见 reports/acceptance.md，逐项结果在 reports/milestone-M0.md 至 milestone-M7.md。
联合回归 36 项测试和 135 个参数化子检查通过、无跳过。9 项 Playwright 全通过。真实本机模型另经 Chrome 验证生成与停止。类型检查、生产构建、Python/前端 lint 通过。备份恢复核对 62 张表。OpenAPI 快照 83 条路径、101 个操作与运行实例完全一致。

## 当前缺口与续做

1. **M3.2 / REQ-15** 正式 bizarch-issue-investigation 在上游注册表注明尚未上线。现有报表筛选、带行号的日志语义证据、调查记录及人工修复决策可用。正式版本可用后先锁定 commit，选择一个经过脱敏且已有确认结论的故障样例，比对调用链、平台/时间窗和 Evidence，再接入。
2. **M6.1 / REQ-17** 真实长期效果需要独立标注案例。为 SDK 客服添加带项目、版本、预期与来源的代表性案例，在固定版本下运行评估，再决定升级。
3. **REQ-14/16** DSH CLI 已审计，跨 Runtime 恢复、第三方脚本、高风险生产工具与远程身份服务尚未完成独立验收。通用任务的 DEMO 回执、真实本机文本回复、只读业务产物和开发沙盒发布演练分别标识。

恢复工作先读 AGENTS.md、PLAN.md 和本文件，核对 git status、API/Worker 健康与对应阶段测试。Phase 1 的实现和报告位于本地工作区。
