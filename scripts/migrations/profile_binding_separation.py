"""Convert the A2 configuration layout once, inside the migration transaction."""

import hashlib
import json
from pathlib import Path
from uuid import UUID, uuid5

from psycopg import sql
from psycopg.types.json import Jsonb

from apps.api import chat_prompt, db, dsh_agent
from apps.api.dsh_runtime_adapter import DshConfiguration
from apps.api.profile_schema import PROFILE_SCHEMA_VERSION, BotProfile
from apps.api.turn_based_adapter import TurnConfiguration

from .profile_before_a3 import BotProfile as PreviousProfile
from .profile_cards import from_v2
from .profile_instructions import v2_markdown

ROOT = Path(__file__).with_name("a4_sql") / "api"
PERMISSION_LIMIT = {
    "read-only": "none",
    "workspace-write": "workspace_write",
    "danger-full-access": "unrestricted",
}


def organization_profile(profile):
    prior = profile.model_dump(mode="json")
    role = prior["role_card"]
    identity = role["identity"]
    identity.pop("slug")
    context = prior["context"]
    context["language"] = identity.pop("language")
    context["timezone"] = identity.pop("timezone")
    role.update(
        accent_color=prior["appearance"]["accent_color"],
        display_label=prior["appearance"]["display_label"],
    )
    context.update(
        knowledge_policy=prior["knowledge_policy"],
        skill_refs=prior["skill_refs"],
        notifications=prior["notifications"],
        custom_prompt_appendix=prior["advanced"]["custom_prompt_appendix"],
        session_policy=prior["runtime"]["session_policy"],
        response_mode=prior["runtime"]["response_mode"],
    )
    permissions = prior["permissions"]
    permissions["tools"] = prior["tools"]
    if permissions["file_access_policy"] == "none":
        permissions["file_access_policy"] = PERMISSION_LIMIT[
            prior["model"]["dsh_permission"] or dsh_agent.PERMISSION
        ]
    return BotProfile.model_validate(
        {
            "role_card": role,
            "behavior_norms": {**prior["behavior_norms"], "policy": prior["behavior"]},
            "organization_context": context,
            "memory_policy": prior["memory_policy"],
            "organization_permissions": permissions,
        }
    ).model_dump(mode="json")


def archive_table(conn, name, key):
    conn.execute(
        sql.SQL(
            "INSERT INTO configuration_migration_archive SELECT %s, {}::text, to_jsonb(t) FROM {} t"
        ).format(sql.Identifier(key), sql.Identifier(name)),
        (name,),
    )


def binding_config(adapter_id, old_profile):
    if adapter_id == "turn-based":
        return TurnConfiguration()
    if adapter_id != "dsh-desktop" or old_profile is None:
        return None
    model = old_profile.model
    if model.provider_connection_id not in (None, dsh_agent.PROVIDER):
        return None
    return DshConfiguration(
        model=model.model_profile_id or dsh_agent.DEFAULT_MODEL,
        thinking_level=model.reasoning_effort,
        native_permission=model.dsh_permission or dsh_agent.PERMISSION,
    )


def selection_config(selection):
    if selection["adapter_id"] == "turn-based":
        return TurnConfiguration()
    if selection["adapter_id"] != "dsh-desktop":
        return None
    native = selection["native_configuration"]
    selected = native.get("selection") or {}
    permission = selection["permission_snapshot"].get("permission")
    if (
        not selected.get("provider")
        or not selected.get("model")
        or permission not in dsh_agent.PERMISSION_MODES
    ):
        return None
    model_key = json.dumps(
        [selected["provider"], selected["model"]], ensure_ascii=False
    ).encode()
    return DshConfiguration(
        provider=None if native.get("follow_default") else selected["provider"],
        model=dsh_agent.DEFAULT_MODEL
        if native.get("follow_default")
        else ("dsh-model-" + hashlib.sha256(model_key).hexdigest()[:24]),
        thinking_level=None
        if native.get("follow_default_reasoning")
        else selected.get("reasoning"),
        native_permission=permission,
    )


def config_json(config):
    return Jsonb(config.model_dump(mode="json")) if config is not None else None


def convert_bindings(conn, profiles, confirmations):
    source = {}
    for binding in conn.execute(
        """SELECT v.*, b.active_version_id, a.adapter_id, p.current_profile_version_id
           FROM agent_runtime_binding_versions v JOIN agent_runtime_bindings b ON b.id=v.binding_id
           JOIN runtime_instances a ON a.id=b.runtime_instance_id JOIN bots p ON p.id=b.bot_id"""
    ):
        source_id = (
            binding["current_profile_version_id"]
            if binding["id"] == binding["active_version_id"]
            else binding["source_profile_version_id"]
        )
        config = binding_config(binding["adapter_id"], profiles.get(source_id))
        high = bool(config and config.native_permission == dsh_agent.DANGER_PERMISSION)
        confirmed = high and source_id in confirmations
        if high and not confirmed:
            config = None
        conn.execute(
            """UPDATE agent_runtime_binding_versions SET native_configuration=%s,
               confirmed_high_permission=%s WHERE id=%s""",
            (config_json(config), confirmed, binding["id"]),
        )
        source[binding["id"]] = (binding, config)
    return source


def convert_sessions(conn, source, confirmations):
    splits = {}
    for row in conn.execute(
        """SELECT id,profile_version_id,runtime_binding_version_id,selection FROM agent_sessions
           WHERE selection IS NOT NULL ORDER BY created_at,id"""
    ):
        snapshot = row["selection"]
        original = row["runtime_binding_version_id"]
        binding, configured = source[original]
        config = selection_config(snapshot)
        version = original
        if config is not None and config != configured:
            key = config.model_dump_json()
            version = uuid5(original, key)
            if version not in splits:
                conn.execute(
                    """INSERT INTO agent_runtime_binding_versions
                         (id,owner_id,bot_id,binding_id,version_number,display_name,purposes,
                          allow_organization,project_ids,configuration_source,source_profile_version_id,
                          native_configuration,confirmed_high_permission,change_reason,created_by,created_at)
                       SELECT %s, v.owner_id,v.bot_id,v.binding_id,
                         (SELECT max(version_number)+1 FROM agent_runtime_binding_versions WHERE binding_id=v.binding_id),
                         v.display_name,v.purposes,v.allow_organization,v.project_ids,v.configuration_source,
                         %s,%s,%s,'保留历史执行使用的原生配置',v.created_by,v.created_at
                       FROM agent_runtime_binding_versions v WHERE v.id=%s""",
                    (
                        version,
                        row["profile_version_id"],
                        config_json(config),
                        config.native_permission == dsh_agent.DANGER_PERMISSION
                        and row["profile_version_id"] in confirmations,
                        binding["id"],
                    ),
                )
                splits[version] = binding["id"]
        snapshot.pop("configuration_source", None)
        snapshot["binding_version_id"] = str(version)
        snapshot["model_label"] = (
            snapshot["native_configuration"].get("selection", {}).get("model")
        )
        conn.execute(
            "UPDATE agent_sessions SET runtime_binding_version_id=%s,selection=%s WHERE id=%s",
            (version, Jsonb(snapshot), row["id"]),
        )


def convert_previews(conn):
    for row in conn.execute("SELECT * FROM profile_sandbox_tests ORDER BY id"):
        bot_id = row["bot_id"]
        old = from_v2(row["profile"])
        profile_id = uuid5(row["id"], "a3-preview-profile")
        conn.execute(
            """INSERT INTO bot_profile_versions
                 (id,bot_id,version_number,profile_schema_version,profile,change_reason,
                  created_by,created_at,instruction_markdown,is_preview)
               SELECT %s,%s,coalesce(max(version_number),0)+1,%s,%s,
                      '保留历史预览快照',%s,%s,%s,true FROM bot_profile_versions
               WHERE bot_id=%s AND is_preview""",
            (
                profile_id,
                bot_id,
                PROFILE_SCHEMA_VERSION,
                Jsonb(organization_profile(old)),
                db.OWNER,
                row["created_at"],
                v2_markdown(old),
                bot_id,
            ),
        )
        status = {"queued": "failed", "running": "unknown_outcome"}.get(
            row["status"], row["status"]
        )
        result = row["result"]
        if row["status"] == "queued":
            result = "配置升级前未派发，请从新版预览入口发起新调用。"
        conn.execute(
            "UPDATE profile_sandbox_tests SET profile_version_id=%s,status=%s,result=%s WHERE id=%s",
            (profile_id, status, result, row["id"]),
        )


def convert_receipts(conn):
    for old in conn.execute(
        """SELECT r.key,r.response FROM effective_command_receipts r
           WHERE r.response ? 'profile' AND jsonb_typeof(r.response->'profile')='object'"""
    ):
        response = old["response"]
        if response["profile"].get("schema_version") != 2:
            continue
        response["profile"] = organization_profile(from_v2(response["profile"]))
        if "profile_schema_version" in response:
            response["profile_schema_version"] = PROFILE_SCHEMA_VERSION
        conn.execute(
            "UPDATE command_receipts SET response=%s WHERE key=%s",
            (Jsonb(response), old["key"]),
        )


def migrate(conn):
    conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
    conn.execute((ROOT / "108_profile_binding_separation.sql").read_text())
    for name, key in (
        ("bot_profile_versions", "id"),
        ("profile_drafts", "bot_id"),
        ("profile_sandbox_tests", "id"),
        ("agent_runtime_binding_versions", "id"),
        ("bot_workspaces", "bot_id"),
        ("historical_profile_cards", "version_id"),
        ("historical_profile_instructions", "version_id"),
        ("historical_profile_receipts", "key"),
    ):
        archive_table(conn, name, key)
    conn.execute("""INSERT INTO configuration_migration_archive
        SELECT 'prior_' || source,id::text,to_jsonb(t) FROM profile_migration_originals t""")
    conn.execute("""INSERT INTO configuration_migration_archive
        SELECT 'session_selection',id::text,selection FROM agent_sessions WHERE selection IS NOT NULL""")
    conn.execute("""INSERT INTO configuration_migration_archive
        SELECT 'command_receipts',key,to_jsonb(r) FROM command_receipts r
        WHERE response ? 'profile' OR response ? 'version' OR key IN (SELECT key FROM historical_profile_receipts)""")
    confirmations = {
        UUID(row["id"])
        for row in conn.execute(
            """SELECT payload->>'profile_version_id' AS id FROM event_outbox
               WHERE event_type='bot.profile.updated' AND actor='owner'
               AND payload->>'confirm_danger_full_access'='true' AND payload ? 'profile_version_id'"""
        )
    }
    profiles = {
        row["id"]: PreviousProfile.model_validate(row["profile"])
        for row in conn.execute("SELECT id,profile FROM effective_profile_versions")
    }
    source = convert_bindings(conn, profiles, confirmations)
    convert_sessions(conn, source, confirmations)
    convert_receipts(conn)
    for row in conn.execute(
        "SELECT id,archived_instructions FROM effective_profile_versions"
    ):
        profile = profiles[row["id"]]
        markdown = row["archived_instructions"] or v2_markdown(profile)
        conn.execute(
            "INSERT INTO configuration_migration_archive VALUES('published_instruction_bytes',%s,%s)",
            (
                str(row["id"]),
                Jsonb(
                    {
                        "markdown": markdown,
                        "sha256": hashlib.sha256(markdown.encode()).hexdigest(),
                    }
                ),
            ),
        )
        canonical = BotProfile.model_validate(organization_profile(profile))
        conn.execute(
            """UPDATE bot_profile_versions SET profile=%s,profile_schema_version=%s,instruction_markdown=%s
               WHERE id=%s""",
            (
                Jsonb(canonical.model_dump(mode="json")),
                PROFILE_SCHEMA_VERSION,
                chat_prompt.agents_markdown(canonical),
                row["id"],
            ),
        )
    for row in conn.execute("SELECT * FROM profile_drafts ORDER BY bot_id"):
        draft = from_v2(row["profile"])
        configuration = binding_config("dsh-desktop", draft)
        base = binding_config(
            "dsh-desktop", profiles.get(row["base_published_version_id"])
        )
        if row["dirty"] and configuration is not None and configuration != base:
            conn.execute(
                "INSERT INTO binding_configuration_suggestions VALUES(%s,%s,%s,NULL)",
                (row["bot_id"], row["revision"], config_json(configuration)),
            )
        conn.execute(
            "UPDATE profile_drafts SET profile=%s WHERE bot_id=%s",
            (Jsonb(organization_profile(draft)), row["bot_id"]),
        )
    convert_previews(conn)
    conn.execute("""
        ALTER TABLE bot_workspaces DROP COLUMN session_title, DROP COLUMN archive_after_run;
        DROP VIEW effective_profile_versions, effective_command_receipts;
        DROP TABLE historical_profile_cards, historical_profile_instructions,
            historical_profile_receipts, profile_migration_originals;
        ALTER TABLE bot_profile_versions
            DROP COLUMN legacy_profile,
            ALTER COLUMN profile_schema_version SET DEFAULT 3,
            ALTER COLUMN instruction_markdown SET NOT NULL,
            ADD CHECK (profile_schema_version=3 AND pao_profile_shape(profile)),
            ADD CHECK (octet_length(instruction_markdown) BETWEEN 1 AND 1000000);
        ALTER TABLE bot_profile_versions ENABLE TRIGGER profile_immutable;
        ALTER TABLE profile_drafts ADD CHECK (pao_profile_shape(profile));
        ALTER TABLE agent_runtime_binding_versions
            DROP COLUMN configuration_source, DROP COLUMN source_profile_version_id,
            ADD CHECK (native_configuration IS NULL OR (
                jsonb_typeof(native_configuration) = 'object'
                AND native_configuration ?& ARRAY['adapter_config_version','provider','model','thinking_level',
                    'native_permission','tools','session_parameters','adapter_configuration']
                AND native_configuration - ARRAY['adapter_config_version','provider','model','thinking_level',
                    'native_permission','tools','session_parameters','adapter_configuration'] = '{}'::jsonb
                AND (native_configuration->'adapter_config_version')::text ~ '^[1-9][0-9]*$'
                AND jsonb_typeof(native_configuration->'provider') IN ('string','null')
                AND jsonb_typeof(native_configuration->'model') IN ('string','null')
                AND jsonb_typeof(native_configuration->'thinking_level') IN ('string','null')
                AND jsonb_typeof(native_configuration->'native_permission') IN ('string','null')
                AND jsonb_typeof(native_configuration->'tools') = 'array'
                AND jsonb_typeof(native_configuration->'session_parameters') = 'object'
                AND jsonb_typeof(native_configuration->'adapter_configuration') = 'object'
            )),
            ADD UNIQUE (bot_id,id);
        ALTER TABLE agent_runtime_binding_versions ENABLE TRIGGER agent_runtime_binding_versions_immutable;
        ALTER TABLE agent_sessions
            ENABLE TRIGGER fixed_session_binding;
        ALTER TABLE agent_sessions ADD CHECK (selection IS NULL OR (
            selection->>'profile_version_id' IS NOT DISTINCT FROM profile_version_id::text
            AND selection->>'binding_version_id' IS NOT DISTINCT FROM runtime_binding_version_id::text
            AND selection->>'runtime_instance_id' IS NOT DISTINCT FROM runtime_instance_id::text
        ));
        ALTER TABLE profile_sandbox_tests
            DROP COLUMN model_profile_id, DROP COLUMN runtime_profile_id, DROP COLUMN profile,
            DROP COLUMN runtime_snapshot, DROP COLUMN attachment_ids,
            ALTER COLUMN profile_version_id SET NOT NULL,
            ADD FOREIGN KEY (bot_id,binding_version_id) REFERENCES agent_runtime_binding_versions(bot_id,id),
            ADD CHECK ((binding_version_id IS NULL) = (invocation_id IS NULL));
        INSERT INTO pao_migrations(version) VALUES(108);
        SET CONSTRAINTS ALL DEFERRED;
    """)
