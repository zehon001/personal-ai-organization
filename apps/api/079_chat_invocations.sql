CREATE TABLE chat_invocations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id uuid NOT NULL REFERENCES conversations,
    bot_id uuid NOT NULL REFERENCES bots,
    profile_version_id uuid NOT NULL,
    user_message_id uuid NOT NULL,
    reply_message_id uuid NOT NULL UNIQUE,
    status text NOT NULL CHECK(status IN ('queued','running','completed','failed','cancelled')),
    runtime_snapshot jsonb NOT NULL,
    bot_name text NOT NULL,
    failure_reason text,
    attempt integer NOT NULL DEFAULT 1 CHECK(attempt>0),
    created_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz,
    FOREIGN KEY(bot_id,profile_version_id) REFERENCES bot_profile_versions(bot_id,id),
    FOREIGN KEY(conversation_id,user_message_id) REFERENCES messages(conversation_id,id),
    FOREIGN KEY(conversation_id,reply_message_id) REFERENCES messages(conversation_id,id),
    UNIQUE(user_message_id,bot_id)
);
CREATE TABLE chat_recipient_sessions (
    conversation_id uuid NOT NULL REFERENCES conversations,
    bot_id uuid NOT NULL REFERENCES bots,
    session_id uuid NOT NULL,
    profile_version_id uuid NOT NULL,
    PRIMARY KEY(conversation_id,bot_id,session_id),
    FOREIGN KEY(bot_id,profile_version_id) REFERENCES bot_profile_versions(bot_id,id)
);
ALTER TABLE text_jobs DROP CONSTRAINT text_jobs_user_message_id_key;
ALTER TABLE text_jobs ADD COLUMN invocation_id uuid UNIQUE REFERENCES chat_invocations;
