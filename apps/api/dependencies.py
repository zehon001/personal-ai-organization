from typing import Annotated

import psycopg
from fastapi import Depends, Header, Request

from . import db


def connection(request: Request):
    with db.transaction() as conn:
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            # This single-owner application serializes related write decisions.
            conn.execute("SELECT pg_advisory_xact_lock(71305)")
        yield conn


Conn = Annotated[psycopg.Connection, Depends(connection, scope="function")]
Key = Annotated[
    str | None, Header(alias="Idempotency-Key", max_length=160, min_length=1)
]
RequiredKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=160)
]
