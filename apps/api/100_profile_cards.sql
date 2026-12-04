-- Published JSON and all foreign keys into it are immutable. Only older rows need a projection.
CREATE TABLE historical_profile_cards (
    version_id uuid PRIMARY KEY REFERENCES bot_profile_versions,
    profile jsonb NOT NULL CHECK (profile ?& ARRAY['role_card','behavior_norms'])
);
CREATE TRIGGER immutable_historical_profile_cards BEFORE UPDATE OR DELETE ON historical_profile_cards
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE VIEW effective_profile_versions AS
    SELECT v.id,v.bot_id,v.version_number,coalesce(h.profile,v.profile) AS profile,
           v.profile_schema_version,v.restored_from_id,v.change_reason,v.created_by,v.created_at
    FROM bot_profile_versions v LEFT JOIN historical_profile_cards h ON h.version_id=v.id;

-- Working drafts can be edited again. Save the complete pre-upgrade row before conversion.
CREATE TABLE profile_migration_originals (
    source text NOT NULL CHECK (source IN ('draft','sandbox')), id uuid NOT NULL,
    original jsonb NOT NULL, PRIMARY KEY(source,id)
);
CREATE TRIGGER immutable_profile_migration_originals BEFORE UPDATE OR DELETE ON profile_migration_originals
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();

-- Old successful commands still replay the original revision/version in the current wire format.
CREATE TABLE historical_profile_receipts (
    key text PRIMARY KEY REFERENCES command_receipts, response jsonb NOT NULL
);
CREATE TRIGGER immutable_historical_profile_receipts BEFORE UPDATE OR DELETE ON historical_profile_receipts
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE VIEW effective_command_receipts AS
    SELECT r.key,r.signature,coalesce(h.response,r.response) AS response
    FROM command_receipts r LEFT JOIN historical_profile_receipts h USING(key);
