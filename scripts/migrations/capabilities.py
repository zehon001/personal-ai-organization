"""Convert historical project access to explicit versioned capability grants."""

from pathlib import Path

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from apps.api import capabilities, db

OLD_SERVICE_ROLES = {
    "personal-assistant": {
        "project.progress",
        "project.qa.lookup",
        "dolphin.reports.latest",
        "document.excerpt",
        "document.text_excerpt",
    },
    "dolphin-reporter": {"dolphin.reports.latest", "dolphin.reports.snapshot"},
    "dolphin-investigator": {
        "dolphin.reports.latest",
        "dolphin.investigations.from_report",
    },
    "sdk-qa": {"project.qa.lookup"},
    "document-reader": {"document.excerpt"},
}


def migrate(conn):
    path = Path(__file__).resolve().parents[2] / "apps/api/109_capabilities.sql"
    conn.execute(path.read_text())
    capabilities.seed_versions(conn)
    rows = conn.execute(
        """SELECT b.id,b.slug,a.project_id,v.profile FROM bots b
           JOIN current_bot_memberships a ON a.bot_id=b.id
           JOIN current_owner_projects p ON p.project_id=a.project_id AND p.owner_id=%s
           JOIN bot_profile_versions v ON (v.bot_id,v.id)=(b.id,b.current_profile_version_id)
           WHERE b.lifecycle='active'""",
        (db.OWNER,),
    ).fetchall()
    installed = set()
    for row in rows:
        policy = row["profile"]["organization_permissions"]
        project = row["project_id"]
        if (
            project not in policy["project_allowlist"]
            or "project.read" in policy["action_denylist"]
        ):
            continue
        for capability_id in sorted(OLD_SERVICE_ROLES.get(row["slug"], ())):
            if capability_id.startswith("dolphin.") and project != "dolphin":
                continue
            if capability_id == "project.qa.lookup" and not project.startswith("sdk-"):
                continue
            if capability_id.startswith("document.") and project != "documents":
                continue
            spec = capabilities.CATALOG[capability_id, 1]
            actions = sorted(set(spec.actions) - set(policy["action_denylist"]))
            if not actions or "capability.execute" in policy["action_denylist"]:
                continue
            grant = conn.execute(
                """INSERT INTO capability_bindings(owner_id,bot_id,project_id,capability_id,
                   version,actions,grant_reason) VALUES(%s,%s,%s,%s,1,%s,%s) RETURNING id""",
                (
                    db.OWNER,
                    row["id"],
                    project,
                    capability_id,
                    actions,
                    "历史服务配置和当前项目授权",
                ),
            ).fetchone()
            if spec.tool_id:
                conn.execute(
                    "INSERT INTO capability_tool_grants(binding_id,tool_id,reason) VALUES(%s,%s,%s)",
                    (grant["id"], spec.tool_id, "历史服务配置和当前项目授权"),
                )
            if spec.extension:
                installed.add(spec.extension)
    for extension in sorted(installed):
        conn.execute(
            "INSERT INTO domain_extension_states VALUES(%s,%s,true,1)",
            (db.OWNER, extension),
        )
    conn.execute("INSERT INTO pao_migrations(version) VALUES(109)")


def migrate_tasks(conn):
    path = Path(__file__).resolve().parents[2] / "apps/api/110_capability_tasks.sql"
    conn.execute(path.read_text())
    conn.execute(
        """INSERT INTO historical_task_modes SELECT id,execution_mode,status FROM tasks
           WHERE execution_mode<>'agent_runtime';
           INSERT INTO historical_automation_settings SELECT id,target,document_id,enabled FROM automations;"""
    )
    for rule in conn.execute("SELECT * FROM automations ORDER BY id").fetchall():
        capability_id = {
            "document_excerpt": "document.excerpt",
            "report_snapshot": "dolphin.reports.snapshot",
        }[rule["target"]]
        grant = conn.execute(
            """SELECT id FROM capability_bindings WHERE owner_id=%s AND bot_id=%s AND project_id=%s
               AND capability_id=%s AND revoked_at IS NULL""",
            (rule["owner_id"], rule["bot_id"], rule["project_id"], capability_id),
        ).fetchone()
        original_input = (
            {"source_id": str(rule["document_id"])} if rule["document_id"] else {}
        )
        conn.execute(
            """UPDATE automations SET capability_binding_id=%s,capability_input=%s,
               enabled=enabled AND %s WHERE id=%s""",
            (
                grant["id"] if grant else None,
                Jsonb(original_input),
                grant is not None,
                rule["id"],
            ),
        )
        if grant is None:
            continue
        pending = conn.execute(
            """SELECT t.id,e.aggregate_id FROM automation_runs ar JOIN tasks t ON t.id=ar.task_id
               LEFT JOIN event_outbox e ON e.event_id=ar.source_event_id AND e.project_id=t.project_id
               WHERE ar.automation_id=%s AND t.execution_mode='local_readonly' AND t.attempt=0
                 AND t.status IN ('draft','queued','assigned','blocked')""",
            (rule["id"],),
        ).fetchall()
        for task in pending:
            current = dict(original_input)
            if task["aggregate_id"]:
                current["source_id"] = str(task["aggregate_id"])
            try:
                _, spec = capabilities.task_target(
                    conn,
                    grant["id"],
                    project=rule["project_id"],
                    bot_id=rule["bot_id"],
                    action="execute",
                )
                value = spec.pin(
                    conn, rule["project_id"], capabilities.validate_input(spec, current)
                )
            except HTTPException:
                continue
            conn.execute(
                """UPDATE tasks SET execution_mode='capability',capability_binding_id=%s,
                   capability_action='execute',capability_input=%s WHERE id=%s""",
                (grant["id"], Jsonb(value.model_dump(mode="json")), task["id"]),
            )
    conn.execute(
        """UPDATE task_runs r SET status='unknown_outcome' FROM tasks t WHERE r.task_id=t.id
            AND t.execution_mode IN ('demo_receipt','local_readonly') AND t.attempt=r.attempt
            AND r.status IN ('running','waiting_for_input','waiting_approval');
           UPDATE tasks SET execution_mode='historical',retryable=false,
            error_message=CASE WHEN status IN ('draft','queued','assigned','running','retrying','waiting_for_input','waiting_approval')
                               THEN '历史任务已停止，原执行须单独核对' ELSE error_message END,
            status=CASE WHEN status IN ('running','waiting_for_input','waiting_approval') AND attempt>0 THEN 'unknown_outcome'
                        WHEN status IN ('draft','queued','assigned','running','retrying','waiting_for_input','waiting_approval') THEN 'blocked'
                        ELSE status END
            WHERE execution_mode IN ('demo_receipt','local_readonly');
           ALTER TABLE tasks ADD CHECK (execution_mode IN ('agent_runtime','capability','historical')),
            ADD CHECK ((execution_mode='capability')=(capability_binding_id IS NOT NULL
                AND capability_action IS NOT NULL AND capability_input IS NOT NULL
                AND jsonb_typeof(capability_input)='object')),
            ADD CHECK (execution_mode='capability' OR (capability_input IS NULL AND capability_action IS NULL));
           ALTER TABLE automations DROP COLUMN target,DROP COLUMN document_id,
            ADD CHECK (capability_binding_id IS NOT NULL OR NOT enabled),
            ADD CHECK (jsonb_typeof(capability_input)='object');
           INSERT INTO pao_migrations(version) VALUES(110);"""
    )
