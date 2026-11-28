CREATE TRIGGER run_snapshot_immutable BEFORE UPDATE OF task_id,attempt,runtime_adapter,runtime_session_ref,profile_version_id,input_snapshot ON task_runs
 FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TRIGGER artifact_immutable BEFORE UPDATE OR DELETE ON artifacts FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TRIGGER event_payload_immutable BEFORE UPDATE OF cursor,event_id,event_type,schema_version,aggregate_type,aggregate_id,occurred_at,actor,project_id,scope,correlation_id,payload ON event_outbox
 FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TABLE run_evidence (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), task_id uuid NOT NULL REFERENCES tasks,
 artifact_id uuid UNIQUE NOT NULL REFERENCES artifacts, project_id text NOT NULL REFERENCES projects,
 source_type text NOT NULL,source_ref text NOT NULL,source_checksum text,artifact_checksum text NOT NULL,
 verification_status text NOT NULL CHECK(verification_status IN ('verified_local','checksum_mismatch')), observed_at timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER run_evidence_history BEFORE UPDATE OR DELETE ON run_evidence FOR EACH ROW EXECUTE FUNCTION pao_immutable();
INSERT INTO run_evidence(task_id,artifact_id,project_id,source_type,source_ref,artifact_checksum,verification_status)
SELECT a.task_id,a.id,a.project_id,r.runtime_adapter,r.runtime_session_ref,a.checksum,
 CASE WHEN encode(sha256(convert_to(a.content,'UTF8')),'hex')=a.checksum THEN 'verified_local' ELSE 'checksum_mismatch' END
 FROM artifacts a JOIN task_runs r ON r.id=a.run_id;
