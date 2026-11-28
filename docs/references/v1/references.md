# 参考资料与工程原则

用户给出的三个 DSH 项目只是设计参考，不是架构边界：
- https://github.com/deepseek-ai/dsh-superagent-prototype
- https://github.com/kadaliao/dsh-bots
- https://github.com/aureth-labs/dsh-aurabot-qq/

其他可参考的公开工程原则：
- Google Cloud：Agentic AI 架构组件选择，强调模块化、工作流、协作模式、精确权限、可靠编排与成本权衡：
  https://docs.cloud.google.com/architecture/choose-agentic-ai-architecture-components
- Google Cloud：Agentic AI 设计模式，包含 Human-in-the-loop 检查点：
  https://docs.cloud.google.com/architecture/choose-design-pattern-agentic-ai-system
- Temporal：Durable Execution，保存工作流状态和进度，故障后恢复：
  https://docs.temporal.io/durable-execution
- MCP Authorization 规范：OAuth、安全凭据和资源受众绑定：
  https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization

使用原则：
- 参考成熟模式，不照搬产品内部结构。
- Human approval 必须由工作流状态和执行层落实。
- 多 Agent 并非默认最优；按任务复杂度决定单 Agent、确定性流程或多 Agent。
- Runtime、模型、工具协议与组织资产解耦。
- 对外部输入做不可信处理，实施最小权限和审计。
