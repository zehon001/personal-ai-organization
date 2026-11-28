# 术语与设计原则

| 术语 | 定义 | 不等同于 |
|---|---|---|
| Bot Identity | 稳定数字成员身份 | 进程/模型实例 |
| Profile Version | 人格、职责、行为和模型策略快照 | 永久 Prompt |
| Conversation | 对话容器 | Task |
| Session | 一次 Runtime 执行上下文 | Bot 本身 |
| Request | 用户希望达成的目标 | 单条消息 |
| Task | 可分派、追踪、验收的工作 | Request |
| Activity | 组织事件 | 普通聊天 |
| Artifact | 报告、文件、代码差异等产物 | 证据断言 |
| Evidence | 有来源、时间和验证状态的依据 | 模型猜测 |
| Memory | Bot/Owner 未来需召回的经历与认知 | 公共知识库 |
| Knowledge | 有来源、作用域、状态和版本的组织知识 | 任意网页文本 |
| Experience Card | 从具体工作提炼的可迁移经验 | 完整 SOP |
| Skill | 可执行、可测试、可版本化方法 | 一段建议 |
| Adoption | Bot 采用某个固定知识/Skill 版本 | 复制文件 |

原则：人格独立、知识互通、权限隔离；聊天是入口、任务是执行单元、证据是结论基础；调查、建议、批准、执行、验证、发布分开；模型输出默认候选；确定性服务负责权限、状态、幂等和审计。
