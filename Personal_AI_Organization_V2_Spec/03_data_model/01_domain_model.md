# 核心领域模型

## 实体分组
Identity：owners、bots、bot_profile_versions、teams、domains、projects、bot_memberships、workspaces。
Communication：conversations、messages、message_attachments、message_task_links。
Work：requests、tasks、task_dependencies、task_runs、activities、artifacts、evidence。
Governance：policies、policy_bindings、approval_requests、approval_decisions、audit_records、secret_refs。
Knowledge：memory_items、memory_sources、knowledge_items、experience_cards、skills、skill_versions、skill_tests、skill_adoptions、adoption_feedback、knowledge_relations。
Evaluation：evaluation_suites、evaluation_cases、evaluation_runs、schedules、triggers、automation_runs。

## 关系
Bot 1:N Profile Versions/Conversations/Memory/Task Runs；Bot M:N Team/Domain/Project；Conversation 1:N Message；Request 1:N Task；Task 1:N TaskRun/Activity/Artifact/Evidence；Task M:N Task Dependency；Skill 1:N Skill Version；Skill Version M:N Bot/Project Adoption；Experience Card 关联 Evidence、Task、Knowledge 和 Skill；Approval 绑定具体资源版本和动作。

## Scope
private_bot、owner、project、domain、team、organization、external_reference。每个 Memory/Knowledge/Artifact 声明 Scope。检索先做 ACL，再全文/向量排序。

## 数据规则
UUID 主键；timestamptz；FK/UNIQUE/CHECK 由 DB 强制；稳定关系用列，不用 JSONB 代替；审计 append-only；版本不可变；跨项目查询必须有授权上下文。
