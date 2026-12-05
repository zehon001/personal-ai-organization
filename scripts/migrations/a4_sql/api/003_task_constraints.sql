CREATE TABLE task_requirements(
 task_id uuid PRIMARY KEY REFERENCES tasks, input_question text, input_answer text, answered_at timestamptz,
 approval_id uuid REFERENCES change_proposals, approval_digest text, CHECK(approval_id IS NOT NULL OR input_question IS NOT NULL),
 CHECK((approval_id IS NULL)=(approval_digest IS NULL)), CHECK((input_answer IS NULL)=(answered_at IS NULL))
);
CREATE TABLE message_attachments(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), message_id uuid NOT NULL REFERENCES messages, name text NOT NULL,
 mime_type text NOT NULL CHECK(mime_type IN ('text/plain','text/markdown')), content text NOT NULL,
 byte_size integer NOT NULL CHECK(byte_size BETWEEN 1 AND 65536), checksum text NOT NULL, scanned_at timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER attachment_immutable BEFORE UPDATE OR DELETE ON message_attachments FOR EACH ROW EXECUTE FUNCTION pao_immutable();
