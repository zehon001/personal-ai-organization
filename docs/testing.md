# 开发测试

从仓库根目录运行。本文说明现有产品的测试。PAO 2.0 的 HTML 原型按[评审方式](pao-2.0/prototype/README.md#评审方式)直接走查，无需启动产品服务。

## 按功能找用例

| 功能 | pytest | Chrome / Playwright |
| --- | --- | --- |
| Agent、运行绑定、DSH 和 Codex | [agents](../tests/agents/) | [agents](../apps/web/tests/agents/) |
| Bot、角色卡、版本和 Studio | [bots](../tests/bots/) | [bots](../apps/web/tests/bots/) |
| 会话、Thread、附件与恢复 | [chat](../tests/chat/) | [chat](../apps/web/tests/chat/) |
| 工作区、文件和产物 | [workspaces](../tests/workspaces/) | [workspaces](../apps/web/tests/workspaces/) |
| 组织、权限、项目问答、Skill 与演示包 | [organization](../tests/organization/) | [organization](../apps/web/tests/organization/) |
| 导航、状态反馈、主题和视口 | — | [console](../apps/web/tests/console/) |
| API 核心流程、SSE 和独立进程恢复 | [apps/api/tests](../apps/api/tests/) | — |
| OpenAPI、JSON Schema 与样例 | [contracts](../tests/contracts/) | — |
| 备份、离线恢复与旧版本转换 | [recovery](../tests/recovery/) | — |

[共享测试工具](../tests/fixtures/)提供合成数据、受控连接和请求辅助函数。新增用例直接引用这些工具，避免从其他测试文件导入。历史恢复脚本 `recovery_111.py` 在固定提交中运行，使用该版本的模块名。

只列出测试时无需启动数据库、Worker 或浏览器。

```sh
.venv/bin/python -m pytest --collect-only -q tests apps/api/tests
npm --prefix apps/web test -- --list
```

## 后端和契约

契约检查可以独立运行，读取 [OpenAPI](contracts/openapi.yaml) 和 [JSON Schema](contracts/schemas/)，核对路由、请求、响应和正反例。涉及 HTTP 契约变更时，用 `.venv/bin/python -m tests.contracts.export_openapi` 更新受版本控制的快照。Bot Profile 检查也读取[合成样例](contracts/schemas/bot-profile.example.json)。

```sh
.venv/bin/python -m pytest -q tests/contracts
```

集成测试只使用专用开发 PostgreSQL。可按功能运行，或在根目录执行全量命令，覆盖 `tests/` 和 `apps/api/tests/`。默认按环境开关跳过实机、Python 浏览器专项及固定 111 快照转换。

```sh
./scripts/db.sh start
export PAO_DATABASE_URL="$(./scripts/db.sh url)"
.venv/bin/python -m pytest -q tests/organization/test_project_qa.py tests/organization/test_bootstrap.py
.venv/bin/python -m pytest -q tests/recovery/test_portable_restore.py tests/recovery/test_workspace_backup.py
.venv/bin/python -m pytest -q tests/agents
.venv/bin/python -m pytest -q -ra
```

## Web 与 Chrome

默认套件使用模拟接口和静态 DEMO。可用 `CHROME_BIN` 指定本机 Chrome。没有 Chrome 时，可运行 `npm --prefix apps/web exec -- playwright install chromium`。

```sh
npm --prefix apps/web run lint
npm --prefix apps/web run typecheck
npm --prefix apps/web run build
npm --prefix apps/web test
npm --prefix apps/web test -- console/console.spec.ts
npm --prefix apps/web test -- agents/dsh-permission.spec.ts
```

### 隔离服务与受控 Adapter

以下命令使用专用开发 PostgreSQL。[测试服务](../tests/fixtures/live_console.py)创建临时数据库和工作区，启动 API 和独立 Worker。环境开关沿用原名。空白组织模式自动选用逐轮 Adapter。

```sh
PAO_E2E_LOCAL=1 PAO_E2E_A2_MODE=turn PAO_E2E_A4=1 \
  npm --prefix apps/web test -- organization/capabilities.spec.ts --grep '失效项目链接' --workers=1
PAO_E2E_A5_MODE=blank PAO_E2E_SCREENSHOTS_DIR="$PWD/test-results/screenshots/blank" \
  npm --prefix apps/web test -- organization/bootstrap.spec.ts --grep '空白组织' --workers=1
PAO_UX3=1 PAO_E2E_A2_MODE=turn npm --prefix apps/web test -- organization/skills.spec.ts --workers=1
PAO_UX6_ROUTES=1 PAO_E2E_A2_MODE=turn npm --prefix apps/web test -- console/routes.spec.ts --workers=1
```

路由回归通过真实导航进入 15 个页面，检查失效深链和浏览器作用域。200% 用例在一次性 Chrome 配置中调整缩放并复核视口。窄屏、草稿、历史和恢复见 [聊天布局](../apps/web/tests/chat/chat-layout.spec.ts) 与 [会话恢复](../apps/web/tests/chat/session-recovery.spec.ts)。

### 真实 Agent

DSH 表单测试使用合成目录，连接测试使用受控 Unix socket。实机联调另行准备已连接的 DSH Desktop 和私有 Codex App Server，使用专用开发库、临时 Bot 和隔离工作区。

```sh
PAO_E2E_A2_MODE=desktop PAO_CODEX_LIVE=1 \
  npm --prefix apps/web test -- agents/native-sessions.spec.ts --workers=1
PAO_A2_DESKTOP_LIVE=1 PAO_ATTACHMENTS_LIVE=1 PAO_CODEX_LIVE=1 \
  .venv/bin/python -m pytest -q tests/agents/test_dsh_live.py tests/agents/test_codex.py tests/chat/test_attachment_context.py
```

双 Agent 专项核对模型、推理档位、权限、原生会话、Thread 和任务交付。实机 Skill 验收在受控 Skill 命令的基础上加 `PAO_UX3_NATIVE=1` 和 `PAO_UX3_SKILL_FILE`，后者指向原始 `SKILL.md`。核对原生回复中的投影值、调用标记、固定版本和双入口回执。

## 结果与历史证据

- Playwright 运行记录默认写入 `test-results/playwright/`。主动截图按功能写入 `test-results/screenshots/`，支持用 `PAO_E2E_SCREENSHOTS_DIR` 指定目录。部分实机用例只有在指定目录时才留图。
- Python 浏览器截图支持 `PAO_STUDIO_SCREENSHOTS` 和 `PAO_SCREENSHOTS`。原生会话稳定性摘要写入 `test-results/native/chat-stability.json`。启动开发服务后，可用 `npm --prefix apps/web run screenshots` 生成静态 DEMO 的桌面与窄屏截图。
- [验收记录](verification.md)分别记录实机、受控 Adapter 和静态 DEMO 的结论。运行产物留在本地，清理时只处理已确认归属且没有活动引用的测试输出。真实输入、凭据和恢复归档留在私有存储。
- 旧快照只用于[离线恢复专项](recovery.md)。历史验收的路径和文件名以对应版本为准。
