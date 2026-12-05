ALTER TABLE agent_runtime_events ADD COLUMN source_event_key text;
ALTER TABLE agent_invocations ADD UNIQUE (id, agent_session_id);
ALTER TABLE agent_runtime_events ADD FOREIGN KEY (invocation_id, agent_session_id)
    REFERENCES agent_invocations(id, agent_session_id);
CREATE UNIQUE INDEX agent_event_source_once
    ON agent_runtime_events(invocation_id, source_event_key)
    WHERE source_event_key IS NOT NULL;
