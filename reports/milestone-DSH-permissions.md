# DSH 原生权限定向验收

[已有会话原地同步](#已有会话原地同步)记录后续行为。以下先保留初次交付的验收记录。

2026-11-29，Bot Studio 在「能力 → 模型 → 权限」保存 `model.dsh_permission`。已发布 Profile 决定新 Chat 的权限。Thread 和重置后创建的 Session 也读取当前已发布权限。R0 Task Run 使用独立只读快照，引用同一版本化 Bot Runtime Binding。PAO 使用既有 Profile、Binding 和 Session JSON 字段，数据库结构无需迁移。

| 模式 | DSH 文件系统范围 |
| --- | --- |
| `read-only` | 允许读取，禁止沙箱内的文件写入。缺省与历史空值使用此模式 |
| `workspace-write` | 允许写入本次会话登记的目录和 DSH 允许的临时目录。目录外写入受 DSH 审批和沙箱约束 |
| `danger-full-access` | 解除常规文件沙箱限制。经本机 Owner 明确二次确认后才能启用 |

Studio 选中完全访问时显示风险并要求确认。发布或回滚启用时再次确认。每次使用完全访问运行草稿沙盒单独确认，确认只绑定该次请求。桌面 DSH 的默认预设不会被用作 PAO 默认值。项目 ACL 先于原生会话登记，`pao-chat` 工具白名单和 PAO Artifact 授权依旧由各自的契约约束。

## 工作目录与快照

隔离开发库使用实际桌面 DSH，从原生 `session/projections` 读回 `workingDirectory`、`agentPreset` 和 `permissions.currentValue`。下表省略隔离测试库的私有 Bot 根目录，保留真实会话和 Run 目录后缀。

| 会话 | 实际登记给 DSH 的 cwd 后缀 | 权限快照中的 `permission` |
| --- | --- | --- |
| 已有 Chat | `sessions/chat/7748a8e1-9fce-53b6-9574-4d13476a83c1/a1eddc99-71cd-54e5-af88-5bd48fbfa0fb` | `read-only` |
| 发布新默认后建立的 Chat | `sessions/chat/07b954ea-f686-5d78-b911-e4bc15e238ab/c5504822-5f2f-5094-862e-d2dcaaa498e3` | `workspace-write` |
| 同一旧 Chat 下新建的 Thread Session | `sessions/chat/7748a8e1-9fce-53b6-9574-4d13476a83c1/9c12c3f4-40d3-5ffd-bb31-c29206127b68` | `workspace-write` |
| 同 Bot 的 R0 Task | `sessions/task/5f549f92-9466-458d-8f5f-e690b21b3c0f` | `read-only` |

新 Chat 的快照为 `{"preset":"pao-chat","permission":"workspace-write","allowed_tools":[]}`。PAO 用该 cwd 调用 `workspace/create`，用返回的 Workspace ID 和快照权限调用 `session/create`，并核对桌面投影。排队调用随 Session 快照使用同一 cwd 和权限。切换 Profile 后，原 Chat 的恢复和排队配置仍匹配原只读快照。原生权限或 cwd 漂移时拒绝运行并要求显式重置。临时 DSH 登记及隔离数据库由验收夹具清理。

开发库现存的 4 条 Session 经只读 SQL 核对，已保存权限和 cwd 均与各自运行配置一致。本地 PAO 开发服务重启后成功读回桌面 DSH 的三种原生模式，接口仍报告 PAO 默认为 `read-only`。

## 定向测试

| 检查 | 结果 |
| --- | --- |
| Profile、DSH 传输、恢复、工作区 Resolver 与 OpenAPI 定向 pytest | 25 通过，6 项未选中。覆盖三个枚举及原生 RPC 参数、默认只读、Owner 确认、拒绝权限漂移，以及旧队列和 Task 恢复 |
| `PAO_BWC_LIVE=1` 下的 `test_native_permission_snapshots_and_execution_roots` | 1 通过。真实桌面 DSH 只读及工作区可写的创建、目录、投影和恢复。Task 取得独占租约即停止验收 |
| `apps/web/tests/dsh-permission.spec.ts` | Chrome 1 通过。使用合成 API 回执实操模式切换、取消、保存、刷新以及发布二次确认 |
| 受影响前端入口 TypeScript、改动 Python 文件 Ruff、Git 空白检查 | 通过 |

真实 DSH 验收通过空会话和投影核对完成，未派发模型轮次、执行文件写入或启用真实完全访问会话。完全访问的参数映射和确认使用模拟传输及隔离库测试。未运行全量 pytest、全量 Playwright 或全量构建。

[Studio 权限下拉](dsh-permissions/studio-dsh-permission-modes.png) · [完全访问确认](dsh-permissions/studio-dsh-permission-confirmation.png)

## 已有会话原地同步

2026-11-29，按 Owner 后续要求，发布的权限同步到已有开放 Chat。实际 Dolphin 错误报表原会话的桌面 DSH 投影从 `read-only` 切换为 `workspace-write`，原生 Session ID、原生 Workspace ID、实际 cwd、上下文及创建权限快照逐项一致。原目录在先前迁移中封存为 `0500`，系统仍禁止写入该目录。使用当前 Binding 建立的会话位于独立可写目录。

同步目标在原生调用前持久化。DSH 回读确认后，PAO 更新有效权限和未派发调用，并记录权限变化事件。已有运行租约的 Chat 在轮次结束后同步。R0 Task 保留独立只读快照。对已有 Chat 的完全访问授权要求 Owner 明确确认发布或回滚。开发环境实测没有派发模型轮次。

定向 pytest 30 项通过，6 项未选中。真实桌面 DSH 隔离用例 1 项通过，覆盖排队、运行租约、发布后的同 ID/cwd 与恢复。定向 TypeScript、Ruff 和 Git 空白检查通过。定向 Playwright 2 项通过，验证 Studio 发布提示、完全访问确认，以及同一 Chat 从待同步切换为已生效并保留创建快照。页面使用合成 API 回执。[同会话权限截图](dsh-permissions/chat-dsh-permission-live.png)
