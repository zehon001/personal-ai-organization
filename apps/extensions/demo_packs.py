"""Owner-managed example manifests and durable installation provenance."""

from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid5

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

from apps.api import bot_studio, db, projects
from apps.api import models as m
from apps.api.dependencies import Conn, RequiredKey
from apps.api.profile_schema import BotProfile
from apps.api.workspace_migration import fingerprint

from .documents import create_document

router = APIRouter(prefix="/demo-packs", tags=["演示包"])
State = Literal["active", "disabled", "uninstalled"]
Operation = Literal["install", "upgrade", "disable", "resume", "uninstall"]


class Entry(m.Input):
    key: m.Short
    title: m.Short
    since: int = Field(gt=0)


class Project(Entry):
    kind: Literal["project"]


class Member(Entry):
    kind: Literal["bot"]
    slug: bot_studio.Slug
    instructions: m.Text
    projects: list[m.Short]


class Document(Entry):
    kind: Literal["document"]
    project: m.Short
    text: m.Text


class Manifest(m.Input):
    id: m.Short
    title: m.Short
    versions: list[int] = Field(min_length=1)
    items: list[Annotated[Project | Member | Document, Field(discriminator="kind")]]

    @model_validator(mode="after")
    def validate_references(self):
        by_key = {}
        slugs = set()
        if sorted(set(self.versions)) != self.versions or self.versions[0] < 1:
            raise ValueError("演示包版本需按正整数顺序登记")
        for item in self.items:
            if item.key in by_key or item.since not in self.versions:
                raise ValueError("演示包条目键或版本有误")
            references = (
                item.projects
                if isinstance(item, Member)
                else [item.project]
                if isinstance(item, Document)
                else []
            )
            if any(
                not isinstance(by_key.get(ref), Project)
                or by_key[ref].since > item.since
                for ref in references
            ):
                raise ValueError("演示包条目必须引用先登记的项目")
            if isinstance(item, Member):
                if item.slug in slugs:
                    raise ValueError("演示包成员标识重复")
                slugs.add(item.slug)
            by_key[item.key] = item
        return self

    def entries(self, version):
        if version not in self.versions:
            raise HTTPException(404, "演示包没有此版本")
        return [item for item in self.items if item.since <= version]


MANIFESTS = {
    manifest.id: manifest
    for path in sorted(Path(__file__).with_name("packs").glob("*.json"))
    for manifest in [Manifest.model_validate_json(path.read_bytes())]
}


class Installation(BaseModel):
    pack_id: str
    version: int
    revision: int
    state: State
    manifest_digest: str
    installed_at: datetime
    updated_at: datetime


class Selection(m.Input):
    version: int = Field(gt=0)


class Command(m.Input):
    version: int | None = Field(default=None, gt=0)
    expected_revision: int = Field(ge=0)
    reason: m.Short


def manifest_for(key):
    manifest = MANIFESTS.get(key)
    if manifest is None:
        raise HTTPException(404, "未登记的演示包")
    return manifest


def installation(conn, key):
    return conn.execute(
        "SELECT * FROM demo_pack_installations WHERE owner_id=%s AND pack_id=%s",
        (db.OWNER, key),
    ).fetchone()


def item_id(pack, item):
    return uuid5(db.OWNER, f"demo-pack/{pack}/{item.key}")


def catalog_item(conn, spec, item, existing):
    ident = item_id(spec.id, item)
    digest = fingerprint(item.model_dump(mode="json"))
    prior = existing.get(item.key)
    if prior:
        status = "existing" if prior["definition_digest"] == digest else "conflict"
        return {
            "key": item.key,
            "kind": item.kind,
            "title": item.title,
            "status": status,
            "resource_id": prior["resource_id"],
            "digest": digest,
        }
    if isinstance(item, Project):
        collision = conn.execute(
            "SELECT 1 FROM projects WHERE id=%s", (str(ident),)
        ).fetchone()
    elif isinstance(item, Member):
        collision = conn.execute(
            "SELECT 1 FROM bots WHERE slug=%s", (item.slug,)
        ).fetchone()
    else:
        collision = conn.execute(
            "SELECT 1 FROM reading_documents WHERE id=%s", (ident,)
        ).fetchone()
    return {
        "key": item.key,
        "kind": item.kind,
        "title": item.title,
        "status": "conflict" if collision else "create",
        "resource_id": None,
        "digest": digest,
    }


def preview(conn, spec, version):
    existing = {
        row["item_key"]: row
        for row in conn.execute(
            "SELECT * FROM demo_pack_items WHERE owner_id=%s AND pack_id=%s",
            (db.OWNER, spec.id),
        )
    }
    return [catalog_item(conn, spec, item, existing) for item in spec.entries(version)]


def materialize(conn, pack_id, item, links, reason):
    if isinstance(item, Project):
        return projects.create(conn, item.title, ident=item_id(pack_id, item))["id"]
    if isinstance(item, Member):
        profile = BotProfile.model_validate(
            {
                "role_card": {
                    "identity": {"display_name": item.title},
                    "active_card_id": "default",
                    "cards": [
                        {"id": "default", "name": "角色卡", "lead": item.instructions}
                    ],
                },
                "organization_permissions": {
                    "project_allowlist": [links[ref] for ref in item.projects]
                },
            }
        )
        bot = bot_studio.create(conn, item.slug, profile, reason)
        draft = bot_studio.draft(conn, bot)
        bot_studio.confirm_publication(
            conn,
            bot,
            bot_studio.Publish(
                expected_revision=draft["revision"], change_reason=reason
            ),
        )
        return str(bot["id"])
    return str(
        create_document(
            conn,
            links[item.project],
            item.title,
            item.text,
            ident=item_id(pack_id, item),
        )["id"]
    )


@router.get("")
def listing(conn: Conn) -> list[dict]:
    return [
        {
            "id": spec.id,
            "title": spec.title,
            "versions": spec.versions,
            "installation": installation(conn, spec.id),
        }
        for spec in MANIFESTS.values()
    ]


@router.post("/{pack_id}/preview")
def plan(pack_id: str, body: Selection, conn: Conn) -> dict:
    spec = manifest_for(pack_id)
    return {
        "pack_id": pack_id,
        "version": body.version,
        "items": preview(conn, spec, body.version),
        "installation": installation(conn, pack_id),
    }


@router.get("/{pack_id}/items")
def items(pack_id: str, conn: Conn) -> list[dict]:
    manifest_for(pack_id)
    return conn.execute(
        "SELECT * FROM demo_pack_items WHERE owner_id=%s AND pack_id=%s ORDER BY item_key",
        (db.OWNER, pack_id),
    ).fetchall()


def change_state(conn, spec, operation, body):
    current = installation(conn, spec.id)
    initial_revision = current["revision"] if current else 0
    if initial_revision != body.expected_revision:
        raise HTTPException(409, "演示包安装状态已变化")
    state = current["state"] if current else "uninstalled"
    version = (
        body.version
        if body.version is not None
        else (current["version"] if current else spec.versions[-1])
    )
    valid = {
        "install": state == "uninstalled"
        and (current is None or current["version"] == version),
        "upgrade": current is not None
        and state != "uninstalled"
        and version > current["version"],
        "disable": state == "active",
        "resume": state == "disabled",
        "uninstall": current is not None and state != "uninstalled",
    }
    if not valid[operation]:
        raise HTTPException(409, "此安装状态或版本不允许该操作")
    materializing = operation in ("install", "upgrade")
    if not materializing and body.version is not None:
        raise HTTPException(422, "此操作沿用已安装版本")
    target = {
        "install": "active",
        "disable": "disabled",
        "resume": "active",
        "uninstall": "uninstalled",
    }.get(operation, state)
    entries = spec.entries(version)
    planned = preview(conn, spec, version) if materializing else []
    if any(item["status"] == "conflict" for item in planned):
        raise HTTPException(409, "演示包条目冲突，请核对预览")
    digest = fingerprint([entry.model_dump(mode="json") for entry in entries])
    revision = initial_revision + 1
    row = conn.execute(
        """INSERT INTO demo_pack_installations(owner_id,pack_id,version,revision,state,manifest_digest)
           VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(owner_id,pack_id) DO UPDATE
           SET version=excluded.version,revision=excluded.revision,state=excluded.state,
               manifest_digest=excluded.manifest_digest,updated_at=now() RETURNING *""",
        (db.OWNER, spec.id, version, revision, target, digest),
    ).fetchone()
    if materializing:
        links = {}
        for entry, item in zip(entries, planned, strict=True):
            ident = item["resource_id"]
            if ident is None:
                ident = materialize(conn, spec.id, entry, links, body.reason)
                conn.execute(
                    """INSERT INTO demo_pack_items(owner_id,pack_id,item_key,resource_kind,resource_id,
                       introduced_version,definition_digest) VALUES(%s,%s,%s,%s,%s,%s,%s)""",
                    (
                        db.OWNER,
                        spec.id,
                        entry.key,
                        entry.kind,
                        ident,
                        entry.since,
                        item["digest"],
                    ),
                )
            links[entry.key] = ident
    conn.execute(
        """INSERT INTO demo_pack_events(owner_id,pack_id,version,revision,state,action,reason)
           VALUES(%s,%s,%s,%s,%s,%s,%s)""",
        (db.OWNER, spec.id, version, revision, target, operation, body.reason),
    )
    db.emit(
        conn,
        f"demo_pack.{operation}",
        "demo_pack",
        uuid5(db.OWNER, "demo-pack/" + spec.id),
        payload={
            "pack_id": spec.id,
            "version": version,
            "revision": revision,
            "state": target,
        },
    )
    return row


@router.post("/{pack_id}/{operation}", response_model=Installation)
def lifecycle(
    pack_id: str, operation: Operation, body: Command, conn: Conn, key: RequiredKey
):
    spec = manifest_for(pack_id)
    return db.once(
        conn,
        key,
        f"demo_pack/{pack_id}/{operation}",
        body,
        lambda: change_state(conn, spec, operation, body),
    )
