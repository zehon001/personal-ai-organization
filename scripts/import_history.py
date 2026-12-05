"""Restore a checksummed PAO backup into an empty local database and workspace."""

import argparse
import hashlib
import json
import os
import subprocess
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row

from apps.api import (
    capabilities,
    db,
    execution_ledger,
    workspace_domain,
    workspace_migration,
)
from apps.api.bootstrap import (
    BASELINE,
    DSH_BASELINE,
    PREVIOUS_BASELINE,
    RUNTIME_BASELINE,
    RUNTIME_PURPOSES,
    SKILL_RECEIPTS,
    foundation,
    install_schema,
)
from apps.api.runtime_contract import AdapterError

# Import application assembly before installing registered extension schemas.
from apps.extensions import router as _assembly  # noqa: F401
from scripts import retired_dolphin
from scripts.backup import pg_tool
from scripts.workspace_backup import avatar_path, avatar_references, verify_restore

DOLPHIN_BASELINE = 111
SUPPORTED = {
    DOLPHIN_BASELINE,
    PREVIOUS_BASELINE,
    DSH_BASELINE,
    RUNTIME_BASELINE,
    BASELINE,
}
ARCHIVE = {"pao_migrations"}
RUNTIME_PULSES = {"worker_liveness"}


def sha256(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def check_hash(path, expected):
    if path.is_symlink() or not path.is_file() or sha256(path) != expected:
        raise ValueError("文件与提供的 SHA-256 校验和不符")


def environment(params, database):
    env = dict(os.environ)
    env.pop("PGOPTIONS", None)
    for key, variable in {
        "host": "PGHOST",
        "port": "PGPORT",
        "user": "PGUSER",
        "password": "PGPASSWORD",
        "sslmode": "PGSSLMODE",
    }.items():
        if key in params:
            env[variable] = params[key]
    env["PAO_DATABASE_URL"] = make_conninfo(**{**params, "dbname": database})
    return env


@contextmanager
def restored_source(params, archive):
    dbname = "pao_history_" + uuid4().hex
    with psycopg.connect(**{**params, "dbname": "postgres"}, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(dbname)))
        try:
            env = environment(params, dbname)
            subprocess.run(
                [
                    pg_tool("pg_restore"),
                    "--no-owner",
                    "--no-acl",
                    "--clean",
                    "--if-exists",
                    "--exit-on-error",
                    "-d",
                    dbname,
                    str(archive),
                ],
                env=env,
                check=True,
            )
            with psycopg.connect(
                env["PAO_DATABASE_URL"], row_factory=dict_row
            ) as source:
                revision = source.execute(
                    "SELECT max(version) AS revision FROM pao_migrations"
                ).fetchone()["revision"]
                if revision not in SUPPORTED:
                    raise ValueError("请先按恢复文档把旧快照离线转换为基线 111")
                if revision < RUNTIME_BASELINE:
                    source.execute(RUNTIME_PURPOSES.read_text())
                if revision < BASELINE:
                    source.execute(SKILL_RECEIPTS.read_text())
                if revision == DOLPHIN_BASELINE:
                    for table in ("project_answers", "project_questions_gaps"):
                        source.execute(
                            sql.SQL(
                                "ALTER TABLE {} RENAME COLUMN sdk_version TO target_version"
                            ).format(sql.Identifier(table))
                        )
            with psycopg.connect(
                env["PAO_DATABASE_URL"], row_factory=dict_row
            ) as source:
                source.execute(
                    "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"
                )
                source.execute("SET LOCAL TIME ZONE 'UTC'")
                yield source, revision
        finally:
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(dbname)))


def metadata(conn):
    columns = {}
    for row in conn.execute(
        """SELECT table_name,column_name,is_generated FROM information_schema.columns
           WHERE table_schema=current_schema() AND table_name IN
           (SELECT tablename FROM pg_tables WHERE schemaname=current_schema())
           ORDER BY table_name,ordinal_position"""
    ):
        if row["is_generated"] == "NEVER":
            columns.setdefault(row["table_name"], []).append(row["column_name"])
    return columns


def projection(table, columns):
    where = (
        sql.SQL(" WHERE extension_id <> {}").format(
            sql.Literal(retired_dolphin.EXTENSION)
        )
        if table in retired_dolphin.REGISTRATION
        else sql.SQL("")
    )
    return sql.SQL("SELECT {} FROM {}{}").format(
        sql.SQL(",").join(map(sql.Identifier, columns)), sql.Identifier(table), where
    )


def transfer(source, target, table, columns):
    write = sql.SQL("COPY {} ({}) FROM STDIN").format(
        sql.Identifier(table),
        sql.SQL(",").join(map(sql.Identifier, columns)),
    )
    with (
        source.cursor().copy(
            sql.SQL("COPY ({}) TO STDOUT").format(projection(table, columns))
        ) as reader,
        target.cursor().copy(write) as writer,
    ):
        for block in reader:
            writer.write(block)


def fingerprint(conn, table, columns):
    # Use a total order over the copied columns. Destination defaults and generated values are outside the comparison.
    selected = projection(table, columns)
    query = sql.SQL(
        "COPY (SELECT * FROM ({}) p ORDER BY to_jsonb(p)::text) TO STDOUT"
    ).format(selected)
    digest = hashlib.sha256()
    with conn.cursor().copy(query) as stream:
        for block in stream:
            digest.update(block)
    count = conn.execute(
        sql.SQL("SELECT count(*) AS n FROM ({}) p").format(selected)
    ).fetchone()["n"]
    return {"rows": count, "sha256": digest.hexdigest()}


def constraint_mode(conn, constraints, setting):
    for item in constraints:
        conn.execute(
            sql.SQL("ALTER TABLE {} ALTER CONSTRAINT {} {}").format(
                sql.Identifier(item["table_name"]),
                sql.Identifier(item["conname"]),
                sql.SQL(setting),
            )
        )


def archive_fact(conn, ident, kind, key, value):
    from psycopg.types.json import Jsonb

    conn.execute(
        """INSERT INTO offline_import_facts(import_id,fact_type,source_key,original)
           VALUES(%s,%s,%s,%s)""",
        (ident, kind, str(key), Jsonb(value)),
    )


def preserve_table(source, target, table, ident):
    extracted = source.execute(
        sql.SQL(
            "SELECT to_jsonb(t) AS row FROM {} t ORDER BY to_jsonb(t)::text"
        ).format(sql.Identifier(table)),
    )
    for index, item in enumerate(extracted):
        archive_fact(target, ident, table, index, item["row"])


def retire_references(source, target, ident):
    changes = Counter()
    for state in source.execute(
        """SELECT owner_id, to_jsonb(t) AS original FROM domain_extension_states t
           WHERE extension_id=%s""",
        (retired_dolphin.EXTENSION,),
    ):
        key = f"{retired_dolphin.EXTENSION}:{state['owner_id']}"
        archive_fact(target, ident, "domain_extension_states", key, state["original"])
        changes["domain_extension_states"] += 1

    retired = [
        row["id"]
        for row in target.execute(
            """SELECT b.id FROM capability_bindings b
               JOIN capability_versions v USING (capability_id,version)
               WHERE v.manifest->>'extension'=%s""",
            (retired_dolphin.EXTENSION,),
        )
    ]
    if not retired:
        return dict(changes)
    for table, reference, active, update in (
        (
            "capability_bindings",
            "id",
            "revoked_at IS NULL",
            "revoked_at=now(), revoke_reason='离线恢复退役能力'",
        ),
        (
            "capability_tool_grants",
            "binding_id",
            "revoked_at IS NULL",
            "revoked_at=now()",
        ),
        (
            "automations",
            "capability_binding_id",
            "enabled",
            "enabled=false, updated_at=now()",
        ),
    ):
        result = target.execute(
            sql.SQL(
                """WITH archived AS (
                     INSERT INTO offline_import_facts(import_id,fact_type,source_key,original)
                     SELECT %s,%s,t.id::text,to_jsonb(t) FROM {table} t
                     WHERE {reference}=ANY(%s) AND {active}
                     RETURNING source_key
                   )
                   UPDATE {table} t SET {update} FROM archived a WHERE t.id=a.source_key::uuid"""
            ).format(
                table=sql.Identifier(table),
                reference=sql.Identifier(reference),
                active=sql.SQL(active),
                update=sql.SQL(update),
            ),
            (ident, table, retired),
        )
        if result.rowcount:
            changes[table] = result.rowcount
    return dict(changes)


def path_map(entries, root):
    paths = {}
    for name, value in entries.items():
        if source := value.get("source_path"):
            path = Path(source)
            if (
                not path.is_absolute()
                or ".." in path.parts
                or value["type"] != "directory"
            ):
                raise ValueError("工作区归档的来源定位无效")
            paths.setdefault(str(path), root / name)
    return paths


def directory_sources(conn, import_id, root, entries):
    from psycopg.types.json import Jsonb

    paths = path_map(entries, root)
    applied = set()
    for row in conn.execute(
        "SELECT * FROM bot_workspace_bindings ORDER BY id"
    ).fetchall():
        old = row["absolute_path"]
        if old is None:
            continue
        path = paths.get(old)
        if path != root / row["root_key"]:
            raise ValueError("归档缺少已登记的工作区根或来源不符")
        original = conn.execute(
            "SELECT to_jsonb(b) AS row FROM bot_workspace_bindings b WHERE id=%s",
            (row["id"],),
        ).fetchone()["row"]
        archive_fact(conn, import_id, "workspace_binding_source", row["id"], original)
        conn.execute(
            """UPDATE bot_workspace_bindings SET absolute_path=%s,configured_parent=%s,storage_name=%s WHERE id=%s""",
            (str(path), str(path.parent), path.name, row["id"]),
        )
        applied.add(row["id"])
    for row in conn.execute(
        "SELECT w.*,to_jsonb(w) AS imported_record FROM workspace_migrations w ORDER BY id"
    ).fetchall():
        archive_fact(
            conn,
            import_id,
            "workspace_migration_source",
            row["id"],
            row["imported_record"],
        )
        if row["applied_at"] is None:
            conn.execute(
                "UPDATE workspace_migrations SET state='invalidated',target_parent=%s WHERE id=%s",
                (str(root / "bots"), row["id"]),
            )
            continue
        parent = row["target_parent"]
        if parent is None:
            previous_path = row["previous"].get("absolute_path")
            if not previous_path:
                raise ValueError("未能定位历史迁移目标")
            parent = str(Path(previous_path).parent)
        target = paths.get(str(Path(parent) / row["target_name"]))
        if target is None:
            seal = hashlib.sha256(row["source_hash"].encode()).hexdigest()
            matching = [
                path
                for origin, path in paths.items()
                if Path(origin).name == row["target_name"]
                and entries.get(
                    str(
                        path.relative_to(root)
                        / ".pao"
                        / "manifests"
                        / f"{row['id']}.sha256"
                    ),
                    {},
                ).get("sha256")
                == seal
            ]
            if len(matching) != 1:
                raise ValueError("归档缺少历史迁移目标")
            target = matching[0]
        prior = dict(row["previous"])
        previous_path = prior.get("absolute_path")
        if previous_path:
            restored = paths.get(previous_path)
            if not restored:
                raise ValueError("归档缺少历史迁移前的工作区")
            prior.update(
                absolute_path=str(restored),
                configured_parent=str(restored.parent),
                storage_name=restored.name,
            )
        targets = {}
        for key, origin in row["sources"].items():
            restored = paths.get(origin)
            if restored is None:
                if row["manifest"].get(key) is not None:
                    raise ValueError("归档缺少历史迁移的已登记源")
                restored = root / "retained" / "unavailable" / row["id"].hex / key
            targets[key] = str(restored)
        conn.execute(
            """UPDATE workspace_migrations SET previous=%s,sources=%s,target_parent=%s,target_name=%s WHERE id=%s""",
            (Jsonb(prior), Jsonb(targets), str(target.parent), target.name, row["id"]),
        )
    for row in conn.execute(
        "SELECT w.*,to_jsonb(w) AS imported_record FROM bot_workspaces w"
    ).fetchall():
        if row["directory"] is None and row["built_directory"] is None:
            continue
        archive_fact(
            conn,
            import_id,
            "workspace_preferences_source",
            row["bot_id"],
            row["imported_record"],
        )
        built = paths.get(row["built_directory"])
        conn.execute(
            "UPDATE bot_workspaces SET directory=NULL,built_directory=%s WHERE bot_id=%s",
            (str(built) if built else None, row["bot_id"]),
        )
    return applied


def reconcile_boundaries(conn, import_id, moved):
    conn.execute(
        "UPDATE workspace_file_capabilities SET revoked_at=now() WHERE revoked_at IS NULL AND expires_at>now()"
    )
    changed = []
    for row in conn.execute(
        """SELECT a.id,to_jsonb(a) AS original FROM agent_invocations a JOIN agent_sessions s ON s.id=a.agent_session_id
           WHERE a.status IN ('running','queued') AND (a.dispatched_at IS NOT NULL OR s.workspace_binding_id=ANY(%s::uuid[]))""",
        (list(moved),),
    ).fetchall():
        item, session = execution_ledger.load(conn, row["id"])
        archive_fact(
            conn, import_id, "interrupted_import_invocation", row["id"], row["original"]
        )
        dispatched = item["dispatched_at"] is not None
        status = "unknown_outcome" if dispatched else "failed"
        error = AdapterError(
            "unknown_outcome" if dispatched else "configuration_error",
            "保留原派发并等待核验"
            if dispatched
            else "原调用未派发，工作区迁移后请重新选择会话",
        )
        execution_ledger.finish(
            conn,
            item,
            session,
            status,
            error=error,
            session_status=status if dispatched else "needs_reset",
        )
        changed.append(status)
    conn.execute(
        """UPDATE agent_sessions SET status='needs_reset',failure_summary='工作区已迁移，请确认后开启新代次',
                 lease_id=NULL,lease_expires_at=NULL
           WHERE workspace_binding_id=ANY(%s::uuid[]) AND working_directory IS NOT NULL
             AND closed_at IS NULL AND status NOT IN ('unknown_outcome','archived','closed')""",
        (list(moved),),
    )
    held = conn.execute(
        """SELECT a.agent_session_id,to_jsonb(a) AS original FROM agent_session_archives a
           WHERE acknowledged_at IS NULL ORDER BY agent_session_id"""
    ).fetchall()
    for archive in held:
        archive_fact(
            conn,
            import_id,
            "pending_native_archive",
            archive["agent_session_id"],
            archive["original"],
        )
        conn.execute(
            "UPDATE agent_session_archives SET next_attempt_at='infinity' WHERE agent_session_id=%s",
            (archive["agent_session_id"],),
        )
    return dict(Counter(changed)), len(held)


def verify_assets(conn, root, entries):
    avatars = avatar_references(conn)
    for bot_id, asset_id in avatars:
        entry = entries.get(avatar_path(bot_id, asset_id), {})
        if entry.get("type") != "file" or entry.get("sha256") != asset_id.removeprefix(
            "avatar-"
        ):
            raise ValueError("归档缺少 Profile 引用的头像或头像摘要不符")

    bindings = conn.execute(
        """SELECT b.* FROM bot_workspace_bindings b
           WHERE EXISTS (SELECT 1 FROM artifact_sources a WHERE a.binding_id=b.id)"""
    )
    count = 0
    for binding in bindings:
        roots = workspace_migration.applied_roots(conn, binding)
        for artifact in conn.execute(
            "SELECT artifact_id,generation,sha256,byte_count FROM artifact_sources WHERE binding_id=%s",
            (binding["id"],),
        ):
            origin = roots.get(artifact["generation"])
            if origin is None:
                raise ValueError("归档缺少产物所属的工作区代次")
            directory = (
                workspace_domain.location(origin).relative_to(root)
                / "artifacts"
                / str(artifact["artifact_id"])
            )
            content = entries.get((directory / "content").as_posix(), {})
            if (
                content.get("type") != "file"
                or content.get("sha256") != artifact["sha256"]
                or content.get("bytes") != artifact["byte_count"]
                or entries.get((directory / "manifest.json").as_posix(), {}).get("type")
                != "file"
            ):
                raise ValueError("归档缺少产物原始文件或产物摘要不符")
            count += 1
    return count, len(avatars)


def migrate_data(
    source, target, revision, root, entries, backup_digest, *, retired=None
):
    from psycopg.types.json import Jsonb

    target.execute("SET LOCAL TIME ZONE 'UTC'")
    target.execute("SELECT pg_advisory_xact_lock(71305)")
    if metadata(target):
        raise ValueError("导入目标数据库必须为空")
    from_cols = metadata(source)
    if retired_dolphin.TABLES.intersection(from_cols) and retired is None:
        raise ValueError("必须先完成已退役业务的离线导出")
    install_schema(target)
    for installed in source.execute(
        "SELECT * FROM domain_extension_schemas WHERE extension_id<>%s",
        (retired_dolphin.EXTENSION,),
    ):
        extension = capabilities.EXTENSIONS.get(installed["extension_id"])
        if extension is None or extension.schema_version != installed["version"]:
            raise ValueError("归档包含未登记的扩展结构版本")
        # The source's schema receipt is transferred with the rest of its data.
        extension.install(target)
    to_cols = metadata(target)
    constraints = target.execute(
        """SELECT con.conrelid::regclass::text AS table_name,con.conname
           FROM pg_constraint con JOIN pg_namespace n ON n.oid=con.connamespace
           WHERE con.contype='f' AND n.nspname=current_schema() AND NOT con.condeferrable"""
    ).fetchall()
    constraint_mode(target, constraints, "DEFERRABLE INITIALLY DEFERRED")
    target.execute("SET CONSTRAINTS ALL DEFERRED")
    target.execute("ALTER TABLE bots DISABLE TRIGGER workspace_lifecycle")
    target.execute(
        "ALTER TABLE workspace_migrations DISABLE TRIGGER immutable_workspace_plan"
    )
    comparison = {}
    skipped = ARCHIVE | RUNTIME_PULSES | retired_dolphin.TABLES
    for table, columns in sorted(from_cols.items()):
        if table in skipped:
            continue
        if table not in to_cols or set(columns) - set(to_cols[table]):
            raise ValueError(f"历史表缺少目标列映射: {table}")
        transfer(source, target, table, columns)
        expected = fingerprint(source, table, columns)
        actual = fingerprint(target, table, columns)
        if actual != expected:
            raise ValueError(f"数据指纹或数量不一致: {table}")
        comparison[table] = expected
    for row in source.execute(
        "SELECT sequencename FROM pg_sequences WHERE schemaname=current_schema()"
    ):
        sequence = row["sequencename"]
        old = source.execute(
            sql.SQL("SELECT last_value,is_called FROM {}").format(
                sql.Identifier(sequence)
            )
        ).fetchone()
        target.execute(
            "SELECT setval(%s,%s,%s)", (sequence, old["last_value"], old["is_called"])
        )
    ident = uuid4()
    # One immutable receipt is inserted once final database and workspace checks have passed.
    boundary = directory_sources(target, ident, root, entries)
    artifact_count, avatar_count = verify_assets(target, root, entries)
    recovered, held = reconcile_boundaries(target, ident, boundary)
    retired_changes = retire_references(source, target, ident)
    verification = {
        "tables": comparison,
        "workspace_entries": len(entries),
        "workspaces_relocated": len(boundary),
        "workspace_artifacts_verified": artifact_count,
        "profile_avatars_verified": avatar_count,
        "dispatch_states_changed": recovered,
        "native_archive_requests_held": held,
    }
    if retired is not None:
        verification["retired_export"] = retired
    if retired_changes:
        verification["retired_changes"] = retired_changes
    target.execute(
        """INSERT INTO offline_imports(id,owner_id,source_revision,backup_sha256,verification)
           VALUES(%s,%s,%s,%s,%s)""",
        (ident, db.OWNER, revision, backup_digest, Jsonb(verification)),
    )
    for name in sorted(ARCHIVE & from_cols.keys()):
        preserve_table(source, target, name, ident)
    archive_fact(target, ident, "workspace_manifest", "source", entries)
    foundation(target)
    target.execute("SET CONSTRAINTS ALL IMMEDIATE")
    target.execute("ALTER TABLE bots ENABLE TRIGGER workspace_lifecycle")
    target.execute(
        "ALTER TABLE workspace_migrations ENABLE TRIGGER immutable_workspace_plan"
    )
    constraint_mode(target, constraints, "NOT DEFERRABLE")
    return {
        "import_id": str(ident),
        "source_revision": revision,
        "tables_verified": len(comparison),
        "workspace_entries_verified": len(entries),
        "workspaces_relocated": len(boundary),
        "workspace_artifacts_verified": artifact_count,
        "profile_avatars_verified": avatar_count,
        "dispatch_states_changed": recovered,
        "native_archive_requests_held": held,
        **({"retired_export": retired} if retired is not None else {}),
        **({"retired_changes": retired_changes} if retired_changes else {}),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup", type=Path, required=True)
    parser.add_argument("--backup-sha256", required=True)
    parser.add_argument("--workspace-archive", type=Path, required=True)
    parser.add_argument("--workspace-archive-sha256", required=True)
    parser.add_argument("--workspace-manifest", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument(
        "--retired-output", type=Path, help="已退役业务的私有离线导出文件（不覆盖）"
    )
    parser.add_argument(
        "--target-database",
        required=True,
        help="必须与 PAO_DATABASE_URL 的空目标数据库一致",
    )
    parser.add_argument("--workspace-root", type=Path, required=True)
    args = parser.parse_args()
    params = conninfo_to_dict(db.dsn())
    host = params.get("host", "")
    if params.get("dbname") != args.target_database or args.target_database in {
        "postgres",
        "template0",
        "template1",
    }:
        parser.error("请声明与连接一致的空目标数据库")
    if host not in ("", "localhost", "127.0.0.1", "::1") and not host.startswith("/"):
        parser.error("离线导入仅支持本机 PostgreSQL")
    check_hash(args.backup, args.backup_sha256)
    check_hash(args.workspace_archive, args.workspace_archive_sha256)
    check_hash(args.workspace_manifest, args.manifest_sha256)
    entries = json.loads(args.workspace_manifest.read_text())
    root = args.workspace_root.absolute()
    if root.is_symlink() or (
        root.exists() and (not root.is_dir() or any(root.iterdir()))
    ):
        parser.error("目标 Workspace 根必须为空")
    with TemporaryDirectory(dir=root.parent, prefix="pao-workspace-import-") as scratch:
        prepared = Path(scratch) / "workspace"
        verify_restore(args.workspace_archive, prepared, entries)
        with restored_source(params, args.backup) as (source, revision):
            with psycopg.connect(**params, row_factory=dict_row) as target:
                if metadata(target):
                    raise ValueError("导入目标数据库必须为空")
                retirement = retired_dolphin.export(
                    source,
                    metadata(source),
                    args.retired_output,
                    revision,
                    args.backup_sha256,
                )
                receipt = migrate_data(
                    source,
                    target,
                    revision,
                    root,
                    entries,
                    args.backup_sha256,
                    retired=retirement,
                )
                os.rename(prepared, root)
            print(json.dumps(receipt, ensure_ascii=False))


if __name__ == "__main__":
    main()
