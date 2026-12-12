# PAO 2.0 运行架构

[总体设计](pao-2.0/architecture.md)及[切换协议](pao-2.0/agent-switching.md)规定目标行为。下表对应当前产品代码。

| 组件 | 入口及职责 |
| --- | --- |
| Web | [React 入口](../apps/web/src/pao/main.tsx)、[聊天](../apps/web/src/pao/Chat.tsx)、[编辑和设置](../apps/web/src/pao/studio/)。原型作为交互参考，页面由 Vite 构建 |
| 本机服务 | [main.py](../apps/pao/main.py) 在回环地址提供静态资源、读模型和命令，监督独立聊天执行进程，检查 Host、Origin 和写请求头 |
| 安装与版本 | [store.py](../apps/pao/store.py) 负责空目录、独占打开、SQLite WAL 和事务。[bots.py](../apps/pao/bots.py) 管理草稿修订、校验、不可变发布和设置 |
| 聊天事实 | [chat.py](../apps/pao/chat.py) 负责范围、标签、草稿、消息、查找与删除。[dispatch.py](../apps/pao/dispatch.py) 生成发送清单，校验权限、交接和幂等键 |
| 运行 | [worker.py](../apps/pao/worker.py) 领取执行，以独立锁和代次隔离处理者。按[适配器契约](../apps/pao/adapters/README.md)记录接收、增量、工具、终态或待核验。平台操作由 [platform.py](../apps/pao/platform.py) 单独管理 |
| 资源 | [工作区、附件、技能、删除与快照](../apps/pao/resources/) 按目录身份、受管清单和内容摘要处理文件。SQLite 结构分为[聊天和执行](../apps/pao/schema.sql)与[资源](../apps/pao/resources/schema.sql) |

## 调用与恢复

- 数据根下只有一套当前结构。启用目录独占锁与执行进程的 `.worker.lock` 分离。外键、WAL 和 FULL 同步配合短事务。会话、范围与输入的空串字段仅表达尚未创建会话或没有讨论串根。
- 首发接单时原子创建必要会话或讨论串、用户消息、回复位置、待运行记录与命令回执。运行进程按请求快照复核后调用宿主。只有接收回执能改变生效映射。超时和丢失回执保留核验入口，不能自动改投。
- [角色指令](../apps/pao/resources/instructions.py)按固定发布版独立交付。DSH 在受管工作区下使用 `dsh-v<版本>/AGENTS.md`，Codex 在创建和恢复线程时使用 `developerInstructions`。执行进程按原 Bot 工作区核对占用、绑定和权限，向宿主传入核验后的实际工作目录。
- 交接只提取同范围内已接收的用户输入和完成的回复，最多检查最近 40 条，正文预算 12,000 个字符。详情分开展示 PAO 原文、附件、执行选择和宿主回执。宿主模型内部载荷不可见。
- 服务每次提交事件后，页面从 `GET /api/events?after=序号` 增量轮询，再读取范围快照。正文增量仅来自提供增量的宿主。所有时间线按消息序号分页。关闭页面和关闭标签都不取消执行。
- 永久删除先返回含文件归属的影响摘要。两次确认后重新核对范围、草稿和资源身份，通过事务删除本机记录并登记文件清理清单。占用未释放时需先停止或核验。清理再次检查归属，保留未登记文件。
- `/api` 路由见 [OpenAPI](pao-2.0/openapi.yaml)。同源写操作需带 `X-PAO: 2`，服务只在本机使用。不要把本机服务反向代理到远程。
