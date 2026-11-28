CREATE TABLE bot_workspaces (
    bot_id uuid PRIMARY KEY REFERENCES bots(id),
    directory text,
    session_title text NOT NULL DEFAULT '',
    reuse_session boolean NOT NULL DEFAULT true,
    archive_after_run boolean NOT NULL DEFAULT false,
    built_at timestamptz,
    built_directory text,
    generation integer NOT NULL DEFAULT 0
);
