"""Archive synthetic native sessions and revoke only their private workspace grants."""

import hashlib
import os
from contextlib import contextmanager
from pathlib import Path

from apps.api import dsh_agent, dsh_bridge


@contextmanager
def temporary_registrations(directory):
    root = Path(directory).resolve(strict=True)
    selected = dsh_bridge.require()
    grants = Path(selected.workspace_root) / ".targets"

    def owned_grants():
        if not grants.is_dir():
            return {}
        result = {}
        for entry in grants.iterdir():
            if entry.is_symlink():
                path = entry.readlink()
                if (
                    entry.lstat().st_uid == os.getuid()
                    and path.is_relative_to(root)
                    and path.resolve() == path
                    and entry.name == hashlib.sha256(os.fsencode(path)).hexdigest()
                ):
                    result[entry] = path
        return result

    before = owned_grants()
    try:
        yield
    finally:
        created = {
            link: path for link, path in owned_grants().items() if link not in before
        }
        if created:
            with dsh_agent.use_bridge(dsh_bridge.require(selected.instance_id)):
                for link, path in created.items():
                    workspace = dsh_agent.call("workspace/create", {"path": str(path)})[
                        "workspace"
                    ]
                    if workspace["path"] != str(path) or any(
                        not session.startswith(selected.session_prefix)
                        for session in workspace["sessionIds"]
                    ):
                        raise RuntimeError("测试工作区归属已变化，保留登记")
                    for session in workspace["sessionIds"]:
                        workspace_id = workspace["workspaceId"]
                        try:
                            dsh_agent.call(
                                "session/archive",
                                {
                                    "sessionId": session,
                                    "workspaceId": workspace_id,
                                    "workspacePath": str(path),
                                },
                            )
                        except dsh_agent.DSHErr as error:
                            if (
                                error.code != "bridge/session-scope"
                                or dsh_agent.native_registration(
                                    session, workspace_id, str(path)
                                )
                                not in ("archived", "missing")
                            ):
                                raise
                    if link.is_symlink() and link.readlink() == path:
                        link.unlink()
