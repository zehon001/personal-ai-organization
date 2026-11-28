CREATE TABLE change_proposals (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), finding_id uuid NOT NULL REFERENCES pilot_findings,
 project_id text NOT NULL REFERENCES projects, summary text NOT NULL, reason text NOT NULL,
 validation_plan text NOT NULL, rollback_plan text NOT NULL, risk text NOT NULL CHECK(risk='R2'),
 action text NOT NULL CHECK(action='sandbox.set_label'), target uuid NOT NULL,
 parameters jsonb NOT NULL, digest text NOT NULL, expires_at timestamptz NOT NULL,
 execute_after timestamptz NOT NULL, status text NOT NULL DEFAULT 'pending'
 CHECK(status IN ('pending','deferred','needs_input','approved','rejected','executed','rolled_back')),
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE change_actions (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), proposal_id uuid REFERENCES change_proposals,
 project_id text NOT NULL REFERENCES projects, actor uuid NOT NULL REFERENCES owners, decision text NOT NULL,
 reason text NOT NULL, digest text, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER change_history BEFORE UPDATE OR DELETE ON change_actions FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TABLE sandbox_labels (
 target uuid PRIMARY KEY, label text NOT NULL, proposal_id uuid UNIQUE REFERENCES change_proposals
);
CREATE TABLE change_results (
 proposal_id uuid PRIMARY KEY REFERENCES change_proposals, previous_label text, previous_proposal uuid,
 verified_value text NOT NULL, verified_at timestamptz NOT NULL DEFAULT now()
);
