CREATE TABLE configuration_migration_archive (
    record_type text NOT NULL,
    source_key text NOT NULL,
    original jsonb NOT NULL,
    PRIMARY KEY (record_type, source_key)
);
CREATE TRIGGER configuration_migration_archive_immutable
    BEFORE UPDATE OR DELETE ON configuration_migration_archive
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TABLE binding_configuration_suggestions (
    bot_id uuid PRIMARY KEY REFERENCES bots,
    draft_revision integer NOT NULL,
    native_configuration jsonb NOT NULL CHECK (jsonb_typeof(native_configuration) = 'object'),
    applied_version_id uuid REFERENCES agent_runtime_binding_versions
);

ALTER TABLE bot_profile_versions
    DROP CONSTRAINT published_profile_cards,
    DROP CONSTRAINT bot_profile_versions_check,
    DROP CONSTRAINT bot_profile_versions_profile_schema_version_check,
    DROP CONSTRAINT bot_profile_versions_bot_id_version_number_key,
    ADD COLUMN instruction_markdown text,
    ADD COLUMN is_preview boolean NOT NULL DEFAULT false;
ALTER TABLE bot_profile_versions DISABLE TRIGGER profile_immutable;
CREATE UNIQUE INDEX profile_published_version ON bot_profile_versions(bot_id,version_number)
    WHERE NOT is_preview;
CREATE UNIQUE INDEX profile_preview_version ON bot_profile_versions(bot_id,version_number)
    WHERE is_preview;
ALTER TABLE profile_drafts
    DROP CONSTRAINT draft_profile_cards,
    DROP CONSTRAINT profile_drafts_profile_check;
ALTER TABLE agent_runtime_binding_versions
    ADD COLUMN native_configuration jsonb,
    ADD COLUMN confirmed_high_permission boolean NOT NULL DEFAULT false,
    ADD COLUMN restored_from_id uuid,
    ADD FOREIGN KEY (binding_id, restored_from_id)
        REFERENCES agent_runtime_binding_versions(binding_id,id);
ALTER TABLE agent_runtime_binding_versions DISABLE TRIGGER agent_runtime_binding_versions_immutable;
ALTER TABLE agent_sessions DISABLE TRIGGER fixed_session_binding;

ALTER TABLE profile_sandbox_tests
    ADD COLUMN preview_kind text NOT NULL DEFAULT 'sandbox'
        CHECK (preview_kind IN ('sandbox','polish')),
    ADD COLUMN profile_version_id uuid,
    ADD COLUMN binding_version_id uuid,
    ADD COLUMN invocation_id uuid UNIQUE REFERENCES agent_invocations,
    ADD FOREIGN KEY (bot_id,profile_version_id) REFERENCES bot_profile_versions(bot_id,id),
    ADD UNIQUE (bot_id,id),
    DROP CONSTRAINT profile_sandbox_tests_status_check,
    ADD CHECK (status IN ('queued','running','completed','failed','interrupted','unknown_outcome'));

ALTER TABLE agent_sessions
    DROP CONSTRAINT agent_sessions_kind_check,
    DROP CONSTRAINT agent_sessions_check,
    DROP CONSTRAINT agent_sessions_check1,
    ADD COLUMN preview_id uuid UNIQUE,
    ADD FOREIGN KEY (bot_id,preview_id) REFERENCES profile_sandbox_tests(bot_id,id),
    ADD CHECK (
        (kind='chat' AND conversation_id IS NOT NULL AND task_run_id IS NULL AND preview_id IS NULL)
        OR (kind='task' AND project_id IS NOT NULL AND task_run_id IS NOT NULL AND conversation_id IS NULL AND preview_id IS NULL)
        OR (kind='preview' AND preview_id IS NOT NULL AND conversation_id IS NULL AND task_run_id IS NULL)
    );
CREATE TRIGGER immutable_agent_preview_scope BEFORE UPDATE OF preview_id
    ON agent_sessions FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE FUNCTION pao_profile_shape(profile jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT jsonb_typeof(profile) = 'object'
       AND profile ?& ARRAY['role_card','behavior_norms','organization_context','memory_policy','organization_permissions']
       AND profile - ARRAY['role_card','behavior_norms','organization_context','memory_policy','organization_permissions'] = '{}'::jsonb
       AND jsonb_typeof(profile->'role_card') = 'object'
       AND jsonb_typeof(profile->'behavior_norms') = 'object'
       AND jsonb_typeof(profile->'organization_context') = 'object'
       AND jsonb_typeof(profile->'memory_policy') = 'object'
       AND jsonb_typeof(profile->'organization_permissions') = 'object'
$$;
