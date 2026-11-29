"""A desktop catalog and session allocator for tests below the transport boundary."""

from apps.api import dsh_agent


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
