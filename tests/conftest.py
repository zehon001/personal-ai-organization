from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql

from apps.api import db
from apps.api.main import app


@pytest.fixture
def client(monkeypatch):
    schema = "pao_pilot_" + uuid4().hex
    with psycopg.connect(db.dsn(), autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    monkeypatch.setenv("PGOPTIONS", "-c search_path=" + schema)
    try:
        with TestClient(
            app, base_url="http://localhost", client=("127.0.0.1", 9100)
        ) as client:
            yield client
    finally:
        with psycopg.connect(db.dsn(), autocommit=True) as admin:
            admin.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema))
            )
