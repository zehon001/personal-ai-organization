# Runtime、Bot 与 Agent 执行

## Bot 与 Session
Bot 是稳定身份，可有多个 Conversation、Task、Session。Session 结束不终止 Bot；Runtime 迁移不丢失 Bot Memory、Knowledge Adoption 和 Task History。每个 Task Run 固定 Profile Version、Skill Version 和 Context Snapshot。

## Profile 字段
identity、persona、role、expertise、behavior、memory_policy、capability_refs、model_policy、reporting。职责包含 responsibilities、non_responsibilities、quality_bar、escalation_rules。Profile 修改生成不可变版本；活跃 Session 继续使用启动时版本。

## Runtime Adapter 契约
```typescript
interface RuntimeAdapter {
 capabilities(): RuntimeCapabilities;
 healthCheck(): Promise<HealthStatus>;
 createSession(input: CreateSessionInput): Promise<RuntimeSessionRef>;
 dispatch(input: TaskEnvelope): Promise<DispatchReceipt>;
 sendMessage(input: RuntimeMessage): Promise<void>;
 streamEvents(ref: RuntimeSessionRef): AsyncIterable<RuntimeEvent>;
 interrupt(ref: RuntimeSessionRef): Promise<InterruptResult>;
 getStatus(ref: RuntimeSessionRef): Promise<RuntimeStatus>;
 closeSession(ref: RuntimeSessionRef): Promise<void>;
}
```
能力声明包括 streaming、tool_calling、file_io、interrupt、resume、structured_output、vision、code_execution。

## Task Envelope
必须包含 task_id、request_id、correlation_id、idempotency_key、bot_id、profile_version_id、project/domain scope、workspace_id、objective、acceptance_criteria、input_artifacts、allowed_tools、denied_actions、risk_level、deadline、budget、memory/knowledge refs、output_contract。不得塞入全局 Secret 或未授权记忆。

## 执行流程
Orchestrator 锁 Task → Policy 检查 → Context Builder 取授权上下文 → 创建/恢复 Session → Dispatch → 消费 Runtime Events → 每次工具调用再鉴权 → 验证输出契约 → 保存 Artifact/Evidence → 触发后续流程。

## 上下文管理
只召回有限相关记忆，不加载全部聊天；压缩快照保留用户要求、决策、证据引用、未决问题和状态。上下文超预算先裁剪低相关资料，不裁剪权限和安全规则。

## 生命周期
Bot：draft → configured → active → paused → retired → archived。paused 不接新任务，可安全完成现有任务；retired 历史只读。删除不级联删除审计和历史任务。

## 错误处理
Runtime 不可用则排队重试；Session 丢失则恢复或基于 Context Snapshot 重建；工具超时按错误分类重试；输出不符合契约不能标完成；预算超限暂停或终止。
