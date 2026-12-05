ALTER TABLE owner_projects ADD COLUMN valid_from timestamptz NOT NULL DEFAULT '-infinity',
 ADD COLUMN valid_until timestamptz, ADD CHECK(valid_until IS NULL OR valid_until>valid_from);
ALTER TABLE bot_memberships ADD COLUMN valid_from timestamptz NOT NULL DEFAULT '-infinity',
 ADD COLUMN valid_until timestamptz, ADD CHECK(valid_until IS NULL OR valid_until>valid_from);
CREATE VIEW current_owner_projects AS SELECT owner_id,project_id FROM owner_projects
 WHERE valid_from<=now() AND (valid_until IS NULL OR valid_until>now());
CREATE VIEW current_bot_memberships AS SELECT bot_id,project_id FROM bot_memberships
 WHERE valid_from<=now() AND (valid_until IS NULL OR valid_until>now());
CREATE TABLE core_access_audit (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), occurred_at timestamptz NOT NULL DEFAULT now(),
 method text NOT NULL, route_template text NOT NULL, decision text NOT NULL CHECK(decision='deny'),
 policy text NOT NULL
);
CREATE TRIGGER access_audit_immutable BEFORE UPDATE OR DELETE ON core_access_audit FOR EACH ROW EXECUTE FUNCTION pao_immutable();
