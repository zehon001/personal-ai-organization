ALTER TABLE bot_agent_runtime_preferences
    ADD COLUMN purpose text NOT NULL DEFAULT 'chat' CHECK (purpose IN ('chat', 'task')),
    DROP CONSTRAINT bot_agent_runtime_preferences_pkey,
    ADD PRIMARY KEY (owner_id, bot_id, purpose);

-- Keep the old selections and revisions for both purposes. Existing scope checks still apply.
INSERT INTO bot_agent_runtime_preferences
    (owner_id, bot_id, purpose, default_binding_id, backup_binding_id, revision, updated_at)
SELECT owner_id, bot_id, 'task', default_binding_id, backup_binding_id, revision, updated_at
FROM bot_agent_runtime_preferences;

ALTER TABLE bot_agent_runtime_preferences ALTER COLUMN purpose DROP DEFAULT;
