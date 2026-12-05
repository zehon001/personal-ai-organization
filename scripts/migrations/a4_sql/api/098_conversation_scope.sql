ALTER TABLE conversations ALTER COLUMN project_id DROP NOT NULL;
ALTER TABLE conversations
    ADD COLUMN scope text GENERATED ALWAYS AS (
        CASE WHEN project_id IS NULL THEN 'organization' ELSE 'project' END
    ) STORED NOT NULL,
    ADD COLUMN is_default boolean NOT NULL DEFAULT false,
    ADD CHECK (NOT is_default OR project_id IS NULL);
CREATE UNIQUE INDEX bot_default_conversation ON conversations(owner_id,bot_id) WHERE is_default;

ALTER TABLE agent_sessions ALTER COLUMN project_id DROP NOT NULL;
ALTER TABLE agent_sessions ADD CHECK (kind='chat' OR project_id IS NOT NULL);
