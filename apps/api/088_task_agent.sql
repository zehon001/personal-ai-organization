ALTER TABLE tasks DROP CONSTRAINT tasks_execution_mode_check;
ALTER TABLE tasks ADD CONSTRAINT tasks_execution_mode_check CHECK(execution_mode IN ('demo_receipt','local_readonly','dsh_agent'));
