CREATE TABLE evaluation_cases(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), domain text NOT NULL CHECK(domain IN ('engineering','documents')),
 project_id text NOT NULL REFERENCES projects, bot_id uuid NOT NULL REFERENCES bots,
 suite text NOT NULL CHECK(suite IN ('sdk_qa','document_excerpt','skill_regression')),
 name text NOT NULL, input jsonb NOT NULL, expected jsonb NOT NULL, source_ref text NOT NULL, created_by uuid NOT NULL REFERENCES owners,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER case_immutable BEFORE UPDATE OR DELETE ON evaluation_cases FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TABLE evaluation_runs(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), project_id text NOT NULL REFERENCES projects, bot_id uuid NOT NULL REFERENCES bots,
 profile_version_id uuid NOT NULL REFERENCES bot_profile_versions, suite text NOT NULL, skill_version_id uuid REFERENCES asset_versions,
 signature text NOT NULL, sample_count integer NOT NULL, pass_count integer NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE evaluation_results(
 run_id uuid REFERENCES evaluation_runs, case_id uuid REFERENCES evaluation_cases, passed boolean NOT NULL,
 actual jsonb NOT NULL, duration_ms integer NOT NULL, evidence_match boolean NOT NULL, PRIMARY KEY(run_id,case_id)
);
CREATE TRIGGER eval_results_immutable BEFORE UPDATE OR DELETE ON evaluation_results FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TRIGGER eval_history_immutable BEFORE UPDATE OR DELETE ON evaluation_runs FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TABLE reflections(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), project_id text NOT NULL REFERENCES projects, bot_id uuid NOT NULL REFERENCES bots,
 task_id uuid REFERENCES tasks, run_id uuid REFERENCES evaluation_runs, trigger_key text UNIQUE NOT NULL, stage text NOT NULL DEFAULT 'candidate' CHECK(stage='candidate'),
 summary text NOT NULL, expected_actual text NOT NULL, limits text NOT NULL, evidence_refs jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(), CHECK(num_nonnulls(task_id,run_id)=1)
);
CREATE INDEX eval_scope ON evaluation_runs(project_id,bot_id,suite,created_at DESC);
