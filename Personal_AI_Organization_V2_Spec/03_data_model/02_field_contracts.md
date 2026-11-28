# 数据库字段契约

下列为逻辑必需字段，ORM 命名可调整，但语义、约束和索引不可丢。

- bots：id、slug unique、display_name、description、lifecycle、current_profile_version_id、timestamps。
- bot_profile_versions：id、bot_id FK、version_number、profile_json、change_reason、created_by、created_at；unique(bot_id, version_number)。
- bot_memberships：bot_id、subject_type(team/domain/project)、subject_id、role、access_level、valid_from/until；唯一约束。
- conversations：id、bot_id、owner_id、title、status、timestamps。
- messages：id、conversation_id、sequence、sender_type/id、content JSONB、created_at；unique(conversation_id, sequence)。
- requests：id、owner_id、title、objective、status、priority、source_conversation_id、timestamps。
- tasks：id、request_id、parent_task_id、title、description、assignee_bot_id、project_id、status、risk_level、acceptance_criteria、scope_json、idempotency_key unique、timestamps。
- task_runs：id、task_id、runtime_adapter、runtime_session_ref、profile_version_id、status、attempt、input_snapshot、output_summary、cost_metadata、timestamps。
- activities：id、event_id unique、aggregate_type/id、actor、event_type、payload、occurred_at。
- artifacts：id、task_id、name、mime_type、storage_key、checksum、artifact_type、scope、created_at。
- evidence：id、task_id、artifact_id、source_type/ref、excerpt、observed_at、verification_status、project_id、metadata。
- memory_items：id、bot_id、memory_type、scope、statement、epistemic_status、confidence、validity、source_refs、status、supersedes_id、timestamps。
- knowledge_items：id、type、title、summary、body、scope、status、trust_level、source_refs、version、validity、timestamps。
- experience_cards：knowledge_item_id、problem_context、observations、root_cause、recommended_steps、applicability、limitations、validation_records、maintainer。
- skills / skill_versions：稳定 Skill 身份与不可变版本分离；manifest、content_ref、test/security status。
- skill_adoptions：skill_version_id、bot_id、project_id、status、adopted_at。
- adoption_feedback：adoption_id、task_id、outcome、notes、evidence_refs。
- approval_requests：subject_type/id/version、action、risk、rationale、impact_scope、rollback_plan、status、requester、decider、expiry。
- audit_records：actor、action、resource、decision、policy、request_context、occurred_at；append-only。

索引至少覆盖 tasks(status,priority,created_at)、tasks(assignee,status)、messages(conversation,sequence)、activities(aggregate,occurred_at)、memory(bot,scope,status)、knowledge(scope,status,updated_at)、approvals(status,requested_at)。向量索引必须配合 ACL 过滤。
