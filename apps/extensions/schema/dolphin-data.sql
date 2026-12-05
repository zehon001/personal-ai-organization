-- Dolphin data integration. Applied when an Owner enables or imports it.

CREATE TABLE change_actions (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    proposal_id uuid,
    project_id text NOT NULL,
    actor uuid NOT NULL,
    decision text NOT NULL,
    reason text NOT NULL,
    digest text,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE change_proposals (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    finding_id uuid NOT NULL,
    validation_plan text NOT NULL,
    rollback_plan text NOT NULL
);

CREATE TABLE change_results (
    proposal_id uuid NOT NULL,
    previous_label text,
    previous_proposal uuid,
    verified_value text NOT NULL,
    verified_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE finding_decisions (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    finding_id uuid NOT NULL,
    project_id text NOT NULL,
    decider uuid NOT NULL,
    decision text NOT NULL,
    reason text NOT NULL,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT finding_decisions_decision_check CHECK ((decision = ANY (ARRAY['no_change'::text, 'monitor'::text, 'need_more_evidence'::text, 'propose_change'::text, 'unknown'::text])))
);

CREATE TABLE historical_release_reviews (
    release_id uuid NOT NULL,
    decided_by uuid,
    decision_reason text
);

CREATE TABLE investigation_log_evidence (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    finding_id uuid NOT NULL,
    input_digest text NOT NULL,
    skill_version text NOT NULL,
    timeline jsonb NOT NULL,
    ignored_lines integer NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE pilot_findings (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    report_id uuid NOT NULL,
    project_id text NOT NULL,
    issue text NOT NULL,
    finding jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE pilot_reports (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    project_id text NOT NULL,
    appname text NOT NULL,
    app_label text NOT NULL,
    platform text NOT NULL,
    begin_time timestamp without time zone NOT NULL,
    end_time timestamp without time zone NOT NULL,
    event_total bigint NOT NULL,
    error_total bigint NOT NULL,
    distribution jsonb NOT NULL,
    source_digest text NOT NULL,
    source_mode text NOT NULL,
    collected_at timestamp with time zone NOT NULL,
    imported_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT pilot_reports_check CHECK ((end_time >= begin_time)),
    CONSTRAINT pilot_reports_error_total_check CHECK ((error_total >= 0)),
    CONSTRAINT pilot_reports_event_total_check CHECK ((event_total >= 0)),
    CONSTRAINT pilot_reports_platform_check CHECK ((platform = ANY (ARRAY['android'::text, 'ios'::text])))
);

CREATE TABLE sandbox_labels (
    target uuid NOT NULL,
    label text NOT NULL,
    proposal_id uuid
);

CREATE TABLE sandbox_release_manifests (
    release_id uuid NOT NULL,
    manifest jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE sandbox_releases (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    proposal_id uuid NOT NULL,
    recorded_at timestamp with time zone
);

ALTER TABLE ONLY change_actions
    ADD CONSTRAINT change_actions_pkey PRIMARY KEY (id);

ALTER TABLE ONLY change_proposals
    ADD CONSTRAINT change_proposals_pkey PRIMARY KEY (id);

ALTER TABLE ONLY change_results
    ADD CONSTRAINT change_results_pkey PRIMARY KEY (proposal_id);

ALTER TABLE ONLY finding_decisions
    ADD CONSTRAINT finding_decisions_pkey PRIMARY KEY (id);

ALTER TABLE ONLY historical_release_reviews
    ADD CONSTRAINT historical_release_reviews_pkey PRIMARY KEY (release_id);

ALTER TABLE ONLY investigation_log_evidence
    ADD CONSTRAINT investigation_log_evidence_finding_id_input_digest_key UNIQUE (finding_id, input_digest);

ALTER TABLE ONLY investigation_log_evidence
    ADD CONSTRAINT investigation_log_evidence_pkey PRIMARY KEY (id);

ALTER TABLE ONLY pilot_findings
    ADD CONSTRAINT pilot_findings_pkey PRIMARY KEY (id);

ALTER TABLE ONLY pilot_findings
    ADD CONSTRAINT pilot_findings_report_id_issue_key UNIQUE (report_id, issue);

ALTER TABLE ONLY pilot_reports
    ADD CONSTRAINT pilot_reports_pkey PRIMARY KEY (id);

ALTER TABLE ONLY pilot_reports
    ADD CONSTRAINT pilot_reports_project_id_source_digest_key UNIQUE (project_id, source_digest);

ALTER TABLE ONLY sandbox_labels
    ADD CONSTRAINT sandbox_labels_pkey PRIMARY KEY (target);

ALTER TABLE ONLY sandbox_labels
    ADD CONSTRAINT sandbox_labels_proposal_id_key UNIQUE (proposal_id);

ALTER TABLE ONLY sandbox_release_manifests
    ADD CONSTRAINT sandbox_release_manifests_pkey PRIMARY KEY (release_id);

ALTER TABLE ONLY sandbox_releases
    ADD CONSTRAINT sandbox_releases_pkey PRIMARY KEY (id);

CREATE INDEX finding_decision_history ON finding_decisions USING btree (finding_id, created_at);

CREATE INDEX pilot_report_scope ON pilot_reports USING btree (project_id, platform, appname, begin_time, end_time);

CREATE TRIGGER change_history BEFORE DELETE OR UPDATE ON change_actions FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER finding_decision_immutable BEFORE DELETE OR UPDATE ON finding_decisions FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER historical_release_review_immutable BEFORE DELETE OR UPDATE ON historical_release_reviews FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER log_evidence_history BEFORE DELETE OR UPDATE ON investigation_log_evidence FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER manifest_history BEFORE DELETE OR UPDATE ON sandbox_release_manifests FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TRIGGER pilot_report_history BEFORE DELETE OR UPDATE ON pilot_reports FOR EACH ROW EXECUTE FUNCTION pao_immutable();

ALTER TABLE ONLY change_actions
    ADD CONSTRAINT change_actions_actor_fkey FOREIGN KEY (actor) REFERENCES owners(id);

ALTER TABLE ONLY change_actions
    ADD CONSTRAINT change_actions_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY change_actions
    ADD CONSTRAINT change_actions_proposal_id_fkey FOREIGN KEY (proposal_id) REFERENCES change_proposals(id);

ALTER TABLE ONLY change_proposals
    ADD CONSTRAINT change_proposals_finding_id_fkey FOREIGN KEY (finding_id) REFERENCES pilot_findings(id);

ALTER TABLE ONLY change_proposals
    ADD CONSTRAINT change_proposals_id_fkey FOREIGN KEY (id) REFERENCES approvals(id);

ALTER TABLE ONLY change_results
    ADD CONSTRAINT change_results_proposal_id_fkey FOREIGN KEY (proposal_id) REFERENCES change_proposals(id);

ALTER TABLE ONLY finding_decisions
    ADD CONSTRAINT finding_decisions_decider_fkey FOREIGN KEY (decider) REFERENCES owners(id);

ALTER TABLE ONLY finding_decisions
    ADD CONSTRAINT finding_decisions_finding_id_fkey FOREIGN KEY (finding_id) REFERENCES pilot_findings(id);

ALTER TABLE ONLY finding_decisions
    ADD CONSTRAINT finding_decisions_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY historical_release_reviews
    ADD CONSTRAINT historical_release_reviews_decided_by_fkey FOREIGN KEY (decided_by) REFERENCES owners(id);

ALTER TABLE ONLY historical_release_reviews
    ADD CONSTRAINT historical_release_reviews_release_id_fkey FOREIGN KEY (release_id) REFERENCES sandbox_releases(id);

ALTER TABLE ONLY investigation_log_evidence
    ADD CONSTRAINT investigation_log_evidence_finding_id_fkey FOREIGN KEY (finding_id) REFERENCES pilot_findings(id);

ALTER TABLE ONLY pilot_findings
    ADD CONSTRAINT pilot_findings_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY pilot_findings
    ADD CONSTRAINT pilot_findings_report_id_fkey FOREIGN KEY (report_id) REFERENCES pilot_reports(id);

ALTER TABLE ONLY pilot_reports
    ADD CONSTRAINT pilot_reports_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);

ALTER TABLE ONLY sandbox_labels
    ADD CONSTRAINT sandbox_labels_proposal_id_fkey FOREIGN KEY (proposal_id) REFERENCES change_proposals(id);

ALTER TABLE ONLY sandbox_release_manifests
    ADD CONSTRAINT sandbox_release_manifests_release_id_fkey FOREIGN KEY (release_id) REFERENCES sandbox_releases(id);

ALTER TABLE ONLY sandbox_releases
    ADD CONSTRAINT sandbox_releases_id_fkey FOREIGN KEY (id) REFERENCES approvals(id);

ALTER TABLE ONLY sandbox_releases
    ADD CONSTRAINT sandbox_releases_proposal_id_fkey FOREIGN KEY (proposal_id) REFERENCES change_results(proposal_id);
