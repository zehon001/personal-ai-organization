"""Promote existing PAO sessions and invocations to the single execution model."""

from pathlib import Path
from uuid import uuid5

from psycopg.types.json import Jsonb

from apps.api import db

ROOT = Path(__file__).with_name("a4_sql") / "api"


def retain_dsh_versions(conn):
    versions = {}
    instance = conn.execute(
        "SELECT id FROM runtime_instances WHERE owner_id=%s AND instance_key='dsh-desktop'",
        (db.OWNER,),
    ).fetchone()["id"]
    for old in conn.execute(
        "SELECT * FROM bot_runtime_bindings ORDER BY bot_id,version_number"
    ):
        bot, owner = old["bot_id"], old["created_by"]
        records = conn.execute(
            """SELECT DISTINCT project_id,kind,profile_version_id FROM agent_sessions
               WHERE runtime_binding_version_id=%s ORDER BY profile_version_id""",
            (old["id"],),
        ).fetchall()
        db.emit(
            conn,
            "bot.runtime_history_imported",
            "bot",
            bot,
            actor="migration",
            payload={
                key: old[key]
                for key in (
                    "id",
                    "version_number",
                    "created_by",
                    "created_at",
                    "enabled",
                    "workspace_binding_id",
                    "selection",
                    "permission_snapshot",
                    "change_reason",
                )
            },
        )
        if not records:
            continue
        binding = conn.execute(
            """SELECT id FROM agent_runtime_bindings WHERE owner_id=%s AND bot_id=%s
               AND runtime_instance_id=%s ORDER BY enabled DESC,created_at,id LIMIT 1""",
            (owner, bot, instance),
        ).fetchone()
        binding_id = binding["id"] if binding else uuid5(bot, "historical-dsh-binding")
        if not binding:
            conn.execute(
                """INSERT INTO agent_runtime_bindings
                   (id,owner_id,bot_id,runtime_instance_id,enabled,active_version_id)
                   VALUES (%s,%s,%s,%s,false,%s)""",
                (binding_id, owner, bot, instance, old["id"]),
            )
        conn.execute(
            """INSERT INTO agent_runtime_binding_versions
               (id,owner_id,bot_id,binding_id,version_number,display_name,purposes,allow_organization,
                project_ids,configuration_source,source_profile_version_id,change_reason,created_by,created_at)
               SELECT %s,%s,%s,%s,coalesce(max(version_number),0)+1,%s,%s,%s,%s,'profile',%s,%s,%s,%s
               FROM agent_runtime_binding_versions WHERE binding_id=%s""",
            (
                old["id"],
                owner,
                bot,
                binding_id,
                "已记录的 DSH 启动版本",
                sorted({r["kind"] for r in records}),
                any(r["project_id"] is None for r in records),
                sorted(
                    {r["project_id"] for r in records if r["project_id"] is not None}
                ),
                records[0]["profile_version_id"],
                old["change_reason"],
                owner,
                old["created_at"],
                binding_id,
            ),
        )
        versions[old["id"]] = (binding_id, instance)
    return versions


def migrate_sessions(conn, versions):
    for row in conn.execute(
        """SELECT s.*, row_number() OVER (PARTITION BY conversation_id,bot_id,scope_key,task_run_id
                   ORDER BY s.created_at,s.id) AS epoch,
                  (SELECT (e.summary->>'context_start_sequence')::bigint FROM agent_runtime_events e
                   WHERE e.agent_session_id=s.id AND e.event_type='session.created' ORDER BY sequence LIMIT 1) AS boundary,
                  b.current_profile_version_id
           FROM agent_sessions s JOIN bots b ON b.id=s.bot_id"""
    ):
        config = row["runtime_config"]
        saved = conn.execute(
            """SELECT c.response->'selection' AS selection FROM agent_invocations i
               JOIN command_receipts c ON c.key=i.idempotency_key
               WHERE i.agent_session_id=%s AND i.runtime_command_version='pao-execution/1'
               ORDER BY i.started_at NULLS LAST,i.id LIMIT 1""",
            (row["id"],),
        ).fetchone()
        selection = saved["selection"] if saved else None
        if selection is None:
            binding, instance = versions[row["runtime_binding_version_id"]]
            permission = config.get("effective_permission") or config.get("permission")
            selection = {
                "owner_id": str(row["owner_id"]),
                "bot_id": str(row["bot_id"]),
                "binding_id": str(binding),
                "runtime_instance_id": str(instance),
                "binding_version_id": str(row["runtime_binding_version_id"]),
                "profile_version_id": str(row["profile_version_id"]),
                "policy_profile_version_id": str(row["current_profile_version_id"]),
                "workspace_binding_id": str(row["workspace_binding_id"]),
                "workspace_generation": config.get("binding_generation"),
                "adapter_id": "dsh-desktop",
                "agent_type_id": "dsh.desktop",
                "adapter_contract_version": 1,
                "configuration_source": "profile",
                "purpose": row["kind"],
                "project_id": row["project_id"],
                "scope": "project" if row["project_id"] else "organization",
                "selected_by": "pinned",
                "permission_snapshot": {
                    **row["permission_snapshot"],
                    "permission": permission,
                },
                "native_configuration": {
                    "selection": config["selection"],
                    "permission": permission,
                },
                "declared_capabilities": {
                    "native_session": True,
                    "native_workspace": True,
                    "resume": True,
                    "reconcile": True,
                    "working_directory": True,
                    "session_close": True,
                    "session_inspection": True,
                    "native_attachments": True,
                    "file_input": True,
                },
                "observed_capabilities": {},
                "observed_at": None,
            }
        native = selection["declared_capabilities"].get("native_session", False)
        workspace = selection["declared_capabilities"].get("working_directory", False)
        if not workspace:
            selection.update(workspace_binding_id=None, workspace_generation=None)
        conn.execute(
            """UPDATE agent_sessions SET generation=%s,context_start_sequence=%s,selection=%s,
                 runtime_binding_version_id=%s,runtime_instance_id=%s,native_session_id=%s,native_workspace_id=%s,
                 title=%s,instructions_sha256=%s,workspace_generation=%s,working_directory=%s,workspace_binding_id=%s,
                 lease_id=NULL,lease_expires_at=NULL
               WHERE id=%s""",
            (
                row["epoch"],
                row["boundary"] or 0,
                Jsonb(selection),
                selection["binding_version_id"],
                selection["runtime_instance_id"],
                row["native_session_id"]
                if native and row["native_workspace_id"]
                else None,
                row["native_workspace_id"] if native else None,
                config.get("title") or "Agent 会话",
                config.get("agents_md_sha256") if workspace else None,
                config.get("binding_generation") if workspace else None,
                row["working_directory"] if workspace else None,
                row["workspace_binding_id"] if workspace else None,
                row["id"],
            ),
        )


def migrate_invocations(conn):
    conn.execute(
        """UPDATE agent_invocations i SET created_at=COALESCE(
               (SELECT c.created_at FROM chat_invocations c WHERE c.id=i.chat_invocation_id),i.started_at,s.created_at)
           FROM agent_sessions s WHERE s.id=i.agent_session_id"""
    )
    conn.execute(
        """UPDATE agent_invocations i SET request=c.response->'request',runtime_input=c.response->'payload',
                  result=(SELECT r.response FROM command_receipts r WHERE r.key=i.idempotency_key || ':result')
           FROM command_receipts c
           WHERE i.runtime_command_version='pao-execution/1' AND c.key=i.idempotency_key"""
    )
    conn.execute(
        """UPDATE agent_invocations i SET result=jsonb_build_object(
                 'invocation_id',i.id,'attempt',i.attempt,'text',m.content->>'text',
                 'output_tokens',i.usage_json->'output_tokens','status','completed')
           FROM messages m WHERE i.status='completed' AND i.result IS NULL
             AND i.assistant_message_id=m.id AND m.content->>'text' IS NOT NULL"""
    )
    conn.execute(
        """UPDATE agent_invocations i SET result=jsonb_build_object(
                 'invocation_id',i.id,'attempt',i.attempt,'text',a.content,
                 'output_tokens',i.usage_json->'output_tokens','status','completed')
           FROM agent_sessions s JOIN artifacts a ON a.run_id=s.task_run_id
           JOIN run_evidence e ON e.artifact_id=a.id AND e.artifact_checksum=a.checksum
           WHERE i.agent_session_id=s.id AND i.status='completed' AND i.result IS NULL
             AND a.name='agent-result.md' AND e.verification_status='verified_local'"""
    )
    conn.execute(
        """UPDATE agent_invocations SET status='unknown_outcome',outcome_certainty='unknown',
               failure_code='lost_worker',ended_at=coalesce(ended_at,now())
           WHERE status='running' AND dispatched_at IS NOT NULL"""
    )
    conn.execute(
        """UPDATE agent_invocations SET status='queued' WHERE status='running' AND dispatched_at IS NULL"""
    )
    conn.execute(
        """UPDATE agent_sessions s SET status=CASE WHEN EXISTS (
                 SELECT FROM agent_invocations i WHERE i.agent_session_id=s.id AND i.status='unknown_outcome')
                 THEN 'unknown_outcome' ELSE 'ready' END
           WHERE s.closed_at IS NULL AND (s.status='running' OR EXISTS (
                 SELECT FROM agent_invocations i WHERE i.agent_session_id=s.id AND i.status='unknown_outcome'))"""
    )
    conn.execute(
        """DELETE FROM command_receipts c USING agent_invocations i WHERE i.runtime_command_version='pao-execution/1'
             AND c.key IN (i.idempotency_key, i.idempotency_key || ':result')"""
    )


def retain_conversation_history(conn):
    for row in conn.execute(
        """SELECT c.* FROM conversations c WHERE c.dsh_session_id IS NOT NULL
           AND NOT EXISTS (SELECT FROM agent_sessions s WHERE s.conversation_id=c.id
                           AND s.native_session_id=c.dsh_session_id)"""
    ):
        db.emit(
            conn,
            "conversation.native_history_imported",
            "conversation",
            row["id"],
            project=row["project_id"],
            actor="migration",
            payload={
                "native_session_id": row["dsh_session_id"],
                "native_workspace_id": row["dsh_workspace_id"],
                "selection": row["dsh_selection"],
                "status": row["agent_state"],
                "profile_version_id": row["profile_version_id"],
            },
        )
        if row["status"] == "open" and row["profile_version_id"]:
            conn.execute(
                """INSERT INTO agent_sessions
                   (id,owner_id,bot_id,project_id,kind,scope_key,conversation_id,profile_version_id,
                    native_session_id,native_workspace_id,context_snapshot,status,failure_summary)
                   SELECT %s,%s,%s,%s,'chat','main',%s,%s,%s,%s,'{}','needs_reset',%s
                   WHERE NOT EXISTS (SELECT FROM agent_sessions WHERE conversation_id=%s AND bot_id=%s AND scope_key='main')""",
                (
                    uuid5(row["id"], "retired-native-mapping"),
                    row["owner_id"],
                    row["bot_id"],
                    row["project_id"],
                    row["id"],
                    row["profile_version_id"],
                    row["dsh_session_id"],
                    row["dsh_workspace_id"],
                    "历史原生会话未登记受管路径，请显式重置上下文",
                    row["id"],
                    row["bot_id"],
                ),
            )


def migrate(conn):
    conn.execute((ROOT / "105_pao_execution.sql").read_text())
    migrate_sessions(conn, retain_dsh_versions(conn))
    migrate_invocations(conn)
    retain_conversation_history(conn)
    conn.execute(
        """INSERT INTO bot_agent_runtime_preferences(owner_id,bot_id,default_binding_id,revision)
           SELECT b.owner_id,b.bot_id,(array_agg(b.id))[1],1 FROM agent_runtime_bindings b
           JOIN agent_runtime_binding_versions v ON v.id=b.active_version_id
           JOIN runtime_instances r ON r.id=b.runtime_instance_id
           WHERE b.enabled AND r.instance_key='dsh-desktop' AND v.change_reason='从已发布的 DSH 配置登记'
           GROUP BY b.owner_id,b.bot_id HAVING count(*)=1
           ON CONFLICT (owner_id,bot_id) DO NOTHING"""
    )
    for pin in conn.execute(
        """SELECT p.*,c.project_id FROM chat_recipient_sessions p
           JOIN conversations c ON c.id=p.conversation_id"""
    ):
        db.emit(
            conn,
            "conversation.recipient_profile_imported",
            "conversation",
            pin["conversation_id"],
            project=pin["project_id"],
            actor="migration",
            payload={
                key: pin[key] for key in ("bot_id", "session_id", "profile_version_id")
            },
        )
    for run in conn.execute(
        """SELECT r.id,r.runtime_session_ref,t.project_id FROM task_runs r JOIN tasks t ON t.id=r.task_id
           WHERE r.runtime_adapter='dsh-desktop'"""
    ):
        db.emit(
            conn,
            "task_run.native_history_imported",
            "task_run",
            run["id"],
            actor="migration",
            project=run["project_id"],
            payload={"native_session_id": run["runtime_session_ref"]},
        )
    conn.execute((ROOT / "105_pao_execution_finalize.sql").read_text())
    conn.execute("INSERT INTO pao_migrations(version) VALUES(105)")
