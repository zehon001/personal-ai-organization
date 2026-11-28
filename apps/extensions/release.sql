CREATE TABLE sandbox_releases(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), proposal_id uuid NOT NULL REFERENCES change_results(proposal_id),
 project_id text NOT NULL REFERENCES projects, digest text NOT NULL UNIQUE, reason text NOT NULL,
 status text NOT NULL CHECK(status IN ('pending','approved','rejected','recorded')), expires_at timestamptz NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(), decided_by uuid REFERENCES owners, decision_reason text,
 recorded_at timestamptz
);
CREATE UNIQUE INDEX release_open ON sandbox_releases(proposal_id) WHERE status IN ('pending','approved','recorded');
CREATE TABLE sandbox_release_manifests(
 release_id uuid PRIMARY KEY REFERENCES sandbox_releases, manifest jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER manifest_history BEFORE UPDATE OR DELETE ON sandbox_release_manifests FOR EACH ROW EXECUTE FUNCTION pao_immutable();
