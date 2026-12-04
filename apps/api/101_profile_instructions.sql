-- Only an older version whose authored blocks repeat needs its original instruction bytes.
CREATE TABLE historical_profile_instructions (
    version_id uuid PRIMARY KEY REFERENCES bot_profile_versions,
    markdown text NOT NULL
);
CREATE TRIGGER immutable_historical_profile_instructions BEFORE UPDATE OR DELETE ON historical_profile_instructions
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE OR REPLACE VIEW effective_profile_versions AS
    SELECT v.id,v.bot_id,v.version_number,coalesce(h.profile,v.profile) AS profile,
           v.profile_schema_version,v.restored_from_id,v.change_reason,v.created_by,v.created_at,
           i.markdown AS archived_instructions
    FROM bot_profile_versions v LEFT JOIN historical_profile_cards h ON h.version_id=v.id
    LEFT JOIN historical_profile_instructions i ON i.version_id=v.id;
