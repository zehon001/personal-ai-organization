CREATE TABLE runtime_adapter_registrations (
    agent_type_id text NOT NULL,
    adapter_id text NOT NULL,
    connection_ref text NOT NULL,
    PRIMARY KEY (agent_type_id, adapter_id, connection_ref)
);

-- Migration 102 already verified these combinations. Preserve existing instance rows.
INSERT INTO runtime_adapter_registrations (agent_type_id, adapter_id, connection_ref)
SELECT DISTINCT agent_type_id, adapter_id, connection_ref FROM runtime_instances;

ALTER TABLE runtime_instances
    DROP CONSTRAINT runtime_instances_check,
    ADD FOREIGN KEY (agent_type_id, adapter_id, connection_ref)
        REFERENCES runtime_adapter_registrations;
