ALTER TABLE pilot_reports DROP CONSTRAINT pilot_reports_source_digest_key,
    ADD UNIQUE(project_id,source_digest);
CREATE FUNCTION qa_question_key(value text) RETURNS text LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT lower(btrim(regexp_replace(normalize(value,NFKC),'[[:space:]]+',' ','g')))
$$;
CREATE INDEX qa_answer_lookup ON pilot_answers(project_id,qa_question_key(question),platform,sdk_version);
CREATE INDEX qa_gap_lookup ON pilot_gaps(project_id,qa_question_key(question),platform,sdk_version);

CREATE TABLE approvals (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id uuid NOT NULL REFERENCES owners,
    bot_id uuid REFERENCES bots,
    project_id text REFERENCES projects,
    action text NOT NULL,
    resource_type text NOT NULL,
    resource_id text NOT NULL,
    resource_version text,
    parameters jsonb NOT NULL CHECK (jsonb_typeof(parameters)='object'),
    digest text NOT NULL CHECK (length(digest)=64),
    summary text NOT NULL,
    reason text NOT NULL,
    risk text NOT NULL CHECK (risk IN ('R0','R1','R2','R3')),
    status text NOT NULL CHECK (status IN ('pending','deferred','needs_input','approved','rejected','executed','rolled_back')),
    execute_after timestamptz NOT NULL,
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (expires_at>execute_after)
);
CREATE TRIGGER approval_scope_immutable BEFORE UPDATE OF id, owner_id,bot_id,project_id,action,
    resource_type,resource_id,resource_version,parameters,digest,summary,reason,risk,execute_after,
    expires_at,created_at ON approvals FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TABLE approval_decisions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    approval_id uuid NOT NULL REFERENCES approvals,
    actor uuid NOT NULL REFERENCES owners,
    decision text NOT NULL,
    reason text NOT NULL,
    digest text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER approval_decision_immutable BEFORE UPDATE OR DELETE ON approval_decisions
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();

INSERT INTO approvals(id,owner_id,project_id,action,resource_type,resource_id,parameters,digest,
    summary,reason,risk,status,execute_after,expires_at,created_at)
    SELECT id,'00000000-0000-4000-8000-000000000001',project_id,action,'finding',target::text,
        parameters,digest,summary,reason,risk,status,execute_after,expires_at,created_at
    FROM change_proposals;
INSERT INTO approval_decisions(id,approval_id,actor,decision,reason,digest,created_at)
    SELECT id,proposal_id,actor,decision,reason,digest,created_at FROM change_actions
    WHERE proposal_id IS NOT NULL AND decision IN ('approve','reject','defer','request_input') AND digest IS NOT NULL;
ALTER TABLE task_requirements DROP CONSTRAINT task_requirements_approval_id_fkey,
    ADD FOREIGN KEY(approval_id) REFERENCES approvals;
ALTER TABLE change_proposals
    ADD FOREIGN KEY(id) REFERENCES approvals,
    DROP COLUMN project_id,DROP COLUMN action,DROP COLUMN target,DROP COLUMN parameters,
    DROP COLUMN digest,DROP COLUMN summary,DROP COLUMN reason,DROP COLUMN risk,DROP COLUMN status,
    DROP COLUMN execute_after,DROP COLUMN expires_at,DROP COLUMN created_at;

CREATE TABLE historical_release_reviews (
    release_id uuid PRIMARY KEY REFERENCES sandbox_releases,
    decided_by uuid REFERENCES owners,
    decision_reason text
);
CREATE TRIGGER historical_release_review_immutable BEFORE UPDATE OR DELETE ON historical_release_reviews
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();
INSERT INTO historical_release_reviews SELECT id,decided_by,decision_reason FROM sandbox_releases
    WHERE decided_by IS NOT NULL OR decision_reason IS NOT NULL;
INSERT INTO approvals(id,owner_id,project_id,action,resource_type,resource_id,resource_version,parameters,digest,
    summary,reason,risk,status,execute_after,expires_at,created_at)
    SELECT r.id,p.owner_id,r.project_id,'sandbox.record_release','change',r.proposal_id::text,p.digest,
        COALESCE(m.manifest,jsonb_build_object('action','sandbox.record_release','risk','R3','environment','development',
            'project',r.project_id,'target',p.resource_id,'proposal_id',r.proposal_id,'approved_change',p.digest,
            'verified_label',e.verified_value)),r.digest,'本地发布演练',r.reason,'R3',
        CASE WHEN r.status='recorded' THEN 'executed' ELSE r.status END,
        LEAST(r.created_at,r.expires_at-interval '1 microsecond'),r.expires_at,r.created_at
    FROM sandbox_releases r JOIN approvals p ON p.id=r.proposal_id JOIN change_results e ON e.proposal_id=r.proposal_id
    LEFT JOIN sandbox_release_manifests m ON m.release_id=r.id;
INSERT INTO approval_decisions(id,approval_id,actor,decision,reason,digest,created_at)
    SELECT e.event_id,r.id,r.decided_by,replace(e.event_type,'sandbox_release.',''),r.decision_reason,r.digest,e.occurred_at
    FROM sandbox_releases r JOIN event_outbox e ON e.aggregate_id=r.id AND e.event_type IN ('sandbox_release.approved','sandbox_release.rejected')
    WHERE r.decided_by IS NOT NULL AND r.decision_reason IS NOT NULL;
ALTER TABLE sandbox_releases ADD FOREIGN KEY(id) REFERENCES approvals,
    DROP COLUMN project_id,DROP COLUMN digest,DROP COLUMN reason,DROP COLUMN status,
    DROP COLUMN expires_at,DROP COLUMN created_at,DROP COLUMN decided_by,DROP COLUMN decision_reason;

CREATE TABLE domain_extension_states (
    owner_id uuid NOT NULL REFERENCES owners,
    extension_id text NOT NULL,
    enabled boolean NOT NULL,
    revision integer NOT NULL CHECK (revision > 0),
    PRIMARY KEY (owner_id,extension_id)
);

CREATE TABLE capability_versions (
    capability_id text NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    manifest jsonb NOT NULL CHECK (jsonb_typeof(manifest)='object'),
    PRIMARY KEY (capability_id,version)
);
CREATE TRIGGER capability_version_immutable BEFORE UPDATE OR DELETE ON capability_versions
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TABLE capability_bindings (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id uuid NOT NULL REFERENCES owners,
    bot_id uuid NOT NULL REFERENCES bots,
    project_id text REFERENCES projects,
    project_scope text GENERATED ALWAYS AS (coalesce(project_id,'')) STORED,
    capability_id text NOT NULL,
    version integer NOT NULL,
    actions text[] NOT NULL CHECK (cardinality(actions)>0),
    granted_at timestamptz NOT NULL DEFAULT now(),
    grant_reason text NOT NULL,
    revoked_at timestamptz,
    revoke_reason text,
    UNIQUE (id, owner_id, bot_id, capability_id, version, project_scope),
    CHECK ((revoked_at IS NULL) = (revoke_reason IS NULL)),
    FOREIGN KEY (capability_id,version) REFERENCES capability_versions
);
CREATE UNIQUE INDEX capability_one_active_scope
    ON capability_bindings(owner_id,bot_id,project_id,capability_id) NULLS NOT DISTINCT
    WHERE revoked_at IS NULL;
CREATE TRIGGER capability_binding_identity BEFORE UPDATE OF id,owner_id,bot_id,project_id,
    capability_id,version,actions,granted_at,grant_reason ON capability_bindings
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TABLE capability_tool_grants (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    binding_id uuid NOT NULL REFERENCES capability_bindings,
    tool_id text NOT NULL,
    granted_at timestamptz NOT NULL DEFAULT now(),
    reason text NOT NULL,
    revoked_at timestamptz
);
CREATE UNIQUE INDEX capability_tool_active ON capability_tool_grants(binding_id,tool_id)
    WHERE revoked_at IS NULL;

CREATE TABLE capability_invocations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id uuid NOT NULL REFERENCES owners,
    bot_id uuid REFERENCES bots,
    project_id text REFERENCES projects,
    project_scope text GENERATED ALWAYS AS (coalesce(project_id,'')) STORED,
    actor text NOT NULL CHECK (actor IN ('owner','chat','task','tool','automation','evaluation')),
    action text NOT NULL,
    capability_id text NOT NULL,
    version integer NOT NULL,
    binding_id uuid,
    tool_grant_id uuid REFERENCES capability_tool_grants,
    conversation_id uuid REFERENCES conversations,
    user_message_id uuid REFERENCES messages,
    task_run_id uuid UNIQUE REFERENCES task_runs,
    parent_id uuid REFERENCES capability_invocations,
    approval_id uuid REFERENCES approvals,
    attempt integer NOT NULL CHECK (attempt > 0),
    command_key text NOT NULL,
    input_digest text NOT NULL CHECK (length(input_digest)=64),
    input jsonb NOT NULL CHECK (jsonb_typeof(input)='object'),
    status text NOT NULL CHECK (status IN ('queued','running','completed','failed','unknown_outcome')),
    result jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    ended_at timestamptz,
    UNIQUE (owner_id,command_key),
    FOREIGN KEY (capability_id,version) REFERENCES capability_versions,
    FOREIGN KEY (binding_id,owner_id,bot_id,capability_id,version,project_scope)
        REFERENCES capability_bindings(id,owner_id,bot_id,capability_id,version,project_scope),
    CHECK ((binding_id IS NULL) = (bot_id IS NULL)),
    CHECK ((actor='chat')=(conversation_id IS NOT NULL AND user_message_id IS NOT NULL)),
    CHECK ((actor='task')=(task_run_id IS NOT NULL)),
    CHECK ((actor='tool')=(tool_grant_id IS NOT NULL))
);
CREATE TRIGGER capability_invocation_input BEFORE UPDATE OF id,owner_id,bot_id,project_id,actor,action,
    capability_id,version,binding_id,tool_grant_id,conversation_id,user_message_id,task_run_id,
    parent_id,approval_id,attempt,command_key,input_digest,input ON capability_invocations
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TABLE capability_evidence (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    invocation_id uuid NOT NULL REFERENCES capability_invocations,
    kind text NOT NULL,
    source_ref text NOT NULL,
    sha256 text CHECK (sha256 IS NULL OR length(sha256)=64),
    UNIQUE (invocation_id,kind,source_ref)
);
CREATE TRIGGER capability_evidence_immutable BEFORE UPDATE OR DELETE ON capability_evidence
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();

ALTER TABLE chat_invocations ADD COLUMN capability_invocation_id uuid REFERENCES capability_invocations,
    ADD CHECK (capability_invocation_id IS NULL OR agent_invocation_id IS NULL);
