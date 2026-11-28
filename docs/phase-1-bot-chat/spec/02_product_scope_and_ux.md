# 02 — 产品范围与交互设计

## 1. 产品核心
Phase 1 = **Bot Registry + Bot Studio + Chat Workspace**。Bot 是长期身份；Chat 是与 Bot 的主要交互入口。用户应在聊天窗口管理 Bot，而不是在另一个不相干的设置后台找配置。

## 2. 信息架构
一级入口继续保留现有侧栏和导航。Bot/Chat 主路径：
- Chat Workspace：左侧 Bot/会话列表；中间消息；右侧可收起 Bot Context。
- Bot Studio：由聊天右上角 `···` → 编辑 Bot 打开。
- Organization 成员详情仍可查看 Profile 摘要和版本，但编辑主入口统一跳转 Bot Studio，避免两套编辑器。

## 3. Chat Workspace 桌面布局
- 左侧会话栏 260–300px：搜索、最近会话、Bot 列表、Bot 状态、最近消息摘要。
- 中间聊天区域：顶栏、消息流、Thread/引用、输入 Composer。
- 右侧 Context Panel 260–320px：Bot 简介、职责摘要、项目范围、当前 Profile Version、模型/Runtime 摘要、可用能力。
- 右侧面板可收起；窄屏自动折叠到详情抽屉。
- 聊天主区域必须优先保证宽度和消息可读性。

## 4. Chat 顶栏
左：Bot 头像、显示名、短描述、状态。
右：上下文开关 + `···` 更多菜单。
更多菜单项：
1. 编辑 Bot
2. 查看 Bot Profile
3. 新建会话
4. 复制 Bot
5. 暂停/恢复 Bot
6. 版本历史
7. 归档 Bot
危险动作需二次确认。归档/暂停不能清除历史消息。

## 5. Composer
- 多行文本，Enter 发送、Shift+Enter 换行，兼容 IME composition。
- 图片按钮：选择图片、粘贴图片、拖拽图片。
- 附件缩略图队列：预览、删除、上传进度、失败重试。
- `@` 输入触发 Bot Picker；可键盘上下选择、Enter 确认、Esc 关闭。
- 发送按钮和快捷键行为一致。
- 显示当前消息接收者：默认当前 Bot；明确 @ 后展示所有被提及 Bot。
- 当前阶段不支持文件系统任意文件搜索，只支持图片消息。

## 6. Message Layout
- Owner 消息右侧，Bot 消息左侧。
- 支持 Markdown、代码块、时间、发送状态。
- 图片作为独立附件块显示；点击可放大查看。
- 引用回复显示被引用消息卡片，点击跳转原消息。
- Thread 在右侧子面板或独立路由展开；保留根消息和回复序列。
- Bot 输出可显示模型/Runtime 状态，但不展示虚假的“正在思考”进度。

## 7. @Bot 规则（本阶段严格简单）
- 私聊：无 @ 时发给当前会话 Bot。
- 消息中有 @Bot：仅被明确提及的 Bot 收到这条消息；当前会话 Bot 不自动额外接收，除非也被提及。
- 一条消息最多 3 个 mention。
- 被提及 Bot 必须在 Owner 可访问且与当前会话 Project Scope 有授权关系。
- 每个 Bot 收到的上下文只包括：该消息、显式引用消息、Owner 授权的附件、允许共享的会话摘要；默认不注入其他 Bot 私有记忆和其他项目数据。
- Mention 是显式咨询/回复，不创建 Task、不触发 Dispatcher、不允许隐式工具广播。
- 被提及 Bot 的响应必须在同一消息流中明确标识发送者。
- 一个 Bot 失败时其他被提及 Bot 可独立失败/返回；展示部分成功，不能整条消息静默丢失。

## 8. Bot Studio 入口和布局
全屏路由 `/bots/:botId/studio`，不做小弹窗。
- 左侧分区导航 220–260px。
- 中间配置表单 600–800px。
- 右侧摘要/校验 280–320px，可收起。
- 底部固定操作栏：保存草稿、校验、沙盒测试、发布。
- 顶部显示 Bot 身份、Lifecycle、当前 Published Version、Draft 状态。
- 离开有未保存变更时拦截。

## 9. Bot Studio 分区
1. Identity
2. Role
3. Persona
4. Model
5. Runtime
6. Context
7. Memory Policy
8. Knowledge & Skills References
9. Tools
10. Permissions
11. Behavior
12. Notifications
13. Appearance
14. Advanced
15. Version History

每个分区是独立可编辑表单，但属于同一 Profile Draft。支持局部保存到 Draft；不要求每次改一项就发布新版本。分区状态：未配置、有效、存在错误、未接入（后续阶段）。

## 10. Bot 创建向导
新建 Bot：
- 空白 Bot
- 从现有 Bot 复制 Profile（默认不复制权限、密钥、私有记忆、历史对话）
创建步骤：
1. Identity 必填；
2. Role 必填；
3. Persona 可用默认模板；
4. Model/Runtime 可选择稍后配置，但未配置时 Bot 只能保存草稿，不可发布为可聊天 Active；
5. Permissions 默认最小权限（无工具、无写权限、无项目范围）；
6. Review Summary；
7. Save Draft / Publish。
不得自动创建一个拥有所有项目权限的 Bot。

## 11. 四个初始 Bot
保留现有 seed：
- Personal Assistant
- Dolphin Investigator
- Dolphin Reporter
- SDK QA
允许 Owner 自由增删其他 Bot，不把四个 seed 写死在前端。

## 12. 视觉要求
- 延续当前中文控制台设计系统，但 Bot Studio 应达到成熟桌面应用质量。
- 不用大面积渐变、无意义指标卡和过度圆角堆叠。
- 配置表单使用分组、说明、默认值、验证反馈和高级项折叠。
- 高风险权限使用清晰的危险区和二次确认。
- 空态、错误、未连接、能力不支持都必须有设计。
- 必须实际启动并在 1440px 桌面、1024px 平板、390px 手机验收。
