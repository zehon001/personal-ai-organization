"""A desktop catalog and session allocator for tests below the transport boundary."""

from hashlib import sha256
from uuid import uuid4

from apps.api import dsh_agent, dsh_bridge


def fixture_bridge(
    tmp_path, name="desktop", *, prefix="session-pao-", preset="pao-chat"
):
    root = tmp_path.resolve() / name
    root.mkdir(mode=0o700)
    workspace_root = root / "workspaces"
    workspace_root.mkdir(mode=0o700)
    return dsh_bridge.Bridge(
        plugin="dsh-agent-bridge",
        pluginVersion="0.2.2",
        protocolVersion=1,
        instanceId=sha256(str(root).encode()).hexdigest()[:32],
        connectionId=str(uuid4()),
        profile=name,
        profileDirectory=str(root),
        transport="unix-http",
        socketPath=str(root / "bridge.sock"),
        workspaceRoot=str(workspace_root),
        agentPreset=preset,
        sessionPrefix=prefix,
    )


def stub_desktop_connection(monkeypatch, tmp_path):
    bridge = fixture_bridge(tmp_path)
    require = dsh_bridge.require
    monkeypatch.setattr(dsh_bridge, "discovery_root", lambda: tmp_path / "discovery")
    monkeypatch.setattr(
        dsh_bridge,
        "require",
        lambda profile_id=None: (
            bridge if profile_id in (None, bridge.instance_id) else require(profile_id)
        ),
    )
    return bridge


def stub_desktop_dsh(monkeypatch):
    model = dsh_agent.ModelOption(
        provider="desktop-fixture", model="default-fixture", label="Desktop", efforts=[]
    )
    connection = {"available": True}

    def status(conn):
        return dsh_agent.Status(
            enabled=dsh_agent.enabled(conn),
            connected=connection["available"],
            effective_selection=model if connection["available"] else None,
            models=[model] if connection["available"] else [],
        )

    monkeypatch.setattr(dsh_agent, "status", status)
    monkeypatch.setattr(
        dsh_agent,
        "ensure_session",
        lambda project, *args, **kwargs: "dsh-" + (project or "organization"),
    )
    monkeypatch.setattr(dsh_agent, "require_attachment_support", lambda config: None)
    from apps.api.agent_adapter import desktop

    monkeypatch.setattr(desktop, "close_session", lambda config: None)
    monkeypatch.setattr(desktop, "resume", lambda config: "ready")
    return connection
