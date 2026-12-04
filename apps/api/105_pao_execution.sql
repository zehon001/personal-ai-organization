DROP TRIGGER immutable_agent_snapshot ON agent_sessions;
DROP TRIGGER immutable_invocation_input ON agent_invocations;
ALTER TABLE agent_sessions
    DROP CONSTRAINT agent_sessions_runtime_binding_version_id_fkey;
ALTER TABLE agent_sessions RENAME COLUMN runtime_session_ref TO native_session_id;
ALTER TABLE agent_sessions
    ALTER COLUMN native_session_id DROP NOT NULL,
    ALTER COLUMN working_directory DROP NOT NULL,
    ALTER COLUMN workspace_binding_id DROP NOT NULL,
    ALTER COLUMN runtime_binding_version_id DROP NOT NULL,
    ALTER COLUMN runtime_adapter DROP NOT NULL,
    ALTER COLUMN model_profile_id DROP NOT NULL,
    ALTER COLUMN permission_snapshot DROP NOT NULL,
    ALTER COLUMN runtime_config DROP NOT NULL,
    ADD COLUMN runtime_instance_id uuid,
    ADD COLUMN selection jsonb,
    ADD COLUMN generation integer NOT NULL DEFAULT 1 CHECK (generation > 0),
    ADD COLUMN context_start_sequence bigint NOT NULL DEFAULT 0,
    ADD COLUMN title text NOT NULL DEFAULT 'Agent 会话',
    ADD COLUMN instructions_sha256 text,
    ADD COLUMN workspace_generation bigint;
ALTER TABLE agent_invocations
    ADD COLUMN created_at timestamptz NOT NULL DEFAULT now(),
    ADD COLUMN request jsonb,
    ADD COLUMN runtime_input jsonb,
    ADD COLUMN result jsonb,
    ADD COLUMN error jsonb,
    ADD COLUMN claim_token uuid,
    ADD COLUMN cancel_requested_at timestamptz,
    ADD COLUMN inputs_released_at timestamptz;

-- Product run records can refer to the PAO Invocation through its Session.
ALTER TABLE task_runs ALTER COLUMN runtime_session_ref DROP NOT NULL;
