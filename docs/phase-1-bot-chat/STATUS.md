# Phase 1 实施状态

2026-11-29 聊天布局专项：最近会话移到 Bot 成员之后并默认收起，新建入口合并到搜索右侧「+」，移除聊天页标题说明。编辑与版本历史改为大弹窗，发布后关闭刷新数据并保留会话和输入。24 项浏览器回归、5 项隔离库验收及 Lint/构建通过。[报告与截图](../../reports/chat-layout/acceptance.md)

2026-11-29 附件专项：Composer 多文件随消息原子发送，历史只读；DSH 使用 Session 只读临时文件与原生附件句柄按需读取，不内联正文或内部 JSON，不自动导入长期 Workspace。后续运行状态以 [实施状态](../implementation/STATUS.md) 为准，最新测试与截图见 [原生验收](../../reports/chat-attachments/native-file-acceptance.md)。

更新时间 2026-11-29 Asia/Shanghai。A–J 已完成本机验收。应用由 `scripts/dev.sh` 启动，Web 5173、API 8875、任务 Worker、llama.cpp 文本 Worker 与回环兼容模型 Worker 已就绪。

- 073–081 已在原开发数据库应用。4 个预置 Bot 的 UUID、现有 v1、项目范围及既有会话保留。升级前后备份均已在独立临时库完成恢复核对。
- Studio 15 分区、草稿并发、验证、沙盒、发布、Diff、回滚及生命周期有真实数据库与浏览器证据。
- 正式聊天支持图文、最多 3 个结构化提及、同会话引用、隔离的 Thread、SSE、停止与重试。
- 当前实例实际使用 Qwen 文本推理。已验证视觉请求的兼容接口协议；真实视觉模型需要另行登记。记忆、知识与 Skill 引用和通知偏好在工作台中标记为仅配置。

按单元阅读 [需求追踪](TRACEABILITY.md)，证据、截图及命令见 [阶段验收](../../reports/phase-1-bot-chat/acceptance.md)。

工作台视觉、插件和 DSH 原生会话的后续验收见 [Bot Studio 与 DSHAgent](../../reports/dsh-agent-studio/acceptance.md)。

全站深色、分组和 DSH 模型直选的修订记录见 [样式与模型选择验收](../../reports/blueprint-style/acceptance.md)。
