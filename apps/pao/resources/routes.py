from pathlib import Path

from fastapi import APIRouter, UploadFile
from pydantic import BaseModel, Field

from .. import store
from . import inventory
from .attachments import UPLOAD_LIMIT, read_attachment, serve, upload
from .cleanup import collect
from .io import accessible, require
from .package import scan
from .workspace import artifact, check_workspace, overview, work_file, workspace

router = APIRouter()


class Location(BaseModel):
    path: str


class Import(Location):
    sha256: str
    replace: bool = False


class Digest(BaseModel):
    sha256: str


class Switch(BaseModel):
    enabled: bool


class Bind(BaseModel):
    names: list[str]
    expected: dict[str, str] | None = None
    refresh: list[str] = Field(default_factory=list)


class Preference(BaseModel):
    workspace: str = ""


class Restore(Location):
    target: str


@router.post("/skills/check")
def check(body: Location):
    with accessible():
        return inventory.inspect(inventory.source_path(body.path))


@router.post("/skills/discover")
def discover_skills():
    # Show candidate folders only after explicit user action. Validation and
    # import still use the same read-only preflight as a manually entered path.
    result = []
    for path in (Path.home() / ".agents" / "skills", Path.home() / ".codex" / "skills"):
        if not path.is_dir() or path.is_symlink():
            continue
        for item in sorted(path.iterdir()):
            if (
                not item.name.startswith(".")
                and not item.is_symlink()
                and item.is_dir()
                and (item / "SKILL.md").is_file()
            ):
                result.append(str(item))
    return result


@router.post("/skills/import")
def import_skill(body: Import):
    with accessible():
        pkg = scan(inventory.source_path(body.path), digest=body.sha256)
        with store.db(write=True) as c:
            return inventory.install(c, pkg, body.replace)


@router.get("/skills")
def validate():
    if not store.initialized():
        return []
    with store.db() as c:
        return inventory.skills(c, verify=True)


@router.post("/skills/{name}/enabled")
def toggle(name: str, body: Switch):
    with store.db(write=True) as c:
        require(
            c.execute(
                "UPDATE skills SET enabled=? WHERE name=?", (body.enabled, name)
            ).rowcount,
            "找不到此技能",
            404,
        )
        return {"enabled": body.enabled}


@router.post("/skills/{name}/delete")
def delete(name: str, body: Digest):
    with accessible(), store.db(write=True) as c:
        inventory.delete_skill(c, name, body.sha256)
    return {"issues": collect()}


@router.post("/bots/{bot_id}/skills")
def bind(bot_id: str, body: Bind):
    with accessible(), store.db(write=True) as c:
        if body.expected is not None:
            require(
                body.expected == inventory.bindings(c, bot_id),
                "技能绑定已被其他窗口修改，请重新打开选择器",
            )
        return inventory.bind(c, bot_id, body.names, body.refresh)


@router.post("/bots/{bot_id}/workspace/check")
def verify(bot_id: str, body: Preference):
    with store.db() as c:
        path = check_workspace(c, bot_id, body.workspace)
        return {
            "path": path,
            "managed": not body.workspace,
            "exists": Path(path).exists(),
        }


@router.get("/bots/{bot_id}/workspace")
def info(bot_id: str, path: str = ""):
    with accessible(), store.db() as c:
        return overview(c, bot_id, path)


@router.get("/bots/{bot_id}/file")
def file(bot_id: str, path: str = "", artifact_id: str = "", download: bool = False):
    with accessible(), store.db() as c:
        if artifact_id:
            path, data = artifact(c, bot_id, artifact_id)
        else:
            data, _ = work_file(c, bot_id, workspace(c, bot_id), path)
    return serve(Path(path).name, data, download)


@router.post("/bots/{bot_id}/attachments")
def attach(bot_id: str, file: UploadFile, conversation_id: str = ""):
    data = file.file.read(UPLOAD_LIMIT + 1)
    with accessible(), store.db(write=True) as c:
        return upload(
            c,
            bot_id,
            conversation_id,
            file.filename or "",
            data,
            file.content_type or "",
        )


@router.get("/bots/{bot_id}/attachments/{file_id}")
def attachment(bot_id: str, file_id: str, download: bool = False):
    with accessible(), store.db() as c:
        name, data, _ = read_attachment(c, bot_id, file_id)
    return serve(name, data, download)


@router.post("/backup")
def backup():
    from .snapshot import backup

    with accessible():
        return {"path": str(backup())}


@router.post("/restore")
def restore(body: Restore):
    from .snapshot import restore

    with accessible():
        return {"path": str(restore(body.path, body.target))}
