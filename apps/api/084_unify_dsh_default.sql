UPDATE dsh_agent_settings
SET enabled=true,provider=NULL,model=NULL,reasoning=NULL;

-- Keep retired registry rows for existing sandbox and message snapshots.
UPDATE provider_connections SET enabled=false WHERE enabled;
UPDATE model_profiles SET enabled=false WHERE enabled;
UPDATE chat_runtime_profiles SET enabled=false
WHERE enabled AND id NOT IN ('dsh-agent-v1','builtin-service-v1');

-- An existing native session belongs to the host that created it.
UPDATE conversations SET status='archived' WHERE status='open';

-- Published profiles are immutable, so append only changed current versions.
-- Seed schema v1 is projected to the default by profile_schema.from_legacy.
SELECT pg_advisory_xact_lock(71304);
WITH sources AS (
    SELECT b.id AS bot_id,'published' AS kind,p.id AS base_id,p.profile,p.legacy_profile,p.created_by
    FROM bots b JOIN bot_profile_versions p ON p.id=b.current_profile_version_id
    WHERE p.profile_schema_version=2 AND b.lifecycle NOT IN ('archived','retired')
    UNION ALL
    SELECT d.bot_id,'draft',d.base_published_version_id,d.profile,NULL,NULL
    FROM profile_drafts d JOIN bots b ON b.id=d.bot_id
    WHERE b.lifecycle NOT IN ('archived','retired')
), normalized AS (
    SELECT sources.*,profile || jsonb_build_object(
        'model',coalesce(profile->'model','{}'::jsonb) ||
            '{"provider_connection_id":"dsh-agent","model_profile_id":"dsh-default","fallback_model_profile_ids":[],"vision_enabled":false}'::jsonb,
        'runtime',coalesce(profile->'runtime','{}'::jsonb) || CASE
            WHEN profile#>>'{runtime,response_mode}'='deterministic_service'
                THEN '{"runtime_adapter_id":"builtin.service","runtime_profile_id":"builtin-service-v1"}'::jsonb
            ELSE '{"runtime_adapter_id":"dsh","runtime_profile_id":"dsh-agent-v1"}'::jsonb END,
        'context',coalesce(profile->'context','{}'::jsonb) || '{"include_images":false}'::jsonb
    ) AS changed
    FROM sources
), inserted AS (
    INSERT INTO bot_profile_versions(bot_id,version_number,profile_schema_version,profile,
                                     legacy_profile,change_reason,created_by)
    SELECT n.bot_id,
        (SELECT max(version_number)+1 FROM bot_profile_versions WHERE bot_id=n.bot_id),
        2,n.changed,n.legacy_profile,'统一使用 DSH 默认模型',n.created_by
    FROM normalized n
    WHERE n.kind='published' AND n.profile IS DISTINCT FROM n.changed
    RETURNING id,bot_id,created_by
), published AS (
    UPDATE bots b SET current_profile_version_id=i.id,updated_at=now()
    FROM inserted i,normalized n
    WHERE i.bot_id=b.id AND n.kind='published' AND n.bot_id=b.id
    RETURNING b.id AS bot_id,i.id AS version_id,i.created_by,n.base_id
), updated_drafts AS (
    UPDATE profile_drafts d
    SET profile=n.changed,base_published_version_id=coalesce(p.version_id,d.base_published_version_id),
        revision=d.revision+1,updated_at=now()
    FROM normalized n
    LEFT JOIN published p ON p.bot_id=n.bot_id AND p.base_id=n.base_id
    WHERE d.bot_id=n.bot_id AND n.kind='draft'
        AND (n.changed IS DISTINCT FROM d.profile OR p.version_id IS NOT NULL)
    RETURNING d.bot_id
)
INSERT INTO event_outbox(event_type,aggregate_type,aggregate_id,actor,scope,correlation_id,payload)
SELECT 'bot.profile.updated','bot',bot_id,'owner',jsonb_build_object('owner_id',created_by),
    bot_id,jsonb_build_object('profile_version_id',version_id,'restored_from_id',NULL)
FROM published;
