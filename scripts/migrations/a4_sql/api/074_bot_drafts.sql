CREATE TABLE profile_drafts (
    bot_id uuid PRIMARY KEY REFERENCES bots,
    base_published_version_id uuid,
    profile jsonb NOT NULL CHECK(profile->>'schema_version' IS NOT DISTINCT FROM '2'),
    revision integer NOT NULL DEFAULT 1 CHECK(revision>0),
    dirty boolean NOT NULL DEFAULT true,
    updated_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY(bot_id,base_published_version_id) REFERENCES bot_profile_versions(bot_id,id)
);
