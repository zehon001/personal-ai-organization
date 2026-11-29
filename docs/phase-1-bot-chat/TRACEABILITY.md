# Phase 1 需求追踪

D/F 布局专项：聊天成员优先、最近会话默认收起、搜索旁统一新建菜单；编辑、只读 Profile 和版本历史在大弹窗打开。Chrome 验证当前路由、历史与输入保留、发布成功后关闭刷新、失败与未保存关闭、窄屏及键盘返回。隔离 PostgreSQL 验证真实创建和 v1/v2 发布。[验收证据](../../reports/chat-layout/acceptance.md)

F/G 附件专项：文件随消息提交，历史仅预览和下载。DSH 通过原生文件句柄读取 Session 临时副本，用户正文不包含附件 JSON 或工具说明。覆盖真实工具调用、多文件、原消息重试、幂等、作用域、恢复清理和 Composer 浏览器操作。[原生证据](../../reports/chat-attachments/native-file-acceptance.md)

| ID | 规格 | 实现与证据 |
|---|---|---|
| A | 03 / 06 §1–2 | 073、profile_schema.py、test_seed_profile_projection_preserves_source_and_scope，通过 |
| B | 02 §10–11 / 07 §2 | 074、bot_studio.py、test_registry_create_duplicate_and_archive，通过 |
| C | 04 / 07 §3 | 075、bot_studio.py、test_draft_publish_rollback_and_diff，通过 |
| D | 02 §8–10 / 07 §5 | BotStudio.tsx、phase1.spec.ts，真实创建、编辑与三种宽度已验证 |
| E | 03 §5–6 / 04 §4–6 | 075–076、chat_registry.py、provider_secrets.py，Qwen 实测及 Secret 测试通过 |
| F | 02 §2–6 / 05 §1、5 | 077、LocalChat.tsx，固定版本、消息幂等、Chrome 多标签及真实模型通过 |
| G | 05 §2、6 / 07 §1、4 | 078、chat_images.py，图像签名、持久 bytes、ACL、真实 Chrome 选取/粘贴/拖入/重试通过 |
| H | 05 §3 / 07 §1、4 | 079、chat_delivery.py，Chrome 键盘选择，API 多接收、独立失败/原位重试、撤权审计通过 |
| I | 05 §4 / 07 §4 | 080、chat_delivery.py，Chrome 图文 Thread、重开及手机页面，固定版本和上下文隔离通过 |
| J | 06 §6 / 07 §5–6 | 48 项 API 等 Python 回归、159 子检查、10 项 Playwright、17 张截图及 OpenAPI 125 操作通过 |
