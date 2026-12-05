ALTER TABLE image_attachments ALTER COLUMN project_id DROP NOT NULL;
ALTER TABLE workspace_file_stages ALTER COLUMN project_id DROP NOT NULL,
 ADD CHECK (project_id IS NOT NULL OR task_run_id IS NULL);
ALTER TABLE workspace_file_capabilities ALTER COLUMN project_id DROP NOT NULL,
 ADD CHECK (project_id IS NOT NULL OR task_run_id IS NULL);
ALTER TABLE workspace_trash ALTER COLUMN project_id DROP NOT NULL;
ALTER TABLE artifacts ALTER COLUMN project_id DROP NOT NULL,
 ADD CHECK (project_id IS NOT NULL OR (task_id IS NULL AND scope = 'bot_private'));
ALTER TABLE artifact_sources ALTER COLUMN project_id DROP NOT NULL,
 ADD CHECK (project_id IS NOT NULL OR (task_run_id IS NULL AND conversation_id IS NOT NULL));
