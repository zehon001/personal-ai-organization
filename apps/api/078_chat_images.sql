CREATE TABLE image_attachments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id uuid NOT NULL REFERENCES owners,
    project_id text NOT NULL REFERENCES projects,
    conversation_id uuid NOT NULL REFERENCES conversations,
    message_id uuid,
    mime_type text NOT NULL CHECK(mime_type IN ('image/png','image/jpeg','image/webp')),
    byte_size integer NOT NULL CHECK(byte_size>0),
    checksum text NOT NULL CHECK(checksum ~ '^[a-f0-9]{64}$'),
    width integer NOT NULL CHECK(width>0),
    height integer NOT NULL CHECK(height>0),
    bytes bytea NOT NULL CHECK(octet_length(bytes)=byte_size),
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY(conversation_id,message_id) REFERENCES messages(conversation_id,id)
);
CREATE INDEX image_pending ON image_attachments(created_at) WHERE message_id IS NULL;
