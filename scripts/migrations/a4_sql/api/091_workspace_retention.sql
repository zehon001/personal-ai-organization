ALTER TABLE bot_workspace_bindings ADD COLUMN archived_at timestamptz,
 ADD COLUMN retention_days integer NOT NULL DEFAULT 30 CHECK(retention_days BETWEEN 1 AND 3650);
UPDATE bot_workspace_bindings SET archived_at=now() WHERE status='archived';
CREATE FUNCTION pao_workspace_archived_at() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.status='archived' AND OLD.status<>'archived' THEN NEW.archived_at=now(); END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER workspace_archive_time BEFORE UPDATE OF status ON bot_workspace_bindings
 FOR EACH ROW EXECUTE FUNCTION pao_workspace_archived_at();
