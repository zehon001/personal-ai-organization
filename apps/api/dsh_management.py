"""Administration of plugins installed in the local Desktop Adapter."""

from uuid import UUID

from fastapi import APIRouter, HTTPException

from . import core, db, plugins
from .dependencies import Conn

router = APIRouter(
    prefix="/agent-runtime/adapters/dsh-desktop/plugins", tags=["DSH 桌面插件"]
)


@router.get("/sources", response_model=list[plugins.Source])
def plugin_sources(conn: Conn):
    return conn.execute("SELECT * FROM plugin_sources ORDER BY title,id").fetchall()


@router.post("/sources", status_code=201, response_model=plugins.Source)
def add_plugin_source(body: plugins.SourceInput):
    address, title, entries = plugins.discover(body.url)
    with db.transaction() as conn:
        return plugins.save_source(conn, address, title, entries)


@router.post("/sources/{source_id}/refresh", response_model=plugins.Source)
def refresh_plugin_source(source_id: UUID):
    with db.transaction() as conn:
        source = core.row(conn, "plugin_sources", source_id)
    _, title, entries = plugins.discover(source["url"])
    with db.transaction() as conn:
        return plugins.refresh_source(conn, source_id, title, entries)


@router.delete("/sources/{source_id}", response_model=plugins.Removal)
def delete_plugin_source(source_id: UUID, conn: Conn):
    if not conn.execute(
        "DELETE FROM plugin_sources WHERE id=%s RETURNING id", (source_id,)
    ).fetchone():
        raise HTTPException(404, "插件来源不存在")
    return {"status": "removed"}


@router.get("/bundles", response_model=list[plugins.Bundle])
def plugin_bundles(conn: Conn):
    return plugins.bundles(conn)


@router.post("/bundles/install", response_model=plugins.Change)
def install_plugin(body: plugins.Install):
    return plugins.install(body)


@router.post("/bundles/manage", response_model=plugins.Change)
def manage_plugin(body: plugins.BundleAction):
    return plugins.manage(body)
