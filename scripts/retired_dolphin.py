"""Write a private offline record of the retired integration from a restored backup."""

import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from psycopg import sql

EXTENSION = "dolphin-data"
TABLES = frozenset(
    {
        "pilot_reports",
        "pilot_findings",
        "finding_decisions",
        "investigation_log_evidence",
        "change_proposals",
        "change_actions",
        "sandbox_labels",
        "change_results",
        "sandbox_releases",
        "sandbox_release_manifests",
        "historical_release_reviews",
    }
)
REGISTRATION = ("domain_extension_schemas", "domain_extension_states")
ALL_ROWS = sql.SQL("true")


def rows(conn, table, where=ALL_ROWS, params=()):
    query = sql.SQL(
        "SELECT to_jsonb(t)::text AS row FROM {} t WHERE {} ORDER BY 1"
    ).format(sql.Identifier(table), where)
    return [item["row"] for item in conn.execute(query, params)]


def export(conn, source_tables, path, revision, backup_digest):
    present = TABLES.intersection(source_tables)
    if not present:
        if conn.execute(
            "SELECT 1 FROM domain_extension_schemas WHERE extension_id=%s", (EXTENSION,)
        ).fetchone():
            raise ValueError("已退役集成的安装回执存在，但缺少业务表")
        if conn.execute(
            "SELECT 1 FROM domain_extension_states WHERE extension_id=%s AND enabled",
            (EXTENSION,),
        ).fetchone():
            raise ValueError("已退役集成处于启用状态，但缺少业务表")
        return None
    if present != TABLES:
        raise ValueError("已退役集成的备份结构不完整")
    if path is None:
        raise ValueError("请使用 --retired-output 指定新的私有离线导出文件")

    records = {table: rows(conn, table) for table in sorted(TABLES)}
    for table in REGISTRATION:
        records[table] = rows(conn, table, sql.SQL("extension_id=%s"), (EXTENSION,))
    ids = [
        json.loads(item)["id"]
        for table in (
            "pilot_reports",
            "pilot_findings",
            "change_proposals",
            "sandbox_releases",
        )
        for item in records[table]
    ]
    projects = [
        json.loads(item)["project_id"]
        for table in ("pilot_reports", "pilot_findings")
        for item in records[table]
    ]
    records["projects"] = rows(conn, "projects", sql.SQL("id=ANY(%s)"), (projects,))
    records["capability_invocations"] = rows(
        conn,
        "capability_invocations",
        sql.SQL(
            """capability_id LIKE 'dolphin.%%' OR EXISTS (
               SELECT 1 FROM capability_evidence e
               WHERE e.invocation_id=t.id AND e.source_ref=ANY(%s))"""
        ),
        (ids,),
    )
    invocations = [json.loads(item) for item in records["capability_invocations"]]
    calls = [item["id"] for item in invocations]
    approvals = ids + [
        item["approval_id"] for item in invocations if item["approval_id"] is not None
    ]
    records["approvals"] = rows(
        conn,
        "approvals",
        sql.SQL("id::text=ANY(%s) OR resource_id=ANY(%s)"),
        (approvals, ids),
    )
    records["approval_decisions"] = rows(
        conn,
        "approval_decisions",
        sql.SQL("approval_id::text=ANY(%s)"),
        ([json.loads(item)["id"] for item in records["approvals"]],),
    )
    records["capability_evidence"] = rows(
        conn, "capability_evidence", sql.SQL("invocation_id::text=ANY(%s)"), (calls,)
    )
    records["run_evidence"] = rows(
        conn, "run_evidence", sql.SQL("source_ref=ANY(%s)"), (ids + calls,)
    )

    header = {"source_revision": revision, "backup_sha256": backup_digest}
    with NamedTemporaryFile(dir=path.parent, mode="w+b") as temporary:
        temporary.write((json.dumps(header)[:-1] + ', "tables": {\n').encode())
        for index, (table, entries) in enumerate(records.items()):
            if index:
                temporary.write(b",\n")
            temporary.write((json.dumps(table) + ": [").encode())
            temporary.write(",\n".join(entries).encode())
            temporary.write(b"]")
        temporary.write(b"\n}}\n")
        temporary.flush()
        temporary.seek(0)
        digest = hashlib.file_digest(temporary, "sha256").hexdigest()
        os.link(Path(temporary.name), path)
    return {
        "sha256": digest,
        "tables": {table: len(entries) for table, entries in records.items()},
    }
