CREATE TABLE bot_runtime_bindings (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), bot_id uuid NOT NULL REFERENCES bots,
 version_number integer NOT NULL, workspace_binding_id uuid NOT NULL REFERENCES bot_workspace_bindings,
 runtime_adapter text NOT NULL, selection jsonb NOT NULL, permission_snapshot jsonb NOT NULL,
 enabled boolean NOT NULL DEFAULT true, created_by uuid NOT NULL REFERENCES owners,
 change_reason text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(bot_id,version_number)
);
CREATE UNIQUE INDEX active_bot_runtime ON bot_runtime_bindings(bot_id) WHERE enabled;
CREATE TABLE agent_sessions (
 id uuid PRIMARY KEY, owner_id uuid NOT NULL REFERENCES owners, bot_id uuid NOT NULL REFERENCES bots,
 project_id text NOT NULL REFERENCES projects, kind text NOT NULL CHECK(kind IN ('chat','task')), scope_key text NOT NULL,
 conversation_id uuid REFERENCES conversations, task_run_id uuid UNIQUE REFERENCES task_runs,
 CHECK((kind='chat' AND conversation_id IS NOT NULL AND task_run_id IS NULL) OR
       (kind='task' AND task_run_id IS NOT NULL AND conversation_id IS NULL)),
 runtime_adapter text NOT NULL, runtime_session_ref text NOT NULL UNIQUE, native_workspace_id text,
 workspace_binding_id uuid NOT NULL REFERENCES bot_workspace_bindings, working_directory text NOT NULL,
 profile_version_id uuid NOT NULL, FOREIGN KEY(bot_id,profile_version_id) REFERENCES bot_profile_versions(bot_id,id),
 runtime_binding_version_id uuid NOT NULL REFERENCES bot_runtime_bindings, model_profile_id text NOT NULL,
 permission_snapshot jsonb NOT NULL, context_snapshot_id uuid NOT NULL DEFAULT gen_random_uuid(),
 context_snapshot jsonb NOT NULL, runtime_config jsonb NOT NULL, status text NOT NULL,
 lease_id uuid, lease_expires_at timestamptz, last_sequence bigint NOT NULL DEFAULT 0,
 resume_supported boolean NOT NULL DEFAULT true, last_resume_verified_at timestamptz,
 created_at timestamptz NOT NULL DEFAULT now(), last_activity_at timestamptz NOT NULL DEFAULT now(),
 closed_at timestamptz, failure_code text, failure_summary text
);
CREATE UNIQUE INDEX open_chat_scope ON agent_sessions(conversation_id,bot_id,scope_key) WHERE closed_at IS NULL AND kind='chat';
CREATE INDEX sessions_by_bot ON agent_sessions(bot_id,project_id,last_activity_at DESC);
CREATE TABLE agent_invocations (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), agent_session_id uuid NOT NULL REFERENCES agent_sessions,
 chat_invocation_id uuid REFERENCES chat_invocations, user_message_id uuid REFERENCES messages, assistant_message_id uuid REFERENCES messages,
 idempotency_key text NOT NULL UNIQUE, attempt integer NOT NULL, input_digest text NOT NULL,
 runtime_command_version text NOT NULL DEFAULT 'dsh-desktop-pao/1', status text NOT NULL DEFAULT 'queued',
 started_at timestamptz, dispatched_at timestamptz, ended_at timestamptz, failure_code text,
 usage_json jsonb NOT NULL DEFAULT '{}', last_event_sequence bigint NOT NULL DEFAULT 0,
 outcome_certainty text NOT NULL DEFAULT 'pending' CHECK(outcome_certainty IN ('pending','confirmed','failed','unknown')),
 UNIQUE(chat_invocation_id,attempt)
);
ALTER TABLE chat_invocations ADD COLUMN agent_invocation_id uuid REFERENCES agent_invocations;
CREATE TABLE agent_runtime_events (
 agent_session_id uuid NOT NULL REFERENCES agent_sessions, sequence bigint NOT NULL,
 invocation_id uuid REFERENCES agent_invocations, event_type text NOT NULL, summary jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(agent_session_id,sequence)
);
ALTER TABLE conversations ADD COLUMN agent_state text;
