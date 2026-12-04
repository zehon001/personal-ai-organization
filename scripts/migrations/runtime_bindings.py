"""Discover initial A1 binding registrations from the revision 104 schema."""

from apps.api import agent_runtime_bindings as bindings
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
        bindings.BOT
        + """ WHERE COALESCE(w.owner_id,v.created_by)=%s AND v.id IS NOT NULL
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
        denied = (profile.get("permissions") or {}).get("action_denylist", [])
        projects = [project["id"] for project in bindings.owner_projects(conn, bot)]
        chat = "chat.respond" not in denied
        task = bool(projects) and "task.execute" not in denied
        purposes = [
            purpose for purpose, allowed in (("chat", chat), ("task", task)) if allowed
        ]
        if purposes:
            settings = bindings.VersionSettings(
                display_name="DSH Desktop",
                purposes=purposes,
                allow_organization=chat,
                project_ids=projects,
                change_reason="从已发布的 DSH 配置登记",
            )
            bindings.create(
                conn,
                bot,
                instance["id"],
                settings,
            )
