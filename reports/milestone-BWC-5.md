# BWC-5 · Bot 管理与聊天控制台

Studio 提供组织工作区、文件浏览、Agent 会话与版本化运行绑定。聊天显示运行来源、固定上下文、原生事件、停止/重置和关联任务。总览按服务端数据统计成员活动。

## 验收记录

Playwright 在独立开发库和真实桌面 DSH 上完成创建聊天、调用、刷新、引用为任务、打开产物、浏览 Profile 文件，以及检查会话与运行绑定。另一个使用缺失 socket 的真实 API 验证 DSH 不可用时仍保留会话。375px 窄屏启用浏览器离线后草稿保留、发送禁用，恢复后可继续。两项用例通过，截图来自只含四名试点成员的独立开发库。

## 实施决定

组织目录只展示逻辑名称。来源标签区分 DSH Agent、Local Text、Deterministic Service 和 DEMO；实时进度取自已提交的原生事件。

[桌面聊天](bwc/chat-desktop.png) · [手机离线](bwc/chat-mobile-offline.png) · [任务产物](bwc/task-result.png) · [工作区](bwc/bot-workspace.png) · [会话管理](bwc/bot-sessions.png) · [运行绑定](bwc/runtime-binding.png) · [运行时不可用](bwc/runtime-offline.png) · [组织总览](bwc/organization-activity.png)
