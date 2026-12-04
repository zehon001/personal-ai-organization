ALTER TABLE agent_invocations DROP COLUMN runtime_command_version;
ALTER TABLE agent_runtime_binding_versions ADD UNIQUE (owner_id,bot_id,id);
ALTER TABLE agent_sessions
    DROP CONSTRAINT agent_sessions_runtime_session_ref_key,
    ADD FOREIGN KEY (owner_id, runtime_instance_id) REFERENCES runtime_instances(owner_id,id),
    ADD FOREIGN KEY (owner_id,bot_id,runtime_binding_version_id)
        REFERENCES agent_runtime_binding_versions(owner_id,bot_id,id),
    ADD CHECK ((selection IS NULL AND runtime_binding_version_id IS NULL AND runtime_instance_id IS NULL)
            OR (selection IS NOT NULL AND runtime_binding_version_id IS NOT NULL AND runtime_instance_id IS NOT NULL)),
    ADD CHECK ((lease_id IS NULL) = (lease_expires_at IS NULL)),
    DROP COLUMN model_profile_id,
    DROP COLUMN permission_snapshot,
    DROP COLUMN runtime_config,
    DROP COLUMN runtime_adapter,
    DROP COLUMN resume_supported,
    DROP COLUMN last_resume_verified_at;
CREATE UNIQUE INDEX native_session_mapping ON agent_sessions(runtime_instance_id,native_session_id)
    WHERE native_session_id IS NOT NULL;
CREATE UNIQUE INDEX chat_session_generation ON agent_sessions (conversation_id,bot_id,scope_key,generation)
    WHERE kind='chat';
CREATE INDEX pending_agent_invocations ON agent_invocations(agent_session_id,created_at,id)
    WHERE status IN ('queued','running','unknown_outcome');
CREATE UNIQUE INDEX session_claim_token ON agent_sessions (lease_id) WHERE lease_id IS NOT NULL;
CREATE UNIQUE INDEX invocation_claim_token ON agent_invocations (claim_token) WHERE claim_token IS NOT NULL;

CREATE TRIGGER immutable_agent_scope BEFORE UPDATE OF id,owner_id,bot_id,project_id,kind,scope_key,conversation_id,
    task_run_id,generation,profile_version_id,context_snapshot_id,context_snapshot,context_start_sequence,title
    ON agent_sessions FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE FUNCTION pao_fix_session_binding() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF (OLD.selection IS NOT NULL AND
        (NEW.selection, NEW.runtime_binding_version_id, NEW.runtime_instance_id)
            IS DISTINCT FROM (OLD.selection, OLD.runtime_binding_version_id, OLD.runtime_instance_id))
       OR (OLD.native_session_id IS NOT NULL AND NEW.native_session_id IS DISTINCT FROM OLD.native_session_id)
       OR (OLD.native_workspace_id IS NOT NULL AND NEW.native_workspace_id IS DISTINCT FROM OLD.native_workspace_id)
       OR (OLD.working_directory IS NOT NULL AND
           (NEW.working_directory, NEW.workspace_binding_id, NEW.workspace_generation)
             IS DISTINCT FROM (OLD.working_directory, OLD.workspace_binding_id, OLD.workspace_generation))
       OR (OLD.instructions_sha256 IS NOT NULL AND NEW.instructions_sha256 IS DISTINCT FROM OLD.instructions_sha256)
    THEN RAISE EXCEPTION 'PAO session binding is fixed'; END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER fixed_session_binding BEFORE UPDATE ON agent_sessions
    FOR EACH ROW EXECUTE FUNCTION pao_fix_session_binding();

CREATE TRIGGER immutable_invocation_input BEFORE UPDATE OF agent_session_id,chat_invocation_id,user_message_id,
    assistant_message_id,idempotency_key,attempt,input_digest,request ON agent_invocations
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();

ALTER TABLE agent_runtime_binding_versions DROP COLUMN legacy_runtime_binding_id;
DROP TABLE bot_runtime_bindings;
DROP TABLE chat_recipient_sessions;
ALTER TABLE bot_workspaces DROP COLUMN reuse_session;
ALTER TABLE conversations DROP COLUMN dsh_session_id, DROP COLUMN dsh_workspace_id,
    DROP COLUMN dsh_selection, DROP COLUMN agent_state;

ALTER TABLE tasks DROP CONSTRAINT tasks_execution_mode_check;
UPDATE tasks SET execution_mode='agent_runtime' WHERE execution_mode='dsh_agent';
ALTER TABLE tasks ADD CHECK (execution_mode IN ('demo_receipt','local_readonly','agent_runtime'));
DROP TRIGGER run_snapshot_immutable ON task_runs;
UPDATE task_runs SET runtime_adapter='pao-agent',runtime_session_ref=NULL
    WHERE runtime_adapter='dsh-desktop';

CREATE TRIGGER run_snapshot_immutable BEFORE UPDATE OF task_id,attempt,runtime_adapter,runtime_session_ref,profile_version_id,input_snapshot ON task_runs
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE FUNCTION pao_fix_invocation_input() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF (OLD.runtime_input IS NOT NULL AND NEW.runtime_input IS DISTINCT FROM OLD.runtime_input)
       OR (OLD.dispatched_at IS NOT NULL AND NEW.dispatched_at IS DISTINCT FROM OLD.dispatched_at)
       OR (OLD.result IS NOT NULL AND NEW.result IS DISTINCT FROM OLD.result)
    THEN RAISE EXCEPTION 'PAO invocation evidence is fixed'; END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER fixed_invocation_evidence BEFORE UPDATE ON agent_invocations
    FOR EACH ROW EXECUTE FUNCTION pao_fix_invocation_input();
