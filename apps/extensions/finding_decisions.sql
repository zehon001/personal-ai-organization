CREATE TABLE finding_decisions (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), finding_id uuid NOT NULL REFERENCES pilot_findings,
 project_id text NOT NULL REFERENCES projects, decider uuid NOT NULL REFERENCES owners,
 decision text NOT NULL CHECK(decision IN('no_change','monitor','need_more_evidence','propose_change','unknown')),
 reason text NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX finding_decision_history ON finding_decisions(finding_id,created_at);
CREATE TRIGGER finding_decision_immutable BEFORE UPDATE OR DELETE ON finding_decisions FOR EACH ROW EXECUTE FUNCTION pao_immutable();
