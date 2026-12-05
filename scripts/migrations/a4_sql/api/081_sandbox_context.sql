ALTER TABLE profile_sandbox_tests ADD COLUMN project_id text REFERENCES projects;
ALTER TABLE profile_sandbox_tests ADD COLUMN attachment_ids uuid[] NOT NULL DEFAULT '{}'
 CHECK(cardinality(attachment_ids)<=10);
ALTER TABLE profile_sandbox_tests ADD COLUMN context_preview jsonb;
