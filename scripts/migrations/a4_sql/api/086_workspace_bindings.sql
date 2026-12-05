CREATE TABLE bot_workspace_bindings (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), bot_id uuid NOT NULL UNIQUE REFERENCES bots,
 owner_id uuid NOT NULL REFERENCES owners, root_key text NOT NULL UNIQUE, absolute_path text UNIQUE,
 status text NOT NULL DEFAULT 'provisioning' CHECK(status IN ('provisioning','ready','degraded','suspended','archived')),
 quota_bytes bigint NOT NULL DEFAULT 67108864 CHECK(quota_bytes>0), used_bytes bigint NOT NULL DEFAULT 0,
 created_at timestamptz NOT NULL DEFAULT now(), last_verified_at timestamptz, failure_summary text
);
INSERT INTO bot_workspace_bindings(bot_id,owner_id,root_key)
 SELECT b.id,o.id,'bots/'||b.id FROM bots b CROSS JOIN owners o
 WHERE b.slug IN ('personal-assistant','dolphin-investigator','dolphin-reporter','sdk-qa');
CREATE FUNCTION pao_workspace_lifecycle() RETURNS trigger LANGUAGE plpgsql AS $$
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
CREATE TRIGGER workspace_lifecycle AFTER INSERT OR UPDATE OF lifecycle ON bots
 FOR EACH ROW EXECUTE FUNCTION pao_workspace_lifecycle();
