ALTER TABLE workspace_migrations ADD COLUMN source_modes jsonb NOT NULL DEFAULT '{}';
CREATE TRIGGER immutable_pinned_source_modes BEFORE UPDATE OF source_modes ON workspace_migrations
 FOR EACH ROW WHEN (OLD.source_modes <> '{}'::jsonb) EXECUTE FUNCTION pao_immutable();
UPDATE bot_workspace_bindings SET storage_name=bot_id::text
 WHERE schema_version=2 AND storage_name IS NULL AND absolute_path IS NOT NULL AND absolute_path LIKE '%/'||bot_id;
