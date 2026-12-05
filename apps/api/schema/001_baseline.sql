-- PAO development database baseline. Organization data is installed by bootstrap.

CREATE FUNCTION asset_visible_to(vid uuid, consumer uuid, project text) RETURNS boolean
    LANGUAGE sql STABLE
    AS $$
  SELECT EXISTS (
    SELECT 1 FROM asset_versions v JOIN org_assets a ON a.id=v.asset_id
    JOIN current_bot_memberships m ON m.project_id=a.project_id AND m.bot_id=consumer
    LEFT JOIN asset_publications pub ON pub.public_asset_id=a.id
    WHERE v.id=vid AND a.project_id=project AND (pub.id IS NULL OR EXISTS (
        SELECT 1 FROM asset_share_requests req JOIN asset_versions src ON src.id=req.source_version_id
        JOIN org_assets src_asset ON src_asset.id=src.asset_id
        JOIN asset_audience_members producer ON producer.audience_id=pub.audience_id AND producer.bot_id=src_asset.author_bot_id
                                            AND producer.project_id=src_asset.project_id
        JOIN current_bot_memberships active_producer ON active_producer.bot_id=producer.bot_id AND active_producer.project_id=producer.project_id
        JOIN current_owner_projects sf ON sf.project_id=src_asset.project_id
        JOIN current_owner_projects tf ON tf.owner_id=sf.owner_id AND tf.project_id=project
        JOIN asset_audience_members recipient ON recipient.audience_id=pub.audience_id AND recipient.bot_id=consumer
                                              AND recipient.project_id=project
        WHERE req.public_version_id=v.id AND req.status='approved'
        AND (SELECT r.stage FROM asset_reviews r WHERE r.version_id=src.id ORDER BY r.id DESC LIMIT 1) IN ('released','published')
        AND NOT EXISTS (SELECT 1 FROM asset_validation_evidence l JOIN asset_evidence e ON e.id=l.evidence_id
                        WHERE l.version_id=src.id AND e.valid_until<=now())
    )))
$$;

CREATE FUNCTION pao_fix_invocation_input() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    IF (OLD.runtime_input IS NOT NULL AND NEW.runtime_input IS DISTINCT FROM OLD.runtime_input)
       OR (OLD.dispatched_at IS NOT NULL AND NEW.dispatched_at IS DISTINCT FROM OLD.dispatched_at)
       OR (OLD.result IS NOT NULL AND NEW.result IS DISTINCT FROM OLD.result)
    THEN RAISE EXCEPTION 'PAO invocation evidence is fixed'; END IF;
    RETURN NEW;
END $$;

CREATE FUNCTION pao_fix_session_binding() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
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

CREATE FUNCTION pao_immutable() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN RAISE EXCEPTION 'immutable history'; END;
$$;

CREATE FUNCTION pao_profile_shape(profile jsonb) RETURNS boolean
    LANGUAGE sql IMMUTABLE STRICT
    AS $$
    SELECT jsonb_typeof(profile) = 'object'
       AND profile ?& ARRAY['role_card','behavior_norms','organization_context','memory_policy','organization_permissions']
       AND profile - ARRAY['role_card','behavior_norms','organization_context','memory_policy','organization_permissions'] = '{}'::jsonb
       AND jsonb_typeof(profile->'role_card') = 'object'
       AND jsonb_typeof(profile->'behavior_norms') = 'object'
       AND jsonb_typeof(profile->'organization_context') = 'object'
       AND jsonb_typeof(profile->'memory_policy') = 'object'
       AND jsonb_typeof(profile->'organization_permissions') = 'object'
$$;

CREATE FUNCTION pao_workspace_archived_at() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
 IF NEW.status='archived' AND OLD.status<>'archived' THEN NEW.archived_at=now(); END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION pao_workspace_lifecycle() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
 IF TG_OP='INSERT' THEN
  INSERT INTO bot_workspace_bindings(bot_id,owner_id,root_key) SELECT NEW.id,id,'bots/'||NEW.id FROM owners;
 ELSIF NEW.lifecycle IS DISTINCT FROM OLD.lifecycle THEN
  UPDATE bot_workspace_bindings SET status=CASE
   WHEN NEW.lifecycle IN ('retired','archived') THEN 'archived'
   WHEN status='archived' THEN status WHEN NEW.lifecycle='paused' THEN 'suspended'
   WHEN status='suspended' AND absolute_path IS NULL THEN 'provisioning'
   WHEN status='suspended' THEN 'degraded' ELSE status END,last_verified_at=NULL WHERE bot_id=NEW.id;
 END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION project_question_key(value text) RETURNS text
    LANGUAGE sql IMMUTABLE STRICT
    AS $$
    SELECT lower(btrim(regexp_replace(normalize(value,NFKC),'[[:space:]]+',' ','g')))
$$;

CREATE TABLE activities (
    event_id uuid NOT NULL,
    occurred_at timestamp with time zone NOT NULL,
    cursor bigint NOT NULL
);

CREATE TABLE adoption_requests (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    asset_id uuid NOT NULL,
    version_id uuid NOT NULL,
    bot_id uuid NOT NULL,
    project_id text NOT NULL,
    expected_adoption_id uuid,
    reason text NOT NULL,
    status text DEFAULT 'pending'::text NOT NULL,
    decided_at timestamp with time zone,
    decision_reason text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT adoption_requests_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'approved'::text, 'rejected'::text])))
);

CREATE TABLE agent_invocations (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    agent_session_id uuid NOT NULL,
    chat_invocation_id uuid,
    user_message_id uuid,
    assistant_message_id uuid,
    idempotency_key text NOT NULL,
    attempt integer NOT NULL,
    input_digest text NOT NULL,
    status text DEFAULT 'queued'::text NOT NULL,
    started_at timestamp with time zone,
    dispatched_at timestamp with time zone,
    ended_at timestamp with time zone,
    failure_code text,
    usage_json jsonb DEFAULT '{}'::jsonb NOT NULL,
    last_event_sequence bigint DEFAULT 0 NOT NULL,
    outcome_certainty text DEFAULT 'pending'::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    request jsonb,
    runtime_input jsonb,
    result jsonb,
    error jsonb,
    claim_token uuid,
    cancel_requested_at timestamp with time zone,
    inputs_released_at timestamp with time zone,
    CONSTRAINT agent_invocations_outcome_certainty_check CHECK ((outcome_certainty = ANY (ARRAY['pending'::text, 'confirmed'::text, 'failed'::text, 'unknown'::text])))
);

CREATE TABLE agent_runtime_binding_versions (
    id uuid NOT NULL,
    owner_id uuid NOT NULL,
    bot_id uuid NOT NULL,
    binding_id uuid NOT NULL,
    version_number integer NOT NULL,
    display_name text NOT NULL,
    purposes text[] NOT NULL,
    allow_organization boolean NOT NULL,
    project_ids text[] NOT NULL,
    change_reason text NOT NULL,
    created_by uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    native_configuration jsonb,
    confirmed_high_permission boolean DEFAULT false NOT NULL,
    restored_from_id uuid,
    CONSTRAINT agent_runtime_binding_versions_check CHECK ((created_by = owner_id)),
    CONSTRAINT agent_runtime_binding_versions_check1 CHECK (((NOT allow_organization) OR ('chat'::text = ANY (purposes)))),
    CONSTRAINT agent_runtime_binding_versions_check2 CHECK ((allow_organization OR (cardinality(project_ids) > 0))),
    CONSTRAINT agent_runtime_binding_versions_check3 CHECK (((NOT ('task'::text = ANY (purposes))) OR (cardinality(project_ids) > 0))),
    CONSTRAINT agent_runtime_binding_versions_native_configuration_check CHECK (((native_configuration IS NULL) OR ((jsonb_typeof(native_configuration) = 'object'::text) AND (native_configuration ?& ARRAY['adapter_config_version'::text, 'provider'::text, 'model'::text, 'thinking_level'::text, 'native_permission'::text, 'tools'::text, 'session_parameters'::text, 'adapter_configuration'::text]) AND ((native_configuration - ARRAY['adapter_config_version'::text, 'provider'::text, 'model'::text, 'thinking_level'::text, 'native_permission'::text, 'tools'::text, 'session_parameters'::text, 'adapter_configuration'::text]) = '{}'::jsonb) AND (((native_configuration -> 'adapter_config_version'::text))::text ~ '^[1-9][0-9]*$'::text) AND (jsonb_typeof((native_configuration -> 'provider'::text)) = ANY (ARRAY['string'::text, 'null'::text])) AND (jsonb_typeof((native_configuration -> 'model'::text)) = ANY (ARRAY['string'::text, 'null'::text])) AND (jsonb_typeof((native_configuration -> 'thinking_level'::text)) = ANY (ARRAY['string'::text, 'null'::text])) AND (jsonb_typeof((native_configuration -> 'native_permission'::text)) = ANY (ARRAY['string'::text, 'null'::text])) AND (jsonb_typeof((native_configuration -> 'tools'::text)) = 'array'::text) AND (jsonb_typeof((native_configuration -> 'session_parameters'::text)) = 'object'::text) AND (jsonb_typeof((native_configuration -> 'adapter_configuration'::text)) = 'object'::text)))),
    CONSTRAINT agent_runtime_binding_versions_purposes_check CHECK (((cardinality(purposes) > 0) AND (purposes <@ ARRAY['chat'::text, 'task'::text]))),
    CONSTRAINT agent_runtime_binding_versions_version_number_check CHECK ((version_number > 0))
);

CREATE TABLE agent_runtime_bindings (
    id uuid NOT NULL,
    owner_id uuid NOT NULL,
    bot_id uuid NOT NULL,
    runtime_instance_id uuid NOT NULL,
    enabled boolean DEFAULT true NOT NULL,
    active_version_id uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE agent_runtime_events (
    agent_session_id uuid NOT NULL,
    sequence bigint NOT NULL,
    invocation_id uuid,
    event_type text NOT NULL,
    summary jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    source_event_key text
);

CREATE TABLE agent_session_archives (
    agent_session_id uuid NOT NULL,
    requested_at timestamp with time zone DEFAULT now() NOT NULL,
    acknowledged_at timestamp with time zone,
    attempts integer DEFAULT 0 NOT NULL,
    next_attempt_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE agent_sessions (
    id uuid NOT NULL,
    owner_id uuid NOT NULL,
    bot_id uuid NOT NULL,
    project_id text,
    kind text NOT NULL,
    scope_key text NOT NULL,
    conversation_id uuid,
    task_run_id uuid,
    native_session_id text,
    native_workspace_id text,
    workspace_binding_id uuid,
    working_directory text,
    profile_version_id uuid NOT NULL,
    runtime_binding_version_id uuid,
    context_snapshot_id uuid DEFAULT gen_random_uuid() NOT NULL,
    context_snapshot jsonb NOT NULL,
    status text NOT NULL,
    lease_id uuid,
    lease_expires_at timestamp with time zone,
    last_sequence bigint DEFAULT 0 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    last_activity_at timestamp with time zone DEFAULT now() NOT NULL,
    closed_at timestamp with time zone,
    failure_code text,
    failure_summary text,
    runtime_instance_id uuid,
    selection jsonb,
    generation integer DEFAULT 1 NOT NULL,
    context_start_sequence bigint DEFAULT 0 NOT NULL,
    title text DEFAULT 'Agent 会话'::text NOT NULL,
    instructions_sha256 text,
    workspace_generation bigint,
    preview_id uuid,
    CONSTRAINT agent_sessions_check CHECK ((((kind = 'chat'::text) AND (conversation_id IS NOT NULL) AND (task_run_id IS NULL) AND (preview_id IS NULL)) OR ((kind = 'task'::text) AND (project_id IS NOT NULL) AND (task_run_id IS NOT NULL) AND (conversation_id IS NULL) AND (preview_id IS NULL)) OR ((kind = 'preview'::text) AND (preview_id IS NOT NULL) AND (conversation_id IS NULL) AND (task_run_id IS NULL)))),
    CONSTRAINT agent_sessions_check1 CHECK (((selection IS NULL) OR ((NOT ((selection ->> 'profile_version_id'::text) IS DISTINCT FROM (profile_version_id)::text)) AND (NOT ((selection ->> 'binding_version_id'::text) IS DISTINCT FROM (runtime_binding_version_id)::text)) AND (NOT ((selection ->> 'runtime_instance_id'::text) IS DISTINCT FROM (runtime_instance_id)::text))))),
    CONSTRAINT agent_sessions_check2 CHECK ((((selection IS NULL) AND (runtime_binding_version_id IS NULL) AND (runtime_instance_id IS NULL)) OR ((selection IS NOT NULL) AND (runtime_binding_version_id IS NOT NULL) AND (runtime_instance_id IS NOT NULL)))),
    CONSTRAINT agent_sessions_check3 CHECK (((lease_id IS NULL) = (lease_expires_at IS NULL))),
    CONSTRAINT agent_sessions_generation_check CHECK ((generation > 0))
);

CREATE TABLE approval_decisions (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    approval_id uuid NOT NULL,
    actor uuid NOT NULL,
    decision text NOT NULL,
    reason text NOT NULL,
    digest text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE approvals (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    owner_id uuid NOT NULL,
    bot_id uuid,
    project_id text,
    action text NOT NULL,
    resource_type text NOT NULL,
    resource_id text NOT NULL,
    resource_version text,
    parameters jsonb NOT NULL,
    digest text NOT NULL,
    summary text NOT NULL,
    reason text NOT NULL,
    risk text NOT NULL,
    status text NOT NULL,
    execute_after timestamp with time zone NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT approvals_check CHECK ((expires_at > execute_after)),
    CONSTRAINT approvals_digest_check CHECK ((length(digest) = 64)),
    CONSTRAINT approvals_parameters_check CHECK ((jsonb_typeof(parameters) = 'object'::text)),
    CONSTRAINT approvals_risk_check CHECK ((risk = ANY (ARRAY['R0'::text, 'R1'::text, 'R2'::text, 'R3'::text]))),
    CONSTRAINT approvals_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'deferred'::text, 'needs_input'::text, 'approved'::text, 'rejected'::text, 'executed'::text, 'rolled_back'::text])))
);

CREATE TABLE artifact_sources (
    artifact_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    bot_id uuid NOT NULL,
    project_id text,
    binding_id uuid NOT NULL,
    generation bigint NOT NULL,
    root_snapshot text NOT NULL,
    logical_path text NOT NULL,
    operation_id uuid NOT NULL,
    session_id uuid,
    invocation_id uuid,
    task_run_id uuid,
    conversation_id uuid,
    message_id uuid,
    sha256 text NOT NULL,
    byte_count bigint NOT NULL,
    mime text NOT NULL,
    version integer NOT NULL,
    validation_status text NOT NULL,
    actor text NOT NULL,
    reason text NOT NULL,
    supersedes_artifact_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT artifact_sources_check CHECK (((session_id IS NOT NULL) OR (task_run_id IS NOT NULL))),
    CONSTRAINT artifact_sources_check1 CHECK (((project_id IS NOT NULL) OR ((task_run_id IS NULL) AND (conversation_id IS NOT NULL)))),
    CONSTRAINT artifact_sources_sha256_check CHECK ((length(sha256) = 64)),
    CONSTRAINT artifact_sources_version_check CHECK ((version > 0))
);

CREATE TABLE artifacts (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    task_id uuid,
    run_id uuid,
    name text NOT NULL,
    mime_type text NOT NULL,
    content text NOT NULL,
    checksum text NOT NULL,
    artifact_type text NOT NULL,
    project_id text,
    scope text DEFAULT 'project'::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT artifacts_check CHECK ((((task_id IS NOT NULL) AND (run_id IS NOT NULL)) OR ((task_id IS NULL) AND (run_id IS NULL) AND (artifact_type = 'workspace_file'::text)))),
    CONSTRAINT artifacts_check1 CHECK (((project_id IS NOT NULL) OR ((task_id IS NULL) AND (scope = 'bot_private'::text))))
);

CREATE TABLE asset_adoptions (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    asset_id uuid NOT NULL,
    version_id uuid NOT NULL,
    bot_id uuid NOT NULL,
    project_id text NOT NULL,
    replaces_id uuid,
    reason text NOT NULL,
    adopted_at timestamp with time zone DEFAULT now() NOT NULL,
    ended_at timestamp with time zone
);

CREATE TABLE asset_audience_members (
    audience_id uuid NOT NULL,
    bot_id uuid NOT NULL,
    project_id text NOT NULL
);

CREATE TABLE asset_audiences (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    kind text NOT NULL,
    name text NOT NULL,
    revision integer DEFAULT 1 NOT NULL,
    CONSTRAINT asset_audiences_kind_check CHECK ((kind = ANY (ARRAY['team'::text, 'domain'::text, 'organization'::text])))
);

CREATE TABLE asset_evidence (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    project_id text NOT NULL,
    kind text NOT NULL,
    source_ref text NOT NULL,
    summary text NOT NULL,
    observed_at timestamp with time zone NOT NULL,
    valid_until timestamp with time zone,
    confirmed_by uuid NOT NULL,
    CONSTRAINT asset_evidence_check CHECK (((valid_until IS NULL) OR (valid_until > observed_at))),
    CONSTRAINT asset_evidence_kind_check CHECK ((kind = ANY (ARRAY['case'::text, 'authoritative_source'::text])))
);

CREATE TABLE asset_feedback (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    invocation_id uuid NOT NULL,
    outcome text NOT NULL,
    notes text NOT NULL,
    evidence_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT asset_feedback_outcome_check CHECK ((outcome = ANY (ARRAY['success'::text, 'partial'::text, 'failed'::text, 'outdated'::text, 'not_applicable'::text])))
);

CREATE TABLE asset_invocations (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    adoption_id uuid NOT NULL,
    task_id uuid NOT NULL,
    outcome text NOT NULL,
    duration_ms integer NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT asset_invocations_duration_ms_check CHECK ((duration_ms >= 0)),
    CONSTRAINT asset_invocations_outcome_check CHECK ((outcome = ANY (ARRAY['success'::text, 'failed'::text])))
);

CREATE TABLE asset_publications (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    audience_id uuid NOT NULL,
    source_asset_id uuid NOT NULL,
    target_project text NOT NULL,
    public_asset_id uuid NOT NULL
);

CREATE TABLE asset_reviews (
    id bigint NOT NULL,
    version_id uuid NOT NULL,
    stage text NOT NULL,
    reason text NOT NULL,
    reviewer uuid NOT NULL,
    detail jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT asset_reviews_stage_check CHECK ((stage = ANY (ARRAY['candidate'::text, 'validated'::text, 'proposed_for_sharing'::text, 'approved'::text, 'published'::text, 'drafted'::text, 'sandbox_tested'::text, 'reviewed'::text, 'released'::text, 'rejected'::text, 'deprecated'::text, 'withdrawn'::text])))
);

ALTER TABLE asset_reviews ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME asset_reviews_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

CREATE TABLE asset_share_requests (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    audience_id uuid NOT NULL,
    source_version_id uuid NOT NULL,
    target_project text NOT NULL,
    steward_bot_id uuid NOT NULL,
    snapshot jsonb NOT NULL,
    source_artifact_id uuid NOT NULL,
    target_artifact_id uuid NOT NULL,
    source_result text NOT NULL,
    target_result text NOT NULL,
    reason text NOT NULL,
    status text DEFAULT 'pending'::text NOT NULL,
    public_version_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    decided_at timestamp with time zone,
    decision_reason text,
    source_excerpt text DEFAULT ''::text NOT NULL,
    target_excerpt text DEFAULT ''::text NOT NULL,
    CONSTRAINT asset_share_requests_check CHECK ((source_artifact_id <> target_artifact_id)),
    CONSTRAINT asset_share_requests_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'approved'::text, 'rejected'::text, 'revoked'::text])))
);

CREATE TABLE asset_validation_evidence (
    version_id uuid NOT NULL,
    evidence_id uuid NOT NULL
);

CREATE TABLE asset_versions (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    asset_id uuid NOT NULL,
    version_number integer NOT NULL,
    title text NOT NULL,
    summary text NOT NULL,
    body jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT asset_versions_version_number_check CHECK ((version_number > 0))
);

CREATE TABLE automation_bot_limits (
    bot_id uuid NOT NULL,
    max_runs_per_day integer NOT NULL,
    CONSTRAINT automation_bot_limits_max_runs_per_day_check CHECK (((max_runs_per_day >= 1) AND (max_runs_per_day <= 1000)))
);

CREATE TABLE automation_project_limits (
    project_id text NOT NULL,
    max_runs_per_day integer NOT NULL,
    CONSTRAINT automation_project_limits_max_runs_per_day_check CHECK (((max_runs_per_day >= 1) AND (max_runs_per_day <= 1000)))
);

CREATE TABLE automation_runs (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    automation_id uuid NOT NULL,
    trigger_key text NOT NULL,
    source_event_id uuid,
    task_id uuid,
    decision text NOT NULL,
    reason text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT automation_runs_decision_check CHECK ((decision = ANY (ARRAY['dispatched'::text, 'skipped'::text])))
);

CREATE TABLE automation_settings (
    owner_id uuid NOT NULL,
    stopped boolean DEFAULT false NOT NULL,
    max_runs_per_day integer DEFAULT 100 NOT NULL,
    CONSTRAINT automation_settings_max_runs_per_day_check CHECK (((max_runs_per_day >= 1) AND (max_runs_per_day <= 1000)))
);

CREATE TABLE automations (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    owner_id uuid NOT NULL,
    project_id text NOT NULL,
    bot_id uuid NOT NULL,
    title text NOT NULL,
    trigger_type text NOT NULL,
    event_type text,
    event_cursor bigint DEFAULT 0 NOT NULL,
    next_run_at timestamp with time zone,
    interval_minutes integer,
    max_runs integer NOT NULL,
    max_concurrency integer NOT NULL,
    runtime_seconds integer NOT NULL,
    enabled boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    capability_binding_id uuid,
    capability_action text DEFAULT 'execute'::text NOT NULL,
    capability_input jsonb DEFAULT '{}'::jsonb NOT NULL,
    CONSTRAINT automations_capability_input_check CHECK ((jsonb_typeof(capability_input) = 'object'::text)),
    CONSTRAINT automations_check CHECK (((capability_binding_id IS NOT NULL) OR (NOT enabled))),
    CONSTRAINT automations_check1 CHECK (((trigger_type = 'event'::text) = (event_type IS NOT NULL))),
    CONSTRAINT automations_check2 CHECK (((trigger_type = 'schedule'::text) = (interval_minutes IS NOT NULL))),
    CONSTRAINT automations_check3 CHECK (((trigger_type = 'schedule'::text) = (next_run_at IS NOT NULL))),
    CONSTRAINT automations_max_concurrency_check CHECK (((max_concurrency >= 1) AND (max_concurrency <= 4))),
    CONSTRAINT automations_max_runs_check CHECK (((max_runs >= 1) AND (max_runs <= 100))),
    CONSTRAINT automations_runtime_seconds_check CHECK (((runtime_seconds >= 1) AND (runtime_seconds <= 60))),
    CONSTRAINT automations_trigger_type_check CHECK ((trigger_type = ANY (ARRAY['manual'::text, 'schedule'::text, 'event'::text])))
);

CREATE TABLE binding_configuration_suggestions (
    bot_id uuid NOT NULL,
    draft_revision integer NOT NULL,
    native_configuration jsonb NOT NULL,
    applied_version_id uuid,
    CONSTRAINT binding_configuration_suggestions_native_configuration_check CHECK ((jsonb_typeof(native_configuration) = 'object'::text))
);

CREATE TABLE bot_agent_runtime_preferences (
    owner_id uuid NOT NULL,
    bot_id uuid NOT NULL,
    default_binding_id uuid,
    backup_binding_id uuid,
    revision integer NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT bot_agent_runtime_preferences_check CHECK (((backup_binding_id IS NULL) OR ((default_binding_id IS NOT NULL) AND (backup_binding_id <> default_binding_id)))),
    CONSTRAINT bot_agent_runtime_preferences_revision_check CHECK ((revision > 0))
);

CREATE TABLE bot_memberships (
    bot_id uuid NOT NULL,
    project_id text NOT NULL,
    valid_from timestamp with time zone DEFAULT '-infinity'::timestamp with time zone NOT NULL,
    valid_until timestamp with time zone,
    CONSTRAINT bot_memberships_check CHECK (((valid_until IS NULL) OR (valid_until > valid_from)))
);

CREATE TABLE bot_profile_versions (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    bot_id uuid NOT NULL,
    version_number integer NOT NULL,
    profile jsonb NOT NULL,
    change_reason text NOT NULL,
    created_by uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    profile_schema_version integer DEFAULT 3 NOT NULL,
    restored_from_id uuid,
    instruction_markdown text NOT NULL,
    is_preview boolean DEFAULT false NOT NULL,
    CONSTRAINT bot_profile_versions_check CHECK (((profile_schema_version = 3) AND pao_profile_shape(profile))),
    CONSTRAINT bot_profile_versions_instruction_markdown_check CHECK (((octet_length(instruction_markdown) >= 1) AND (octet_length(instruction_markdown) <= 1000000))),
    CONSTRAINT bot_profile_versions_version_number_check CHECK ((version_number > 0))
);

CREATE TABLE bot_workspace_bindings (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    bot_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    root_key text NOT NULL,
    absolute_path text,
    status text DEFAULT 'provisioning'::text NOT NULL,
    quota_bytes bigint DEFAULT 67108864 NOT NULL,
    used_bytes bigint DEFAULT 0 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    last_verified_at timestamp with time zone,
    failure_summary text,
    archived_at timestamp with time zone,
    retention_days integer DEFAULT 30 NOT NULL,
    configured_parent text,
    storage_name text,
    generation bigint DEFAULT 1 NOT NULL,
    schema_version integer DEFAULT 2 NOT NULL,
    migration_state text DEFAULT 'current'::text NOT NULL,
    migration_id uuid,
    manifest_hash text,
    storage_policy text DEFAULT 'private-local'::text NOT NULL,
    CONSTRAINT bot_workspace_bindings_generation_check CHECK ((generation > 0)),
    CONSTRAINT bot_workspace_bindings_migration_state_check CHECK ((migration_state = ANY (ARRAY['current'::text, 'required'::text]))),
    CONSTRAINT bot_workspace_bindings_quota_bytes_check CHECK ((quota_bytes > 0)),
    CONSTRAINT bot_workspace_bindings_retention_days_check CHECK (((retention_days >= 1) AND (retention_days <= 3650))),
    CONSTRAINT bot_workspace_bindings_status_check CHECK ((status = ANY (ARRAY['provisioning'::text, 'ready'::text, 'degraded'::text, 'suspended'::text, 'archived'::text])))
);

CREATE TABLE bot_workspaces (
    bot_id uuid NOT NULL,
    directory text,
    built_at timestamp with time zone,
    built_directory text,
    generation integer DEFAULT 0 NOT NULL
);

CREATE TABLE bots (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    slug text NOT NULL,
    display_name text NOT NULL,
    description text NOT NULL,
    current_profile_version_id uuid,
    lifecycle text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    legacy_chat_projects text[] DEFAULT '{}'::text[] NOT NULL,
    CONSTRAINT bots_lifecycle_check CHECK ((lifecycle = ANY (ARRAY['draft'::text, 'configured'::text, 'active'::text, 'paused'::text, 'retired'::text, 'archived'::text])))
);

CREATE TABLE capability_bindings (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    owner_id uuid NOT NULL,
    bot_id uuid NOT NULL,
    project_id text,
    project_scope text GENERATED ALWAYS AS (COALESCE(project_id, ''::text)) STORED,
    capability_id text NOT NULL,
    version integer NOT NULL,
    actions text[] NOT NULL,
    granted_at timestamp with time zone DEFAULT now() NOT NULL,
    grant_reason text NOT NULL,
    revoked_at timestamp with time zone,
    revoke_reason text,
    CONSTRAINT capability_bindings_actions_check CHECK ((cardinality(actions) > 0)),
    CONSTRAINT capability_bindings_check CHECK (((revoked_at IS NULL) = (revoke_reason IS NULL)))
);

CREATE TABLE capability_evidence (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    invocation_id uuid NOT NULL,
    kind text NOT NULL,
    source_ref text NOT NULL,
    sha256 text,
    CONSTRAINT capability_evidence_sha256_check CHECK (((sha256 IS NULL) OR (length(sha256) = 64)))
);

CREATE TABLE capability_invocations (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    owner_id uuid NOT NULL,
    bot_id uuid,
    project_id text,
    project_scope text GENERATED ALWAYS AS (COALESCE(project_id, ''::text)) STORED,
    actor text NOT NULL,
    action text NOT NULL,
    capability_id text NOT NULL,
    version integer NOT NULL,
    binding_id uuid,
    tool_grant_id uuid,
    conversation_id uuid,
    user_message_id uuid,
    task_run_id uuid,
    parent_id uuid,
    approval_id uuid,
    attempt integer NOT NULL,
    command_key text NOT NULL,
    input_digest text NOT NULL,
    input jsonb NOT NULL,
    status text NOT NULL,
    result jsonb,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    ended_at timestamp with time zone,
    CONSTRAINT capability_invocations_actor_check CHECK ((actor = ANY (ARRAY['owner'::text, 'chat'::text, 'task'::text, 'tool'::text, 'automation'::text, 'evaluation'::text]))),
    CONSTRAINT capability_invocations_attempt_check CHECK ((attempt > 0)),
    CONSTRAINT capability_invocations_check CHECK (((binding_id IS NULL) = (bot_id IS NULL))),
    CONSTRAINT capability_invocations_check1 CHECK (((actor = 'chat'::text) = ((conversation_id IS NOT NULL) AND (user_message_id IS NOT NULL)))),
    CONSTRAINT capability_invocations_check2 CHECK (((actor = 'task'::text) = (task_run_id IS NOT NULL))),
    CONSTRAINT capability_invocations_check3 CHECK (((actor = 'tool'::text) = (tool_grant_id IS NOT NULL))),
    CONSTRAINT capability_invocations_input_check CHECK ((jsonb_typeof(input) = 'object'::text)),
    CONSTRAINT capability_invocations_input_digest_check CHECK ((length(input_digest) = 64)),
    CONSTRAINT capability_invocations_status_check CHECK ((status = ANY (ARRAY['queued'::text, 'running'::text, 'completed'::text, 'failed'::text, 'unknown_outcome'::text])))
);

CREATE TABLE capability_tool_grants (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    binding_id uuid NOT NULL,
    tool_id text NOT NULL,
    granted_at timestamp with time zone DEFAULT now() NOT NULL,
    reason text NOT NULL,
    revoked_at timestamp with time zone
);

CREATE TABLE capability_versions (
    capability_id text NOT NULL,
    version integer NOT NULL,
    manifest jsonb NOT NULL,
    CONSTRAINT capability_versions_manifest_check CHECK ((jsonb_typeof(manifest) = 'object'::text)),
    CONSTRAINT capability_versions_version_check CHECK ((version > 0))
);

CREATE TABLE chat_deliveries (
    message_id uuid NOT NULL,
    user_message_id uuid NOT NULL,
    profile_version_id uuid NOT NULL,
    model text NOT NULL,
    status text DEFAULT 'queued'::text NOT NULL,
    generated_tokens integer DEFAULT 0 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    completed_at timestamp with time zone,
    invocation_id uuid,
    CONSTRAINT text_jobs_status_check CHECK ((status = ANY (ARRAY['queued'::text, 'generating'::text, 'completed'::text, 'failed'::text, 'cancelled'::text])))
);

CREATE TABLE chat_invocations (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    conversation_id uuid NOT NULL,
    bot_id uuid NOT NULL,
    profile_version_id uuid NOT NULL,
    user_message_id uuid NOT NULL,
    reply_message_id uuid NOT NULL,
    status text NOT NULL,
    runtime_snapshot jsonb NOT NULL,
    bot_name text NOT NULL,
    failure_reason text,
    attempt integer DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    completed_at timestamp with time zone,
    agent_invocation_id uuid,
    capability_invocation_id uuid,
    CONSTRAINT chat_invocations_attempt_check CHECK ((attempt > 0)),
    CONSTRAINT chat_invocations_check CHECK (((capability_invocation_id IS NULL) OR (agent_invocation_id IS NULL))),
    CONSTRAINT chat_invocations_status_check CHECK ((status = ANY (ARRAY['queued'::text, 'running'::text, 'completed'::text, 'failed'::text, 'cancelled'::text])))
);

CREATE TABLE chat_threads (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    conversation_id uuid NOT NULL,
    root_message_id uuid NOT NULL,
    profile_version_id uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE command_receipts (
    key text NOT NULL,
    signature text NOT NULL,
    response jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE configuration_migration_archive (
    record_type text NOT NULL,
    source_key text NOT NULL,
    original jsonb NOT NULL
);

CREATE TABLE conversations (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    bot_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    project_id text,
    title text NOT NULL,
    status text DEFAULT 'open'::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    profile_version_id uuid,
    scope text GENERATED ALWAYS AS (
CASE
    WHEN (project_id IS NULL) THEN 'organization'::text
    ELSE 'project'::text
END) STORED NOT NULL,
    is_default boolean DEFAULT false NOT NULL,
    CONSTRAINT conversations_check1 CHECK (((NOT is_default) OR (project_id IS NULL)))
);

CREATE TABLE core_access_audit (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    occurred_at timestamp with time zone DEFAULT now() NOT NULL,
    method text NOT NULL,
    route_template text NOT NULL,
    decision text NOT NULL,
    policy text NOT NULL,
    CONSTRAINT core_access_audit_decision_check CHECK ((decision = 'deny'::text))
);

CREATE VIEW current_bot_memberships AS
 SELECT bot_id,
    project_id
   FROM bot_memberships
  WHERE ((valid_from <= now()) AND ((valid_until IS NULL) OR (valid_until > now())));

CREATE TABLE owner_projects (
    owner_id uuid NOT NULL,
    project_id text NOT NULL,
    valid_from timestamp with time zone DEFAULT '-infinity'::timestamp with time zone NOT NULL,
    valid_until timestamp with time zone,
    CONSTRAINT owner_projects_check CHECK (((valid_until IS NULL) OR (valid_until > valid_from)))
);

CREATE VIEW current_owner_projects AS
 SELECT owner_id,
    project_id
   FROM owner_projects
  WHERE ((valid_from <= now()) AND ((valid_until IS NULL) OR (valid_until > now())));

CREATE TABLE domain_extension_states (
    owner_id uuid NOT NULL,
    extension_id text NOT NULL,
    enabled boolean NOT NULL,
    revision integer NOT NULL,
    CONSTRAINT domain_extension_states_revision_check CHECK ((revision > 0))
);

CREATE TABLE evaluation_cases (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    domain text,
    project_id text NOT NULL,
    bot_id uuid NOT NULL,
    suite text NOT NULL,
    name text NOT NULL,
    input jsonb NOT NULL,
    expected jsonb NOT NULL,
    source_ref text NOT NULL,
    created_by uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    asset_id uuid,
    capability_id text,
    capability_version integer
);

CREATE TABLE evaluation_results (
    run_id uuid NOT NULL,
    case_id uuid NOT NULL,
    passed boolean NOT NULL,
    actual jsonb NOT NULL,
    duration_ms integer NOT NULL,
    evidence_match boolean NOT NULL,
    capability_invocation_id uuid
);

CREATE TABLE evaluation_runs (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    project_id text NOT NULL,
    bot_id uuid NOT NULL,
    profile_version_id uuid NOT NULL,
    suite text NOT NULL,
    skill_version_id uuid,
    signature text NOT NULL,
    sample_count integer NOT NULL,
    pass_count integer NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE event_outbox (
    cursor bigint NOT NULL,
    event_id uuid DEFAULT gen_random_uuid() NOT NULL,
    event_type text NOT NULL,
    schema_version integer DEFAULT 1 NOT NULL,
    aggregate_type text NOT NULL,
    aggregate_id uuid NOT NULL,
    occurred_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    actor text NOT NULL,
    project_id text,
    scope jsonb NOT NULL,
    correlation_id uuid NOT NULL,
    payload jsonb NOT NULL,
    delivered_at timestamp with time zone,
    attempts smallint DEFAULT 0 NOT NULL,
    available_at timestamp with time zone DEFAULT now() NOT NULL,
    dead_letter boolean DEFAULT false NOT NULL
);

ALTER TABLE event_outbox ALTER COLUMN cursor ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME event_outbox_cursor_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

CREATE TABLE historical_automation_settings (
    automation_id uuid NOT NULL,
    original_target text NOT NULL,
    original_document_id uuid,
    was_enabled boolean NOT NULL
);

CREATE TABLE historical_chat_delivery_states (
    message_id uuid NOT NULL,
    status text NOT NULL,
    original_generation jsonb NOT NULL
);

CREATE TABLE historical_task_modes (
    task_id uuid NOT NULL,
    original_mode text NOT NULL,
    original_status text NOT NULL
);

CREATE TABLE image_attachments (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    owner_id uuid NOT NULL,
    project_id text,
    conversation_id uuid NOT NULL,
    message_id uuid,
    mime_type text NOT NULL,
    byte_size integer NOT NULL,
    checksum text NOT NULL,
    width integer NOT NULL,
    height integer NOT NULL,
    bytes bytea NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT image_attachments_byte_size_check CHECK ((byte_size > 0)),
    CONSTRAINT image_attachments_check CHECK ((octet_length(bytes) = byte_size)),
    CONSTRAINT image_attachments_checksum_check CHECK ((checksum ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT image_attachments_height_check CHECK ((height > 0)),
    CONSTRAINT image_attachments_mime_type_check CHECK ((mime_type = ANY (ARRAY['image/png'::text, 'image/jpeg'::text, 'image/webp'::text]))),
    CONSTRAINT image_attachments_width_check CHECK ((width > 0))
);

CREATE TABLE managed_dsh_plugins (
    name text NOT NULL,
    source_url text NOT NULL,
    version text NOT NULL,
    installed_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE message_attachments (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    message_id uuid NOT NULL,
    name text NOT NULL,
    mime_type text NOT NULL,
    content text NOT NULL,
    byte_size integer NOT NULL,
    checksum text NOT NULL,
    scanned_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT message_attachments_byte_size_check CHECK (((byte_size >= 1) AND (byte_size <= 65536))),
    CONSTRAINT message_attachments_mime_type_check CHECK ((mime_type = ANY (ARRAY['text/plain'::text, 'text/markdown'::text])))
);

CREATE TABLE messages (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    conversation_id uuid NOT NULL,
    sequence bigint NOT NULL,
    sender_type text NOT NULL,
    sender_id uuid NOT NULL,
    message_type text NOT NULL,
    content jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    client_message_id uuid,
    delivery_status text DEFAULT 'completed'::text NOT NULL,
    reply_to_message_id uuid,
    thread_id uuid,
    CONSTRAINT messages_delivery_status_check CHECK ((delivery_status = ANY (ARRAY['sent'::text, 'queued'::text, 'running'::text, 'completed'::text, 'failed'::text, 'cancelled'::text]))),
    CONSTRAINT messages_sender_type_check CHECK ((sender_type = ANY (ARRAY['owner'::text, 'bot'::text, 'system'::text])))
);

CREATE TABLE org_assets (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    project_id text NOT NULL,
    kind text NOT NULL,
    author_bot_id uuid NOT NULL,
    CONSTRAINT org_assets_kind_check CHECK ((kind = ANY (ARRAY['experience'::text, 'knowledge'::text, 'skill'::text])))
);

CREATE TABLE owners (
    id uuid NOT NULL,
    display_name text NOT NULL
);

CREATE TABLE pao_migrations (
    version integer NOT NULL,
    applied_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE project_answers (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    project_id text NOT NULL,
    question text NOT NULL,
    answer text NOT NULL,
    platform text DEFAULT ''::text NOT NULL,
    target_version text DEFAULT ''::text NOT NULL,
    source_ref text NOT NULL,
    confirmed_by uuid NOT NULL,
    confirmed_at timestamp with time zone DEFAULT now() NOT NULL,
    valid_until timestamp with time zone NOT NULL,
    revision integer DEFAULT 1 NOT NULL,
    supersedes_id uuid,
    CONSTRAINT project_answers_revision_check CHECK ((revision > 0))
);

CREATE TABLE project_questions_gaps (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    project_id text NOT NULL,
    question text NOT NULL,
    platform text DEFAULT ''::text NOT NULL,
    target_version text DEFAULT ''::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE plugin_sources (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    url text NOT NULL,
    title text NOT NULL,
    entries jsonb NOT NULL,
    checked_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE private_memories (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    bot_id uuid NOT NULL,
    project_id text NOT NULL,
    scope text DEFAULT 'private_bot'::text NOT NULL,
    memory_type text NOT NULL,
    statement text NOT NULL,
    source_ref text NOT NULL,
    epistemic_status text NOT NULL,
    confidence numeric NOT NULL,
    valid_until timestamp with time zone,
    status text DEFAULT 'candidate'::text NOT NULL,
    supersedes_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT private_memories_confidence_check CHECK (((confidence >= (0)::numeric) AND (confidence <= (1)::numeric))),
    CONSTRAINT private_memories_epistemic_status_check CHECK ((epistemic_status = ANY (ARRAY['user_asserted'::text, 'observed'::text, 'external'::text, 'inferred'::text]))),
    CONSTRAINT private_memories_memory_type_check CHECK ((memory_type = ANY (ARRAY['working'::text, 'episodic'::text, 'semantic'::text, 'procedural'::text, 'relationship'::text]))),
    CONSTRAINT private_memories_scope_check CHECK ((scope = 'private_bot'::text)),
    CONSTRAINT private_memories_status_check CHECK ((status = ANY (ARRAY['candidate'::text, 'active'::text, 'expired'::text, 'superseded'::text, 'rejected'::text])))
);

CREATE TABLE profile_drafts (
    bot_id uuid NOT NULL,
    base_published_version_id uuid,
    profile jsonb NOT NULL,
    revision integer DEFAULT 1 NOT NULL,
    dirty boolean DEFAULT true NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT profile_drafts_profile_check CHECK (pao_profile_shape(profile)),
    CONSTRAINT profile_drafts_revision_check CHECK ((revision > 0))
);

CREATE TABLE profile_sandbox_tests (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    bot_id uuid NOT NULL,
    draft_revision integer NOT NULL,
    input_text text NOT NULL,
    status text DEFAULT 'queued'::text NOT NULL,
    result text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    completed_at timestamp with time zone,
    project_id text,
    context_preview jsonb,
    preview_kind text DEFAULT 'sandbox'::text NOT NULL,
    profile_version_id uuid NOT NULL,
    binding_version_id uuid,
    invocation_id uuid,
    CONSTRAINT profile_sandbox_tests_check CHECK (((binding_version_id IS NULL) = (invocation_id IS NULL))),
    CONSTRAINT profile_sandbox_tests_preview_kind_check CHECK ((preview_kind = ANY (ARRAY['sandbox'::text, 'polish'::text]))),
    CONSTRAINT profile_sandbox_tests_status_check CHECK ((status = ANY (ARRAY['queued'::text, 'running'::text, 'completed'::text, 'failed'::text, 'interrupted'::text, 'unknown_outcome'::text])))
);

CREATE TABLE projects (
    id text NOT NULL,
    title text NOT NULL
);

CREATE TABLE reading_documents (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    project_id text NOT NULL,
    title text NOT NULL,
    body text NOT NULL,
    checksum text NOT NULL,
    owner_id uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE reflection_reviews (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    project_id text NOT NULL,
    bot_id uuid,
    trigger_key text NOT NULL,
    summary text NOT NULL,
    expected_actual text NOT NULL,
    limits text NOT NULL,
    evidence_refs jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE reflection_schedule (
    id boolean DEFAULT true NOT NULL,
    event_cursor bigint DEFAULT 0 NOT NULL,
    consolidate_after timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT reflection_schedule_id_check CHECK (id)
);

CREATE TABLE reflections (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    project_id text NOT NULL,
    bot_id uuid NOT NULL,
    task_id uuid,
    run_id uuid,
    trigger_key text NOT NULL,
    stage text DEFAULT 'candidate'::text NOT NULL,
    summary text NOT NULL,
    expected_actual text NOT NULL,
    limits text NOT NULL,
    evidence_refs jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT reflections_check CHECK ((num_nonnulls(task_id, run_id) = 1)),
    CONSTRAINT reflections_stage_check CHECK ((stage = 'candidate'::text))
);

CREATE TABLE requests (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    owner_id uuid NOT NULL,
    project_id text NOT NULL,
    title text NOT NULL,
    objective text NOT NULL,
    status text DEFAULT 'submitted'::text NOT NULL,
    priority integer DEFAULT 0 NOT NULL,
    source_conversation_id uuid,
    source_message_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT requests_status_check CHECK ((status = ANY (ARRAY['draft'::text, 'submitted'::text, 'active'::text, 'waiting_owner'::text, 'completed'::text, 'cancelled'::text])))
);

CREATE TABLE run_evidence (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    task_id uuid NOT NULL,
    artifact_id uuid NOT NULL,
    project_id text NOT NULL,
    source_type text NOT NULL,
    source_ref text NOT NULL,
    source_checksum text,
    artifact_checksum text NOT NULL,
    verification_status text NOT NULL,
    observed_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT run_evidence_verification_status_check CHECK ((verification_status = ANY (ARRAY['verified_local'::text, 'checksum_mismatch'::text])))
);

CREATE TABLE runtime_adapter_registrations (
    agent_type_id text NOT NULL,
    adapter_id text NOT NULL,
    connection_ref text NOT NULL
);

CREATE TABLE runtime_instances (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    owner_id uuid NOT NULL,
    agent_type_id text NOT NULL,
    adapter_id text NOT NULL,
    instance_key text NOT NULL,
    display_name text NOT NULL,
    enabled boolean DEFAULT true NOT NULL,
    connection_ref text NOT NULL
);

CREATE TABLE task_dependencies (
    task_id uuid NOT NULL,
    prerequisite_id uuid NOT NULL,
    CONSTRAINT task_dependencies_check CHECK ((task_id <> prerequisite_id))
);

CREATE TABLE task_requirements (
    task_id uuid NOT NULL,
    input_question text,
    input_answer text,
    answered_at timestamp with time zone,
    approval_id uuid,
    approval_digest text,
    CONSTRAINT task_requirements_check CHECK (((approval_id IS NOT NULL) OR (input_question IS NOT NULL))),
    CONSTRAINT task_requirements_check1 CHECK (((approval_id IS NULL) = (approval_digest IS NULL))),
    CONSTRAINT task_requirements_check2 CHECK (((input_answer IS NULL) = (answered_at IS NULL)))
);

CREATE TABLE task_runs (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    task_id uuid NOT NULL,
    attempt integer NOT NULL,
    runtime_adapter text NOT NULL,
    runtime_session_ref text,
    profile_version_id uuid NOT NULL,
    input_snapshot jsonb NOT NULL,
    status text NOT NULL,
    output_summary text,
    cost_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE tasks (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    request_id uuid NOT NULL,
    assignee_bot_id uuid NOT NULL,
    project_id text NOT NULL,
    title text NOT NULL,
    objective text NOT NULL,
    status text NOT NULL,
    risk_level text NOT NULL,
    priority integer DEFAULT 0 NOT NULL,
    acceptance_criteria jsonb NOT NULL,
    attempt integer DEFAULT 0 NOT NULL,
    retryable boolean DEFAULT false NOT NULL,
    error_message text,
    available_at timestamp with time zone DEFAULT now() NOT NULL,
    idempotency_key text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    execution_mode text DEFAULT 'agent_runtime'::text NOT NULL,
    binding_id uuid,
    capability_binding_id uuid,
    capability_action text,
    capability_input jsonb,
    CONSTRAINT tasks_check CHECK (((binding_id IS NULL) OR (execution_mode = 'agent_runtime'::text))),
    CONSTRAINT tasks_check1 CHECK (((execution_mode = 'capability'::text) = ((capability_binding_id IS NOT NULL) AND (capability_action IS NOT NULL) AND (capability_input IS NOT NULL) AND (jsonb_typeof(capability_input) = 'object'::text)))),
    CONSTRAINT tasks_check2 CHECK (((execution_mode = 'capability'::text) OR ((capability_input IS NULL) AND (capability_action IS NULL)))),
    CONSTRAINT tasks_execution_mode_check CHECK ((execution_mode = ANY (ARRAY['agent_runtime'::text, 'capability'::text, 'historical'::text]))),
    CONSTRAINT tasks_risk_level_check CHECK ((risk_level = ANY (ARRAY['R0'::text, 'R1'::text, 'R2'::text, 'R3'::text]))),
    CONSTRAINT tasks_status_check CHECK ((status = ANY (ARRAY['draft'::text, 'queued'::text, 'assigned'::text, 'running'::text, 'waiting_for_input'::text, 'waiting_approval'::text, 'blocked'::text, 'retrying'::text, 'unknown_outcome'::text, 'completed'::text, 'failed'::text, 'cancelled'::text])))
);

CREATE TABLE worker_liveness (
    name text NOT NULL,
    last_seen timestamp with time zone NOT NULL
);

CREATE TABLE workspace_artifact_shares (
    artifact_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    project_id text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE workspace_file_capabilities (
    digest text NOT NULL,
    owner_id uuid NOT NULL,
    bot_id uuid NOT NULL,
    project_id text,
    binding_id uuid NOT NULL,
    generation bigint NOT NULL,
    session_id uuid NOT NULL,
    invocation_id uuid NOT NULL,
    task_run_id uuid,
    conversation_id uuid,
    roots text[] NOT NULL,
    operations text[] NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    revoked_at timestamp with time zone,
    CONSTRAINT workspace_file_capabilities_check CHECK (((project_id IS NOT NULL) OR (task_run_id IS NULL)))
);

CREATE TABLE workspace_file_operations (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    owner_id uuid NOT NULL,
    bot_id uuid NOT NULL,
    project_id text,
    binding_id uuid,
    generation bigint,
    session_id uuid,
    invocation_id uuid,
    task_run_id uuid,
    conversation_id uuid,
    actor text NOT NULL,
    operation text NOT NULL,
    logical_path text NOT NULL,
    byte_count bigint,
    sha256 text,
    policy_decision text NOT NULL,
    status text NOT NULL,
    runtime_tool_call_id text,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE workspace_file_stages (
    id uuid NOT NULL,
    binding_id uuid NOT NULL,
    generation bigint NOT NULL,
    project_id text,
    session_id uuid,
    invocation_id uuid,
    actor text NOT NULL,
    operation text NOT NULL,
    logical_path text NOT NULL,
    mime text NOT NULL,
    payload bytea,
    sha256 text NOT NULL,
    byte_count bigint NOT NULL,
    expected_sha256 text,
    state text DEFAULT 'staged'::text NOT NULL,
    receipt_id uuid,
    version integer,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    task_run_id uuid,
    CONSTRAINT workspace_file_stages_check CHECK (((project_id IS NOT NULL) OR (task_run_id IS NULL)))
);

CREATE TABLE workspace_migrations (
    id uuid NOT NULL,
    binding_id uuid NOT NULL,
    base_generation bigint NOT NULL,
    previous jsonb NOT NULL,
    sources jsonb NOT NULL,
    target_parent text,
    target_name text NOT NULL,
    manifest jsonb NOT NULL,
    source_hash text NOT NULL,
    state text DEFAULT 'planned'::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    applied_at timestamp with time zone,
    rolled_back_at timestamp with time zone,
    source_modes jsonb DEFAULT '{}'::jsonb NOT NULL,
    CONSTRAINT workspace_migrations_state_check CHECK (state IN ('planned','applied','rolled_back','invalidated'))
);

CREATE TABLE workspace_trash (
    id uuid NOT NULL,
    binding_id uuid NOT NULL,
    generation bigint NOT NULL,
    project_id text,
    session_id uuid,
    logical_path text NOT NULL,
    sha256 text NOT NULL,
    restored_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY activities
    ADD CONSTRAINT activities_cursor_key UNIQUE (cursor);

ALTER TABLE ONLY activities
    ADD CONSTRAINT activities_pkey PRIMARY KEY (event_id);

ALTER TABLE ONLY adoption_requests
    ADD CONSTRAINT adoption_requests_pkey PRIMARY KEY (id);

ALTER TABLE ONLY agent_invocations
    ADD CONSTRAINT agent_invocations_chat_invocation_id_attempt_key UNIQUE (chat_invocation_id, attempt);

ALTER TABLE ONLY agent_invocations
    ADD CONSTRAINT agent_invocations_id_agent_session_id_key UNIQUE (id, agent_session_id);

ALTER TABLE ONLY agent_invocations
    ADD CONSTRAINT agent_invocations_idempotency_key_key UNIQUE (idempotency_key);

ALTER TABLE ONLY agent_invocations
    ADD CONSTRAINT agent_invocations_pkey PRIMARY KEY (id);

ALTER TABLE ONLY agent_runtime_binding_versions
    ADD CONSTRAINT agent_runtime_binding_versions_binding_id_id_key UNIQUE (binding_id, id);

ALTER TABLE ONLY agent_runtime_binding_versions
    ADD CONSTRAINT agent_runtime_binding_versions_binding_id_version_number_key UNIQUE (binding_id, version_number);

ALTER TABLE ONLY agent_runtime_binding_versions
    ADD CONSTRAINT agent_runtime_binding_versions_bot_id_id_key UNIQUE (bot_id, id);

ALTER TABLE ONLY agent_runtime_binding_versions
    ADD CONSTRAINT agent_runtime_binding_versions_owner_id_bot_id_id_key UNIQUE (owner_id, bot_id, id);

ALTER TABLE ONLY agent_runtime_binding_versions
    ADD CONSTRAINT agent_runtime_binding_versions_pkey PRIMARY KEY (id);

ALTER TABLE ONLY agent_runtime_bindings
    ADD CONSTRAINT agent_runtime_bindings_owner_id_bot_id_id_key UNIQUE (owner_id, bot_id, id);

ALTER TABLE ONLY agent_runtime_bindings
    ADD CONSTRAINT agent_runtime_bindings_pkey PRIMARY KEY (id);

ALTER TABLE ONLY agent_runtime_events
    ADD CONSTRAINT agent_runtime_events_pkey PRIMARY KEY (agent_session_id, sequence);

ALTER TABLE ONLY agent_session_archives
    ADD CONSTRAINT agent_session_archives_pkey PRIMARY KEY (agent_session_id);

ALTER TABLE ONLY agent_sessions
    ADD CONSTRAINT agent_sessions_pkey PRIMARY KEY (id);

ALTER TABLE ONLY agent_sessions
    ADD CONSTRAINT agent_sessions_preview_id_key UNIQUE (preview_id);

ALTER TABLE ONLY agent_sessions
    ADD CONSTRAINT agent_sessions_task_run_id_key UNIQUE (task_run_id);

ALTER TABLE ONLY approval_decisions
    ADD CONSTRAINT approval_decisions_pkey PRIMARY KEY (id);

ALTER TABLE ONLY approvals
    ADD CONSTRAINT approvals_pkey PRIMARY KEY (id);

ALTER TABLE ONLY artifact_sources
    ADD CONSTRAINT artifact_sources_operation_id_key UNIQUE (operation_id);

ALTER TABLE ONLY artifact_sources
    ADD CONSTRAINT artifact_sources_pkey PRIMARY KEY (artifact_id);

ALTER TABLE ONLY artifacts
    ADD CONSTRAINT artifacts_pkey PRIMARY KEY (id);

ALTER TABLE ONLY asset_adoptions
    ADD CONSTRAINT asset_adoptions_pkey PRIMARY KEY (id);

ALTER TABLE ONLY asset_audience_members
    ADD CONSTRAINT asset_audience_members_pkey PRIMARY KEY (audience_id, bot_id, project_id);

ALTER TABLE ONLY asset_audiences
    ADD CONSTRAINT asset_audiences_kind_name_key UNIQUE (kind, name);

ALTER TABLE ONLY asset_audiences
    ADD CONSTRAINT asset_audiences_pkey PRIMARY KEY (id);

ALTER TABLE ONLY asset_evidence
    ADD CONSTRAINT asset_evidence_pkey PRIMARY KEY (id);

ALTER TABLE ONLY asset_feedback
    ADD CONSTRAINT asset_feedback_invocation_id_key UNIQUE (invocation_id);

ALTER TABLE ONLY asset_feedback
    ADD CONSTRAINT asset_feedback_pkey PRIMARY KEY (id);

ALTER TABLE ONLY asset_invocations
    ADD CONSTRAINT asset_invocations_pkey PRIMARY KEY (id);

ALTER TABLE ONLY asset_publications
    ADD CONSTRAINT asset_publications_audience_id_source_asset_id_target_proje_key UNIQUE (audience_id, source_asset_id, target_project);

ALTER TABLE ONLY asset_publications
    ADD CONSTRAINT asset_publications_pkey PRIMARY KEY (id);

ALTER TABLE ONLY asset_publications
    ADD CONSTRAINT asset_publications_public_asset_id_key UNIQUE (public_asset_id);

ALTER TABLE ONLY asset_reviews
    ADD CONSTRAINT asset_reviews_pkey PRIMARY KEY (id);

ALTER TABLE ONLY asset_share_requests
    ADD CONSTRAINT asset_share_requests_pkey PRIMARY KEY (id);

ALTER TABLE ONLY asset_share_requests
    ADD CONSTRAINT asset_share_requests_public_version_id_key UNIQUE (public_version_id);

ALTER TABLE ONLY asset_validation_evidence
    ADD CONSTRAINT asset_validation_evidence_pkey PRIMARY KEY (version_id, evidence_id);

ALTER TABLE ONLY asset_versions
    ADD CONSTRAINT asset_versions_asset_id_id_key UNIQUE (asset_id, id);

ALTER TABLE ONLY asset_versions
    ADD CONSTRAINT asset_versions_asset_id_version_number_key UNIQUE (asset_id, version_number);

ALTER TABLE ONLY asset_versions
    ADD CONSTRAINT asset_versions_pkey PRIMARY KEY (id);

ALTER TABLE ONLY automation_bot_limits
    ADD CONSTRAINT automation_bot_limits_pkey PRIMARY KEY (bot_id);

ALTER TABLE ONLY automation_project_limits
    ADD CONSTRAINT automation_project_limits_pkey PRIMARY KEY (project_id);

ALTER TABLE ONLY automation_runs
    ADD CONSTRAINT automation_runs_automation_id_trigger_key_key UNIQUE (automation_id, trigger_key);

ALTER TABLE ONLY automation_runs
    ADD CONSTRAINT automation_runs_pkey PRIMARY KEY (id);

ALTER TABLE ONLY automation_runs
    ADD CONSTRAINT automation_runs_task_id_key UNIQUE (task_id);

ALTER TABLE ONLY automation_settings
    ADD CONSTRAINT automation_settings_pkey PRIMARY KEY (owner_id);

ALTER TABLE ONLY automations
    ADD CONSTRAINT automations_pkey PRIMARY KEY (id);

ALTER TABLE ONLY binding_configuration_suggestions
    ADD CONSTRAINT binding_configuration_suggestions_pkey PRIMARY KEY (bot_id);

ALTER TABLE ONLY bot_agent_runtime_preferences
    ADD CONSTRAINT bot_agent_runtime_preferences_pkey PRIMARY KEY (owner_id, bot_id);

ALTER TABLE ONLY bot_memberships
    ADD CONSTRAINT bot_memberships_pkey PRIMARY KEY (bot_id, project_id);

ALTER TABLE ONLY bot_profile_versions
    ADD CONSTRAINT bot_profile_versions_bot_id_id_key UNIQUE (bot_id, id);

ALTER TABLE ONLY bot_profile_versions
    ADD CONSTRAINT bot_profile_versions_pkey PRIMARY KEY (id);

ALTER TABLE ONLY bot_workspace_bindings
    ADD CONSTRAINT bot_workspace_bindings_absolute_path_key UNIQUE (absolute_path);

ALTER TABLE ONLY bot_workspace_bindings
    ADD CONSTRAINT bot_workspace_bindings_bot_id_key UNIQUE (bot_id);

ALTER TABLE ONLY bot_workspace_bindings
    ADD CONSTRAINT bot_workspace_bindings_pkey PRIMARY KEY (id);

ALTER TABLE ONLY bot_workspace_bindings
    ADD CONSTRAINT bot_workspace_bindings_root_key_key UNIQUE (root_key);

ALTER TABLE ONLY bot_workspaces
    ADD CONSTRAINT bot_workspaces_pkey PRIMARY KEY (bot_id);

ALTER TABLE ONLY bots
    ADD CONSTRAINT bots_pkey PRIMARY KEY (id);

ALTER TABLE ONLY bots
    ADD CONSTRAINT bots_slug_key UNIQUE (slug);

ALTER TABLE ONLY capability_bindings
    ADD CONSTRAINT capability_bindings_id_owner_id_bot_id_capability_id_versio_key UNIQUE (id, owner_id, bot_id, capability_id, version, project_scope);

ALTER TABLE ONLY capability_bindings
    ADD CONSTRAINT capability_bindings_pkey PRIMARY KEY (id);

ALTER TABLE ONLY capability_evidence
    ADD CONSTRAINT capability_evidence_invocation_id_kind_source_ref_key UNIQUE (invocation_id, kind, source_ref);

ALTER TABLE ONLY capability_evidence
    ADD CONSTRAINT capability_evidence_pkey PRIMARY KEY (id);

ALTER TABLE ONLY capability_invocations
    ADD CONSTRAINT capability_invocations_owner_id_command_key_key UNIQUE (owner_id, command_key);

ALTER TABLE ONLY capability_invocations
    ADD CONSTRAINT capability_invocations_pkey PRIMARY KEY (id);

ALTER TABLE ONLY capability_invocations
    ADD CONSTRAINT capability_invocations_task_run_id_key UNIQUE (task_run_id);

ALTER TABLE ONLY capability_tool_grants
    ADD CONSTRAINT capability_tool_grants_pkey PRIMARY KEY (id);

ALTER TABLE ONLY capability_versions
    ADD CONSTRAINT capability_versions_pkey PRIMARY KEY (capability_id, version);

ALTER TABLE ONLY chat_invocations
    ADD CONSTRAINT chat_invocations_pkey PRIMARY KEY (id);

ALTER TABLE ONLY chat_invocations
    ADD CONSTRAINT chat_invocations_reply_message_id_key UNIQUE (reply_message_id);

ALTER TABLE ONLY chat_invocations
    ADD CONSTRAINT chat_invocations_user_message_id_bot_id_key UNIQUE (user_message_id, bot_id);

ALTER TABLE ONLY chat_threads
    ADD CONSTRAINT chat_threads_conversation_id_id_key UNIQUE (conversation_id, id);

ALTER TABLE ONLY chat_threads
    ADD CONSTRAINT chat_threads_conversation_id_root_message_id_key UNIQUE (conversation_id, root_message_id);

ALTER TABLE ONLY chat_threads
    ADD CONSTRAINT chat_threads_pkey PRIMARY KEY (id);

ALTER TABLE ONLY command_receipts
    ADD CONSTRAINT command_receipts_pkey PRIMARY KEY (key);

ALTER TABLE ONLY configuration_migration_archive
    ADD CONSTRAINT configuration_migration_archive_pkey PRIMARY KEY (record_type, source_key);

ALTER TABLE ONLY conversations
    ADD CONSTRAINT conversations_pkey PRIMARY KEY (id);

ALTER TABLE ONLY core_access_audit
    ADD CONSTRAINT core_access_audit_pkey PRIMARY KEY (id);

ALTER TABLE ONLY domain_extension_states
    ADD CONSTRAINT domain_extension_states_pkey PRIMARY KEY (owner_id, extension_id);

ALTER TABLE ONLY evaluation_cases
    ADD CONSTRAINT evaluation_cases_pkey PRIMARY KEY (id);

ALTER TABLE ONLY evaluation_results
    ADD CONSTRAINT evaluation_results_pkey PRIMARY KEY (run_id, case_id);

ALTER TABLE ONLY evaluation_runs
    ADD CONSTRAINT evaluation_runs_pkey PRIMARY KEY (id);

ALTER TABLE ONLY event_outbox
    ADD CONSTRAINT event_outbox_event_id_key UNIQUE (event_id);

ALTER TABLE ONLY event_outbox
    ADD CONSTRAINT event_outbox_pkey PRIMARY KEY (cursor);

ALTER TABLE ONLY historical_automation_settings
    ADD CONSTRAINT historical_automation_settings_pkey PRIMARY KEY (automation_id);

ALTER TABLE ONLY historical_chat_delivery_states
    ADD CONSTRAINT historical_chat_delivery_states_pkey PRIMARY KEY (message_id);

ALTER TABLE ONLY historical_task_modes
    ADD CONSTRAINT historical_task_modes_pkey PRIMARY KEY (task_id);

ALTER TABLE ONLY image_attachments
    ADD CONSTRAINT image_attachments_pkey PRIMARY KEY (id);

ALTER TABLE ONLY managed_dsh_plugins
    ADD CONSTRAINT managed_dsh_plugins_pkey PRIMARY KEY (name);

ALTER TABLE ONLY message_attachments
    ADD CONSTRAINT message_attachments_pkey PRIMARY KEY (id);

ALTER TABLE ONLY messages
    ADD CONSTRAINT messages_conversation_id_id_key UNIQUE (conversation_id, id);

ALTER TABLE ONLY messages
    ADD CONSTRAINT messages_conversation_id_sequence_key UNIQUE (conversation_id, sequence);

ALTER TABLE ONLY messages
    ADD CONSTRAINT messages_pkey PRIMARY KEY (id);

ALTER TABLE ONLY org_assets
    ADD CONSTRAINT org_assets_pkey PRIMARY KEY (id);

ALTER TABLE ONLY owner_projects
    ADD CONSTRAINT owner_projects_pkey PRIMARY KEY (owner_id, project_id);

ALTER TABLE ONLY owners
    ADD CONSTRAINT owners_pkey PRIMARY KEY (id);

ALTER TABLE ONLY pao_migrations
    ADD CONSTRAINT pao_migrations_pkey PRIMARY KEY (version);

ALTER TABLE ONLY project_answers
    ADD CONSTRAINT project_answers_pkey PRIMARY KEY (id);

ALTER TABLE ONLY project_answers
    ADD CONSTRAINT project_answers_supersedes_id_key UNIQUE (supersedes_id);

ALTER TABLE ONLY project_questions_gaps
    ADD CONSTRAINT project_questions_gaps_pkey PRIMARY KEY (id);

ALTER TABLE ONLY project_questions_gaps
    ADD CONSTRAINT project_questions_gaps_project_id_question_platform_target_version_key UNIQUE (project_id, question, platform, target_version);

ALTER TABLE ONLY plugin_sources
    ADD CONSTRAINT plugin_sources_pkey PRIMARY KEY (id);

ALTER TABLE ONLY plugin_sources
    ADD CONSTRAINT plugin_sources_url_key UNIQUE (url);

ALTER TABLE ONLY private_memories
    ADD CONSTRAINT private_memories_pkey PRIMARY KEY (id);

ALTER TABLE ONLY profile_drafts
    ADD CONSTRAINT profile_drafts_pkey PRIMARY KEY (bot_id);

ALTER TABLE ONLY profile_sandbox_tests
    ADD CONSTRAINT profile_sandbox_tests_bot_id_id_key UNIQUE (bot_id, id);

ALTER TABLE ONLY profile_sandbox_tests
    ADD CONSTRAINT profile_sandbox_tests_invocation_id_key UNIQUE (invocation_id);

ALTER TABLE ONLY profile_sandbox_tests
    ADD CONSTRAINT profile_sandbox_tests_pkey PRIMARY KEY (id);

ALTER TABLE ONLY projects
    ADD CONSTRAINT projects_pkey PRIMARY KEY (id);

ALTER TABLE ONLY reading_documents
    ADD CONSTRAINT reading_documents_pkey PRIMARY KEY (id);

ALTER TABLE ONLY reflection_reviews
    ADD CONSTRAINT reflection_reviews_pkey PRIMARY KEY (id);

ALTER TABLE ONLY reflection_reviews
    ADD CONSTRAINT reflection_reviews_trigger_key_key UNIQUE (trigger_key);

ALTER TABLE ONLY reflection_schedule
    ADD CONSTRAINT reflection_schedule_pkey PRIMARY KEY (id);

ALTER TABLE ONLY reflections
    ADD CONSTRAINT reflections_pkey PRIMARY KEY (id);

ALTER TABLE ONLY reflections
    ADD CONSTRAINT reflections_trigger_key_key UNIQUE (trigger_key);

ALTER TABLE ONLY requests
    ADD CONSTRAINT requests_id_project_id_key UNIQUE (id, project_id);

ALTER TABLE ONLY requests
    ADD CONSTRAINT requests_pkey PRIMARY KEY (id);

ALTER TABLE ONLY run_evidence
    ADD CONSTRAINT run_evidence_artifact_id_key UNIQUE (artifact_id);

ALTER TABLE ONLY run_evidence
    ADD CONSTRAINT run_evidence_pkey PRIMARY KEY (id);

ALTER TABLE ONLY runtime_adapter_registrations
    ADD CONSTRAINT runtime_adapter_registrations_pkey PRIMARY KEY (agent_type_id, adapter_id, connection_ref);

ALTER TABLE ONLY runtime_instances
    ADD CONSTRAINT runtime_instances_owner_id_instance_key_key UNIQUE (owner_id, instance_key);

ALTER TABLE ONLY runtime_instances
    ADD CONSTRAINT runtime_instances_pkey PRIMARY KEY (id);

ALTER TABLE ONLY task_dependencies
    ADD CONSTRAINT task_dependencies_pkey PRIMARY KEY (task_id, prerequisite_id);

ALTER TABLE ONLY task_requirements
    ADD CONSTRAINT task_requirements_pkey PRIMARY KEY (task_id);

ALTER TABLE ONLY task_runs
    ADD CONSTRAINT task_runs_pkey PRIMARY KEY (id);

ALTER TABLE ONLY task_runs
    ADD CONSTRAINT task_runs_task_id_attempt_key UNIQUE (task_id, attempt);

ALTER TABLE ONLY tasks
    ADD CONSTRAINT tasks_idempotency_key_key UNIQUE (idempotency_key);

ALTER TABLE ONLY tasks
    ADD CONSTRAINT tasks_pkey PRIMARY KEY (id);

ALTER TABLE ONLY chat_deliveries
    ADD CONSTRAINT text_jobs_invocation_id_key UNIQUE (invocation_id);

ALTER TABLE ONLY chat_deliveries
    ADD CONSTRAINT text_jobs_pkey PRIMARY KEY (message_id);

ALTER TABLE ONLY worker_liveness
    ADD CONSTRAINT worker_liveness_pkey PRIMARY KEY (name);

ALTER TABLE ONLY workspace_artifact_shares
    ADD CONSTRAINT workspace_artifact_shares_pkey PRIMARY KEY (artifact_id);

ALTER TABLE ONLY workspace_file_capabilities
    ADD CONSTRAINT workspace_file_capabilities_pkey PRIMARY KEY (digest);

ALTER TABLE ONLY workspace_file_operations
    ADD CONSTRAINT workspace_file_operations_pkey PRIMARY KEY (id);

ALTER TABLE ONLY workspace_file_stages
    ADD CONSTRAINT workspace_file_stages_pkey PRIMARY KEY (id);

ALTER TABLE ONLY workspace_migrations
    ADD CONSTRAINT workspace_migrations_pkey PRIMARY KEY (id);

ALTER TABLE ONLY workspace_trash
    ADD CONSTRAINT workspace_trash_pkey PRIMARY KEY (id);

CREATE UNIQUE INDEX active_adoption ON asset_adoptions USING btree (asset_id, bot_id, project_id) WHERE (ended_at IS NULL);

CREATE UNIQUE INDEX agent_event_source_once ON agent_runtime_events USING btree (invocation_id, source_event_key) WHERE (source_event_key IS NOT NULL);

CREATE INDEX aggregate_events ON event_outbox USING btree (aggregate_type, aggregate_id, cursor);

CREATE INDEX asset_latest_review ON asset_reviews USING btree (version_id, id DESC);

CREATE INDEX automation_history ON automation_runs USING btree (automation_id, created_at DESC);

CREATE UNIQUE INDEX bot_default_conversation ON conversations USING btree (owner_id, bot_id) WHERE is_default;

CREATE UNIQUE INDEX capability_one_active_scope ON capability_bindings USING btree (owner_id, bot_id, project_id, capability_id) NULLS NOT DISTINCT WHERE (revoked_at IS NULL);

CREATE UNIQUE INDEX capability_tool_active ON capability_tool_grants USING btree (binding_id, tool_id) WHERE (revoked_at IS NULL);

CREATE UNIQUE INDEX chat_client_messages ON messages USING btree (conversation_id, client_message_id) WHERE (client_message_id IS NOT NULL);

CREATE INDEX chat_deliveries_queue ON chat_deliveries USING btree (created_at) WHERE (status = 'queued'::text);

CREATE UNIQUE INDEX chat_session_generation ON agent_sessions USING btree (conversation_id, bot_id, scope_key, generation) WHERE (kind = 'chat'::text);

CREATE INDEX chat_thread_messages ON messages USING btree (thread_id, sequence) WHERE (thread_id IS NOT NULL);

CREATE INDEX eval_scope ON evaluation_runs USING btree (project_id, bot_id, suite, created_at DESC);

CREATE INDEX image_pending ON image_attachments USING btree (created_at) WHERE (message_id IS NULL);

CREATE UNIQUE INDEX invocation_claim_token ON agent_invocations USING btree (claim_token) WHERE (claim_token IS NOT NULL);

CREATE INDEX memory_recall ON private_memories USING btree (bot_id, project_id, status, created_at);

CREATE UNIQUE INDEX native_session_mapping ON agent_sessions USING btree (runtime_instance_id, native_session_id) WHERE (native_session_id IS NOT NULL);

CREATE UNIQUE INDEX one_memory_correction ON private_memories USING btree (supersedes_id) WHERE (supersedes_id IS NOT NULL);

CREATE UNIQUE INDEX open_chat_scope ON agent_sessions USING btree (conversation_id, bot_id, scope_key) WHERE ((closed_at IS NULL) AND (kind = 'chat'::text));

CREATE INDEX pending_agent_invocations ON agent_invocations USING btree (agent_session_id, created_at, id) WHERE (status = ANY (ARRAY['queued'::text, 'running'::text, 'unknown_outcome'::text]));

CREATE INDEX pending_delivery ON event_outbox USING btree (available_at, cursor) WHERE ((delivered_at IS NULL) AND (NOT dead_letter));

CREATE UNIQUE INDEX profile_preview_version ON bot_profile_versions USING btree (bot_id, version_number) WHERE is_preview;

CREATE UNIQUE INDEX profile_published_version ON bot_profile_versions USING btree (bot_id, version_number) WHERE (NOT is_preview);

CREATE INDEX project_answer_lookup ON project_answers USING btree (project_id, project_question_key(question), platform, target_version);

CREATE INDEX project_gap_lookup ON project_questions_gaps USING btree (project_id, project_question_key(question), platform, target_version);

CREATE UNIQUE INDEX project_answer_revision ON project_answers USING btree (project_id, question, platform, target_version, revision);

CREATE UNIQUE INDEX runtime_instances_owner_id ON runtime_instances USING btree (owner_id, id);

CREATE INDEX sandbox_queue ON profile_sandbox_tests USING btree (created_at) WHERE (status = 'queued'::text);

CREATE UNIQUE INDEX session_claim_token ON agent_sessions USING btree (lease_id) WHERE (lease_id IS NOT NULL);

CREATE INDEX sessions_by_bot ON agent_sessions USING btree (bot_id, project_id, last_activity_at DESC);

CREATE INDEX share_requests_target ON asset_share_requests USING btree (target_project, status);

CREATE INDEX significant_events ON event_outbox USING btree (event_type, cursor);

CREATE INDEX task_assignee ON tasks USING btree (assignee_bot_id, status);

CREATE INDEX task_queue ON tasks USING btree (status, priority DESC, created_at);

CREATE UNIQUE INDEX unique_run_deliverable ON artifacts USING btree (run_id, name) WHERE (artifact_type <> 'workspace_file'::text);

CREATE INDEX workspace_activity ON workspace_file_operations USING btree (binding_id, project_id, created_at DESC);

CREATE TRIGGER access_audit_immutable BEFORE DELETE OR UPDATE ON core_access_audit FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER activity_immutable BEFORE DELETE OR UPDATE ON activities FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER agent_runtime_binding_identity_immutable BEFORE UPDATE OF id, owner_id, bot_id, runtime_instance_id ON agent_runtime_bindings FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER agent_runtime_binding_versions_immutable BEFORE DELETE OR UPDATE ON agent_runtime_binding_versions FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER approval_decision_immutable BEFORE DELETE OR UPDATE ON approval_decisions FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER approval_scope_immutable BEFORE UPDATE OF id, owner_id, bot_id, project_id, action, resource_type, resource_id, resource_version, parameters, digest, summary, reason, risk, execute_after, expires_at, created_at ON approvals FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER artifact_immutable BEFORE DELETE OR UPDATE ON artifacts FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER attachment_immutable BEFORE DELETE OR UPDATE ON message_attachments FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER capability_binding_identity BEFORE UPDATE OF id, owner_id, bot_id, project_id, capability_id, version, actions, granted_at, grant_reason ON capability_bindings FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER capability_evidence_immutable BEFORE DELETE OR UPDATE ON capability_evidence FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER capability_invocation_input BEFORE UPDATE OF id, owner_id, bot_id, project_id, actor, action, capability_id, version, binding_id, tool_grant_id, conversation_id, user_message_id, task_run_id, parent_id, approval_id, attempt, command_key, input_digest, input ON capability_invocations FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER capability_version_immutable BEFORE DELETE OR UPDATE ON capability_versions FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER case_immutable BEFORE DELETE OR UPDATE ON evaluation_cases FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER configuration_migration_archive_immutable BEFORE DELETE OR UPDATE ON configuration_migration_archive FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER eval_history_immutable BEFORE DELETE OR UPDATE ON evaluation_runs FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER eval_results_immutable BEFORE DELETE OR UPDATE ON evaluation_results FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER event_payload_immutable BEFORE UPDATE OF cursor, event_id, event_type, schema_version, aggregate_type, aggregate_id, occurred_at, actor, project_id, scope, correlation_id, payload ON event_outbox FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER fixed_invocation_evidence BEFORE UPDATE ON agent_invocations FOR EACH ROW EXECUTE FUNCTION pao_fix_invocation_input();

CREATE TRIGGER fixed_session_binding BEFORE UPDATE ON agent_sessions FOR EACH ROW EXECUTE FUNCTION pao_fix_session_binding();

CREATE TRIGGER historical_automation_settings_immutable BEFORE DELETE OR UPDATE ON historical_automation_settings FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER historical_chat_state_immutable BEFORE DELETE OR UPDATE ON historical_chat_delivery_states FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER historical_task_mode_immutable BEFORE DELETE OR UPDATE ON historical_task_modes FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER immutable_agent_events BEFORE DELETE OR UPDATE ON agent_runtime_events FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER immutable_agent_preview_scope BEFORE UPDATE OF preview_id ON agent_sessions FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER immutable_agent_scope BEFORE UPDATE OF id, owner_id, bot_id, project_id, kind, scope_key, conversation_id, task_run_id, generation, profile_version_id, context_snapshot_id, context_snapshot, context_start_sequence, title ON agent_sessions FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER immutable_artifact_sources BEFORE DELETE OR UPDATE ON artifact_sources FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER immutable_asset_evidence BEFORE DELETE OR UPDATE ON asset_evidence FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER immutable_asset_feedback BEFORE DELETE OR UPDATE ON asset_feedback FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER immutable_asset_invocation BEFORE DELETE OR UPDATE ON asset_invocations FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER immutable_asset_review BEFORE DELETE OR UPDATE ON asset_reviews FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER immutable_asset_version BEFORE DELETE OR UPDATE ON asset_versions FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER immutable_file_operations BEFORE DELETE OR UPDATE ON workspace_file_operations FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER immutable_invocation_input BEFORE UPDATE OF agent_session_id, chat_invocation_id, user_message_id, assistant_message_id, idempotency_key, attempt, input_digest, request ON agent_invocations FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER immutable_pinned_source_modes BEFORE UPDATE OF source_modes ON workspace_migrations FOR EACH ROW WHEN ((old.source_modes <> '{}'::jsonb)) EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER immutable_validation_link BEFORE DELETE OR UPDATE ON asset_validation_evidence FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER immutable_workspace_plan BEFORE UPDATE OF binding_id, base_generation, previous, sources, target_parent, target_name, manifest, source_hash ON workspace_migrations FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER profile_immutable BEFORE DELETE OR UPDATE ON bot_profile_versions FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER project_answer_immutable BEFORE DELETE OR UPDATE ON project_answers FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER reading_immutable BEFORE DELETE OR UPDATE ON reading_documents FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER run_evidence_history BEFORE DELETE OR UPDATE ON run_evidence FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER run_snapshot_immutable BEFORE UPDATE OF task_id, attempt, runtime_adapter, runtime_session_ref, profile_version_id, input_snapshot ON task_runs FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER workspace_archive_time BEFORE UPDATE OF status ON bot_workspace_bindings FOR EACH ROW EXECUTE FUNCTION pao_workspace_archived_at();

CREATE TRIGGER workspace_lifecycle AFTER INSERT OR UPDATE OF lifecycle ON bots FOR EACH ROW EXECUTE FUNCTION pao_workspace_lifecycle();

ALTER TABLE ONLY activities
    ADD CONSTRAINT activities_event_id_fkey FOREIGN KEY (event_id) REFERENCES event_outbox(event_id);

ALTER TABLE ONLY adoption_requests
    ADD CONSTRAINT adoption_requests_asset_id_fkey FOREIGN KEY (asset_id) REFERENCES org_assets(id);

ALTER TABLE ONLY adoption_requests
    ADD CONSTRAINT adoption_requests_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY adoption_requests
    ADD CONSTRAINT adoption_requests_expected_adoption_id_fkey FOREIGN KEY (expected_adoption_id) REFERENCES asset_adoptions(id);

ALTER TABLE ONLY adoption_requests
    ADD CONSTRAINT adoption_requests_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY adoption_requests
    ADD CONSTRAINT adoption_requests_version_id_fkey FOREIGN KEY (version_id) REFERENCES asset_versions(id);

ALTER TABLE ONLY agent_invocations
    ADD CONSTRAINT agent_invocations_agent_session_id_fkey FOREIGN KEY (agent_session_id) REFERENCES agent_sessions(id);

ALTER TABLE ONLY agent_invocations
    ADD CONSTRAINT agent_invocations_assistant_message_id_fkey FOREIGN KEY (assistant_message_id) REFERENCES messages(id);

ALTER TABLE ONLY agent_invocations
    ADD CONSTRAINT agent_invocations_chat_invocation_id_fkey FOREIGN KEY (chat_invocation_id) REFERENCES chat_invocations(id);

ALTER TABLE ONLY agent_invocations
    ADD CONSTRAINT agent_invocations_user_message_id_fkey FOREIGN KEY (user_message_id) REFERENCES messages(id);

ALTER TABLE ONLY agent_runtime_binding_versions
    ADD CONSTRAINT agent_runtime_binding_versions_binding_id_restored_from_id_fkey FOREIGN KEY (binding_id, restored_from_id) REFERENCES agent_runtime_binding_versions(binding_id, id);

ALTER TABLE ONLY agent_runtime_binding_versions
    ADD CONSTRAINT agent_runtime_binding_versions_created_by_fkey FOREIGN KEY (created_by) REFERENCES owners(id);

ALTER TABLE ONLY agent_runtime_binding_versions
    ADD CONSTRAINT agent_runtime_binding_versions_owner_id_bot_id_binding_id_fkey FOREIGN KEY (owner_id, bot_id, binding_id) REFERENCES agent_runtime_bindings(owner_id, bot_id, id);

ALTER TABLE ONLY agent_runtime_bindings
    ADD CONSTRAINT agent_runtime_bindings_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY agent_runtime_bindings
    ADD CONSTRAINT agent_runtime_bindings_id_active_version_id_fkey FOREIGN KEY (id, active_version_id) REFERENCES agent_runtime_binding_versions(binding_id, id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE ONLY agent_runtime_bindings
    ADD CONSTRAINT agent_runtime_bindings_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES owners(id);

ALTER TABLE ONLY agent_runtime_bindings
    ADD CONSTRAINT agent_runtime_bindings_owner_id_runtime_instance_id_fkey FOREIGN KEY (owner_id, runtime_instance_id) REFERENCES runtime_instances(owner_id, id);

ALTER TABLE ONLY agent_runtime_events
    ADD CONSTRAINT agent_runtime_events_agent_session_id_fkey FOREIGN KEY (agent_session_id) REFERENCES agent_sessions(id);

ALTER TABLE ONLY agent_runtime_events
    ADD CONSTRAINT agent_runtime_events_invocation_id_agent_session_id_fkey FOREIGN KEY (invocation_id, agent_session_id) REFERENCES agent_invocations(id, agent_session_id);

ALTER TABLE ONLY agent_runtime_events
    ADD CONSTRAINT agent_runtime_events_invocation_id_fkey FOREIGN KEY (invocation_id) REFERENCES agent_invocations(id);

ALTER TABLE ONLY agent_session_archives
    ADD CONSTRAINT agent_session_archives_agent_session_id_fkey FOREIGN KEY (agent_session_id) REFERENCES agent_sessions(id);

ALTER TABLE ONLY agent_sessions
    ADD CONSTRAINT agent_sessions_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY agent_sessions
    ADD CONSTRAINT agent_sessions_bot_id_preview_id_fkey FOREIGN KEY (bot_id, preview_id) REFERENCES profile_sandbox_tests(bot_id, id);

ALTER TABLE ONLY agent_sessions
    ADD CONSTRAINT agent_sessions_bot_id_profile_version_id_fkey FOREIGN KEY (bot_id, profile_version_id) REFERENCES bot_profile_versions(bot_id, id);

ALTER TABLE ONLY agent_sessions
    ADD CONSTRAINT agent_sessions_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES conversations(id);

ALTER TABLE ONLY agent_sessions
    ADD CONSTRAINT agent_sessions_owner_id_bot_id_runtime_binding_version_id_fkey FOREIGN KEY (owner_id, bot_id, runtime_binding_version_id) REFERENCES agent_runtime_binding_versions(owner_id, bot_id, id);

ALTER TABLE ONLY agent_sessions
    ADD CONSTRAINT agent_sessions_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES owners(id);

ALTER TABLE ONLY agent_sessions
    ADD CONSTRAINT agent_sessions_owner_id_runtime_instance_id_fkey FOREIGN KEY (owner_id, runtime_instance_id) REFERENCES runtime_instances(owner_id, id);

ALTER TABLE ONLY agent_sessions
    ADD CONSTRAINT agent_sessions_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY agent_sessions
    ADD CONSTRAINT agent_sessions_task_run_id_fkey FOREIGN KEY (task_run_id) REFERENCES task_runs(id);

ALTER TABLE ONLY agent_sessions
    ADD CONSTRAINT agent_sessions_workspace_binding_id_fkey FOREIGN KEY (workspace_binding_id) REFERENCES bot_workspace_bindings(id);

ALTER TABLE ONLY approval_decisions
    ADD CONSTRAINT approval_decisions_actor_fkey FOREIGN KEY (actor) REFERENCES owners(id);

ALTER TABLE ONLY approval_decisions
    ADD CONSTRAINT approval_decisions_approval_id_fkey FOREIGN KEY (approval_id) REFERENCES approvals(id);

ALTER TABLE ONLY approvals
    ADD CONSTRAINT approvals_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY approvals
    ADD CONSTRAINT approvals_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES owners(id);

ALTER TABLE ONLY approvals
    ADD CONSTRAINT approvals_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY artifact_sources
    ADD CONSTRAINT artifact_sources_artifact_id_fkey FOREIGN KEY (artifact_id) REFERENCES artifacts(id);

ALTER TABLE ONLY artifact_sources
    ADD CONSTRAINT artifact_sources_binding_id_fkey FOREIGN KEY (binding_id) REFERENCES bot_workspace_bindings(id);

ALTER TABLE ONLY artifact_sources
    ADD CONSTRAINT artifact_sources_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY artifact_sources
    ADD CONSTRAINT artifact_sources_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES conversations(id);

ALTER TABLE ONLY artifact_sources
    ADD CONSTRAINT artifact_sources_invocation_id_fkey FOREIGN KEY (invocation_id) REFERENCES agent_invocations(id);

ALTER TABLE ONLY artifact_sources
    ADD CONSTRAINT artifact_sources_message_id_fkey FOREIGN KEY (message_id) REFERENCES messages(id);

ALTER TABLE ONLY artifact_sources
    ADD CONSTRAINT artifact_sources_operation_id_fkey FOREIGN KEY (operation_id) REFERENCES workspace_file_operations(id);

ALTER TABLE ONLY artifact_sources
    ADD CONSTRAINT artifact_sources_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES owners(id);

ALTER TABLE ONLY artifact_sources
    ADD CONSTRAINT artifact_sources_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY artifact_sources
    ADD CONSTRAINT artifact_sources_session_id_fkey FOREIGN KEY (session_id) REFERENCES agent_sessions(id);

ALTER TABLE ONLY artifact_sources
    ADD CONSTRAINT artifact_sources_supersedes_artifact_id_fkey FOREIGN KEY (supersedes_artifact_id) REFERENCES artifacts(id);

ALTER TABLE ONLY artifact_sources
    ADD CONSTRAINT artifact_sources_task_run_id_fkey FOREIGN KEY (task_run_id) REFERENCES task_runs(id);

ALTER TABLE ONLY artifacts
    ADD CONSTRAINT artifacts_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY artifacts
    ADD CONSTRAINT artifacts_run_id_fkey FOREIGN KEY (run_id) REFERENCES task_runs(id);

ALTER TABLE ONLY artifacts
    ADD CONSTRAINT artifacts_task_id_fkey FOREIGN KEY (task_id) REFERENCES tasks(id);

ALTER TABLE ONLY asset_adoptions
    ADD CONSTRAINT asset_adoptions_asset_id_fkey FOREIGN KEY (asset_id) REFERENCES org_assets(id);

ALTER TABLE ONLY asset_adoptions
    ADD CONSTRAINT asset_adoptions_asset_id_version_id_fkey FOREIGN KEY (asset_id, version_id) REFERENCES asset_versions(asset_id, id);

ALTER TABLE ONLY asset_adoptions
    ADD CONSTRAINT asset_adoptions_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY asset_adoptions
    ADD CONSTRAINT asset_adoptions_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY asset_adoptions
    ADD CONSTRAINT asset_adoptions_replaces_id_fkey FOREIGN KEY (replaces_id) REFERENCES asset_adoptions(id);

ALTER TABLE ONLY asset_audience_members
    ADD CONSTRAINT asset_audience_members_audience_id_fkey FOREIGN KEY (audience_id) REFERENCES asset_audiences(id);

ALTER TABLE ONLY asset_audience_members
    ADD CONSTRAINT asset_audience_members_bot_id_project_id_fkey FOREIGN KEY (bot_id, project_id) REFERENCES bot_memberships(bot_id, project_id) ON DELETE CASCADE;

ALTER TABLE ONLY asset_evidence
    ADD CONSTRAINT asset_evidence_confirmed_by_fkey FOREIGN KEY (confirmed_by) REFERENCES owners(id);

ALTER TABLE ONLY asset_evidence
    ADD CONSTRAINT asset_evidence_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY asset_feedback
    ADD CONSTRAINT asset_feedback_evidence_id_fkey FOREIGN KEY (evidence_id) REFERENCES asset_evidence(id);

ALTER TABLE ONLY asset_feedback
    ADD CONSTRAINT asset_feedback_invocation_id_fkey FOREIGN KEY (invocation_id) REFERENCES asset_invocations(id);

ALTER TABLE ONLY asset_invocations
    ADD CONSTRAINT asset_invocations_adoption_id_fkey FOREIGN KEY (adoption_id) REFERENCES asset_adoptions(id);

ALTER TABLE ONLY asset_invocations
    ADD CONSTRAINT asset_invocations_task_id_fkey FOREIGN KEY (task_id) REFERENCES tasks(id);

ALTER TABLE ONLY asset_publications
    ADD CONSTRAINT asset_publications_audience_id_fkey FOREIGN KEY (audience_id) REFERENCES asset_audiences(id);

ALTER TABLE ONLY asset_publications
    ADD CONSTRAINT asset_publications_public_asset_id_fkey FOREIGN KEY (public_asset_id) REFERENCES org_assets(id);

ALTER TABLE ONLY asset_publications
    ADD CONSTRAINT asset_publications_source_asset_id_fkey FOREIGN KEY (source_asset_id) REFERENCES org_assets(id);

ALTER TABLE ONLY asset_publications
    ADD CONSTRAINT asset_publications_target_project_fkey FOREIGN KEY (target_project) REFERENCES projects(id);

ALTER TABLE ONLY asset_reviews
    ADD CONSTRAINT asset_reviews_reviewer_fkey FOREIGN KEY (reviewer) REFERENCES owners(id);

ALTER TABLE ONLY asset_reviews
    ADD CONSTRAINT asset_reviews_version_id_fkey FOREIGN KEY (version_id) REFERENCES asset_versions(id);

ALTER TABLE ONLY asset_share_requests
    ADD CONSTRAINT asset_share_requests_audience_id_fkey FOREIGN KEY (audience_id) REFERENCES asset_audiences(id);

ALTER TABLE ONLY asset_share_requests
    ADD CONSTRAINT asset_share_requests_public_version_id_fkey FOREIGN KEY (public_version_id) REFERENCES asset_versions(id);

ALTER TABLE ONLY asset_share_requests
    ADD CONSTRAINT asset_share_requests_source_artifact_id_fkey FOREIGN KEY (source_artifact_id) REFERENCES artifacts(id);

ALTER TABLE ONLY asset_share_requests
    ADD CONSTRAINT asset_share_requests_source_version_id_fkey FOREIGN KEY (source_version_id) REFERENCES asset_versions(id);

ALTER TABLE ONLY asset_share_requests
    ADD CONSTRAINT asset_share_requests_steward_bot_id_fkey FOREIGN KEY (steward_bot_id) REFERENCES bots(id);

ALTER TABLE ONLY asset_share_requests
    ADD CONSTRAINT asset_share_requests_target_artifact_id_fkey FOREIGN KEY (target_artifact_id) REFERENCES artifacts(id);

ALTER TABLE ONLY asset_share_requests
    ADD CONSTRAINT asset_share_requests_target_project_fkey FOREIGN KEY (target_project) REFERENCES projects(id);

ALTER TABLE ONLY asset_validation_evidence
    ADD CONSTRAINT asset_validation_evidence_evidence_id_fkey FOREIGN KEY (evidence_id) REFERENCES asset_evidence(id);

ALTER TABLE ONLY asset_validation_evidence
    ADD CONSTRAINT asset_validation_evidence_version_id_fkey FOREIGN KEY (version_id) REFERENCES asset_versions(id);

ALTER TABLE ONLY asset_versions
    ADD CONSTRAINT asset_versions_asset_id_fkey FOREIGN KEY (asset_id) REFERENCES org_assets(id);

ALTER TABLE ONLY automation_bot_limits
    ADD CONSTRAINT automation_bot_limits_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY automation_project_limits
    ADD CONSTRAINT automation_project_limits_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY automation_runs
    ADD CONSTRAINT automation_runs_automation_id_fkey FOREIGN KEY (automation_id) REFERENCES automations(id);

ALTER TABLE ONLY automation_runs
    ADD CONSTRAINT automation_runs_source_event_id_fkey FOREIGN KEY (source_event_id) REFERENCES event_outbox(event_id);

ALTER TABLE ONLY automation_runs
    ADD CONSTRAINT automation_runs_task_id_fkey FOREIGN KEY (task_id) REFERENCES tasks(id);

ALTER TABLE ONLY automation_settings
    ADD CONSTRAINT automation_settings_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES owners(id);

ALTER TABLE ONLY automations
    ADD CONSTRAINT automations_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY automations
    ADD CONSTRAINT automations_capability_binding_id_fkey FOREIGN KEY (capability_binding_id) REFERENCES capability_bindings(id);

ALTER TABLE ONLY automations
    ADD CONSTRAINT automations_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES owners(id);

ALTER TABLE ONLY automations
    ADD CONSTRAINT automations_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY binding_configuration_suggestions
    ADD CONSTRAINT binding_configuration_suggestions_applied_version_id_fkey FOREIGN KEY (applied_version_id) REFERENCES agent_runtime_binding_versions(id);

ALTER TABLE ONLY binding_configuration_suggestions
    ADD CONSTRAINT binding_configuration_suggestions_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY bot_agent_runtime_preferences
    ADD CONSTRAINT bot_agent_runtime_preferences_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY bot_agent_runtime_preferences
    ADD CONSTRAINT bot_agent_runtime_preferences_owner_id_bot_id_backup_bindi_fkey FOREIGN KEY (owner_id, bot_id, backup_binding_id) REFERENCES agent_runtime_bindings(owner_id, bot_id, id);

ALTER TABLE ONLY bot_agent_runtime_preferences
    ADD CONSTRAINT bot_agent_runtime_preferences_owner_id_bot_id_default_bind_fkey FOREIGN KEY (owner_id, bot_id, default_binding_id) REFERENCES agent_runtime_bindings(owner_id, bot_id, id);

ALTER TABLE ONLY bot_agent_runtime_preferences
    ADD CONSTRAINT bot_agent_runtime_preferences_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES owners(id);

ALTER TABLE ONLY bot_memberships
    ADD CONSTRAINT bot_memberships_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY bot_memberships
    ADD CONSTRAINT bot_memberships_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY bot_profile_versions
    ADD CONSTRAINT bot_profile_versions_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY bot_profile_versions
    ADD CONSTRAINT bot_profile_versions_bot_id_restored_from_id_fkey FOREIGN KEY (bot_id, restored_from_id) REFERENCES bot_profile_versions(bot_id, id);

ALTER TABLE ONLY bot_profile_versions
    ADD CONSTRAINT bot_profile_versions_created_by_fkey FOREIGN KEY (created_by) REFERENCES owners(id);

ALTER TABLE ONLY bot_workspace_bindings
    ADD CONSTRAINT bot_workspace_bindings_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY bot_workspace_bindings
    ADD CONSTRAINT bot_workspace_bindings_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES owners(id);

ALTER TABLE ONLY bot_workspaces
    ADD CONSTRAINT bot_workspaces_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY bots
    ADD CONSTRAINT bots_id_current_profile_version_id_fkey FOREIGN KEY (id, current_profile_version_id) REFERENCES bot_profile_versions(bot_id, id);

ALTER TABLE ONLY capability_bindings
    ADD CONSTRAINT capability_bindings_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY capability_bindings
    ADD CONSTRAINT capability_bindings_capability_id_version_fkey FOREIGN KEY (capability_id, version) REFERENCES capability_versions(capability_id, version);

ALTER TABLE ONLY capability_bindings
    ADD CONSTRAINT capability_bindings_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES owners(id);

ALTER TABLE ONLY capability_bindings
    ADD CONSTRAINT capability_bindings_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY capability_evidence
    ADD CONSTRAINT capability_evidence_invocation_id_fkey FOREIGN KEY (invocation_id) REFERENCES capability_invocations(id);

ALTER TABLE ONLY capability_invocations
    ADD CONSTRAINT capability_invocations_approval_id_fkey FOREIGN KEY (approval_id) REFERENCES approvals(id);

ALTER TABLE ONLY capability_invocations
    ADD CONSTRAINT capability_invocations_binding_id_owner_id_bot_id_capabili_fkey FOREIGN KEY (binding_id, owner_id, bot_id, capability_id, version, project_scope) REFERENCES capability_bindings(id, owner_id, bot_id, capability_id, version, project_scope);

ALTER TABLE ONLY capability_invocations
    ADD CONSTRAINT capability_invocations_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY capability_invocations
    ADD CONSTRAINT capability_invocations_capability_id_version_fkey FOREIGN KEY (capability_id, version) REFERENCES capability_versions(capability_id, version);

ALTER TABLE ONLY capability_invocations
    ADD CONSTRAINT capability_invocations_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES conversations(id);

ALTER TABLE ONLY capability_invocations
    ADD CONSTRAINT capability_invocations_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES owners(id);

ALTER TABLE ONLY capability_invocations
    ADD CONSTRAINT capability_invocations_parent_id_fkey FOREIGN KEY (parent_id) REFERENCES capability_invocations(id);

ALTER TABLE ONLY capability_invocations
    ADD CONSTRAINT capability_invocations_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY capability_invocations
    ADD CONSTRAINT capability_invocations_task_run_id_fkey FOREIGN KEY (task_run_id) REFERENCES task_runs(id);

ALTER TABLE ONLY capability_invocations
    ADD CONSTRAINT capability_invocations_tool_grant_id_fkey FOREIGN KEY (tool_grant_id) REFERENCES capability_tool_grants(id);

ALTER TABLE ONLY capability_invocations
    ADD CONSTRAINT capability_invocations_user_message_id_fkey FOREIGN KEY (user_message_id) REFERENCES messages(id);

ALTER TABLE ONLY capability_tool_grants
    ADD CONSTRAINT capability_tool_grants_binding_id_fkey FOREIGN KEY (binding_id) REFERENCES capability_bindings(id);

ALTER TABLE ONLY chat_invocations
    ADD CONSTRAINT chat_invocations_agent_invocation_id_fkey FOREIGN KEY (agent_invocation_id) REFERENCES agent_invocations(id);

ALTER TABLE ONLY chat_invocations
    ADD CONSTRAINT chat_invocations_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY chat_invocations
    ADD CONSTRAINT chat_invocations_bot_id_profile_version_id_fkey FOREIGN KEY (bot_id, profile_version_id) REFERENCES bot_profile_versions(bot_id, id);

ALTER TABLE ONLY chat_invocations
    ADD CONSTRAINT chat_invocations_capability_invocation_id_fkey FOREIGN KEY (capability_invocation_id) REFERENCES capability_invocations(id);

ALTER TABLE ONLY chat_invocations
    ADD CONSTRAINT chat_invocations_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES conversations(id);

ALTER TABLE ONLY chat_invocations
    ADD CONSTRAINT chat_invocations_conversation_id_reply_message_id_fkey FOREIGN KEY (conversation_id, reply_message_id) REFERENCES messages(conversation_id, id);

ALTER TABLE ONLY chat_invocations
    ADD CONSTRAINT chat_invocations_conversation_id_user_message_id_fkey FOREIGN KEY (conversation_id, user_message_id) REFERENCES messages(conversation_id, id);

ALTER TABLE ONLY chat_threads
    ADD CONSTRAINT chat_threads_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES conversations(id);

ALTER TABLE ONLY chat_threads
    ADD CONSTRAINT chat_threads_conversation_id_root_message_id_fkey FOREIGN KEY (conversation_id, root_message_id) REFERENCES messages(conversation_id, id);

ALTER TABLE ONLY chat_threads
    ADD CONSTRAINT chat_threads_profile_version_id_fkey FOREIGN KEY (profile_version_id) REFERENCES bot_profile_versions(id);

ALTER TABLE ONLY conversations
    ADD CONSTRAINT conversations_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY conversations
    ADD CONSTRAINT conversations_bot_id_profile_version_id_fkey FOREIGN KEY (bot_id, profile_version_id) REFERENCES bot_profile_versions(bot_id, id);

ALTER TABLE ONLY conversations
    ADD CONSTRAINT conversations_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES owners(id);

ALTER TABLE ONLY conversations
    ADD CONSTRAINT conversations_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY domain_extension_states
    ADD CONSTRAINT domain_extension_states_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES owners(id);

ALTER TABLE ONLY evaluation_cases
    ADD CONSTRAINT evaluation_cases_asset_id_fkey FOREIGN KEY (asset_id) REFERENCES org_assets(id);

ALTER TABLE ONLY evaluation_cases
    ADD CONSTRAINT evaluation_cases_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY evaluation_cases
    ADD CONSTRAINT evaluation_cases_capability_id_capability_version_fkey FOREIGN KEY (capability_id, capability_version) REFERENCES capability_versions(capability_id, version) MATCH FULL;

ALTER TABLE ONLY evaluation_cases
    ADD CONSTRAINT evaluation_cases_created_by_fkey FOREIGN KEY (created_by) REFERENCES owners(id);

ALTER TABLE ONLY evaluation_cases
    ADD CONSTRAINT evaluation_cases_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY evaluation_results
    ADD CONSTRAINT evaluation_results_capability_invocation_id_fkey FOREIGN KEY (capability_invocation_id) REFERENCES capability_invocations(id);

ALTER TABLE ONLY evaluation_results
    ADD CONSTRAINT evaluation_results_case_id_fkey FOREIGN KEY (case_id) REFERENCES evaluation_cases(id);

ALTER TABLE ONLY evaluation_results
    ADD CONSTRAINT evaluation_results_run_id_fkey FOREIGN KEY (run_id) REFERENCES evaluation_runs(id);

ALTER TABLE ONLY evaluation_runs
    ADD CONSTRAINT evaluation_runs_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY evaluation_runs
    ADD CONSTRAINT evaluation_runs_profile_version_id_fkey FOREIGN KEY (profile_version_id) REFERENCES bot_profile_versions(id);

ALTER TABLE ONLY evaluation_runs
    ADD CONSTRAINT evaluation_runs_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY evaluation_runs
    ADD CONSTRAINT evaluation_runs_skill_version_id_fkey FOREIGN KEY (skill_version_id) REFERENCES asset_versions(id);

ALTER TABLE ONLY event_outbox
    ADD CONSTRAINT event_outbox_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY historical_automation_settings
    ADD CONSTRAINT historical_automation_settings_automation_id_fkey FOREIGN KEY (automation_id) REFERENCES automations(id);

ALTER TABLE ONLY historical_automation_settings
    ADD CONSTRAINT historical_automation_settings_original_document_id_fkey FOREIGN KEY (original_document_id) REFERENCES reading_documents(id);

ALTER TABLE ONLY historical_chat_delivery_states
    ADD CONSTRAINT historical_chat_delivery_states_message_id_fkey FOREIGN KEY (message_id) REFERENCES chat_deliveries(message_id);

ALTER TABLE ONLY historical_task_modes
    ADD CONSTRAINT historical_task_modes_task_id_fkey FOREIGN KEY (task_id) REFERENCES tasks(id);

ALTER TABLE ONLY image_attachments
    ADD CONSTRAINT image_attachments_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES conversations(id);

ALTER TABLE ONLY image_attachments
    ADD CONSTRAINT image_attachments_conversation_id_message_id_fkey FOREIGN KEY (conversation_id, message_id) REFERENCES messages(conversation_id, id);

ALTER TABLE ONLY image_attachments
    ADD CONSTRAINT image_attachments_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES owners(id);

ALTER TABLE ONLY image_attachments
    ADD CONSTRAINT image_attachments_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY message_attachments
    ADD CONSTRAINT message_attachments_message_id_fkey FOREIGN KEY (message_id) REFERENCES messages(id);

ALTER TABLE ONLY messages
    ADD CONSTRAINT messages_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES conversations(id);

ALTER TABLE ONLY messages
    ADD CONSTRAINT messages_conversation_id_reply_to_message_id_fkey FOREIGN KEY (conversation_id, reply_to_message_id) REFERENCES messages(conversation_id, id);

ALTER TABLE ONLY messages
    ADD CONSTRAINT messages_conversation_id_thread_id_fkey FOREIGN KEY (conversation_id, thread_id) REFERENCES chat_threads(conversation_id, id);

ALTER TABLE ONLY org_assets
    ADD CONSTRAINT org_assets_author_bot_id_fkey FOREIGN KEY (author_bot_id) REFERENCES bots(id);

ALTER TABLE ONLY org_assets
    ADD CONSTRAINT org_assets_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY owner_projects
    ADD CONSTRAINT owner_projects_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES owners(id);

ALTER TABLE ONLY owner_projects
    ADD CONSTRAINT owner_projects_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY project_answers
    ADD CONSTRAINT project_answers_confirmed_by_fkey FOREIGN KEY (confirmed_by) REFERENCES owners(id);

ALTER TABLE ONLY project_answers
    ADD CONSTRAINT project_answers_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY project_answers
    ADD CONSTRAINT project_answers_supersedes_id_fkey FOREIGN KEY (supersedes_id) REFERENCES project_answers(id);

ALTER TABLE ONLY project_questions_gaps
    ADD CONSTRAINT project_questions_gaps_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY private_memories
    ADD CONSTRAINT private_memories_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY private_memories
    ADD CONSTRAINT private_memories_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY private_memories
    ADD CONSTRAINT private_memories_supersedes_id_fkey FOREIGN KEY (supersedes_id) REFERENCES private_memories(id);

ALTER TABLE ONLY profile_drafts
    ADD CONSTRAINT profile_drafts_bot_id_base_published_version_id_fkey FOREIGN KEY (bot_id, base_published_version_id) REFERENCES bot_profile_versions(bot_id, id);

ALTER TABLE ONLY profile_drafts
    ADD CONSTRAINT profile_drafts_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY profile_sandbox_tests
    ADD CONSTRAINT profile_sandbox_tests_bot_id_binding_version_id_fkey FOREIGN KEY (bot_id, binding_version_id) REFERENCES agent_runtime_binding_versions(bot_id, id);

ALTER TABLE ONLY profile_sandbox_tests
    ADD CONSTRAINT profile_sandbox_tests_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY profile_sandbox_tests
    ADD CONSTRAINT profile_sandbox_tests_bot_id_profile_version_id_fkey FOREIGN KEY (bot_id, profile_version_id) REFERENCES bot_profile_versions(bot_id, id);

ALTER TABLE ONLY profile_sandbox_tests
    ADD CONSTRAINT profile_sandbox_tests_invocation_id_fkey FOREIGN KEY (invocation_id) REFERENCES agent_invocations(id);

ALTER TABLE ONLY profile_sandbox_tests
    ADD CONSTRAINT profile_sandbox_tests_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY reading_documents
    ADD CONSTRAINT reading_documents_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES owners(id);

ALTER TABLE ONLY reading_documents
    ADD CONSTRAINT reading_documents_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY reflection_reviews
    ADD CONSTRAINT reflection_reviews_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY reflection_reviews
    ADD CONSTRAINT reflection_reviews_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY reflections
    ADD CONSTRAINT reflections_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY reflections
    ADD CONSTRAINT reflections_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY reflections
    ADD CONSTRAINT reflections_run_id_fkey FOREIGN KEY (run_id) REFERENCES evaluation_runs(id);

ALTER TABLE ONLY reflections
    ADD CONSTRAINT reflections_task_id_fkey FOREIGN KEY (task_id) REFERENCES tasks(id);

ALTER TABLE ONLY requests
    ADD CONSTRAINT requests_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES owners(id);

ALTER TABLE ONLY requests
    ADD CONSTRAINT requests_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY requests
    ADD CONSTRAINT requests_source_conversation_id_fkey FOREIGN KEY (source_conversation_id) REFERENCES conversations(id);

ALTER TABLE ONLY requests
    ADD CONSTRAINT requests_source_message_id_fkey FOREIGN KEY (source_message_id) REFERENCES messages(id);

ALTER TABLE ONLY run_evidence
    ADD CONSTRAINT run_evidence_artifact_id_fkey FOREIGN KEY (artifact_id) REFERENCES artifacts(id);

ALTER TABLE ONLY run_evidence
    ADD CONSTRAINT run_evidence_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY run_evidence
    ADD CONSTRAINT run_evidence_task_id_fkey FOREIGN KEY (task_id) REFERENCES tasks(id);

ALTER TABLE ONLY runtime_instances
    ADD CONSTRAINT runtime_instances_agent_type_id_adapter_id_connection_ref_fkey FOREIGN KEY (agent_type_id, adapter_id, connection_ref) REFERENCES runtime_adapter_registrations(agent_type_id, adapter_id, connection_ref);

ALTER TABLE ONLY runtime_instances
    ADD CONSTRAINT runtime_instances_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES owners(id);

ALTER TABLE ONLY task_dependencies
    ADD CONSTRAINT task_dependencies_prerequisite_id_fkey FOREIGN KEY (prerequisite_id) REFERENCES tasks(id);

ALTER TABLE ONLY task_dependencies
    ADD CONSTRAINT task_dependencies_task_id_fkey FOREIGN KEY (task_id) REFERENCES tasks(id);

ALTER TABLE ONLY task_requirements
    ADD CONSTRAINT task_requirements_approval_id_fkey FOREIGN KEY (approval_id) REFERENCES approvals(id);

ALTER TABLE ONLY task_requirements
    ADD CONSTRAINT task_requirements_task_id_fkey FOREIGN KEY (task_id) REFERENCES tasks(id);

ALTER TABLE ONLY task_runs
    ADD CONSTRAINT task_runs_profile_version_id_fkey FOREIGN KEY (profile_version_id) REFERENCES bot_profile_versions(id);

ALTER TABLE ONLY task_runs
    ADD CONSTRAINT task_runs_task_id_fkey FOREIGN KEY (task_id) REFERENCES tasks(id);

ALTER TABLE ONLY tasks
    ADD CONSTRAINT tasks_assignee_bot_id_fkey FOREIGN KEY (assignee_bot_id) REFERENCES bots(id);

ALTER TABLE ONLY tasks
    ADD CONSTRAINT tasks_binding_id_fkey FOREIGN KEY (binding_id) REFERENCES agent_runtime_bindings(id);

ALTER TABLE ONLY tasks
    ADD CONSTRAINT tasks_capability_binding_id_fkey FOREIGN KEY (capability_binding_id) REFERENCES capability_bindings(id);

ALTER TABLE ONLY tasks
    ADD CONSTRAINT tasks_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY tasks
    ADD CONSTRAINT tasks_request_id_project_id_fkey FOREIGN KEY (request_id, project_id) REFERENCES requests(id, project_id);

ALTER TABLE ONLY chat_deliveries
    ADD CONSTRAINT text_jobs_invocation_id_fkey FOREIGN KEY (invocation_id) REFERENCES chat_invocations(id);

ALTER TABLE ONLY chat_deliveries
    ADD CONSTRAINT text_jobs_message_id_fkey FOREIGN KEY (message_id) REFERENCES messages(id);

ALTER TABLE ONLY chat_deliveries
    ADD CONSTRAINT text_jobs_profile_version_id_fkey FOREIGN KEY (profile_version_id) REFERENCES bot_profile_versions(id);

ALTER TABLE ONLY chat_deliveries
    ADD CONSTRAINT text_jobs_user_message_id_fkey FOREIGN KEY (user_message_id) REFERENCES messages(id);

ALTER TABLE ONLY workspace_artifact_shares
    ADD CONSTRAINT workspace_artifact_shares_artifact_id_fkey FOREIGN KEY (artifact_id) REFERENCES artifact_sources(artifact_id);

ALTER TABLE ONLY workspace_artifact_shares
    ADD CONSTRAINT workspace_artifact_shares_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES owners(id);

ALTER TABLE ONLY workspace_artifact_shares
    ADD CONSTRAINT workspace_artifact_shares_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY workspace_file_capabilities
    ADD CONSTRAINT workspace_file_capabilities_binding_id_fkey FOREIGN KEY (binding_id) REFERENCES bot_workspace_bindings(id);

ALTER TABLE ONLY workspace_file_capabilities
    ADD CONSTRAINT workspace_file_capabilities_bot_id_fkey FOREIGN KEY (bot_id) REFERENCES bots(id);

ALTER TABLE ONLY workspace_file_capabilities
    ADD CONSTRAINT workspace_file_capabilities_invocation_id_fkey FOREIGN KEY (invocation_id) REFERENCES agent_invocations(id);

ALTER TABLE ONLY workspace_file_capabilities
    ADD CONSTRAINT workspace_file_capabilities_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES owners(id);

ALTER TABLE ONLY workspace_file_capabilities
    ADD CONSTRAINT workspace_file_capabilities_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY workspace_file_capabilities
    ADD CONSTRAINT workspace_file_capabilities_session_id_fkey FOREIGN KEY (session_id) REFERENCES agent_sessions(id);

ALTER TABLE ONLY workspace_file_stages
    ADD CONSTRAINT workspace_file_stages_binding_id_fkey FOREIGN KEY (binding_id) REFERENCES bot_workspace_bindings(id);

ALTER TABLE ONLY workspace_file_stages
    ADD CONSTRAINT workspace_file_stages_invocation_id_fkey FOREIGN KEY (invocation_id) REFERENCES agent_invocations(id);

ALTER TABLE ONLY workspace_file_stages
    ADD CONSTRAINT workspace_file_stages_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY workspace_file_stages
    ADD CONSTRAINT workspace_file_stages_receipt_id_fkey FOREIGN KEY (receipt_id) REFERENCES workspace_file_operations(id);

ALTER TABLE ONLY workspace_file_stages
    ADD CONSTRAINT workspace_file_stages_session_id_fkey FOREIGN KEY (session_id) REFERENCES agent_sessions(id);

ALTER TABLE ONLY workspace_file_stages
    ADD CONSTRAINT workspace_file_stages_task_run_id_fkey FOREIGN KEY (task_run_id) REFERENCES task_runs(id);

ALTER TABLE ONLY workspace_migrations
    ADD CONSTRAINT workspace_migrations_binding_id_fkey FOREIGN KEY (binding_id) REFERENCES bot_workspace_bindings(id);

ALTER TABLE ONLY workspace_trash
    ADD CONSTRAINT workspace_trash_binding_id_fkey FOREIGN KEY (binding_id) REFERENCES bot_workspace_bindings(id);

ALTER TABLE ONLY workspace_trash
    ADD CONSTRAINT workspace_trash_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY workspace_trash
    ADD CONSTRAINT workspace_trash_session_id_fkey FOREIGN KEY (session_id) REFERENCES agent_sessions(id);

ALTER TABLE bot_memberships ADD COLUMN revision integer NOT NULL DEFAULT 1 CHECK (revision > 0);

CREATE OR REPLACE VIEW current_bot_memberships AS
    SELECT m.bot_id,m.project_id FROM bot_memberships m
    JOIN bots b ON b.id=m.bot_id
    JOIN bot_profile_versions v ON (v.bot_id,v.id)=(b.id,b.current_profile_version_id)
    WHERE m.valid_from<=now() AND (m.valid_until IS NULL OR m.valid_until>now())
      AND v.profile->'organization_permissions'->'project_allowlist' ? m.project_id;

CREATE TABLE project_membership_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id uuid NOT NULL REFERENCES owners,
    bot_id uuid NOT NULL REFERENCES bots,
    project_id text NOT NULL REFERENCES projects,
    revision integer NOT NULL CHECK (revision > 0),
    granted boolean NOT NULL,
    valid_until timestamptz,
    reason text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(project_id,bot_id,revision)
);
CREATE TRIGGER project_membership_event_immutable BEFORE UPDATE OR DELETE ON project_membership_events
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TABLE domain_extension_schemas (
    extension_id text PRIMARY KEY,
    version integer NOT NULL CHECK (version > 0),
    installed_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE demo_pack_installations (
    owner_id uuid NOT NULL REFERENCES owners,
    pack_id text NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    revision integer NOT NULL CHECK (revision > 0),
    state text NOT NULL CHECK (state IN ('active','disabled','uninstalled')),
    manifest_digest text NOT NULL CHECK (length(manifest_digest)=64),
    installed_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(owner_id,pack_id)
);

CREATE TABLE demo_pack_items (
    owner_id uuid NOT NULL,
    pack_id text NOT NULL,
    item_key text NOT NULL,
    resource_kind text NOT NULL CHECK (resource_kind IN ('project','bot','document')),
    resource_id text NOT NULL,
    introduced_version integer NOT NULL CHECK (introduced_version > 0),
    definition_digest text NOT NULL CHECK (length(definition_digest)=64),
    PRIMARY KEY(owner_id,pack_id,item_key),
    UNIQUE(resource_kind,resource_id),
    FOREIGN KEY(owner_id,pack_id) REFERENCES demo_pack_installations
);
CREATE TRIGGER demo_pack_item_immutable BEFORE UPDATE OR DELETE ON demo_pack_items
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TABLE demo_pack_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id uuid NOT NULL,
    pack_id text NOT NULL,
    version integer NOT NULL,
    revision integer NOT NULL,
    state text NOT NULL,
    action text NOT NULL,
    reason text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY(owner_id,pack_id) REFERENCES demo_pack_installations,
    UNIQUE(owner_id,pack_id,revision)
);
CREATE TRIGGER demo_pack_event_immutable BEFORE UPDATE OR DELETE ON demo_pack_events
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TABLE offline_imports (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id uuid NOT NULL REFERENCES owners,
    source_revision integer NOT NULL,
    backup_sha256 text NOT NULL CHECK (length(backup_sha256)=64),
    verification jsonb NOT NULL,
    imported_at timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER offline_import_immutable BEFORE UPDATE OR DELETE ON offline_imports
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TABLE offline_import_facts (
    import_id uuid NOT NULL REFERENCES offline_imports,
    fact_type text NOT NULL,
    source_key text NOT NULL,
    original jsonb NOT NULL,
    PRIMARY KEY(import_id,fact_type,source_key)
);
CREATE TRIGGER offline_import_fact_immutable BEFORE UPDATE OR DELETE ON offline_import_facts
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();

ALTER TABLE runtime_instances ADD COLUMN revision integer NOT NULL DEFAULT 1 CHECK (revision > 0);
CREATE TRIGGER runtime_instance_identity BEFORE UPDATE OF id,owner_id,agent_type_id,adapter_id,instance_key,connection_ref
    ON runtime_instances FOR EACH ROW EXECUTE FUNCTION pao_immutable();
