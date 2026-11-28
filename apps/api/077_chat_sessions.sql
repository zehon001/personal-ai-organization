ALTER TABLE conversations ADD COLUMN profile_version_id uuid;
UPDATE conversations c SET profile_version_id=COALESCE(
    (SELECT j.profile_version_id FROM text_jobs j JOIN messages m ON m.id=j.message_id
     JOIN bot_profile_versions p ON p.id=j.profile_version_id
     WHERE m.conversation_id=c.id AND p.bot_id=c.bot_id ORDER BY m.sequence LIMIT 1),
    (SELECT b.current_profile_version_id FROM bots b WHERE b.id=c.bot_id)
);
ALTER TABLE conversations ADD FOREIGN KEY(bot_id,profile_version_id) REFERENCES bot_profile_versions(bot_id,id);
ALTER TABLE messages ADD UNIQUE(conversation_id,id);
ALTER TABLE messages ADD COLUMN client_message_id uuid;
ALTER TABLE messages ADD COLUMN delivery_status text NOT NULL DEFAULT 'completed'
 CHECK(delivery_status IN ('sent','queued','running','completed','failed','cancelled'));
CREATE UNIQUE INDEX chat_client_messages ON messages(conversation_id,client_message_id) WHERE client_message_id IS NOT NULL;
