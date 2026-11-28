# BWC-7.6 工作区备份、恢复与联合验收

2026-11-29，私有开发库已应用迁移 093–097。四名试点 Bot 的 Studio、组织服务及新原生会话共用原 Binding。实测 Owner 可以通过「能力 → 工作区」浏览、上传至隔离区、显式导入、下载、提交新版本、移动及回收恢复。会话文件需要选择项目与具体 Session。[Owner 文件界面](bwc7/owner-files.png) · [窄屏活动](bwc7/owner-activity-mobile.png)

## 四个 Binding 与五个原目录

|成员|第 2 代根核验|复制文件|迁移前源清单 SHA-256|
|---|---|---:|---|
|总助手|ready|2|`d2013698b8844829d9d3cff478e71253942b8410a5639a8a0879b6bef24d4701`|
|Dolphin 排查|ready|4|`2c504cdd32c2566bafe75a5ce6cde5619309ebab369d04cc5360ebaf77e635e4`|
|Dolphin 报表|ready|18|`3b3f3c2fb268c2f1f7d922c859deec850915ca96f29f4d50563547b0762cc8cd`|
|SDK 客服|ready|2|`494b1033089fad8ec6db0bf0755dda090aa651ab83b75f741a18cdbe8ccdce66`|

四个旧组织根和报表 Bot 的旧 Studio 根仍在原位。封存前逐项匹配原清单，随后从文件、子目录及根目录的原 mode 中撤去写权限。五个根从 0700 进入 0500，回滚使用登记的原权限。真实源共 26 个文件，冲突为零。隔离库另验证了冲突分流、中断后重试、源变化拒绝、回滚恢复权限、仅存在旧 Studio 目录的升级，以及遇到其他 Binding 的目录时拒绝写入。[盘点](../docs/discovery/bwc7-workspace-inventory.md) · [迁移用例](../tests/test_bwc7_migration.py)

## 真实来源与原生权限

开发库切换前后逐行指纹一致的历史集合包含 264 条消息、66 个 Profile 版本、61 个 Conversation、19 个 Task、19 个 Task Run 和 19 个 Artifact。另核对 4 条 Agent Session 的 PAO ID、native Session、native Workspace 与 cwd。团队中报表 Bot 的 3 条原生 Session 登记逐一匹配桌面投影，另 1 条历史 Chat 仍在桌面登记。总助手 8 条历史引用在开工前已无法从当前桌面投影，引用按原值保留。缺失 cwd 的会话通过独立用例验证为 `needs_reset`，显式重置才分配新会话。

Studio 可沿原 Task、Run 和内容 SHA-256 查阅 19 个历史 Artifact。开发服务中实际打开了报表 Bot 的 16 条历史来源并核对状态。新产物复用原 Registry，记录真实文件提交操作、Bot、项目、Session 或 Run、来源、版本与 SHA-256。真实 DSH Chat 的回复在 Owner 显式保存后出现文件卡片。原生 Task 由组织 Worker 提交 `agent-result.md`；DEMO 和固定业务模式登记各自的 Run。[聊天产物截图](bwc7/chat-artifact.png) · [真实任务验证](../tests/test_bwc_live.py)

桌面桥在独占只读会话中拒绝注册和撤销按 Session 授权的 PAO 文件工具，返回 `bridge/unsupported-operation`。服务能力为 `agent_file_tools=unsupported`，实测预设 `pao-chat`、权限 `read-only`、工具数 0。Shell、通用 MCP 和任意文件访问均未授权。[实测能力矩阵](../docs/discovery/bwc7-dsh-tool-capability.md) · [权限页](bwc7/access-mobile.png)

## 空目录与空数据库恢复

组织写锁和各工作区锁在导出快照前取得。PostgreSQL 恢复到新的临时数据库，90 张表的行数与行指纹相符。当前根和保留根共 217 个条目，恢复到新建的私有目录，逐项核验路径、类型、权限、文件字节、纳秒修改时间及 SHA-256。用独立恢复命令再次回读归档后，四份原迁移清单在恢复目录中全部通过。缺失、额外、权限错配、内容篡改各自有拒绝用例。[备份工具](../scripts/backup.py) · [空目录恢复](../scripts/workspace_backup.py) · [负例](../tests/test_bwc7_backup.py)

私有备份位于 `.local/backups/bwc7-final.dump`、`bwc7-final.tar.gz` 和 `bwc7-final.tar.gz.manifest.json`。三个文件权限均为 0600，独立清单 SHA-256 为 `835b4a3cd92801b8c6ec5071adf6240940cdf81abe05db0ad72d37983a500ea8`。开工前备份另行保留。

## 回归期间修复的测试隔离

旧的 assets 用例创建了隔离数据库，但一度沿用开发工作区定位，在总助手和报表 Bot 的旧组织目录各新增 26 个测试条目。逐项核对测试 Binding 标记、Run、操作及 Artifact 后，将这 52 个新增条目单独保存在 Git 外的 `.local/bwc7/isolated-fixture-recovery`。恢复父目录原时间后，两棵旧树的内容与原清单逐项匹配。原有数据没有发生缺失或内容覆写。

该夹具现在为组织和 Studio 提供独占临时路径，新建根名包含 Binding ID，首次初始化或修复均先检查目录归属。单独开启 BWC-7 浏览器开关也会启动独占的临时组织库与工作目录。[夹具隔离](../tests/test_assets.py) · [目录归属用例](../tests/test_bwc7_resolver.py)

## 联合回归

完整命令记录在项目 README。启用真实桌面、UI、BWC 与 BWC-7 开关后，后端 83 项测试及 221 个子检查通过，Chrome/Playwright 18 项通过，均为零跳过。唯一 Python 提示来自 FastAPI TestClient 所用 Starlette 的 httpx 弃用提醒。Ruff、格式、ESLint、TypeScript、Vite 构建及 Git 空白检查通过。OpenAPI 158 条路径、187 个操作，开发服务提供的契约与快照一致。[复现命令](../README.md#验证与备份) · [API 快照](../docs/implementation/openapi.yaml)

真实桌面验证与隔离库合成负例分别留证。Dolphin 生产资源保持只读。BWC-7 本地验收项已完成，DSH 自动文件工具按实际能力保留为 unsupported。

## 工作区选择器样式修订

工作区直接复用模型页的 StudioSelect，以及相同的字段布局、选中标记和键盘交互。会话按类型和最近活动时间显示，展开后可查看状态和完整 ID。在本地 Chrome 中实际选择 SDK 沙盒和聊天会话，待迁移状态显示原因及可操作的「查看概览」入口。另在 390 像素视口查看了标签、控件和提示的纵向排列。本次按要求仅做界面实操。[桌面](bwc7/workspace-session-files.png) · [展开的会话选择器](bwc7/workspace-selects.png) · [窄屏](bwc7/workspace-selects-mobile.png)

核对期间，旧开发 Bot 的工作区读取接口自动创建了 22 条绑定。按读取时间、备份中的绑定集合、数据库引用及文件指纹逐一确认后，已撤回这批新增绑定。Worker 在此期间生成的 10 个目录完整保存在私有恢复目录，原审计事件按实保留。开发库绑定集合再次与查询前的 5 条一致。

## 旧工作区迁移入口与清单

旧版概览将生成计划的入口命名为「规划默认目录」，工作区偏好又允许对待迁移目录点击「构建工作区」，导致页面只显示拒绝原因。现在概览顶部与偏好操作区均提供「生成迁移计划」。文件页可直接进入同一流程，清单在 Bot 的概览中展示。已保存的计划显示目标父目录、目标文件、冲突项，以及每个文件的来源路径、目标路径和 SHA-256。「应用迁移」是单独的操作。[概览入口](bwc7/workspace-migration-entry.png) · [计划预览](bwc7/workspace-migration-plan.png)

在本地 Chrome 打开四个试点之外的「复制Dolphin Bot」，从工作区偏好实际生成了默认目录的计划。现有旧组织目录包含 5 个文件，旧 Studio 目录不存在，清单有 5 个目标文件、0 项冲突。页面展示的 5 个文件均有 SHA-256，计划源清单指纹为 `5baea48ee5d62a1d5a27bd531b179a7ebec4b8b4c9361287cee2136d76017001`。刷新后可重新展开同一份清单。在 390 像素视口从「会话文件」点击「查看迁移计划」也能进入概览并打开清单。[窄屏计划](bwc7/workspace-migration-mobile.png)

此次工作区操作只提交了一次生成计划请求。操作后数据库新增一份 `planned` 草稿，当前绑定仍为第 1 代。对比生成前后的实际源清单、根目录权限及既有 1 条 Agent Session 的 PAO / 原生标识和工作目录，逐项相同。按本次要求采用浏览器实操，未运行自动化测试套件。
