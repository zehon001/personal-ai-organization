# 模块规格：Chat

能力：会话列表、Bot 切换、Markdown/代码/表格/附件、流式回复、工具状态、引用消息追问、创建 Request/Task、关联 Artifact/Knowledge/Approval Card、右侧上下文面板。

消息类型：text、rich_content、file、task_card、artifact_card、approval_card、knowledge_card、system_event。每会话 sequence 严格递增。流式 delta 完成后合并为最终消息并保存必要事件。

规则：Bot 只读授权会话；引用创建任务保存 source_message_id；聊天出现“修复”仍须意图识别、风险分类和审批；附件需类型/大小/恶意内容扫描和 Scope。API：POST/GET conversations、GET/POST messages、POST messages/{id}/quote-to-request、POST messages/{id}/create-task、GET conversations/{id}/stream。验收：断线 cursor 恢复不丢不重；引用链可追溯。
