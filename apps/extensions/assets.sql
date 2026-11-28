CREATE TABLE private_memories (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), bot_id uuid NOT NULL REFERENCES bots,
    project_id text NOT NULL REFERENCES projects, scope text NOT NULL DEFAULT 'private_bot' CHECK(scope='private_bot'),
    memory_type text NOT NULL CHECK(memory_type IN ('working','episodic','semantic','procedural','relationship')),
    statement text NOT NULL, source_ref text NOT NULL, epistemic_status text NOT NULL
      CHECK(epistemic_status IN ('user_asserted','observed','external','inferred')),
    confidence numeric NOT NULL CHECK(confidence BETWEEN 0 AND 1), valid_until timestamptz,
    status text NOT NULL DEFAULT 'candidate' CHECK(status IN ('candidate','active','expired','superseded','rejected')),
    supersedes_id uuid REFERENCES private_memories, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX memory_recall ON private_memories(bot_id,project_id,status,created_at);
CREATE UNIQUE INDEX one_memory_correction ON private_memories(supersedes_id) WHERE supersedes_id IS NOT NULL;

CREATE TABLE asset_evidence (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), project_id text NOT NULL REFERENCES projects,
    kind text NOT NULL CHECK(kind IN ('case','authoritative_source')), source_ref text NOT NULL,
    summary text NOT NULL, observed_at timestamptz NOT NULL, valid_until timestamptz, confirmed_by uuid NOT NULL REFERENCES owners,
    CHECK(valid_until IS NULL OR valid_until>observed_at)
);
CREATE TABLE org_assets (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), project_id text NOT NULL REFERENCES projects,
    kind text NOT NULL CHECK(kind IN ('experience','skill')), author_bot_id uuid NOT NULL REFERENCES bots
);
CREATE TABLE asset_versions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), asset_id uuid NOT NULL REFERENCES org_assets,
    version_number integer NOT NULL CHECK(version_number>0), title text NOT NULL, summary text NOT NULL,
    body jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(asset_id,version_number), UNIQUE(asset_id,id)
);
CREATE TABLE asset_reviews (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, version_id uuid NOT NULL REFERENCES asset_versions,
    stage text NOT NULL CHECK(stage IN ('candidate','validated','proposed_for_sharing','approved','published',
      'drafted','sandbox_tested','reviewed','released','rejected','deprecated','withdrawn')),
    reason text NOT NULL, reviewer uuid NOT NULL REFERENCES owners, detail jsonb NOT NULL DEFAULT '{}',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX asset_latest_review ON asset_reviews(version_id,id DESC);
CREATE TABLE asset_validation_evidence (
    version_id uuid NOT NULL REFERENCES asset_versions, evidence_id uuid NOT NULL REFERENCES asset_evidence,
    PRIMARY KEY(version_id,evidence_id)
);
CREATE TABLE asset_adoptions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), asset_id uuid NOT NULL REFERENCES org_assets,
    version_id uuid NOT NULL, bot_id uuid NOT NULL REFERENCES bots, project_id text NOT NULL REFERENCES projects,
    replaces_id uuid REFERENCES asset_adoptions, reason text NOT NULL, adopted_at timestamptz NOT NULL DEFAULT now(),
    ended_at timestamptz, FOREIGN KEY(asset_id,version_id) REFERENCES asset_versions(asset_id,id)
);
CREATE UNIQUE INDEX active_adoption ON asset_adoptions(asset_id,bot_id,project_id) WHERE ended_at IS NULL;
CREATE TABLE asset_invocations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), adoption_id uuid NOT NULL REFERENCES asset_adoptions,
    task_id uuid NOT NULL REFERENCES tasks, outcome text NOT NULL CHECK(outcome IN ('success','failed')),
    duration_ms integer NOT NULL CHECK(duration_ms>=0), created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE asset_feedback (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), invocation_id uuid NOT NULL UNIQUE REFERENCES asset_invocations,
    outcome text NOT NULL CHECK(outcome IN ('success','partial','failed','outdated','not_applicable')),
    notes text NOT NULL, evidence_id uuid REFERENCES asset_evidence, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER immutable_asset_version BEFORE UPDATE OR DELETE ON asset_versions FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TRIGGER immutable_asset_review BEFORE UPDATE OR DELETE ON asset_reviews FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TRIGGER immutable_asset_evidence BEFORE UPDATE OR DELETE ON asset_evidence FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TRIGGER immutable_validation_link BEFORE UPDATE OR DELETE ON asset_validation_evidence FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TRIGGER immutable_asset_feedback BEFORE UPDATE OR DELETE ON asset_feedback FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TRIGGER immutable_asset_invocation BEFORE UPDATE OR DELETE ON asset_invocations FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TABLE adoption_requests (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), asset_id uuid NOT NULL REFERENCES org_assets,
    version_id uuid NOT NULL REFERENCES asset_versions, bot_id uuid NOT NULL REFERENCES bots,
    project_id text NOT NULL REFERENCES projects, expected_adoption_id uuid REFERENCES asset_adoptions,
    reason text NOT NULL, status text NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected')),
    decided_at timestamptz, decision_reason text, created_at timestamptz NOT NULL DEFAULT now()
);
