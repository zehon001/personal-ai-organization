CREATE TABLE provider_connections (
    id text PRIMARY KEY,
    provider_type text NOT NULL CHECK(provider_type IN ('llama_cpp','openai_compatible')),
    display_name text NOT NULL,
    base_url text,
    secret_ref uuid,
    enabled boolean NOT NULL DEFAULT true,
    checked_at timestamptz,
    health_status text NOT NULL DEFAULT 'unchecked' CHECK(health_status IN ('unchecked','ready','unavailable'))
);
CREATE TABLE model_profiles (
    id text PRIMARY KEY,
    provider_connection_id text NOT NULL REFERENCES provider_connections,
    model_id text NOT NULL,
    display_name text NOT NULL,
    context_window integer NOT NULL CHECK(context_window>0),
    max_output_tokens integer NOT NULL CHECK(max_output_tokens BETWEEN 1 AND context_window),
    vision boolean NOT NULL DEFAULT false,
    enabled boolean NOT NULL DEFAULT true,
    UNIQUE(provider_connection_id,model_id)
);
CREATE TABLE chat_runtime_profiles (
    id text PRIMARY KEY,
    adapter_id text NOT NULL,
    display_name text NOT NULL,
    provider_type text,
    enabled boolean NOT NULL DEFAULT true
);
INSERT INTO provider_connections(id,provider_type,display_name) VALUES ('local-llama','llama_cpp','本机 llama.cpp');
INSERT INTO model_profiles(id,provider_connection_id,model_id,display_name,context_window,max_output_tokens)
 VALUES ('local-qwen','local-llama','Qwen2.5-0.5B-Instruct-Q4_K_M','Qwen 2.5 · 0.5B',8192,240);
INSERT INTO chat_runtime_profiles(id,adapter_id,display_name,provider_type) VALUES
 ('local-text-v1','llama.cpp','本机文本推理', 'llama_cpp'),
 ('builtin-service-v1','builtin.service','内置业务服务',NULL),
 ('openai-compatible-v1','openai-compatible','本机兼容模型接口','openai_compatible');
ALTER TABLE bot_profile_versions ADD COLUMN restored_from_id uuid;
ALTER TABLE bot_profile_versions ADD FOREIGN KEY(bot_id,restored_from_id) REFERENCES bot_profile_versions(bot_id,id);

CREATE TABLE profile_sandbox_tests (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    bot_id uuid NOT NULL REFERENCES bots,
    draft_revision integer NOT NULL,
    model_profile_id text REFERENCES model_profiles,
    runtime_profile_id text NOT NULL REFERENCES chat_runtime_profiles,
    profile jsonb NOT NULL,
    runtime_snapshot jsonb NOT NULL,
    input_text text NOT NULL,
    status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','completed','failed')),
    result text,
    created_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz
);
CREATE INDEX sandbox_queue ON profile_sandbox_tests(created_at) WHERE status='queued';
