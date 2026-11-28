CREATE TABLE owners (id uuid PRIMARY KEY, display_name text NOT NULL);
CREATE TABLE projects (id text PRIMARY KEY, title text NOT NULL);
CREATE TABLE owner_projects (owner_id uuid REFERENCES owners, project_id text REFERENCES projects, PRIMARY KEY(owner_id, project_id));
CREATE TABLE bots (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), slug text UNIQUE NOT NULL,
    display_name text NOT NULL, description text NOT NULL, current_profile_version_id uuid,
    lifecycle text NOT NULL CHECK(lifecycle IN ('draft','configured','active','paused','retired','archived')),
    created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE bot_profile_versions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), bot_id uuid NOT NULL REFERENCES bots,
    version_number integer NOT NULL CHECK(version_number > 0), profile jsonb NOT NULL,
    change_reason text NOT NULL, created_by uuid NOT NULL REFERENCES owners, created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (bot_id,version_number), UNIQUE (bot_id,id)
);
ALTER TABLE bots ADD FOREIGN KEY(id,current_profile_version_id) REFERENCES bot_profile_versions(bot_id,id);
CREATE TABLE bot_memberships (bot_id uuid REFERENCES bots, project_id text REFERENCES projects, PRIMARY KEY(bot_id,project_id));
CREATE TABLE conversations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), bot_id uuid NOT NULL REFERENCES bots, owner_id uuid NOT NULL REFERENCES owners,
    project_id text NOT NULL REFERENCES projects, title text NOT NULL, status text NOT NULL DEFAULT 'open',
    created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE messages (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), conversation_id uuid NOT NULL REFERENCES conversations, sequence bigint NOT NULL,
    sender_type text NOT NULL CHECK(sender_type IN ('owner','bot','system')), sender_id uuid NOT NULL,
    message_type text NOT NULL, content jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(conversation_id,sequence)
);
CREATE TABLE requests (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), owner_id uuid NOT NULL REFERENCES owners, project_id text NOT NULL REFERENCES projects,
    title text NOT NULL, objective text NOT NULL, status text NOT NULL DEFAULT 'submitted' CHECK(status IN ('draft','submitted','active','waiting_owner','completed','cancelled')),
    priority integer NOT NULL DEFAULT 0, source_conversation_id uuid REFERENCES conversations, source_message_id uuid REFERENCES messages,
    created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(), UNIQUE(id,project_id)
);
CREATE TABLE tasks (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), request_id uuid NOT NULL, assignee_bot_id uuid NOT NULL REFERENCES bots,
    project_id text NOT NULL REFERENCES projects, title text NOT NULL, objective text NOT NULL,
    status text NOT NULL CHECK(status IN ('draft','queued','assigned','running','waiting_for_input','waiting_approval','blocked','retrying','unknown_outcome','completed','failed','cancelled')),
    risk_level text NOT NULL CHECK(risk_level IN ('R0','R1','R2','R3')), priority integer NOT NULL DEFAULT 0,
    acceptance_criteria jsonb NOT NULL, attempt integer NOT NULL DEFAULT 0, retryable boolean NOT NULL DEFAULT false,
    error_message text, available_at timestamptz NOT NULL DEFAULT now(), idempotency_key text NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY(request_id,project_id) REFERENCES requests(id,project_id)
);
CREATE INDEX task_queue ON tasks(status,priority DESC,created_at);
CREATE INDEX task_assignee ON tasks(assignee_bot_id,status);
CREATE TABLE task_dependencies (
    task_id uuid REFERENCES tasks, prerequisite_id uuid REFERENCES tasks, CHECK(task_id <> prerequisite_id),
    PRIMARY KEY(task_id,prerequisite_id)
);
CREATE TABLE task_runs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), task_id uuid NOT NULL REFERENCES tasks, attempt integer NOT NULL,
    runtime_adapter text NOT NULL, runtime_session_ref text NOT NULL, profile_version_id uuid NOT NULL REFERENCES bot_profile_versions,
    input_snapshot jsonb NOT NULL, status text NOT NULL, output_summary text, cost_metadata jsonb NOT NULL DEFAULT '{}',
    created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(), UNIQUE(task_id,attempt)
);
CREATE TABLE artifacts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), task_id uuid NOT NULL REFERENCES tasks, run_id uuid NOT NULL REFERENCES task_runs,
    name text NOT NULL, mime_type text NOT NULL, content text NOT NULL, checksum text NOT NULL, artifact_type text NOT NULL,
    project_id text NOT NULL REFERENCES projects, scope text NOT NULL DEFAULT 'project', created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(run_id,name)
);
CREATE TABLE event_outbox (
    cursor bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, event_id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    event_type text NOT NULL, schema_version integer NOT NULL DEFAULT 1, aggregate_type text NOT NULL, aggregate_id uuid NOT NULL,
    occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(), actor text NOT NULL, project_id text REFERENCES projects,
    scope jsonb NOT NULL, correlation_id uuid NOT NULL, payload jsonb NOT NULL, delivered_at timestamptz,
    attempts smallint NOT NULL DEFAULT 0, available_at timestamptz NOT NULL DEFAULT now(), dead_letter boolean NOT NULL DEFAULT false
);
CREATE INDEX aggregate_events ON event_outbox(aggregate_type,aggregate_id,cursor);
CREATE INDEX pending_delivery ON event_outbox(available_at,cursor) WHERE delivered_at IS NULL AND NOT dead_letter;
CREATE TABLE activities (
    event_id uuid PRIMARY KEY REFERENCES event_outbox(event_id), occurred_at timestamptz NOT NULL, cursor bigint NOT NULL UNIQUE
);
CREATE TABLE command_receipts (
    key text PRIMARY KEY, signature text NOT NULL, response jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE FUNCTION pao_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'immutable history'; END;
$$;
CREATE TRIGGER profile_immutable BEFORE UPDATE OR DELETE ON bot_profile_versions FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TRIGGER activity_immutable BEFORE UPDATE OR DELETE ON activities FOR EACH ROW EXECUTE FUNCTION pao_immutable();
