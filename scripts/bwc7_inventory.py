"""Read-only inventory. Output contains logical locations, metadata and digests only."""

import json
import os
from pathlib import Path

import httpx

from apps.api import bot_workspaces as studio
from apps.api import db, dsh_agent
from apps.api import workspace_files as files
from apps.api.workspace_migration import category


def inventory():
    records = {}
    # Workspace/session membership is independent of the session cwd projection.
    with httpx.Client(trust_env=False) as client:
        token = os.environ.get("PAO_TEST_DSH_TOKEN")
        res = client.get(
            "http://127.0.0.1:49301/api/orchestrator/workspaces",
            headers={"x-api-token": token} if token else {},
        )
        res.raise_for_status()
        native = {w["workspaceId"]: w for w in res.json()["workspaces"]}
    with db.transaction() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        for slug, *_ in db.SEED:
            bot = conn.execute(
                "SELECT b.id,w.id binding,w.absolute_path,w.status,w.quota_bytes FROM bots b JOIN bot_workspace_bindings w ON b.id=w.bot_id WHERE b.slug=%s",
                (slug,),
            ).fetchone()
            pref = studio.stored(conn, bot["id"])
            default = studio.ROOT / str(bot["id"])
            active = (
                Path(pref["directory"]) / (".pao-bot-" + str(bot["id"]))
                if pref["directory"]
                else default
            )
            locations = {
                "organization": Path(bot["absolute_path"]),
                "studio-default": default,
                "studio-active": active,
            }
            if pref["built_directory"]:
                locations["studio-built"] = Path(pref["built_directory"])
            roots = {}
            for k, path in locations.items():
                alias = next((key for key in roots if locations[key] == path), None)
                if alias:
                    roots[k] = {"same_as": alias}
                    continue
                try:
                    with files.absolute_directory(path) as fd:
                        info = os.fstat(fd)
                        roots[k] = {
                            "mode": info.st_mode & 0o7777,
                            "owner": "self" if info.st_uid == os.getuid() else "other",
                            "entries": {
                                p: {**v, "category": category(p, k)}
                                for p, v in files.scan(fd, bot["quota_bytes"]).items()
                            },
                        }
                except FileNotFoundError:
                    roots[k] = {"exists": False}
            refs = conn.execute(
                """SELECT runtime_session_ref ref,native_workspace_id ws,working_directory cwd,kind FROM agent_sessions WHERE bot_id=%s
                    UNION ALL SELECT dsh_session_id,dsh_workspace_id,NULL,'legacy-chat' FROM conversations c WHERE bot_id=%s AND dsh_session_id IS NOT NULL
                    AND NOT EXISTS (SELECT FROM agent_sessions s WHERE s.runtime_session_ref=c.dsh_session_id) ORDER BY ref""",
                (bot["id"], bot["id"]),
            ).fetchall()
            projections = []
            for s in refs:
                w = native.get(s["ws"]) or {}
                row = {
                    "kind": s["kind"],
                    "ref": s["ref"],
                    "workspace": s["ws"],
                    "registered": s["ref"] in w.get("sessionIds", []),
                }
                try:
                    values = dsh_agent.call(
                        "session/projections", {"sessionId": s["ref"]}
                    )["values"]
                    cwd = Path(values["workingDirectory"])
                    row.update(
                        cwd=next(
                            (
                                k + "/" + str(cwd.relative_to(p))
                                for k, p in locations.items()
                                if cwd.is_relative_to(p)
                            ),
                            "legacy-dsh/" + cwd.name,
                        ),
                        registry_cwd_matches=str(cwd) == w.get("path"),
                        db_cwd_matches=str(cwd) == s["cwd"] if s["cwd"] else None,
                        preset=values.get("agentPreset"),
                        permission=values["permissions"]["currentValue"],
                    )
                except dsh_agent.DSHErr as err:
                    row["projection_error"] = err.code
                projections.append(row)
            artifacts = conn.execute(
                """SELECT a.id,a.run_id,a.artifact_type,a.checksum,octet_length(a.content) AS bytes,
                          a.checksum=encode(sha256(convert_to(a.content,'UTF8')),'hex') AS verified
                          FROM artifacts a JOIN tasks t ON t.id=a.task_id WHERE t.assignee_bot_id=%s ORDER BY a.id""",
                (bot["id"],),
            ).fetchall()
            records[slug] = {
                "binding": str(bot["binding"]),
                "status": bot["status"],
                "configured_parent": "selected" if pref["directory"] else "default",
                "stored_preferences": bool(
                    conn.execute(
                        "SELECT 1 FROM bot_workspaces WHERE bot_id=%s", (bot["id"],)
                    ).fetchone()
                ),
                "roots": roots,
                "sessions": projections,
                "artifacts": artifacts,
            }
    return records


if __name__ == "__main__":
    print(json.dumps(inventory(), ensure_ascii=False, indent=2, default=str))
