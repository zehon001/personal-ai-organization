CREATE TABLE runtime_instances (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id uuid NOT NULL REFERENCES owners,
    agent_type_id text NOT NULL,
    adapter_id text NOT NULL,
    instance_key text NOT NULL,
    display_name text NOT NULL,
    enabled boolean NOT NULL DEFAULT true,
    connection_ref text NOT NULL,
    UNIQUE (owner_id, instance_key),
    CHECK ((agent_type_id, adapter_id, connection_ref) =
           ('dsh.desktop', 'dsh-desktop', 'dsh.desktop.local'))
);
