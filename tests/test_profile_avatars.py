import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin
from psycopg.types.json import Jsonb

from apps.api import db, main, profile_avatars
from tests.fixtures.organization import legacy_graph
from tests.test_bot_profiles import command

pytestmark = pytest.mark.usefixtures("desktop_dsh")


def image_bytes(color):
    output = io.BytesIO()
    info = PngImagePlugin.PngInfo()
    info.add_text("Comment", "metadata is discarded")
    Image.new("RGB", (1024, 512), color).save(output, format="PNG", pnginfo=info)
    return output.getvalue()


def test_avatar_upload_binding_and_profile_version(client, monkeypatch, tmp_path):
    root = tmp_path / "profile-assets"
    monkeypatch.setattr(profile_avatars, "ROOT", root)
    bots = {bot["slug"]: bot for bot in client.get("/api/v1/bots").json()}
    bot_id = bots["personal-assistant"]["id"]
    other_id = bots["dolphin-reporter"]["id"]
    base = f"bots/{bot_id}/profile"
    avatar_url = f"/api/v1/{base}/avatar"
    draft_url = f"/api/v1/{base}/draft"
    drafts_before = client.get(draft_url).json()

    spoofed = client.post(
        avatar_url, files={"file": ("avatar.png", b"spoof", "image/png")}
    )
    assert spoofed.status_code == 422
    assert not root.exists()
    source = image_bytes("blue")
    with monkeypatch.context() as settings:
        settings.setenv("PAO_MAX_IMAGE_BYTES", "32")
        oversized = client.post(
            avatar_url, files={"file": ("avatar.png", source, "image/png")}
        )
        assert oversized.status_code == 422
    assert not root.exists()

    def upload(path, data):
        response = client.post(path, files={"file": ("avatar.png", data, "image/png")})
        assert response.status_code == 201, response.text
        return response.json()["avatar_asset_id"]

    first = upload(avatar_url, source)
    assert upload(avatar_url, source) == first
    assert client.get(draft_url).json() == drafts_before
    image = client.get(f"{avatar_url}/{first}")
    assert image.status_code == 200
    assert image.headers["Content-Type"] == "image/png"
    assert image.headers["X-Content-Type-Options"] == "nosniff"
    with Image.open(io.BytesIO(image.content)) as avatar:
        assert avatar.size == (512, 256)
        assert "Comment" not in avatar.info
    other_url = f"/api/v1/bots/{other_id}/profile/avatar"
    assert client.get(f"{other_url}/{first}").status_code == 404
    assert client.get(f"{avatar_url}/opaque-legacy").status_code == 404
    other_avatar = upload(other_url, image_bytes("red"))

    def save(asset_id):
        draft = client.get(draft_url).json()
        draft["profile"]["role_card"]["identity"]["avatar_asset_id"] = asset_id
        return command(
            client,
            base + "/draft",
            {"expected_revision": draft["revision"], "profile": draft["profile"]},
            method="PUT",
        )

    def publish(asset_id):
        saved = save(asset_id)
        assert saved.status_code == 200, saved.text
        result = command(
            client,
            base + "/publish",
            {
                "expected_revision": saved.json()["revision"],
                "change_reason": "头像验收",
            },
        )
        assert result.status_code == 200, result.text
        return result.json()

    for invalid_ref in (other_avatar, "avatar-" + "0" * 64, "opaque-new"):
        assert save(invalid_ref).status_code == 422
    original = publish(first)
    assert client.get(f"/api/v1/bots/{bot_id}").json()["avatar_asset_id"] == first
    second = upload(avatar_url, image_bytes("green"))
    assert second != first
    assert client.get(f"/api/v1/bots/{bot_id}").json()["avatar_asset_id"] == first
    current = publish(second)
    assert current["version_number"] == original["version_number"] + 1
    assert client.get(f"/api/v1/bots/{bot_id}").json()["avatar_asset_id"] == second
    history = client.get(
        f"/api/v1/{base}", params={"version_id": original["id"]}
    ).json()
    assert history["profile"]["role_card"]["identity"]["avatar_asset_id"] == first
    assert client.get(f"{avatar_url}/{first}").content == image.content


def test_opaque_legacy_avatar_survives_modern_profile_save(
    isolated_database, monkeypatch, tmp_path
):
    monkeypatch.setattr(profile_avatars, "ROOT", tmp_path / "profile-assets")

    def embed_legacy_avatar(conn):
        bot = conn.execute(
            "SELECT * FROM bots WHERE slug='personal-assistant'"
        ).fetchone()
        legacy = conn.execute(
            "SELECT * FROM bot_profile_versions WHERE id=%s",
            (bot["current_profile_version_id"],),
        ).fetchone()
        raw = legacy["profile"]
        raw["identity"]["avatar"] = "old-opaque-avatar"
        imported = conn.execute(
            """INSERT INTO bot_profile_versions(bot_id,version_number,profile,change_reason,created_by)
                                VALUES (%s,2,%s,'历史头像',%s) RETURNING id""",
            (bot["id"], Jsonb(raw), db.OWNER),
        ).fetchone()
        conn.execute(
            "UPDATE bots SET current_profile_version_id=%s WHERE id=%s",
            (imported["id"], bot["id"]),
        )

    legacy_graph(customize_revision_99=embed_legacy_avatar)
    with TestClient(
        main.app, base_url="http://localhost", client=("127.0.0.1", 9100)
    ) as client:
        bot = next(
            row
            for row in client.get("/api/v1/bots").json()
            if row["slug"] == "personal-assistant"
        )
        base = f"bots/{bot['id']}"
        draft = client.get(f"/api/v1/{base}/profile/draft").json()
        draft["profile"]["behavior_norms"]["lead"] = "保留原头像"
        saved = command(
            client,
            base + "/profile/draft",
            {"expected_revision": draft["revision"], "profile": draft["profile"]},
            method="PUT",
        )
        assert saved.status_code == 200, saved.text
        result = command(
            client,
            base + "/profile/publish",
            {
                "expected_revision": saved.json()["revision"],
                "change_reason": "保留原头像",
            },
        )
        assert result.status_code == 200, result.text
        assert (
            result.json()["profile"]["role_card"]["identity"]["avatar_asset_id"]
            == "old-opaque-avatar"
        )
