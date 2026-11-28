"""Remove only desktop registrations created under one disposable test directory."""

import hashlib
import os
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

import httpx

from apps.api import dsh_agent


@contextmanager
def temporary_registrations(directory):
    root = Path(directory).resolve(strict=True)
    token = os.environ.get("PAO_TEST_DSH_TOKEN")
    with httpx.Client(
        base_url="http://127.0.0.1:49301/api/orchestrator/",
        headers={"x-api-token": token} if token else {},
        trust_env=False,
        timeout=8,
    ) as admin:

        def registry():
            response = admin.get("workspaces")
            response.raise_for_status()
            return {w["workspaceId"]: w for w in response.json()["workspaces"]}

        before = set(registry())
        try:
            yield
        finally:
            removed = set()
            for ident, row in registry().items():
                path = Path(row["path"])
                if (
                    ident in before
                    or not path.is_relative_to(root)
                    or path.resolve() != path
                ):
                    continue
                url = "workspaces/" + quote(ident, safe="")
                current = admin.get(url)
                current.raise_for_status()
                workspace = current.json()["workspace"]
                if workspace["path"] != str(path) or any(
                    not str(s).startswith("session-pao-")
                    for s in workspace["sessionIds"]
                ):
                    raise RuntimeError("测试工作区归属已变化，保留登记")
                for session_id in workspace["sessionIds"]:
                    response = admin.post(
                        "sessions/" + quote(session_id, safe="") + "/archive"
                    )
                    response.raise_for_status()
                response = admin.delete(url)
                response.raise_for_status()
                if response.json().get("deleted") is not True:
                    raise RuntimeError("桌面 DSH 未确认移除测试工作区")
                removed.add(ident)
            if removed.intersection(registry()):
                raise RuntimeError("桌面 DSH 仍有本次测试的工作区登记")
            grants = dsh_agent.ROOT / "dsh-workspaces" / ".targets"
            if grants.is_dir():
                for entry in grants.iterdir():
                    if entry.is_symlink():
                        target = entry.readlink()
                        if (
                            target.is_relative_to(root)
                            and entry.name
                            == hashlib.sha256(os.fsencode(target)).hexdigest()
                        ):
                            entry.unlink(missing_ok=True)
