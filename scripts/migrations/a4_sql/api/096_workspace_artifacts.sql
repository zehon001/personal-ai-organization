ALTER TABLE artifacts ALTER COLUMN task_id DROP NOT NULL, ALTER COLUMN run_id DROP NOT NULL,
 ADD CHECK ((task_id IS NOT NULL AND run_id IS NOT NULL) OR (task_id IS NULL AND run_id IS NULL AND artifact_type='workspace_file'));
ALTER TABLE artifacts DROP CONSTRAINT artifacts_run_id_name_key;
CREATE UNIQUE INDEX unique_run_deliverable ON artifacts(run_id,name) WHERE artifact_type!='workspace_file';
ALTER TABLE workspace_file_stages ADD COLUMN task_run_id uuid REFERENCES task_runs;
CREATE TABLE artifact_sources (
 artifact_id uuid PRIMARY KEY REFERENCES artifacts, owner_id uuid NOT NULL REFERENCES owners,
 bot_id uuid NOT NULL REFERENCES bots, project_id text NOT NULL REFERENCES projects,
 binding_id uuid NOT NULL REFERENCES bot_workspace_bindings, generation bigint NOT NULL,
 root_snapshot text NOT NULL,logical_path text NOT NULL,operation_id uuid NOT NULL UNIQUE REFERENCES workspace_file_operations,
 session_id uuid REFERENCES agent_sessions,invocation_id uuid REFERENCES agent_invocations,task_run_id uuid REFERENCES task_runs,
 conversation_id uuid REFERENCES conversations,message_id uuid REFERENCES messages,sha256 text NOT NULL CHECK(length(sha256)=64),
 byte_count bigint NOT NULL, mime text NOT NULL,version integer NOT NULL CHECK(version>0), validation_status text NOT NULL,
 actor text NOT NULL,reason text NOT NULL,supersedes_artifact_id uuid REFERENCES artifacts,created_at timestamptz NOT NULL DEFAULT now(),
 CHECK(session_id IS NOT NULL OR task_run_id IS NOT NULL)
);
CREATE TRIGGER immutable_artifact_sources BEFORE UPDATE OR DELETE ON artifact_sources FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TABLE workspace_artifact_shares (
 artifact_id uuid PRIMARY KEY REFERENCES artifact_sources, owner_id uuid NOT NULL REFERENCES owners,project_id text NOT NULL REFERENCES projects,
 created_at timestamptz NOT NULL DEFAULT now()
);
