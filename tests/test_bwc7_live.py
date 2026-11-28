"""Probe the installed scoped bridge, using only an empty, disposable read-only session."""

import os
from uuid import uuid4

import pytest

from apps.api import dsh_agent as dsh
from tests.fixtures.desktop_workspaces import temporary_registrations


@pytest.mark.skipif(
    os.environ.get("PAO_BWC7_LIVE") != "1",
    reason="requires the installed scoped DSH socket",
)
def test_installed_session_file_provider_gate(tmp_path):
    root = tmp_path.resolve()
    ident = "session-pao-" + str(uuid4())
    with temporary_registrations(root):
        directory = root / "empty"
        directory.mkdir(mode=0o700)
        for permission in ("workspace-write", "danger-full-access"):
            with pytest.raises(dsh.DSHErr, match="只读"):
                dsh.ensure_session(
                    "dolphin",
                    ident,
                    "BWC-7 权限核验",
                    None,
                    directory=str(directory),
                    permission=permission,
                )
        workspace = dsh.ensure_session(
            "dolphin", ident, "BWC-7 权限核验", None, directory=str(directory)
        )
        request = {"sessionId": ident, "workspaceId": workspace}
        projection = dsh.call("session/projections", request)["values"]
        assert projection["agentPreset"] == "pao-chat"
        assert projection["permissions"]["currentValue"] == "read-only"
        assert projection["workingDirectory"] == str(directory)
        for method in ("session/registerToolProvider", "session/revokeToolProvider"):
            with pytest.raises(dsh.DSHErr) as exc:
                dsh.call(method, {**request, "tools": []})
            assert exc.value.code == "bridge/unsupported-operation"
        assert dsh.verify_scope(ident, str(directory)) == "read-only"
