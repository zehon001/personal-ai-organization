# Blueprint 风格修订与 DSH 模型直连验收

2026-11-29，Asia/Shanghai。对照用户截图和 Blueprint Studio `2d1b4c8` 的 `theme.css`、`PersonEditor`、`SectionEditor`、`SettingsTabs`。

## 可观察变化

- 控制台使用近黑画布、深灰面板、抬高一级的输入面和蓝色选中状态。所有根路由、弹窗及 DEMO 与本地模式使用同一套语义变量。原来仅应用于聊天、插件和 Studio 的页面主题已移至根主题。
- 一级「资料、能力、管理」各自承载二级分区，合计保留原来的 15 项。返回一级类别时恢复上次所选分区。切换分类保留尚未保存的草稿。
- 分节直接在带色条的卡片内编辑，标题同行显示字数。空的可选节在添加区，需要时展开。整段与分节共用 Profile 字段，结构校验仍生效。
- 已连接的 DSHAgent 提供原生可路由模型目录。Bot Studio 可跟随原生默认或选择具体模型。模型分区保存同时绑定相应的 Runtime。DSH 采样与思考参数在 DSH 侧管理。

## 运行验证

Chrome 实际操作新建 Bot，在插件设置未另存模型的状态下直接选择 DSHAgent，读取原生默认和本机 Qwen，通过该 Bot 的模型配置保存、校验、沙盒、发布和创建项目会话，收到真实 DSH 回复。迁移 083 已在私有开发库运行，DSH Provider 的连接地址为空，实际通信凭据和端口由本机进程管理。

主题测试遍历 DEMO 11 个入口和本地 12 个入口，检查画布、顶栏、面板及搜索弹窗。Studio 桌面、平板和手机页面实测分组切换、整段写回、发布和回滚。已有图文、@Bot、引用和 Thread 流程的浏览器回归通过。

Python 53 项、168 项子检查和 Chrome 13 项通过。前端 lint、生产构建、变更 Python 文件 Ruff 检查以及差异空白检查通过。

## 配色复核

2026-11-29，使用 Blueprint Studio 源码和对照截图，取样一级菜单、分节开关和输入面。上一版让菜单与分节开关共用单一纯色底，并将菜单文字提亮为 `#91AFFF`。本次为两个组件保留各自的底面，以 20% 强调蓝叠色。

| 取样位置 | Blueprint 实拍 | 修订前 | 修订后 Chrome |
| --- | --- | --- | --- |
| 一级菜单选中底面 | `#1F2A44` | `#1E273D` | `#1F2A43` |
| 分节选中底面 | `#28334F` | `#1E273D` | `#28334F` |
| 输入面 | `#1B1D23` | `#1B1D23` | `#1B1D23` |

两级菜单的选中字使用 `#5B8CFF`。分节卡片的色点按源码顺序使用蓝 `#5B8CFF`、青绿 `#4F9A8C`、紫 `#8A7BC0` 等。分节开关小字使用较亮的同色蓝 `#709AFC`，在选中底面上的对比度约 4.6:1。Chrome 13 项回归通过，选中色、叠色比例、三种色点与全站切换都有断言。下方截图已更新。

## 控件与模型来源复核

- Blueprint Studio 的人员设置使用 32 px 高的按钮与下拉触发器，按钮圆角为 9 px，下拉圆角为 10 px。Bot Studio 同步这些桌面尺寸，并对齐两级标签、卡片标题、表单列距和连接标记。大模型下拉显示模型名称和 ID。Chrome 在 1440 px 和 390 px 视口检查展开、方向键、Escape 和点选，窄屏触发器为 44 px。
- Blueprint Studio 的桌面 DSH 编排端口 `49301` 实测返回 DeepSeek‑V4.1‑Flash 和 DeepSeek‑V4‑Pro。PAO 使用独立的只读 DSH Web 实例 `3880`。此前 `scripts/dsh-local-model.yml` 注册 `pao-local`，让「跟随 DSH 默认」和指定模型两项指向同一份本机 Qwen2.5‑0.5B。PAO 自有的 `local-llama` 仍单独提供 Qwen。
- 新启动的独立 DSH 默认不注册 Qwen 联调模型。`PAO_DSH_LOCAL_MODEL=1` 可启用联调模型或继续运行固定到该模型的已有会话。当前联调服务未重启。独立新启动实例验证默认只读且没有预置模型，DeepSeek 模型需在私有 DSH 中授权。
- Chrome 本地测试覆盖分区保存、DSH 沙盒和项目聊天，以及草稿、发布、差异和回滚。11 项相关 Python 测试、前端类型检查、Lint 与生产构建通过。见 [桌面模型下拉](studio-model-picker.png) 和 [窄屏模型下拉](studio-model-picker-mobile.png)。

## 截图

- Studio [分节](studio-persona.png)、[整段](studio-persona-whole.png)、[移动端](studio-mobile.png)
- 根主题 [总览](overview-dark.png)、[插件](plugins-dark.png)
- DSH [直接选择模型](studio-dsh-model.png)、[新会话真实回复](studio-dsh-chat.png)

## 统一桌面 DSH

- 重启后，Bot Studio 和 Blueprint Studio 读到同一桌面 DSH 实例。目录实测为 DeepSeek‑V4.1‑Flash 与 DeepSeek‑V4‑Pro，当前默认 `deepseek-flash`。PAO 的 Qwen 启动配置已删除，权重已移入废纸篓。
- 迁移 084 已在开发库运行。14 个有当前版本的活动 Bot 和可编辑草稿统一为 `dsh-default`，58 条旧会话归档并保留消息。Chrome 新建空白项目会话并核对 `deepseek-flash`、原生会话和工作区绑定，桌面 DSH 读回只读权限。验收范围涵盖目录、权限和建会话，没有发送推理请求。
- 52 项 Python 测试和 168 项子检查通过，2 项可选环境测试跳过。前端类型检查、Lint、构建和独立浏览器验证通过。见 [Bot Studio 实拍](studio-dsh-default.png)。

## 模型下拉与现有桥接插件

- Chrome 在 1440 px 和 390 px 视口实测下拉可选「跟随 DSH 默认」、DeepSeek‑V4.1‑Flash、DeepSeek‑V4‑Pro。验证了鼠标选择、键盘打开及恢复默认。 [桌面实拍](studio-dsh-picker-restored.png) · [窄屏实拍](studio-dsh-picker-restored-mobile.png)
- 在隔离开发库将测试 Bot 的草稿改为 Pro，验证保存、发布及创建真实 DSH 空会话。原生会话记录 `deepseek-v4-pro`，权限为只读，桌面全局默认仍为 `deepseek-flash`。空白验收会话已归档。
- 桌面 DSH 重载后，原有 `dsh-agent-bridge` 提供会话 socket 和 Blueprint Studio 使用的 HTTP 目录，独立适配器已从桌面 profile 移除。两个项目的实时模型 ID 和默认值一致。桥接回归、52 项 Python 测试、前端类型检查、Lint 和构建通过。

## 模型设置与工作区

- 参照 Blueprint Studio 的模型页，移除推理超时，使用桌面 DSH 的实时目录呈现模型、该模型的思考强度和权限预设。旧 Bot Profile 读取为只读权限，显式选择跟随默认时使用桌面 DSH 当前的默认预设。 [思考强度](studio-dsh-reasoning.png) · [权限下拉](studio-dsh-permissions.png)
- 模型旁新增工作区标签。工作区可选取或清除目录、保存会话标题、切换复用与执行后归档，并提供构建、重置和目录信息。自选文件夹内使用 Bot 专用目录，项目会话和沙盒各自使用独立执行目录。 [桌面工作区](studio-workspace.png) · [窄屏工作区](studio-workspace-mobile.png)
- Chrome 在隔离库验证目录回传后的保存、构建、重置确认、持久化和窄屏；系统文件夹选择窗口的点选仍需实机验证。测试把 Pro、低强度及工作区可写传给真实桌面 DSH，读回已应用的会话权限、标题及工作目录。空白测试会话已归档。执行后归档和工作进度保留由回归测试覆盖。
- 开发服务及桌面 DSH 已重启，迁移 085 已在开发库生效。现有桥接插件在上游源仓库分支 `codex/studio-model-selection` 的本地提交为 `7d53fdd`。58 项 Python 测试与 173 项子检查、两项桥接测试、前端构建和 Lint 通过。
