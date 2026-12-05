"""Project creation and explicit, independently audited member access."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import AwareDatetime, BaseModel, Field

from . import core, db
from . import models as m
from .dependencies import Conn, RequiredKey

router = APIRouter(prefix="/projects", tags=["项目授权"])


class Create(m.Input):
    title: m.Short


class MemberChange(m.Input):
    enabled: bool
    expected_revision: int = Field(ge=0)
    valid_until: AwareDatetime | None = None
    reason: m.Short


class Membership(BaseModel):
    bot_id: UUID
    project_id: str
    revision: int
    valid_from: datetime | None
    valid_until: datetime | None
    enabled: bool
    effective: bool


def create(conn, title, *, ident=None):
    ident = str(ident or uuid4())
    row = conn.execute(
        "INSERT INTO projects(id,title) VALUES(%s,%s) RETURNING *", (ident, title)
    ).fetchone()
    conn.execute(
        "INSERT INTO owner_projects(owner_id,project_id) VALUES(%s,%s)",
        (db.OWNER, ident),
    )
    db.emit(
        conn,
        "project.created",
        "project",
        db.OWNER,
        project=ident,
        payload={"project_id": ident},
    )
    return row


@router.post("", status_code=201, response_model=m.ProjectView)
def new_project(body: Create, conn: Conn, key: RequiredKey):
    return db.once(conn, key, "project.create", body, lambda: create(conn, body.title))


MEMBERS = """SELECT m.bot_id,m.project_id,m.revision,
  CASE WHEN isfinite(m.valid_from) THEN m.valid_from END AS valid_from,
  CASE WHEN isfinite(m.valid_until) THEN m.valid_until END AS valid_until,
  m.valid_from<=now() AND (m.valid_until IS NULL OR m.valid_until>now()) AS enabled,
  EXISTS(SELECT 1 FROM current_bot_memberships effective WHERE (effective.project_id,effective.bot_id)=
  (m.project_id,m.bot_id)) AS effective FROM bot_memberships m WHERE m.project_id=%s"""


@router.get("/{project_id}/members", response_model=list[Membership])
def members(project_id: m.Project, conn: Conn):
    db.authorize_project(conn, project_id)
    return conn.execute(MEMBERS + " ORDER BY bot_id", (project_id,)).fetchall()


@router.put("/{project_id}/members/{bot_id}", response_model=Membership)
def member(
    project_id: m.Project,
    bot_id: UUID,
    body: MemberChange,
    conn: Conn,
    key: RequiredKey,
):
    db.authorize_project(conn, project_id)
    bot = core.row(conn, "bots", bot_id)

    def save():
        if body.valid_until and (
            not body.enabled or body.valid_until <= datetime.now(UTC)
        ):
            raise HTTPException(422, "授权到期时间须晚于当前时间")
        if body.enabled and bot["lifecycle"] in ("retired", "archived"):
            raise HTTPException(409, "已退役或归档的成员无法获授项目")
        original = conn.execute(
            "SELECT revision FROM bot_memberships WHERE project_id=%s AND bot_id=%s FOR UPDATE",
            (project_id, bot_id),
        ).fetchone()
        if (original["revision"] if original else 0) != body.expected_revision:
            raise HTTPException(409, "项目授权已变化")
        if body.enabled:
            conn.execute(
                """INSERT INTO bot_memberships(bot_id,project_id,valid_from,valid_until)
                   VALUES(%s,%s,now(),%s) ON CONFLICT(bot_id,project_id) DO UPDATE
                   SET valid_from=now(),valid_until=excluded.valid_until,revision=bot_memberships.revision+1""",
                (bot_id, project_id, body.valid_until),
            )
        elif original:
            conn.execute(
                """UPDATE bot_memberships SET valid_until=GREATEST(now(),valid_from+interval '1 microsecond'),
                   revision=revision+1 WHERE project_id=%s AND bot_id=%s""",
                (project_id, bot_id),
            )
        else:
            raise HTTPException(404, "该成员没有此项目授权")
        row = conn.execute(
            MEMBERS + " AND m.bot_id=%s", (project_id, bot_id)
        ).fetchone()
        conn.execute(
            """INSERT INTO project_membership_events(owner_id,bot_id,project_id,revision,granted,valid_until,reason)
               VALUES(%s,%s,%s,%s,%s,%s,%s)""",
            (
                db.OWNER,
                bot_id,
                project_id,
                row["revision"],
                body.enabled,
                row["valid_until"],
                body.reason,
            ),
        )
        db.emit(
            conn,
            "project.member_granted" if body.enabled else "project.member_revoked",
            "bot",
            bot_id,
            project=project_id,
            payload={"revision": row["revision"]},
        )
        return row

    return db.once(conn, key, f"project.member/{project_id}/{bot_id}", body, save)
