CREATE TABLE dsh_agent_settings (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    enabled boolean NOT NULL DEFAULT true,
    provider text,
    model text,
    reasoning text,
    CHECK ((provider IS NULL) = (model IS NULL))
);
INSERT INTO dsh_agent_settings DEFAULT VALUES;

ALTER TABLE conversations ADD COLUMN dsh_workspace_id text,
    ADD COLUMN dsh_session_id text UNIQUE,
    ADD COLUMN dsh_selection jsonb,
    ADD CHECK ((dsh_session_id IS NULL AND dsh_workspace_id IS NULL AND dsh_selection IS NULL)
        OR (dsh_session_id IS NOT NULL AND dsh_workspace_id IS NOT NULL AND dsh_selection IS NOT NULL));

CREATE TABLE plugin_sources (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    url text UNIQUE NOT NULL,
    title text NOT NULL,
    entries jsonb NOT NULL,
    checked_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE managed_dsh_plugins (
    name text PRIMARY KEY,
    source_url text NOT NULL,
    version text NOT NULL,
    installed_at timestamptz NOT NULL DEFAULT now()
);
