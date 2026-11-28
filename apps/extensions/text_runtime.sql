CREATE TABLE text_runtime_health (
 model text PRIMARY KEY, last_seen timestamptz NOT NULL
);
CREATE TABLE text_jobs (
 message_id uuid PRIMARY KEY REFERENCES messages, user_message_id uuid UNIQUE NOT NULL REFERENCES messages,
 profile_version_id uuid NOT NULL REFERENCES bot_profile_versions, model text NOT NULL,
 status text NOT NULL DEFAULT 'queued' CHECK(status IN('queued','generating','completed','failed','cancelled')),
 generated_tokens integer NOT NULL DEFAULT 0, created_at timestamptz NOT NULL DEFAULT now(), completed_at timestamptz
);
CREATE INDEX text_jobs_queue ON text_jobs(created_at) WHERE status='queued';
