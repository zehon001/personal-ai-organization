ALTER TABLE runtime_instances
    ADD COLUMN dsh_profile_id text CHECK (
        dsh_profile_id IS NULL OR (agent_type_id = 'dsh.desktop' AND dsh_profile_id ~ '^[0-9a-f]{32}$')
    ),
    ADD COLUMN removed_at timestamp with time zone CHECK (removed_at IS NULL OR NOT enabled);

CREATE UNIQUE INDEX runtime_instances_dsh_profile
    ON runtime_instances(owner_id, dsh_profile_id)
    WHERE dsh_profile_id IS NOT NULL AND removed_at IS NULL;
