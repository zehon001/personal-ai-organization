# 07 — 安全与 Phase 1 验收

## 1. Security
- 继续使用当前 Owner/loopback 和 Project ACL；不降低现有安全边界。
- 所有 Bot、Conversation、Message、Attachment、Thread、Profile 操作服务端检查 Owner 与 Project Scope。
- Bot 默认无工具、无写权限、无项目权限；必须显式授权。
- Provider API Key 只存 Secret Store 引用；不进入 Profile JSON、前端响应、日志和导出。
- 图片使用私有存储；下载鉴权或短期签名。
- 图片 MIME 与 magic bytes 双重校验；限制大小和像素数；清除 EXIF 中不必要的地理位置元数据。
- Prompt/Persona 不能提升权限。
- Mention 只能向 Owner 授权且 Project membership 有效的 Bot 路由。
- 不允许 Mention 造成跨项目上下文泄漏。
- Bot 暂停后拒绝新 Invocation；运行中的调用按中断策略处理。
- 复制 Bot 不复制 Secret、权限 Grant、私有 Memory、会话和项目授权。

## 2. Bot Registry 验收
1. 创建空白 Bot，保存 Draft。
2. slug 重复被拒绝。
3. 必填字段缺失被拒绝。
4. 默认权限为零。
5. 复制 Bot 后权限和密钥不被复制。
6. 暂停后不能接收新消息 Invocation。
7. 归档后不可编辑/不可新建会话，但历史可查看。
8. 刷新/重启后数据仍存在。

## 3. Bot Studio 验收
1. 15 个配置分区均能查看和编辑其纳入 Phase 1 的字段。
2. 每个分区可独立保存到同一 Draft。
3. 切换分区不丢未保存数据。
4. 离开未保存页面有提醒。
5. 字段错误能定位到具体分区。
6. Model Capability 不匹配阻止发布。
7. Tool enabled 但无 Grant 阻止发布。
8. Provider Secret 永不回显。
9. Draft Sandbox 测试绑定准确 Draft Revision。
10. Publish 生成不可变版本。
11. 旧 Session 继续固定旧版本；新 Session 采用新版本。
12. Rollback 生成新版本并保留历史。
13. Diff 能显示嵌套字段变化。

## 4. Chat 验收
1. 四个初始 Bot 均可创建会话。
2. 会话消息持久化，刷新后顺序不变。
3. Enter/Shift+Enter 和 IME 行为正确。
4. 图片粘贴、拖拽、文件选择、预览、发送、失败重试。
5. 不支持视觉模型时明确提示。
6. @Bot Picker 只列可用且当前项目授权的 Bot。
7. 无 @ 发给当前 Bot；有 @ 仅发给被提及 Bot。
8. Mention Invocation 状态独立展示。
9. 引用消息能跳转原消息。
10. Thread 中图片和文字都能工作。
11. SSE 断线恢复不丢消息、不重复消息。
12. Bot 暂停/项目撤权时 Mention 失败并记录审计。

## 5. UI 验收
桌面 1440×900、1024×768；手机 390×844。
重点页面：
- Chat 主界面
- Bot 更多菜单
- Bot Studio Identity
- Role/Persona
- Model/Runtime
- Tools/Permissions
- Memory/Knowledge References
- Version History/Diff
- 图片发送与预览
- Mention Picker
- Thread Panel

不接受只提供截图；必须真实点击、编辑、保存、刷新、发布、回滚、聊天和发送图片。

## 6. Definition of Done
- 原四个 Bot、旧 Profile 历史和已有业务聊天不回归。
- Bot CRUD 和 Profile 生命周期真实持久化。
- Bot Studio 所有分区结构清晰、可独立编辑。
- 至少一个实际可用 Model/Runtime 路径完成真实对话；其余 Runtime 未接入明确标记。
- Chat 图片、@Bot、Thread 按本阶段支持范围真实工作。
- 安全测试和核心自动化测试通过。
- 新增迁移、API、测试、截图和运行说明全部更新。
- 当前阶段报告明确列出未接入能力，不夸大完成度。
