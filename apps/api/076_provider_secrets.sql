CREATE TABLE provider_secrets (id uuid PRIMARY KEY DEFAULT gen_random_uuid(), encrypted_value bytea NOT NULL);
ALTER TABLE provider_connections ADD FOREIGN KEY(secret_ref) REFERENCES provider_secrets(id);
