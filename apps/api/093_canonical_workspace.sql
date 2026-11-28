ALTER TABLE bot_workspace_bindings
 ADD COLUMN configured_parent text,
 ADD COLUMN storage_name text,
 ADD COLUMN generation bigint NOT NULL DEFAULT 1 CHECK(generation>0),
 ADD COLUMN schema_version integer NOT NULL DEFAULT 2,
 ADD COLUMN migration_state text NOT NULL DEFAULT 'current' CHECK(migration_state IN ('current','required')),
 ADD COLUMN migration_id uuid,
 ADD COLUMN manifest_hash text,
 ADD COLUMN storage_policy text NOT NULL DEFAULT 'private-local';
UPDATE bot_workspace_bindings SET schema_version=1,migration_state='required' WHERE absolute_path IS NOT NULL;
