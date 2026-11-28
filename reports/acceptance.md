# 本地联合验收 · 2026-11-28

本次验证使用仓库根目录、PostgreSQL 17.12、Python 3.12、Node 24 与系统 Chrome。标准入口 scripts/dev.sh 在释放本项目旧的开发进程后实际重新启动成功。前端 5173、API 8875、独立 Worker 和私有本机文本模型均可用。数据库和两个业务源码 checkout 独立。

|入口 / 命令|实测结果|
|---|---|
|npm --prefix apps/web run lint、run build|ESLint、TypeScript、Vite 生产构建通过|
|.venv/bin/ruff check apps scripts tests|通过|
|PAO_UI_SMOKE=1 .venv/bin/python -m pytest -q apps/api/tests tests|36 项通过、135 个参数化子检查通过、无跳过。测试框架输出 1 个 Starlette TestClient 的 httpx 弃用提醒|
|PAO_E2E_LOCAL=1 npm --prefix apps/web test|9 项全部通过，含真实本机 API、PostgreSQL、SSE、引用任务与 Worker 写入交付|
|.venv/bin/python -m scripts.check_local_model|真实 Chrome 发送消息、同一条候选回复流式呈现、刷新读取、真实停止生成均通过|
|OpenAPI 与 /openapi.json 深比较|83 个路径、101 个操作完全一致，OpenAPI 3.1 验证通过|
|import_reports、replay_golden|再次导入 20 个重复、11 个范围缺失、0 个新增。23 组独立计数指纹逐组复算一致|
|collect_report 两平台|Android 与 iOS 各执行同一分钟的五条只读查询并核验，开发库共有 20 份历史投影、2 份实时来源投影|
|scripts.backup|一致性快照在新数据库恢复成功，62 张表的行数与数据指纹一致；备份仅在 .local/backups/|
|运行状态|检查到 4 个产品成员，API/Worker 均 ready，文本推理 available，检查时无待投递事件、无死信|

## 界面证据

[桌面总览](screenshots/m1-overview.png) · [移动总览](screenshots/m1-overview-mobile.png) · [聊天](screenshots/m1-chat.png) · [经验卡](screenshots/m1-experience.png) · [任务](screenshots/m1-task.png)

[真实本机模型](screenshots/M2-local-model.png) · [调查](screenshots/M3-pilot.png) · [跨项目共享](screenshots/M4-sharing.png) · [审批](screenshots/M5-approval.png) · [成长评估](screenshots/M6-evaluation.png) · [跨域自动化](screenshots/M7-automation.png)

前六张 m1-* 截图使用 DEMO。M3/M4/M5/M6/M7 的浏览器业务流程使用隔离开发库和合成材料。M3 真实历史和实时验证另见阶段报告。和运行服务的联调在本地开发库留有注明“联调/浏览器验收”的会话及相应任务回执。没有业务源码改动、推送或部署。

## 待核验

上游尚未提供正式的跨日志与源码调查编排。当前支持统计、已审计的音频语义日志和基于证据的人工决策。DSH 实跑、远程多用户部署、第三方可执行 Skill 沙箱、生产发布、长期专业能力提升和生产负载未验收。各项前置条件与对应需求见 docs/implementation/TRACEABILITY.md。
