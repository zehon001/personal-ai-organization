CREATE TABLE agent_session_archives (
 agent_session_id uuid PRIMARY KEY REFERENCES agent_sessions,
 requested_at timestamptz NOT NULL DEFAULT now(), acknowledged_at timestamptz,
 attempts integer NOT NULL DEFAULT 0, next_attempt_at timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER immutable_agent_events BEFORE UPDATE OR DELETE ON agent_runtime_events
 FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TRIGGER immutable_runtime_binding BEFORE UPDATE OF bot_id,version_number,workspace_binding_id,
 runtime_adapter,selection,permission_snapshot,created_by,change_reason,created_at ON bot_runtime_bindings
 FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TRIGGER immutable_agent_snapshot BEFORE UPDATE OF owner_id,bot_id,project_id,kind,scope_key,conversation_id,
 task_run_id,runtime_adapter,runtime_session_ref,workspace_binding_id,working_directory,profile_version_id,
 runtime_binding_version_id,model_profile_id,permission_snapshot,context_snapshot_id,context_snapshot ON agent_sessions
 FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TRIGGER immutable_invocation_input BEFORE UPDATE OF agent_session_id,chat_invocation_id,user_message_id,
 assistant_message_id,idempotency_key,attempt,input_digest,runtime_command_version ON agent_invocations
 FOR EACH ROW EXECUTE FUNCTION pao_immutable();
