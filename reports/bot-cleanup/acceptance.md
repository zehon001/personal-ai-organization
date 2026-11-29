# 本地额外 Bot 清理

2026-11-29，Asia/Shanghai。Owner 要求只留下错误报表、问题排查、Personal Assistant 与客服 QA。

**后续遗漏修复：** 本轮原验收只覆盖聊天、组织等入口，未覆盖私有记忆所用的项目成员候选接口，Owner 随后发现下拉仍含已归档成员。此问题及成长/自动化相关入口已统一修复，详见 [跨页候选修复验收](../bot-directory/acceptance.md)。下方保留原清理操作与当时的验证范围。

## 清理结果

日常列表保留以下四名活动成员：

- Dolphin 错误报表 Bot（`dolphin-reporter`）
- Dolphin 问题排查 Bot（`dolphin-investigator`）
- Personal Assistant（`personal-assistant`）
- SDK 客服 QA Bot（`sdk-qa`）

清理前注册表有 27 名成员，其中额外成员 23 名：10 名已归档、11 名活动、2 名草稿。通过现有生命周期 API 将后两类共 13 名归档。全部额外成员现均为 archived，从聊天成员、最近会话、组织目录、总览计数、任务成员选项及复制来源移除；日常成员数为 4。

本次采用归档移除，未物理删除历史记录。完整 API 注册表仍保留 27 行用于历史身份解析；旧会话和成员详情可通过原地址查看，Profile 的不可变约束、历史消息、工作区和原生 Session 保留。没有按四个 slug 固定前端白名单，新建成员仍按正常生命周期展示。

## 备份与数据核对

- 清理前备份：`.local/backups/bot-cleanup-20261129-before.dump`，文件权限 0600。使用 `scripts.backup` 在独立临时库恢复，90 张表的数量和数据指纹核对通过。
- 四名保留成员的 Bot、Profile Version、草稿、Membership、会话、消息和任务数据指纹前后一致。
- 清理前后保留 68 个 Profile Version、65 个会话、286 条消息和 19 个任务，数量均未改变。
- 操作前确认额外成员无执行中的任务或排队/运行中的聊天调用。归档使用幂等键与 Owner 清理理由，沿用现有审计事件。
- 细节回执位于 Git 外的 `.local/bot-cleanup-20261129/`，未提交数据库备份或业务正文；未改动外部仓库或原始业务资产。

## 浏览器和构建验证

- `npm --prefix apps/web run lint`、`npm --prefix apps/web run build` 通过。
- 定向运行 `bot-cleanup.spec.ts`、`chat-layout.spec.ts` 和 `bwc8.spec.ts`：6 项通过，1 项需显式启用真实发布的用例跳过。覆盖归档成员隐藏、默认会话选择、总览计数、复制来源、旧会话与成员详情可读，以及既有折叠、菜单、发布关闭刷新和 DSH 归档恢复交互。
- Chrome 连接真实开发服务实测组织目录 4 张卡片、聊天 4 名成员、总览计数 4，成员折叠/展开正常。截图只包含成员元数据，不含历史业务消息。

[四名组织成员](organization-four.png) · [四名聊天成员](chat-four.png)

数据库清理已在本地生效；目录过滤、测试与验收材料按 Owner 后续授权纳入本次 Git 交付。数据库、备份和私有回执继续留在 Git 外，没有执行新的模型推理或生产发布。

## Git 交付范围

2026-11-29，Owner 明确授权提交并推送。提交包含归档成员的界面过滤、浏览器回归用例、状态与追踪文档以及仅展示成员元数据的截图；不包含本地数据库内容。沿用前述 Lint、构建和 6 项浏览器验收，本轮 Git 交付未重复运行测试。
