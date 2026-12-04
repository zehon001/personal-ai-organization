CREATE UNIQUE INDEX runtime_instances_owner_id ON runtime_instances(owner_id, id);

CREATE TABLE agent_runtime_bindings (
    id uuid PRIMARY KEY,
    owner_id uuid NOT NULL REFERENCES owners,
    bot_id uuid NOT NULL REFERENCES bots,
    runtime_instance_id uuid NOT NULL,
    enabled boolean NOT NULL DEFAULT true,
    active_version_id uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (owner_id, bot_id, id),
    FOREIGN KEY (owner_id, runtime_instance_id) REFERENCES runtime_instances(owner_id, id)
);

CREATE TABLE agent_runtime_binding_versions (
    id uuid PRIMARY KEY,
    owner_id uuid NOT NULL,
    bot_id uuid NOT NULL,
    binding_id uuid NOT NULL,
    version_number integer NOT NULL CHECK (version_number > 0),
    display_name text NOT NULL,
    purposes text[] NOT NULL CHECK (cardinality(purposes) > 0 AND purposes <@ ARRAY['chat', 'task']),
    allow_organization boolean NOT NULL,
    project_ids text[] NOT NULL,
    configuration_source text NOT NULL,
    source_profile_version_id uuid NOT NULL,
    legacy_runtime_binding_id uuid REFERENCES bot_runtime_bindings,
    change_reason text NOT NULL,
    created_by uuid NOT NULL REFERENCES owners CHECK (created_by = owner_id),
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (NOT allow_organization OR 'chat' = ANY(purposes)),
    CHECK (allow_organization OR cardinality(project_ids) > 0),
    CHECK (NOT ('task' = ANY(purposes)) OR cardinality(project_ids) > 0),
    UNIQUE (binding_id, version_number),
    UNIQUE (binding_id, id),
    FOREIGN KEY (owner_id, bot_id, binding_id) REFERENCES agent_runtime_bindings(owner_id, bot_id, id),
    FOREIGN KEY (bot_id, source_profile_version_id) REFERENCES bot_profile_versions(bot_id, id)
);

ALTER TABLE agent_runtime_bindings ADD FOREIGN KEY (id, active_version_id)
    REFERENCES agent_runtime_binding_versions(binding_id, id) DEFERRABLE INITIALLY DEFERRED;

CREATE TRIGGER agent_runtime_binding_identity_immutable
    BEFORE UPDATE OF id, owner_id, bot_id, runtime_instance_id ON agent_runtime_bindings
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();
CREATE TRIGGER agent_runtime_binding_versions_immutable
    BEFORE UPDATE OR DELETE ON agent_runtime_binding_versions
    FOR EACH ROW EXECUTE FUNCTION pao_immutable();

CREATE TABLE bot_agent_runtime_preferences (
    owner_id uuid NOT NULL REFERENCES owners,
    bot_id uuid NOT NULL REFERENCES bots,
    default_binding_id uuid,
    backup_binding_id uuid,
    revision integer NOT NULL CHECK (revision > 0),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (owner_id, bot_id),
    CHECK (backup_binding_id IS NULL OR
        (default_binding_id IS NOT NULL AND backup_binding_id <> default_binding_id)),
    FOREIGN KEY (owner_id, bot_id, default_binding_id) REFERENCES agent_runtime_bindings(owner_id, bot_id, id),
    FOREIGN KEY (owner_id, bot_id, backup_binding_id) REFERENCES agent_runtime_bindings(owner_id, bot_id, id)
);
