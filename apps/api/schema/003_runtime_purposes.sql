ALTER TABLE bot_agent_runtime_preferences
    ADD COLUMN purpose text NOT NULL DEFAULT 'chat' CHECK (purpose IN ('chat', 'task')),
    DROP CONSTRAINT bot_agent_runtime_preferences_pkey,
    ADD PRIMARY KEY (owner_id, bot_id, purpose);

WITH purposes(purpose) AS (VALUES ('chat'), ('task')),
binding_purposes AS (
    SELECT b.owner_id, b.bot_id, b.id, u.purpose,
           CASE
               WHEN NOT b.enabled THEN 'binding_disabled'
               WHEN v.id IS NULL THEN 'version_missing'
               WHEN i.id IS NULL THEN 'instance_missing'
               WHEN NOT i.enabled THEN 'instance_disabled'
               WHEN v.native_configuration IS NULL THEN 'configuration_missing'
               WHEN (u.purpose = ANY(v.purposes)) IS NOT TRUE THEN 'purpose_mismatch'
           END AS issue
    FROM agent_runtime_bindings b
    CROSS JOIN purposes u
    LEFT JOIN agent_runtime_binding_versions v
        ON (v.owner_id, v.bot_id, v.binding_id, v.id) = (b.owner_id, b.bot_id, b.id, b.active_version_id)
    LEFT JOIN runtime_instances i
        ON (i.owner_id, i.id) = (b.owner_id, b.runtime_instance_id)
), reviewed AS (
    SELECT p.owner_id, p.bot_id, u.purpose, p.default_binding_id, p.backup_binding_id,
           p.revision, p.updated_at,
           CASE WHEN p.default_binding_id IS NOT NULL
               THEN CASE WHEN d.id IS NULL THEN 'binding_missing' ELSE d.issue END
           END AS default_issue,
           CASE WHEN p.backup_binding_id IS NOT NULL
               THEN CASE WHEN b.id IS NULL THEN 'binding_missing' ELSE b.issue END
           END AS backup_issue
    FROM bot_agent_runtime_preferences p
    CROSS JOIN purposes u
    LEFT JOIN binding_purposes d
        ON (d.owner_id, d.bot_id, d.id, d.purpose) = (p.owner_id, p.bot_id, p.default_binding_id, u.purpose)
    LEFT JOIN binding_purposes b
        ON (b.owner_id, b.bot_id, b.id, b.purpose) = (p.owner_id, p.bot_id, p.backup_binding_id, u.purpose)
), migrated AS (
    SELECT reviewed.*,
           CASE WHEN default_issue IS NULL THEN default_binding_id END AS next_default_id,
           CASE WHEN default_binding_id IS NOT NULL AND default_issue IS NULL AND backup_issue IS NULL
               THEN backup_binding_id
           END AS next_backup_id
    FROM reviewed
), archived AS (
    INSERT INTO configuration_migration_archive (record_type, source_key, original)
    SELECT 'runtime_preferences_review', concat_ws('/', owner_id, bot_id, purpose),
           jsonb_build_object(
               'status', 'pending', 'owner_id', owner_id, 'bot_id', bot_id, 'purpose', purpose,
               'default_binding_id', default_binding_id, 'backup_binding_id', backup_binding_id,
               'revision', revision, 'updated_at', updated_at,
               'issues', jsonb_strip_nulls(jsonb_build_object(
                   'default', default_issue,
                   'backup', CASE WHEN backup_binding_id IS NOT NULL AND next_default_id IS NULL
                       THEN COALESCE(backup_issue, 'default_unavailable')
                       ELSE backup_issue
                   END
               ))
           )
    FROM migrated
    WHERE (default_binding_id, backup_binding_id) IS DISTINCT FROM (next_default_id, next_backup_id)
), chat_preferences AS (
    UPDATE bot_agent_runtime_preferences p
    SET default_binding_id = m.next_default_id, backup_binding_id = m.next_backup_id
    FROM migrated m
    WHERE (p.owner_id, p.bot_id, p.purpose) = (m.owner_id, m.bot_id, m.purpose)
      AND m.purpose = 'chat'
      AND (p.default_binding_id, p.backup_binding_id) IS DISTINCT FROM (m.next_default_id, m.next_backup_id)
)
INSERT INTO bot_agent_runtime_preferences
    (owner_id, bot_id, purpose, default_binding_id, backup_binding_id, revision, updated_at)
SELECT owner_id, bot_id, purpose, next_default_id, next_backup_id, revision, updated_at
FROM migrated
WHERE purpose = 'task';

ALTER TABLE bot_agent_runtime_preferences ALTER COLUMN purpose DROP DEFAULT;
