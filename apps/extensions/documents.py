"""Versioned document inputs available to any authorized project."""

import re
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from apps.api import db
from apps.api import models as m
from apps.api.dependencies import Conn, RequiredKey
from apps.api.runtime import digest

router = APIRouter(tags=["文档"])


class Document(m.Input):
    project_id: m.Project
    title: m.Short
    body: m.Text


class DocumentView(BaseModel):
    id: UUID
    project_id: str
    title: str
    checksum: str
    created_at: datetime


@router.get("/documents", response_model=list[DocumentView])
def documents(project_id: m.Project, conn: Conn):
    db.authorize_project(conn, project_id)
    return conn.execute(
        """SELECT id,project_id,title,checksum,created_at FROM reading_documents
           WHERE owner_id=%s AND project_id=%s ORDER BY created_at DESC,id DESC""",
        (db.OWNER, project_id),
    ).fetchall()


@router.post("/documents", status_code=201, response_model=DocumentView)
def save_document(body: Document, conn: Conn, key: RequiredKey):
    db.authorize_project(conn, body.project_id)

    def save():
        doc = conn.execute(
            """INSERT INTO reading_documents(project_id,owner_id,title,body,checksum)
               VALUES(%s,%s,%s,%s,%s) RETURNING *""",
            (body.project_id, db.OWNER, body.title, body.body, digest(body.body)),
        ).fetchone()
        db.emit(
            conn,
            "document.saved",
            "document",
            doc["id"],
            project=body.project_id,
            payload={"checksum": doc["checksum"]},
        )
        return doc

    return db.once(conn, key, "document.save", body, save)


def excerpt(text):
    values = [
        s.strip()
        for s in re.findall(
            r"[^。！？.!?\n]+(?:[。！？.!?]+|$)", text.strip(), re.MULTILINE
        )
        if s.strip()
    ]
    return "\n".join(values[:2])[:1200] or text.strip()[:1200]
