ALTER TABLE tasks ADD COLUMN binding_id uuid REFERENCES agent_runtime_bindings(id);
ALTER TABLE tasks ADD CHECK (binding_id IS NULL OR execution_mode='agent_runtime');
