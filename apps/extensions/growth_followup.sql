ALTER TABLE evaluation_cases ADD COLUMN asset_id uuid REFERENCES org_assets;
CREATE TABLE reflection_reviews (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), project_id text NOT NULL REFERENCES projects, bot_id uuid NOT NULL REFERENCES bots,
 trigger_key text NOT NULL UNIQUE, summary text NOT NULL, expected_actual text NOT NULL, limits text NOT NULL,
 evidence_refs jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE reflection_schedule (
 id boolean PRIMARY KEY DEFAULT true CHECK(id), event_cursor bigint NOT NULL DEFAULT 0,
 consolidate_after timestamptz NOT NULL DEFAULT now()
);
INSERT INTO reflection_schedule(id) VALUES(true);
CREATE INDEX significant_events ON event_outbox(event_type,cursor);
