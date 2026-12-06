# 个人 AI 组织

PAO 是面向本机单 Owner 的中文组织控制台。Owner 为 Bot 配置角色、项目访问和 Agent 运行绑定，用聊天推进请求和任务，并回查审批、产物和证据。首次启动引导空白组织。设置中可选装演示包，静态 DEMO 提供独立的只读预览。

## 启动

准备 Python 3.12、Node 22.12+ 和 PostgreSQL 17。在仓库根目录运行下列命令。

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
npm --prefix apps/web ci
./scripts/dev.sh
```

打开 [Web 控制台](http://127.0.0.1:5173) 和 [本机 API 文档](http://127.0.0.1:8875/docs)。脚本启动 API、Chat Worker 和 Task Worker，也会启动专用开发库。Ctrl-C 结束本次应用进程，数据库由 `./scripts/db.sh stop` 管理。多个 PostgreSQL 版本并存时，用 `PAO_PG_BIN` 指向 17 的 bin 目录。已有专用空数据库时，设置 `PAO_DATABASE_URL` 可直接使用该实例。

在「项目」创建项目并选择「创建成员」。保存角色草稿后，可在「开始使用」发布角色、单独授予项目访问、检查 Agent，再开始项目聊天。使用 DSH 时，在「编辑 Bot → 运行与会话 → 运行配置」选择 DSH Desktop，设置模型、推理强度和原生会话权限，核对保存影响后应用到新聊天。任务默认和备用在「运行绑定与版本」设置。Codex 在「运行连接」登记。聊天右上角的「运行与上下文」可对照已保存配置、下次执行预检和本次固定配置。每条 Agent 回复、Thread 和任务运行均可回查运行版本、已确认的原生会话配置和提交的推理档位。已归档会话可以从聊天列表单独打开。

「设置」中的演示工作区打开静态示例。退出演示后返回先前的本地页面。可选演示包在本地服务模式下单独预览和安装。

「Skills」提供创建、Markdown 导入预检、版本评审、项目采用和使用历史。可在 Bot 的项目对话中用「使用 Skill」选定已采用版本并提交字段。「能力中心」提供组织能力、工具、Agent 插件和可选集成的管理入口。

在线基线为 115。114 分开保存聊天和任务的运行选择，115 保存聊天 Skill 回执和投影输出。112 至 114 可在启动时增量升级。其它旧库通过一致快照恢复到独立目标库。 [备份与离线恢复](docs/recovery.md)

## 开发入口

| 入口 | 内容 |
| --- | --- |
| [应用架构](docs/architecture.md) | 产品边界、数据与执行链路、本机 DSH 和 Codex 接入 |
| [开发测试](docs/testing.md) | 后端、契约、Chrome 定向测试和截图命令 |
| [OpenAPI](docs/contracts/openapi.yaml) | FastAPI 的 HTTP 契约快照 |
| [JSON Schema 和 Profile 样例](docs/contracts/schemas/) | 测试读取的任务信封、经验卡和 Profile 输入 |
| [验收记录](docs/verification.md) | 当前基线、离线保全及固定历史证据 |
| [核心产品 UX 实施进度](docs/ux/implementation.md) | 本轮阶段与剩余工作 |
| [协作约定](AGENTS.md) | 工作区、权限和本地验证规则 |
