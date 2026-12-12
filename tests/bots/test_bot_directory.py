"""Current member choices exclude archived identities while history stays readable."""

from uuid import uuid4

import pytest

from apps.api import db


@pytest.mark.parametrize(
    "slug",
    ["document-editor", "evidence-reviewer", "personal-assistant", "knowledge-member"],
)
def test_archive_updates_all_member_sources_and_preserves_identity(client, slug):
    base = "/api/v1/"
    bots = client.get(base + "bots").json()
    bot = next(item for item in bots if item["slug"] == slug)
    choices = client.get(base + "sharing/membership-options").json()
    assert any(choice["bot_id"] == bot["id"] for choice in choices)
    with db.transaction() as conn:
        membership_count = conn.execute(
            "SELECT count(*) AS n FROM current_bot_memberships WHERE bot_id=%s",
            (bot["id"],),
        ).fetchone()["n"]

    response = client.post(
        base + "bots/" + bot["id"] + "/lifecycle",
        json={"lifecycle": "archived", "reason": "Owner 移除成员"},
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert response.status_code == 200, response.text
    assert response.json()["lifecycle"] == "archived"
    expected = [item for item in bots if item["id"] != bot["id"]]
    assert client.get(base + "bots").json() == expected
    assert client.get(base + "bots?include_archived=false").json() == expected
    history = client.get(base + "bots?include_archived=true").json()
    assert len(history) == len(bots)
    assert (
        next(item for item in history if item["id"] == bot["id"])["lifecycle"]
        == "archived"
    )
    assert client.get(base + "sharing/membership-options").json() == [
        item for item in choices if item["bot_id"] != bot["id"]
    ]
    assert client.get(base + "bots/" + bot["id"]).json()["lifecycle"] == "archived"
    version = client.get(base + "bots/" + bot["id"] + "/profile")
    assert version.status_code == 200
    assert version.json()["id"] == bot["current_profile_version_id"]
    with db.transaction() as conn:
        assert (
            conn.execute(
                "SELECT count(*) AS n FROM current_bot_memberships WHERE bot_id=%s",
                (bot["id"],),
            ).fetchone()["n"]
            == membership_count
        )
    assert client.get(base + "bots?include_archived=invalid").status_code == 422
