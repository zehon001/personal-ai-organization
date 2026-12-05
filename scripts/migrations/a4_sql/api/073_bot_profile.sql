ALTER TABLE bots ADD COLUMN legacy_chat_projects text[] NOT NULL DEFAULT '{}';
UPDATE bots b SET legacy_chat_projects=ARRAY(
    SELECT project_id FROM current_bot_memberships WHERE bot_id=b.id ORDER BY project_id
);
ALTER TABLE bot_profile_versions
    ADD COLUMN profile_schema_version integer NOT NULL DEFAULT 1 CHECK(profile_schema_version IN (1,2)),
    ADD COLUMN legacy_profile jsonb,
    ADD CHECK(profile_schema_version=1 OR profile->>'schema_version' IS NOT DISTINCT FROM '2');
