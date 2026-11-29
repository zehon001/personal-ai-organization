"""Copy and verify a pinned manifest before atomically changing the binding pointer."""

import hashlib
import json
import os
import stat
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from . import (
    bot_workspaces as studio,
)
from . import (
    core,
    db,
)
from . import (
    managed_workspaces as work,
)
from . import (
    workspace_domain as domain,
)
from . import (
    workspace_files as fs,
)
from .models import Input


class PlanInput(Input):
    directory: str | None = Field(None, max_length=4096)


class Receipt(BaseModel):
    id: UUID
    binding_id: UUID
    base_generation: int
    state: str
    target_parent: str | None = None
    source_hash: str
    files: int
    conflicts: int


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def source_paths(conn, row):
    roots = {"organization": str(domain.location(row))}
    if row["schema_version"] == 1:
        for label, path in domain.resolve_binding(conn, row["bot_id"])[
            "legacy_paths"
        ].items():
            if path not in roots.values():
                roots[label] = path
    return roots


def capture(sources, quota):
    result = {}
    for name, path in sources.items():
        try:
            with fs.absolute_directory(path) as fd:
                result[name] = fs.scan(fd, quota)
        except FileNotFoundError:
            result[name] = None
    return result


def root_modes(sources):
    modes = {}
    for label, path in sources.items():
        try:
            with fs.absolute_directory(path) as fd:
                modes[label] = stat.S_IMODE(os.fstat(fd).st_mode)
        except FileNotFoundError:
            pass
    return modes


def pin_source_modes(conn, plan, quota):
    if plan["source_modes"]:
        return plan
    # Plans recorded before 097 contain the complete entry manifest but lack root modes.
    if fingerprint(capture(plan["sources"], quota)) != plan["source_hash"]:
        raise HTTPException(409, "旧计划的源清单已变化，请核验后处理")
    return conn.execute(
        "UPDATE workspace_migrations SET source_modes=%s WHERE id=%s RETURNING *",
        (Jsonb(root_modes(plan["sources"])), plan["id"]),
    ).fetchone()


def sources_match(plan, quota, *, sealed=False, partial=False):
    actual = capture(plan["sources"], quota)
    modes = root_modes(plan["sources"])

    def matches(mode, original):
        if partial:
            return mode in (original, original & ~0o222)
        return mode == (original & ~0o222 if sealed else original)

    for key, expected in plan["source_modes"].items():
        if key not in modes or not matches(modes[key], expected):
            return False
    for key, tree in actual.items():
        original = plan["manifest"][key]
        if tree is None or original is None:
            if tree != original:
                return False
            continue
        for path, item in tree.items():
            if path not in original or not matches(
                item["mode"], original[path]["mode"]
            ):
                return False
            item["mode"] = original[path]["mode"]
    return fingerprint(actual) == plan["source_hash"]


def retain_modes(plan, *, read_only):
    for label, tree in plan["manifest"].items():
        if tree is None:
            continue
        with fs.absolute_directory(plan["sources"][label]) as fd:
            for path, item in tree.items():
                bits = fs.parts(path)
                with fs.directory(fd, bits[:-1]) as parent:
                    flags = fs.DIR if item["type"] == "directory" else fs.READ
                    handle = os.open(bits[-1], flags, dir_fd=parent)
                    try:
                        current = os.fstat(handle)
                        fs.check(current, folder=item["type"] == "directory")
                        mode = item["mode"] & ~0o222 if read_only else item["mode"]
                        if stat.S_IMODE(current.st_mode) != mode:
                            os.fchmod(handle, mode)
                    finally:
                        os.close(handle)
            original = plan["source_modes"][label]
            os.fchmod(fd, original & ~0o222 if read_only else original)


def destination(origin, source, modern):
    head, *tail = source.split("/")
    if modern:
        return source
    if origin == "organization":
        if head == "profile":
            return "/".join(("identity", *tail))
        if head == "memory-export":
            return "/".join(("memory", "exports", *tail))
        if head in {"sessions", "shared", "knowledge", "artifacts", "tmp", "identity"}:
            return source
    elif source in ("AGENTS.md", "PERSON.md", "TASK.md"):
        return "identity/" + source
    return ".pao/legacy/" + origin + "/" + source


def mapped(manifest, modern, *, trace=None):
    selected = {}
    for origin in sorted(manifest, key=lambda name: (name != "organization", name)):
        conflicts = set()
        for name, item in sorted((manifest[origin] or {}).items()):
            target = destination(origin, name, modern)
            if any(str(p) in conflicts for p in Path(name).parents) or any(
                str(parent) in selected
                and selected[str(parent)][2]["type"] != "directory"
                for parent in Path(target).parents
            ):
                conflicts.add(name)
                target = ".pao/migration-conflicts/" + origin + "/" + name
            prior = selected.get(target)
            duplicate = prior and all(
                prior[2][k] == item[k] for k in ("type", "sha256", "mode")
            )
            if prior and not duplicate:
                conflicts.add(name)
                target = ".pao/migration-conflicts/" + origin + "/" + name
                if target in selected:
                    raise ValueError("迁移冲突目录已被占用")
            fs.parts(target)
            if trace is not None:
                trace[origin][name].update(
                    destination=target, deduplicated=bool(duplicate)
                )
            if not duplicate:
                selected[target] = (origin, name, item)
    return selected


def category(path, origin):
    head = path.split("/", 1)[0]
    if head in ("identity", "profile") or path in ("AGENTS.md", "PERSON.md", "TASK.md"):
        return "identity"
    if head in ("memory", "memory-export"):
        return "memory-export"
    if head == "artifacts":
        return "artifact"
    if path.startswith("sessions/task/") and "/output/" in path:
        return "task-output"
    if head in ("sessions", "STATE.md"):
        return "session"
    if head in ("shared", "reports") or origin.startswith("studio") and head == "data":
        return "user-file"
    return "unknown"


def public_manifest(plan):
    from copy import deepcopy

    tree = deepcopy(plan["manifest"])
    mapped(tree, plan["previous"]["schema_version"] == 2, trace=tree)
    for origin, files in tree.items():
        for path, entry in (files or {}).items():
            entry["category"] = category(path, origin)
    return tree


def checked(operation, *args):
    try:
        return operation(*args)
    except (OSError, ValueError):
        raise HTTPException(409, "目录归属、权限或迁移清单校验失败") from None


def receipt(plan):
    targets = mapped(plan["manifest"], plan["previous"]["schema_version"] == 2)
    return Receipt(
        **plan,
        files=sum(e["type"] == "file" for _, _, e in targets.values()),
        conflicts=sum(k.startswith(".pao/migration-conflicts/") for k in targets),
    )


def locked(conn, bot):
    studio.require_idle(conn, core.row(conn, "bots", bot))
    row = work.require_binding(conn, bot)
    if (
        row["status"] in ("suspended", "archived")
        or conn.execute(
            """SELECT 1 FROM agent_sessions
            WHERE bot_id=%s AND lease_id IS NOT NULL UNION ALL SELECT 1 FROM tasks
            WHERE assignee_bot_id=%s AND status='running' LIMIT 1""",
            (bot, bot),
        ).fetchone()
    ):
        raise HTTPException(409, "工作区存在活动执行或已停用")
    return row


def plan(conn, bot, parent):
    row = locked(conn, bot)
    if not row["absolute_path"]:
        row = work.reconcile(conn, bot)
    if parent:
        parent = str(studio.parent_directory(parent))
        chosen = Path(parent)
        if any(
            (p / ".git").exists()
            or p.name.startswith(".pao-bot-")
            or p.name in (".dsh", ".bizarch")
            for p in (chosen, *chosen.parents)
        ):
            raise HTTPException(422, "请选择独立的资料目录")
        for bound in conn.execute(
            "SELECT absolute_path FROM bot_workspace_bindings WHERE absolute_path IS NOT NULL"
        ):
            if chosen.is_relative_to(bound["absolute_path"]):
                raise HTTPException(422, "父目录不能位于现有工作区内")
    sources = source_paths(conn, row)
    manifest = capture(sources, row["quota_bytes"])
    if manifest["organization"] is None and (
        row["absolute_path"] is not None
        or all(tree is None for tree in manifest.values())
    ):
        raise HTTPException(409, "组织工作区缺失，请先核验")
    ident = uuid4()
    previous = {
        k: row[k]
        for k in (
            "configured_parent",
            "absolute_path",
            "storage_name",
            "migration_state",
            "migration_id",
            "schema_version",
            "manifest_hash",
        )
    }
    result = conn.execute(
        """INSERT INTO workspace_migrations(id,binding_id,base_generation,previous,sources,target_parent,target_name,manifest,source_hash,source_modes)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (
            ident,
            row["id"],
            row["generation"],
            Jsonb(jsonable_encoder(previous)),
            Jsonb(sources),
            parent,
            f".pao-bot-{bot}-{ident}",
            Jsonb(manifest),
            fingerprint(manifest),
            Jsonb(root_modes(sources)),
        ),
    ).fetchone()
    db.emit(
        conn,
        "workspace.migration_planned",
        "bot",
        bot,
        payload={"migration_id": ident, "manifest": result["source_hash"]},
    )
    return receipt(result)


def get(conn, bot, ident):
    row = conn.execute(
        """SELECT m.* FROM workspace_migrations m JOIN bot_workspace_bindings b ON b.id=m.binding_id
        WHERE m.id=%s AND b.bot_id=%s AND b.owner_id=%s""",
        (ident, bot, db.OWNER),
    ).fetchone()
    if not row:
        raise HTTPException(404, "找不到当前 Bot 的迁移")
    return row


@contextmanager
def target_parent(plan):
    if plan["target_parent"]:
        parent = Path(plan["target_parent"])
        with fs.absolute_directory(parent) as fd:
            meta = os.fstat(fd)
            if meta.st_uid != os.getuid() or meta.st_mode & 0o022:
                raise ValueError("迁移父目录权限异常")
            yield fd, parent
    else:
        root = domain.configured_root()
        with (
            fs.absolute_directory(root.parent) as base,
            fs.directory(base, (root.name, "bots"), create=True) as fd,
        ):
            yield fd, root / "bots"


def copy_entries(root, plan, targets):
    for path, (origin, source, item) in targets.items():
        components = fs.parts(path)
        if item["type"] == "directory":
            with fs.directory(root, components, create=True):
                pass
            continue
        original = fs.parts(source)
        with (
            fs.absolute_directory(plan["sources"][origin]) as src,
            fs.directory(src, original[:-1]) as at,
            fs.directory(root, components[:-1], create=True) as dst,
        ):
            data, info = fs.regular(at, original[-1])
            if (
                hashlib.sha256(data).hexdigest() != item["sha256"]
                or stat.S_IMODE(info.st_mode) != item["mode"]
            ):
                raise ValueError("迁移源已变化，请重新规划")
            fs.immutable_file(dst, components[-1], data, item["mode"])
    # Set source directory modes only after their descendants have been copied.
    for path, (_, _, item) in reversed(list(targets.items())):
        if item["type"] == "directory":
            with fs.directory(root, fs.parts(path)) as child:
                os.fchmod(child, item["mode"])


def verify_copy(root, targets, quota, *, strict, extra=()):
    actual = fs.scan(root, quota)
    expected = {str(p) for path in targets for p in (Path(path), *Path(path).parents)}
    for path, (_, _, item) in targets.items():
        found = actual.get(path)
        if not found or any(
            found[k] != item[k] for k in ("type", "owner", "mode", "sha256", "bytes")
        ):
            raise ValueError("迁移副本与清单不符")
    if strict and set(actual) - expected - set(extra):
        raise ValueError("迁移副本包含未登记内容")


def apply(conn, bot, ident):
    row = locked(conn, bot)
    p = pin_source_modes(conn, get(conn, bot, ident), row["quota_bytes"])
    if p["state"] == "applied" and row["migration_id"] == ident:
        if not sources_match(p, row["quota_bytes"], partial=True):
            raise HTTPException(409, "迁移源已变化，请核验后处理")
        retain_modes(p, read_only=True)
        return receipt(p)
    if row["generation"] != p["base_generation"] or p["state"] != "planned":
        raise HTTPException(409, "迁移代次已过期")
    targets = mapped(p["manifest"], row["schema_version"] == 2)
    with target_parent(p) as (parent, location):
        name = p["target_name"]
        stage = ".pao-stage-" + str(ident)
        marker_name = ".pao-copy-" + str(ident)
        try:
            os.stat(name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            if not sources_match(p, row["quota_bytes"]):
                raise HTTPException(409, "迁移源已变化，请重新规划")
            try:
                os.mkdir(stage, 0o700, dir_fd=parent)
            except FileExistsError:
                pass
            with fs.directory(parent, (stage,)) as dst:
                marker = str(ident).encode()
                if os.listdir(dst):
                    if fs.regular(dst, marker_name)[0] != marker:
                        raise ValueError("迁移暂存目录归属不符")
                else:
                    fs.publish(dst, marker_name, marker, mode=0o400)
                copy_entries(dst, p, targets)
                verify_copy(
                    dst, targets, row["quota_bytes"], strict=True, extra=(marker_name,)
                )
            fs.rename_new(parent, stage, parent, name)
            os.fsync(parent)
        with fs.directory(parent, (name,)) as root:
            if fs.regular(root, marker_name)[0] != str(ident).encode():
                raise ValueError("迁移目标不属于当前计划")
            # A transaction may have failed after publication or reconciliation.
            # Accept only this plan's copied entries and the declared system layout.
            extras = {
                marker_name,
                ".pao/workspace.json",
                f".pao/manifests/{ident}.sha256",
            }
            extras.update(
                str(parent)
                for entry in work.LAYOUT
                for parent in (Path(entry), *Path(entry).parents)
            )
            profile = conn.execute(
                """SELECT v.id,v.version_number FROM bots b JOIN bot_profile_versions v
                    ON v.id=b.current_profile_version_id WHERE b.id=%s""",
                (bot,),
            ).fetchone()
            if profile:
                snapshot = f"identity/v{profile['version_number']}-{profile['id']}.json"
                extras.update((snapshot, snapshot + ".sha256"))
            verify_copy(root, targets, row["quota_bytes"], strict=True, extra=extras)
            if not sources_match(p, row["quota_bytes"], partial=True):
                raise ValueError("迁移源在校验期间已变化")
            # System layout is provisioned only in the new copy.
            for part in work.LAYOUT:
                with fs.directory(root, fs.parts(part), create=True):
                    pass
            with fs.directory(root, (".pao",)) as identity:
                fs.immutable_file(identity, "workspace.json", domain.marker(row))
            with fs.directory(root, (".pao", "manifests")) as manifests:
                fs.immutable_file(
                    manifests, str(ident) + ".sha256", p["source_hash"].encode()
                )
        conn.execute(
            """UPDATE bot_workspace_bindings SET configured_parent=%s,storage_name=%s,absolute_path=%s,
             generation=generation+1,schema_version=2,migration_state='current',migration_id=%s,manifest_hash=%s,
             last_verified_at=NULL,status='ready' WHERE id=%s""",
            (
                p["target_parent"],
                name,
                str(location / name),
                ident,
                p["source_hash"],
                row["id"],
            ),
        )
    result = work.reconcile(conn, bot)
    if result["status"] != "ready":
        raise HTTPException(409, "迁移后的组织核验失败")
    conn.execute(
        "UPDATE workspace_migrations SET state='applied',applied_at=now() WHERE id=%s",
        (ident,),
    )
    retain_modes(p, read_only=True)
    if not sources_match(p, row["quota_bytes"], sealed=True):
        raise HTTPException(409, "旧根只读封存校验失败")
    db.emit(
        conn, "workspace.migration_applied", "bot", bot, payload={"migration_id": ident}
    )
    return receipt(get(conn, bot, ident))


def rollback(conn, bot, ident):
    row = locked(conn, bot)
    p = pin_source_modes(conn, get(conn, bot, ident), row["quota_bytes"])
    if p["state"] == "rolled_back":
        return receipt(p)
    if row["migration_id"] != ident or p["state"] != "applied":
        raise HTTPException(409, "当前根不属于此迁移")
    if not sources_match(p, row["quota_bytes"], partial=True):
        raise HTTPException(409, "原目录发生变化，请核验后处理")
    retain_modes(p, read_only=False)
    old = p["previous"]
    conn.execute(
        """UPDATE bot_workspace_bindings SET configured_parent=%(configured_parent)s,absolute_path=%(absolute_path)s,
       storage_name=%(storage_name)s,schema_version=%(schema_version)s,migration_state=%(migration_state)s,
       migration_id=%(migration_id)s,manifest_hash=%(manifest_hash)s,generation=generation+1,last_verified_at=NULL WHERE id=%(id)s""",
        {**old, "id": row["id"]},
    )
    conn.execute(
        "UPDATE workspace_migrations SET state='rolled_back',rolled_back_at=now() WHERE id=%s",
        (ident,),
    )
    db.emit(
        conn,
        "workspace.migration_rolled_back",
        "bot",
        bot,
        payload={"migration_id": ident},
    )
    return receipt(get(conn, bot, ident))


def historical_roots(row, plans):
    """Map binding generations to the roots selected by applied/rollback transitions."""
    roots = {row["generation"]: row}
    transitions = []
    for p in plans:
        previous = {**row, **p["previous"]}
        parent = (
            Path(p["target_parent"])
            if p["target_parent"]
            else domain.configured_root() / "bots"
        )
        target = {
            **row,
            "configured_parent": p["target_parent"],
            "storage_name": p["target_name"],
            "absolute_path": str(parent / p["target_name"]),
            "schema_version": 2,
        }
        if p["applied_at"]:
            roots[p["base_generation"]] = previous
            transitions.append(
                (p["applied_at"], "apply", p["base_generation"] + 1, target)
            )
        if p["rolled_back_at"]:
            transitions.append((p["rolled_back_at"], "rollback", None, previous))
    generation = 0
    for _, kind, number, root in sorted(
        transitions, key=lambda item: (item[0], item[1])
    ):
        generation = number if kind == "apply" else generation + 1
        roots[generation] = root
    if domain.location(roots[row["generation"]]) != domain.location(row):
        raise HTTPException(409, "迁移代次与当前根不符")
    return roots


def verify(conn, bot):
    row = work.require_binding(conn, bot)
    plans = conn.execute(
        """SELECT * FROM workspace_migrations WHERE binding_id=%s
           AND (applied_at IS NOT NULL OR state IN ('applied','rolled_back') OR id=%s)""",
        (row["id"], row["migration_id"]),
    ).fetchall()
    roots = historical_roots(row, plans)
    for p in plans:
        if fingerprint(p["manifest"]) != p["source_hash"] or (
            row["migration_id"] == p["id"] and row["manifest_hash"] != p["source_hash"]
        ):
            raise HTTPException(409, "迁移回执或清单指纹损坏")
        if p["state"] == "applied" and not sources_match(
            p, row["quota_bytes"], sealed=True
        ):
            raise HTTPException(409, "保留的旧工作区清单或只读权限发生变化")
        with (
            domain.bot_directory(roots[p["base_generation"] + 1]) as (fd, _),
            fs.directory(fd, (".pao", "manifests")) as at,
        ):
            if fs.regular(at, str(p["id"]) + ".sha256")[0] != p["source_hash"].encode():
                raise ValueError("迁移清单指纹不符")
    # Active user files evolve independently; immutable versions are checked in their actual roots and copies.
    with domain.bot_directory(row) as (fd, _):
        fs.scan(fd, row["quota_bytes"])
    for version in conn.execute(
        """SELECT s.*,o.sha256 receipt_sha FROM workspace_file_stages s
           LEFT JOIN workspace_file_operations o ON o.id=s.receipt_id
           WHERE s.binding_id=%s AND s.state='committed'""",
        (row["id"],),
    ):
        if version["receipt_sha"] != version["sha256"] or not version["version"]:
            raise HTTPException(409, "文件版本回执不符")
        origin = roots.get(version["generation"])
        if not origin:
            raise HTTPException(409, "文件版本所属代次无法定位")
        path = f".pao/versions/{version['id']}"
        locations = {(str(domain.location(origin)), path): origin}
        for p in plans:
            if path + "/intent" in (p["manifest"].get("organization") or {}):
                target = roots[p["base_generation"] + 1]
                copied = destination(
                    "organization", path, p["previous"]["schema_version"] == 2
                )
                locations[str(domain.location(target)), copied] = target
        for (_, stored_path), root in locations.items():
            with (
                domain.bot_directory(root) as (fd, _),
                fs.directory(fd, fs.parts(stored_path)) as history,
            ):
                if fs.regular(history, "intent")[0] != version["sha256"].encode():
                    raise HTTPException(409, "文件版本提交指纹不符")
                if (
                    version["expected_sha256"]
                    and hashlib.sha256(fs.regular(history, "previous")[0]).hexdigest()
                    != version["expected_sha256"]
                ):
                    raise HTTPException(409, "文件历史版本完整性异常")
    return work.reconcile(conn, bot)
