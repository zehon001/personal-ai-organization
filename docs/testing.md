# 开发测试

在仓库根目录使用专用开发 PostgreSQL。普通 pytest 和 Playwright 从当前基线创建隔离测试数据。按改动选择相关文件。绑定真实 DSH 或 Codex 的测试需要额外开关，受控逐轮流程可以独立运行。

## 后端和契约

```sh
./scripts/db.sh start
export PAO_DATABASE_URL="$(./scripts/db.sh url)"
.venv/bin/python -m pytest -q tests/contracts tests/test_project_qa.py tests/test_a5_organization.py
.venv/bin/python -m pytest -q tests/test_a5_portable_restore.py tests/test_bwc7_backup.py
.venv/bin/python -m pytest -q tests/test_dsh_connections.py tests/test_dsh_agent.py tests/test_a1_runtime_registry.py tests/test_a1_runtime_bindings.py
.venv/bin/python -m pytest -q -ra
```

[契约检查](../tests/contracts/) 读取 [OpenAPI](contracts/openapi.yaml) 和 [JSON Schema](contracts/schemas/)，核对实际路由、请求、响应与正反例。涉及 HTTP 契约的改动使用 `.venv/bin/python -m tests.contracts.export_openapi` 更新受版本控制的快照。Bot Profile 检查也读取 [合成样例](contracts/schemas/bot-profile.example.json)。

## Web 与 Chrome

```sh
npm --prefix apps/web run lint
npm --prefix apps/web run build
npm --prefix apps/web test -- console.spec.ts
npm --prefix apps/web test -- dsh-permission.spec.ts
PAO_E2E_LOCAL=1 PAO_E2E_A2_MODE=turn PAO_E2E_A4=1 \
  npm --prefix apps/web test -- a4-capabilities.spec.ts --grep '失效项目链接' --workers=1
PAO_E2E_A5_MODE=blank PAO_E2E_SCREENSHOTS_DIR="$PWD/test-results/screenshots/blank" \
  npm --prefix apps/web test -- a5-bootstrap.spec.ts --grep '空白组织' --workers=1
PAO_UX3=1 PAO_E2E_A2_MODE=turn npm --prefix apps/web test -- ux3-skills.spec.ts --workers=1
PAO_UX6_ROUTES=1 PAO_E2E_A2_MODE=turn npm --prefix apps/web test -- ux6-routes.spec.ts --workers=1
```

Chrome 端到端测试启动临时数据库、API 和独立 Worker，使用受控 Adapter 验证从组织设置到聊天、项目 ACL、R0 任务与 Artifact 的流程。若本机没有 Chrome，运行 `npm --prefix apps/web exec -- playwright install chromium` 安装 Playwright 浏览器。也可以用 `CHROME_BIN` 指向本机 Chrome。

DSH 浏览器表单测试使用合成目录。后端连接测试启动两个受控 Unix socket，覆盖握手、Profile 分流、并发复用、Worker 续接和移除。实机验收使用已安装的正式桥接与临时 Bot，对照两轮回复、DSH 原生会话 ID 和原生模型、推理档位及权限投影。

聊天运行配置可运行 `a6-codex.spec.ts` 验证主会话、Thread 和任务。配置 `PAO_E2E_A2_MODE=desktop` 与 `PAO_CODEX_LIVE=1`，沿用私有 Codex App Server 环境。现行本机目录的实机用例显式选择 DSH 两个模型及不同档位，以及 Codex 固定模型和档位。附带授权的窄屏、草稿、历史与恢复用例见 `chat-layout.spec.ts` 和 `bwc8.spec.ts`。

实机 Skill 验收可在已启动私有 Codex App Server 的环境额外设置 `PAO_UX3_NATIVE=1` 和 `PAO_UX3_SKILL_FILE`，后者指向原始 `SKILL.md`。该用例对照 Agent 原生回复中的投影值、调用使用标记、固定运行版本和双入口回执。

路由回归通过真实导航进入 15 个页面，检查失效深链和浏览器作用域。200% 用例在一次性 Chrome 配置中通过「外观」修改网页缩放，核对实际视口和像素比例后重复导航。

实机后端可运行 `PAO_A2_DESKTOP_LIVE=1 PAO_ATTACHMENTS_LIVE=1 PAO_CODEX_LIVE=1 .venv/bin/python -m pytest -q tests/test_a2_dsh_live.py tests/test_a6_codex.py tests/test_chat_attachment_context.py`。先准备已连接的 DSH 和私有 Codex App Server。默认全量用例会按开关跳过实机、Python 浏览器专项和固定 111 快照转换。

Playwright 运行记录保存在仓库根目录的 `test-results/playwright/`。各用例的主动截图默认使用 `test-results/screenshots/`，支持 `PAO_E2E_SCREENSHOTS_DIR` 指定本地目录。启动 `./scripts/dev.sh` 后，可用 `npm --prefix apps/web run screenshots` 生成静态 DEMO 桌面与窄屏截图。截图、运行记录、真实输入和恢复归档使用私有存储。

## 历史恢复

只在恢复专项使用旧快照。当前备份回读与固定提交转换的命令见 [离线恢复](recovery.md)。验收记录和固定版本历史链接见 [验收记录](verification.md)。
