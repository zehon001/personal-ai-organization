CREATE TABLE pilot_reports (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), project_id text NOT NULL REFERENCES projects,
 appname text NOT NULL, app_label text NOT NULL, platform text NOT NULL CHECK(platform IN ('android','ios')),
 begin_time timestamp NOT NULL, end_time timestamp NOT NULL CHECK(end_time>=begin_time),
 event_total bigint NOT NULL CHECK(event_total>=0), error_total bigint NOT NULL CHECK(error_total>=0),
 distribution jsonb NOT NULL, source_digest text NOT NULL UNIQUE, source_mode text NOT NULL,
 collected_at timestamptz NOT NULL, imported_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX pilot_report_scope ON pilot_reports(project_id,platform,appname,begin_time,end_time);
CREATE TRIGGER pilot_report_history BEFORE UPDATE OR DELETE ON pilot_reports FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TABLE pilot_gaps (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), project_id text NOT NULL REFERENCES projects,
 question text NOT NULL, platform text NOT NULL DEFAULT '', sdk_version text NOT NULL DEFAULT '', created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(project_id,question,platform,sdk_version)
);
CREATE TABLE pilot_answers (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), project_id text NOT NULL REFERENCES projects,
 question text NOT NULL, answer text NOT NULL, platform text NOT NULL DEFAULT '', sdk_version text NOT NULL DEFAULT '',
 source_ref text NOT NULL, confirmed_by uuid NOT NULL REFERENCES owners, confirmed_at timestamptz NOT NULL DEFAULT now(),
 valid_until timestamptz NOT NULL, UNIQUE(project_id,question,platform,sdk_version)
);
CREATE TABLE pilot_findings (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), report_id uuid NOT NULL REFERENCES pilot_reports,
 project_id text NOT NULL REFERENCES projects, issue text NOT NULL, finding jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(report_id,issue)
);
