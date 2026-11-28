# Bot Studio、插件与 DSH 原生会话验收

2026-11-29，Asia/Shanghai。基线为本仓库已落地的 Bot & Chat Phase 1。保留 15 个 Profile 分区、四个预置 Bot、现有会话和业务路由。迁移 082 已应用于私有开发库。

## 源码核对与实施

| 参考 | 核对范围 | 采用的交互或契约 |
| --- | --- | --- |
| Blueprint Studio `2d1b4c8` | `PersonEditor`、`PersonaTabs`、`SectionEditor` 及 DSH 适配器 | 双层标签、独立卡片和两种编辑方式。应用在原 15 个分区内定位。 |
| [dsh-bots `2f90a80`](https://github.com/kadaliao/dsh-bots/tree/2f90a80c84322d7ab1762575ee6623f33df06f58) | `client.js` 聊天、Thread 和 `index.js` 会话分配 | 左侧 Bot 与会话，中间消息和一体化输入框。工作区与会话分别使用原生 ID。 |
| [DeepSeek Harness `dsh-v0.2.2-rc.5`](https://github.com/deepseek-ai/deepseek-harness/tree/dsh-v0.2.2-rc.5) | 原生 `session-controller`、`workspace-controller`、`permission-presets`、`plugin-manager` 及插件界面 | 私有 DSH Web 原生会话、只读投影和模型选择。独立的已安装、插件市场和来源视图。 |

## 实际验收

| 单元 | 结果 |
| --- | --- |
| Bot Studio | Chrome 创建 Bot，检查 15 个分区和两层标签。分节与整段双向映射读回一致，缺少标题时阻止保存。验证独立保存、沙盒、发布、Diff 和回滚。使用桌面与手机视口。 |
| 插件设置 | Chrome 打开左侧插件页，连接真实 DSH，选择并保存本机 Qwen，再从保存后的目录读回。按 GitHub 仓库地址读取并刷新 dsh-bots 0.20.2。 |
| 插件安装 | 在私有 DSH 安装固定提交的 dsh-bots 0.20.2，原生读回已安装且停用，随后通过同一管理 API 卸载。第三方启用与确认契约由隔离测试覆盖。 |
| DSH 会话 | Chrome 新建 DSH 会话，API 读回工作区、会话和模型。发送问题后实际收到本机 Qwen 的 DSH 回复。结构化 @Bot 和 Thread 分别生成并持久化回复。重启后继续原生会话，实读 Dolphin 与 SDK 沙盒拥有不同的原生工作区 ID 且均为只读。 |
| 图片与兼容 | 浏览器验收真实上传、渲染和放大，含文件选取、粘贴、拖拽及失败重试。DSH 为文字推理，图片按确认保存和显示。原有 PAO 会话的固定业务处理、事件和版本回归通过。 |
| 边界与状态 | 测试覆盖创建前项目 ACL、幂等重放、不同项目绑定、工作区及权限漂移拒绝、源地址与版本固定、停用状态、真实事件与请求关联。 |

原生 DSH 会话使用 `.local/dsh-agent`，项目工作区在 `.local/dsh-workspaces`。本轮指令和引用遵守 PAO 的 Profile 预算，后续会话历史由 DSH 管理；关闭历史和显式提及时使用独立的原生会话。开发验收用本机模型和合成输入。现有 PAO Profile Model 与 Runtime 设置继续用于 PAO 本机会话和沙盒。

## 验证命令

```sh
./scripts/dev.sh
PAO_UI_SMOKE=1 PAO_DATABASE_URL="$(scripts/db.sh url)" .venv/bin/python -m pytest -q apps/api/tests tests
npm --prefix apps/web run lint
npm --prefix apps/web run build
PAO_E2E_LOCAL=1 PAO_E2E_DSH=1 npm --prefix apps/web test -- --workers=2
```

记录结果为 Python 52 项测试、168 项子检查，Chrome 11 项通过。前端 lint、生产构建与变更 Python 文件 Ruff 检查通过。

## 截图

- Studio [分节](studio-persona.png)、[整段](studio-persona-whole.png)、[模型](studio-model.png)、[版本历史](studio-history.png)、[手机](studio-mobile.png)
- 插件 [DSHAgent 设置](plugins-dsh-agent.png)、[GitHub 来源](plugins-github-source.png)
- 聊天 [DSH 回复](chat-native-dsh.png)、[图片预览](chat-image-preview.png)、[@Bot](chat-mention-picker.png)、[DSH Thread](chat-native-thread.png)、[手机](chat-native-mobile.png)
