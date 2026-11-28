CREATE TABLE investigation_log_evidence(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), finding_id uuid NOT NULL REFERENCES pilot_findings,
 input_digest text NOT NULL, skill_version text NOT NULL, timeline jsonb NOT NULL,
 ignored_lines integer NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(finding_id,input_digest)
);
CREATE TRIGGER log_evidence_history BEFORE UPDATE OR DELETE ON investigation_log_evidence FOR EACH ROW EXECUTE FUNCTION pao_immutable();
