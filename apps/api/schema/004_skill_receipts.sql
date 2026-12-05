ALTER TABLE asset_invocations
    ALTER COLUMN task_id DROP NOT NULL,
    ADD COLUMN message_id uuid UNIQUE REFERENCES messages(id),
    ADD COLUMN output jsonb CHECK (output IS NULL OR jsonb_typeof(output) = 'object'),
    ADD CONSTRAINT asset_invocations_context_check CHECK (num_nonnulls(task_id, message_id) = 1);

CREATE INDEX asset_invocations_adoption_time ON asset_invocations (adoption_id, created_at DESC);
