"""Back up the local organization DB and verify a restore in a newly created sibling DB."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

from apps.api.db import dsn


def pg_tool(name):
    override = os.environ.get("PAO_PG_BIN")
    if override:
        return str(Path(override) / name)
    if found := shutil.which(name):
        return found
    prefix = subprocess.check_output(
        ["brew", "--prefix", "postgresql@17"], text=True
    ).strip()
    return str(Path(prefix) / "bin" / name)


def summary(conn):
    tables = conn.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename"
    ).fetchall()
    result = {}
    for (table,) in tables:
        query = sql.SQL("""SELECT count(*),md5(coalesce(string_agg(fingerprint,'' ORDER BY fingerprint),''))
            FROM (SELECT md5(to_jsonb(t)::text) AS fingerprint FROM public.{} t) rows""").format(
            sql.Identifier(table)
        )
        result[table] = conn.execute(query).fetchone()
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--output", type=Path, required=True, help="新备份文件路径（不覆盖）"
    )
    p.add_argument(
        "--workspace-output",
        type=Path,
        help="附带受管 Bot 目录的私有 tar.gz，并在空目录回读校验",
    )
    args = p.parse_args()
    workspace_count = None
    if args.workspace_output:
        args.workspace_output.parent.mkdir(parents=True, exist_ok=True)
        sidecar = Path(str(args.workspace_output) + ".manifest.json")
        if (
            sidecar.exists()
            or args.output.resolve() == sidecar.resolve()
            or args.workspace_output.exists()
            or args.output.exists()
            or args.workspace_output.resolve() == args.output.resolve()
        ):
            p.error("请使用两个不同且尚不存在的备份文件名")
    params = conninfo_to_dict(dsn())
    host = params.get("host", "")
    if host not in ("", "localhost", "127.0.0.1", "::1") and not host.startswith("/"):
        p.error("此工具只验证本机开发数据库")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    name = "pao_restore_" + uuid4().hex
    # Keep command line free of passwords. Pass individual connection settings via libpq variables.
    env = os.environ.copy()
    keys = {
        "host": "PGHOST",
        "port": "PGPORT",
        "user": "PGUSER",
        "password": "PGPASSWORD",
        "sslmode": "PGSSLMODE",
    }
    for key, var in keys.items():
        if key in params:
            env[var] = params[key]
    with TemporaryDirectory(dir=args.output.parent) as t:
        archive = Path(t) / "org.dump"
        from scripts.workspace_backup import freeze

        with (
            psycopg.connect(**params) as writer_lock,
            freeze(writer_lock) if args.workspace_output else nullcontext(),
            psycopg.connect(**params) as source,
        ):
            source.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            source.execute("SET TIME ZONE 'UTC'")
            snapshot = source.execute("SELECT pg_export_snapshot()").fetchone()[0]
            subprocess.run(
                [
                    pg_tool("pg_dump"),
                    "-Fc",
                    "--no-owner",
                    "--schema=public",
                    "--snapshot",
                    snapshot,
                    "-f",
                    str(archive),
                    params["dbname"],
                ],
                env=env,
                check=True,
            )
            expected = summary(source)
            if args.workspace_output:
                from scripts.workspace_backup import verify_restore, write_archive

                bundle = Path(t) / "workspaces.tar.gz"
                manifest = write_archive(source, bundle)
                manifest_file = Path(t) / "manifest.json"
                manifest_bytes = json.dumps(
                    manifest, sort_keys=True, separators=(",", ":")
                ).encode()
                manifest_file.write_bytes(manifest_bytes)
                manifest_file.chmod(0o600)
                workspace_count = verify_restore(
                    bundle,
                    Path(t) / "restored-workspaces",
                    json.loads(manifest_file.read_bytes()),
                )
        with psycopg.connect(
            **{**params, "dbname": "postgres"}, autocommit=True
        ) as admin:
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
            try:
                subprocess.run(
                    [
                        pg_tool("pg_restore"),
                        "--exit-on-error",
                        "--clean",
                        "--if-exists",
                        "--no-owner",
                        "--no-acl",
                        "-d",
                        name,
                        str(archive),
                    ],
                    env=env,
                    check=True,
                )
                with psycopg.connect(**{**params, "dbname": name}) as restored:
                    restored.execute("SET TIME ZONE 'UTC'")
                    if summary(restored) != expected:
                        raise RuntimeError("恢复后数据指纹或行数不一致")
            finally:
                admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
        archive.chmod(0o600)
        os.link(archive, args.output)
        if args.workspace_output:
            try:
                os.link(bundle, args.workspace_output)
                try:
                    os.link(manifest_file, sidecar)
                except OSError:
                    args.workspace_output.unlink()
                    raise
            except OSError:
                args.output.unlink()
                raise
    print(
        json.dumps(
            {
                "restored": True,
                "tables_checked": len(expected),
                "workspace_entries_verified": workspace_count,
                "backup": args.output.name,
                "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest()
                if args.workspace_output
                else None,
            }
        )
    )


if __name__ == "__main__":
    main()
