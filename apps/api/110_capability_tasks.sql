ALTER TABLE tasks ADD COLUMN capability_binding_id uuid REFERENCES capability_bindings;
ALTER TABLE tasks ADD COLUMN capability_action text;
ALTER TABLE tasks ADD COLUMN capability_input jsonb;
ALTER TABLE tasks DROP CONSTRAINT tasks_execution_mode_check;
ALTER TABLE tasks ALTER COLUMN execution_mode SET DEFAULT 'agent_runtime';

ALTER TABLE automations ADD COLUMN capability_binding_id uuid REFERENCES capability_bindings;
ALTER TABLE automations ADD COLUMN capability_action text NOT NULL DEFAULT 'execute';
ALTER TABLE automations ADD COLUMN capability_input jsonb NOT NULL DEFAULT '{}';
ALTER TABLE reading_documents DROP CONSTRAINT reading_documents_project_id_check;

ALTER TABLE evaluation_cases ADD COLUMN capability_id text, ADD COLUMN capability_version integer,
    ADD FOREIGN KEY(capability_id,capability_version) REFERENCES capability_versions MATCH FULL;
ALTER TABLE evaluation_cases DROP CONSTRAINT evaluation_cases_suite_check;
ALTER TABLE evaluation_cases DROP CONSTRAINT evaluation_cases_domain_check, ALTER COLUMN domain DROP NOT NULL;
DROP TRIGGER case_immutable ON evaluation_cases;
UPDATE evaluation_cases SET capability_id=CASE suite WHEN 'sdk_qa' THEN 'project.qa.lookup'
    WHEN 'document_excerpt' THEN 'document.text_excerpt' END,capability_version=1
    WHERE suite IN ('sdk_qa','document_excerpt');
CREATE TRIGGER case_immutable BEFORE UPDATE OR DELETE ON evaluation_cases
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();
ALTER TABLE evaluation_results ADD COLUMN capability_invocation_id uuid REFERENCES capability_invocations;
ALTER TABLE reflection_reviews ALTER COLUMN bot_id DROP NOT NULL;

ALTER TABLE text_jobs RENAME TO chat_deliveries;
ALTER TABLE text_runtime_health RENAME TO historical_text_runtime_health;
ALTER INDEX text_jobs_queue RENAME TO chat_deliveries_queue;
CREATE TABLE historical_chat_delivery_states (
    message_id uuid PRIMARY KEY REFERENCES chat_deliveries,
    status text NOT NULL,
    original_generation jsonb NOT NULL
);
CREATE TRIGGER historical_chat_state_immutable BEFORE UPDATE OR DELETE ON historical_chat_delivery_states
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();
INSERT INTO historical_chat_delivery_states
    SELECT d.message_id,d.status,m.content FROM chat_deliveries d JOIN messages m ON m.id=d.message_id
    LEFT JOIN chat_invocations i ON i.id=d.invocation_id
    WHERE i.agent_invocation_id IS NULL AND d.status IN ('queued','generating');
UPDATE chat_invocations i SET status='failed',runtime_snapshot=runtime_snapshot ||
    jsonb_build_object('outcome_uncertain',h.status='generating'),
    failure_reason='历史执行通道已停用，请核对原记录',completed_at=now()
    FROM historical_chat_delivery_states h WHERE h.message_id=i.reply_message_id;
UPDATE messages SET delivery_status='failed' WHERE id IN (SELECT message_id FROM historical_chat_delivery_states);
UPDATE chat_deliveries SET status='failed',completed_at=now() WHERE message_id IN (SELECT message_id FROM historical_chat_delivery_states);

CREATE TABLE historical_task_modes (
    task_id uuid PRIMARY KEY REFERENCES tasks,
    original_mode text NOT NULL,
    original_status text NOT NULL
);
CREATE TRIGGER historical_task_mode_immutable BEFORE UPDATE OR DELETE ON historical_task_modes
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TABLE historical_automation_settings (
    automation_id uuid PRIMARY KEY REFERENCES automations,
    original_target text NOT NULL,
    original_document_id uuid REFERENCES reading_documents,
    was_enabled boolean NOT NULL
);
CREATE TRIGGER historical_automation_settings_immutable BEFORE UPDATE OR DELETE ON historical_automation_settings
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();
