CREATE TABLE workspace_file_operations (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), owner_id uuid NOT NULL, bot_id uuid NOT NULL,
 project_id text, binding_id uuid, generation bigint, session_id uuid, invocation_id uuid,
 task_run_id uuid, conversation_id uuid, actor text NOT NULL, operation text NOT NULL,
 logical_path text NOT NULL, byte_count bigint, sha256 text, policy_decision text NOT NULL,
 status text NOT NULL, runtime_tool_call_id text, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX workspace_activity ON workspace_file_operations(binding_id,project_id,created_at DESC);
CREATE TRIGGER immutable_file_operations BEFORE UPDATE OR DELETE ON workspace_file_operations
 FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TABLE workspace_file_stages (
 id uuid PRIMARY KEY, binding_id uuid NOT NULL REFERENCES bot_workspace_bindings, generation bigint NOT NULL,
 project_id text NOT NULL REFERENCES projects, session_id uuid REFERENCES agent_sessions, invocation_id uuid REFERENCES agent_invocations,
 actor text NOT NULL, operation text NOT NULL, logical_path text NOT NULL, mime text NOT NULL, payload bytea,
 sha256 text NOT NULL, byte_count bigint NOT NULL, expected_sha256 text, state text NOT NULL DEFAULT 'staged',
 receipt_id uuid REFERENCES workspace_file_operations, version integer, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE workspace_file_capabilities (
 digest text PRIMARY KEY, owner_id uuid NOT NULL REFERENCES owners, bot_id uuid NOT NULL REFERENCES bots,
 project_id text NOT NULL REFERENCES projects,binding_id uuid NOT NULL REFERENCES bot_workspace_bindings,
 generation bigint NOT NULL,session_id uuid NOT NULL REFERENCES agent_sessions,invocation_id uuid NOT NULL REFERENCES agent_invocations,
 task_run_id uuid,conversation_id uuid,roots text[] NOT NULL,operations text[] NOT NULL,
 expires_at timestamptz NOT NULL,revoked_at timestamptz
);
CREATE TABLE workspace_trash (
 id uuid PRIMARY KEY, binding_id uuid NOT NULL REFERENCES bot_workspace_bindings, generation bigint NOT NULL,
 project_id text NOT NULL REFERENCES projects, session_id uuid REFERENCES agent_sessions, logical_path text NOT NULL,
 sha256 text NOT NULL, restored_at timestamptz, created_at timestamptz NOT NULL DEFAULT now()
);
