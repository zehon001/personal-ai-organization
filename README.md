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

在「项目」创建项目。发布 Bot Profile 的项目范围上限后，在项目页独立授予成员访问。使用 DSH 时，在「编辑 Bot → 能力 → 运行配置」选择 DSH Desktop，设置模型、推理强度和原生会话权限后保存。Codex 在「运行连接」登记。聊天、Thread 和任务按固定的 Profile 与运行版本执行。

开发基线为 114。首次启动直接建立空白组织。已有开发库需要重建时，先关闭项目服务，再运行 `./scripts/db.sh reset` 和 `./scripts/dev.sh`。重建会清空本仓库专用开发库的数据。 [备份与离线恢复](docs/recovery.md)

## 开发入口

| 入口 | 内容 |
| --- | --- |
| [应用架构](docs/architecture.md) | 产品边界、数据与执行链路、本机 DSH 和 Codex 接入 |
| [开发测试](docs/testing.md) | 后端、契约、Chrome 定向测试和截图命令 |
| [OpenAPI](docs/contracts/openapi.yaml) | FastAPI 的 HTTP 契约快照 |
| [JSON Schema 和 Profile 样例](docs/contracts/schemas/) | 测试读取的任务信封、经验卡和 Profile 输入 |
| [验收记录](docs/verification.md) | 当前基线、受控执行与实机验证 |
| [协作约定](AGENTS.md) | 工作区、权限和本地验证规则 |
