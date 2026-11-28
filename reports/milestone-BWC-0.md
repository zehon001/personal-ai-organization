# BWC-0 · 基线与 DSH Headless 验收

**BWC-0 按 Owner 确认的桌面原生路径通过。** 在私有空目录使用 PAO 专用 socket，实际选中 `deepseek-account / deepseek-flash`、`pao-chat` 和 `read-only`。真实首轮答对随机口令（9 个输出 token），新 Python 客户端仅发送追问，同一原生 ID 再次答对（44 个输出 token）。归档成功后，原生工作区列表仍包含旧 ID。新建同工作区、同标题的新 ID 回答 EMPTY（114 个输出 token），两次归档均收到原生确认。独立 CLI 官方模型路径仍返回 `MISSING_CREDENTIAL`。[CLI 逐项结果](../docs/discovery/dsh-headless-spike.md)

## 同步与既有实现

- 启动时工作区干净。本地 `main` 有独立的 Studio 提交 `296fa1c`，远端更新到 `88aebf9`。两边改动路径互不重叠，以本地合并提交 `be1b7f0` 保留两条历史。
- macOS arm64、Python 3.12.14、PostgreSQL 17.12，开发库迁移到 085。API 8875 返回 ready，独立任务 Worker 心跳 ready，控制台 5173 返回 HTTP 200。`/health` 的任务运行器标记为 `available_demo`。
- 四个初始 slug 的生命周期均为 active。迁移 085 的工作区设置中，四名目标 Bot 只有 Dolphin 报表 Bot 已保存设置和构建时间。历史联调另有其他 Bot，后续迁移以这四个稳定身份为范围。
- 复用 079 的 `chat_invocations`、082 的桌面 Session 绑定、085 的工作区设置、既有 ACL、Profile、消息、Outbox/SSE、Task Run 及审批。现有聊天已有独立生成 Worker。开发库尚无 `agent_sessions` 注册表。
- M2 的 DEMO 任务、本机文本生成和 M7 的固定只读模板各有存量验收。桌面桥接通过私有 socket 调用 DSH 原生会话。以上链路继续按各自的来源标识。[M2](milestone-M2.md) · [M7](milestone-M7.md) · [此前的桌面 DSH 验收](blueprint-style/acceptance.md)

## 本次运行

|命令|结果|
|---|---|
|`PAO_UI_SMOKE=1 .venv/bin/python -m pytest -q apps/api/tests tests`|58 项通过，173 项子检查通过。一个既有的 Starlette TestClient 弃用提示|
|`npm --prefix apps/web run lint`、`npm --prefix apps/web run build`|ESLint、TypeScript 和 Vite 构建通过|
|`PAO_E2E_LOCAL=1 npm --prefix apps/web test -- console.spec.ts theme.spec.ts --workers=2`|现有控制台与主题的 9 项 Playwright 基线通过。包含 API 会话持久化与消息关联本地任务|
|`.venv/bin/ruff check scripts/probe_dsh_headless.py`|通过|
|`.venv/bin/python -m scripts.probe_dsh_headless --fixtures .local/bwc-0/fixtures`|已执行所有协议和停止检查。真实模型门槛返回 2，DSH 子进程返回 1、空 final 与 `MISSING_CREDENTIAL`|

## 参考实现

只读核对 Blueprint Studio 工作树（HEAD `2d1b4c8`，适配器另有未提交修改）。`server/agents/dsh.ts` 创建或复用工作区，发送后核对新 turn 完成。`server/personnel.ts` 按上次 ID、目录和运行状态复用，`server/agents/ledger.ts` 排除归档 ID。PAO 使用自己的受限桥接及 PostgreSQL 映射。
