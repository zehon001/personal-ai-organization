"""Discover initial A1 binding registrations from the revision 104 schema."""

from uuid import uuid4

from apps.api import db, dsh_agent, runtime_registry


def migrate(conn):
    instance = conn.execute(
        """SELECT id FROM runtime_instances WHERE owner_id=%s AND instance_key='dsh-desktop'
           AND agent_type_id=%s AND adapter_id=%s""",
        (db.OWNER, runtime_registry.DSH_TYPE, runtime_registry.DSH_ADAPTER),
    ).fetchone()
    if not instance:
        return
    for bot in conn.execute(
        """SELECT b.id,b.current_profile_version_id,v.profile
           FROM bots b JOIN effective_profile_versions v ON v.id=b.current_profile_version_id
           LEFT JOIN bot_workspace_bindings w ON w.bot_id=b.id
           WHERE COALESCE(w.owner_id,v.created_by)=%s
             AND b.lifecycle NOT IN ('draft','retired','archived')""",
        (db.OWNER,),
    ):
        profile = bot["profile"]
        runtime = profile.get("runtime") or {}
        if runtime.get("response_mode") == "deterministic_service":
            continue
        previous = conn.execute(
            """SELECT id FROM bot_runtime_bindings WHERE bot_id=%s AND created_by=%s
               AND enabled AND runtime_adapter=%s""",
            (bot["id"], db.OWNER, runtime_registry.DSH_ADAPTER),
        ).fetchone()
        adapter = runtime.get("runtime_adapter_id")
        if adapter != dsh_agent.ADAPTER and not (adapter is None and previous):
            continue
        permissions = profile.get("permissions") or {}
        denied = permissions.get("action_denylist", [])
        projects = []
        if "project.read" not in denied:
            projects = [
                project["project_id"]
                for project in conn.execute(
                    """SELECT m.project_id FROM current_bot_memberships m
                       JOIN current_owner_projects o USING(project_id)
                       WHERE m.bot_id=%s AND o.owner_id=%s AND m.project_id=ANY(%s)
                       ORDER BY m.project_id""",
                    (bot["id"], db.OWNER, permissions.get("project_allowlist", [])),
                )
            ]
        chat = "chat.respond" not in denied
        task = bool(projects) and "task.execute" not in denied
        purposes = [
            purpose for purpose, allowed in (("chat", chat), ("task", task)) if allowed
        ]
        if purposes:
            binding, version = uuid4(), uuid4()
            conn.execute(
                """INSERT INTO agent_runtime_bindings
                     (id,owner_id,bot_id,runtime_instance_id,active_version_id) VALUES(%s,%s,%s,%s,%s)""",
                (binding, db.OWNER, bot["id"], instance["id"], version),
            )
            conn.execute(
                """INSERT INTO agent_runtime_binding_versions
                     (id,owner_id,bot_id,binding_id,version_number,display_name,purposes,
                      allow_organization,project_ids,configuration_source,source_profile_version_id,change_reason,created_by)
                   VALUES (%s,%s,%s,%s,1,'DSH Desktop',%s,%s,%s,'profile',%s,'从已发布的 DSH 配置登记',%s)""",
                (
                    version,
                    db.OWNER,
                    bot["id"],
                    binding,
                    purposes,
                    chat,
                    projects,
                    bot["current_profile_version_id"],
                    db.OWNER,
                ),
            )
