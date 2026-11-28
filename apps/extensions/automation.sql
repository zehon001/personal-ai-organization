INSERT INTO projects(id,title) VALUES('documents','个人文档') ON CONFLICT DO NOTHING;
INSERT INTO owner_projects SELECT id,'documents' FROM owners ON CONFLICT DO NOTHING;
INSERT INTO bot_memberships SELECT id,'documents' FROM bots WHERE slug='personal-assistant' ON CONFLICT DO NOTHING;

CREATE TABLE reading_documents(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), project_id text NOT NULL REFERENCES projects CHECK(project_id='documents'),
 title text NOT NULL, body text NOT NULL, checksum text NOT NULL, owner_id uuid NOT NULL REFERENCES owners,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER reading_immutable BEFORE UPDATE OR DELETE ON reading_documents FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TABLE automation_settings(
 owner_id uuid PRIMARY KEY REFERENCES owners, stopped boolean NOT NULL DEFAULT false,
 max_runs_per_day integer NOT NULL DEFAULT 100 CHECK(max_runs_per_day BETWEEN 1 AND 1000)
);
INSERT INTO automation_settings(owner_id) SELECT id FROM owners;
CREATE TABLE automations(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), owner_id uuid NOT NULL REFERENCES owners,
 project_id text NOT NULL REFERENCES projects, bot_id uuid NOT NULL REFERENCES bots,
 title text NOT NULL, trigger_type text NOT NULL CHECK(trigger_type IN ('manual','schedule','event')),
 target text NOT NULL CHECK(target IN ('document_excerpt','report_snapshot')), document_id uuid REFERENCES reading_documents,
 event_type text, event_cursor bigint NOT NULL DEFAULT 0, next_run_at timestamptz, interval_minutes integer,
 max_runs integer NOT NULL CHECK(max_runs BETWEEN 1 AND 100), max_concurrency integer NOT NULL CHECK(max_concurrency BETWEEN 1 AND 4),
 runtime_seconds integer NOT NULL CHECK(runtime_seconds BETWEEN 1 AND 60), enabled boolean NOT NULL DEFAULT false,
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
 CHECK((target='document_excerpt' AND trigger_type<>'event')=(document_id IS NOT NULL)),
 CHECK((trigger_type='event')=(event_type IS NOT NULL)),
 CHECK((trigger_type='schedule')=(interval_minutes IS NOT NULL)),
 CHECK((trigger_type='schedule')=(next_run_at IS NOT NULL))
);
CREATE TABLE automation_runs(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), automation_id uuid NOT NULL REFERENCES automations,
 trigger_key text NOT NULL, source_event_id uuid REFERENCES event_outbox(event_id), task_id uuid UNIQUE REFERENCES tasks,
 decision text NOT NULL CHECK(decision IN ('dispatched','skipped')), reason text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(automation_id,trigger_key)
);
CREATE INDEX automation_history ON automation_runs(automation_id,created_at DESC);
