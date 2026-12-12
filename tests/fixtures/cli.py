"""Run isolated service processes and offline restore commands."""

import json
import os
import subprocess
import sys
from contextlib import contextmanager
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from apps.api import db


@contextmanager
def process(args, **options):
    proc = subprocess.Popen(
        [sys.executable, "-m", *args],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        **options,
    )
    try:
        yield proc
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3)


@contextmanager
def databases():
    params = conninfo_to_dict(db.dsn())
    host = params.get("host", "")
    assert host in ("", "localhost", "127.0.0.1", "::1") or host.startswith("/")
    names = [f"pao_portability_{uuid4().hex}" for _ in range(2)]
    with psycopg.connect(**{**params, "dbname": "postgres"}, autocommit=True) as admin:
        created = []
        try:
            for name in names:
                admin.execute(
                    sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name))
                )
                created.append(name)
            yield [
                (name, make_conninfo(**{**params, "dbname": name})) for name in names
            ]
        finally:
            for name in created:
                admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


def shell(module, *args, cwd=None):
    command = [sys.executable, "-m", module, *map(str, args)]
    result = subprocess.run(
        command,
        cwd=cwd,
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)
