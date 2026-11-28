CREATE TABLE workspace_migrations (
 id uuid PRIMARY KEY, binding_id uuid NOT NULL REFERENCES bot_workspace_bindings,
 base_generation bigint NOT NULL, previous jsonb NOT NULL, sources jsonb NOT NULL,
 target_parent text, target_name text NOT NULL, manifest jsonb NOT NULL, source_hash text NOT NULL,
 state text NOT NULL DEFAULT 'planned' CHECK(state IN ('planned','applied','rolled_back')),
 created_at timestamptz NOT NULL DEFAULT now(), applied_at timestamptz, rolled_back_at timestamptz
);
CREATE TRIGGER immutable_workspace_plan BEFORE UPDATE OF binding_id,base_generation,previous,sources,target_parent,target_name,manifest,source_hash
 ON workspace_migrations FOR EACH ROW EXECUTE FUNCTION pao_immutable();
