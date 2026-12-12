# PAO 2.0 开发与测试

在仓库根目录安装 [README](../README.md) 中的依赖。本机 Chrome 用于浏览器实操。默认 pytest 只收集 [tests/pao](../tests/pao/) 并隔离上级夹具。测试数据在独立临时目录生成。

```sh
npm --prefix apps/web run build
npm --prefix apps/web run lint
.venv/bin/ruff check apps/pao tests/pao
.venv/bin/ruff format --check apps/pao tests/pao
PAO_E2E=1 .venv/bin/python -m pytest -q
```

不设置 `PAO_E2E` 时跳过 Chrome 用例。单独执行浏览器回归可用 `npm --prefix apps/web test`。Chrome 测试在随机回环端口打开构建页面，使用真实 SQLite、临时目录、受控适配器和进程内调度。独立进程的心跳、锁与重启由 [Worker 用例](../tests/pao/test_worker.py) 验证。

变更接口后运行 `.venv/bin/python -m scripts.pao_openapi` 更新[本机契约](pao-2.0/openapi.yaml)。测试会对照 FastAPI 路由校验契约。

## 实机与受控测试分开

- [执行与交接](../tests/pao/test_dispatch.py)、[宿主协议](../tests/pao/test_adapters.py)、[平台操作](../tests/pao/test_platform.py)、[文件与快照](../tests/pao/test_resources.py) 只使用合成材料。不得将结果表述为真实宿主验收。
- 实机验收用全新的私有测试根，分别将 `PAO_LOCATOR` 和 `PAO_DEFAULT_ROOT` 指向根内的位置文件和空数据目录。不得使用日常安装或现有工作区。先记录清单，检查测试路径未登记。DSH Desktop 选择按工作区树分组，受管根目录与 Bot 目录都需登记。
- 结束时先核对原生会话与清单，归档本次创建的会话，检查未归档数为零。仅从 Desktop 移除本次创建的空子目录登记和空根登记，撤销本次桥接授权。核对侧栏、登记与授权后清理 PAO 测试记录。停服务，确认目录不再被进程占用，再按清单删除专用测试材料。保留截图时使用忽略目录 `test-results/`。
- [设计原型](pao-2.0/prototype/README.md) 仍独立走查。提交的证据范围见[验收记录](verification.md)。
