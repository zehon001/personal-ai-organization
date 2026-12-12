"""Provision a workspace for a synthetic member."""

from pathlib import Path

from tests.fixtures.http import command


def ready(client, slug="personal-assistant"):
    bot = next(x["id"] for x in client.get("/api/v1/bots").json() if x["slug"] == slug)
    path = f"bots/{bot}/workspace"
    row = command(client, path + "/provision", {}).json()
    return (
        path,
        {"project_id": "atlas", "generation": row["generation"]},
        Path(row["absolute_path"]),
    )
