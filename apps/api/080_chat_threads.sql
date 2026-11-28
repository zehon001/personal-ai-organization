CREATE TABLE chat_threads (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id uuid NOT NULL REFERENCES conversations,
    root_message_id uuid NOT NULL,
    profile_version_id uuid NOT NULL REFERENCES bot_profile_versions,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(conversation_id,root_message_id),
    UNIQUE(conversation_id,id),
    FOREIGN KEY(conversation_id,root_message_id) REFERENCES messages(conversation_id,id)
);
ALTER TABLE messages ADD COLUMN reply_to_message_id uuid;
ALTER TABLE messages ADD COLUMN thread_id uuid;
ALTER TABLE messages ADD FOREIGN KEY(conversation_id,reply_to_message_id) REFERENCES messages(conversation_id,id);
ALTER TABLE messages ADD FOREIGN KEY(conversation_id,thread_id) REFERENCES chat_threads(conversation_id,id);
CREATE INDEX chat_thread_messages ON messages(thread_id,sequence) WHERE thread_id IS NOT NULL;
