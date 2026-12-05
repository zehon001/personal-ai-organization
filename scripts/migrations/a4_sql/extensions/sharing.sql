CREATE TABLE asset_audiences (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), kind text NOT NULL CHECK(kind IN ('team','domain','organization')),
    name text NOT NULL, revision integer NOT NULL DEFAULT 1, UNIQUE(kind,name)
);
CREATE TABLE asset_audience_members (
    audience_id uuid REFERENCES asset_audiences, bot_id uuid NOT NULL, project_id text NOT NULL,
    PRIMARY KEY(audience_id,bot_id,project_id),
    FOREIGN KEY(bot_id,project_id) REFERENCES bot_memberships(bot_id,project_id) ON DELETE CASCADE
);
CREATE TABLE asset_publications (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), audience_id uuid NOT NULL REFERENCES asset_audiences,
    source_asset_id uuid NOT NULL REFERENCES org_assets, target_project text NOT NULL REFERENCES projects,
    public_asset_id uuid NOT NULL UNIQUE REFERENCES org_assets, UNIQUE(audience_id,source_asset_id,target_project)
);
CREATE TABLE asset_share_requests (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), audience_id uuid NOT NULL REFERENCES asset_audiences,
    source_version_id uuid NOT NULL REFERENCES asset_versions, target_project text NOT NULL REFERENCES projects,
    steward_bot_id uuid NOT NULL REFERENCES bots, snapshot jsonb NOT NULL,
    source_artifact_id uuid NOT NULL REFERENCES artifacts,target_artifact_id uuid NOT NULL REFERENCES artifacts,
    source_result text NOT NULL,target_result text NOT NULL, reason text NOT NULL,
    status text NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected','revoked')),
    public_version_id uuid UNIQUE REFERENCES asset_versions, created_at timestamptz NOT NULL DEFAULT now(),
    decided_at timestamptz, decision_reason text, CHECK(source_artifact_id<>target_artifact_id)
);
CREATE INDEX share_requests_target ON asset_share_requests(target_project,status);
