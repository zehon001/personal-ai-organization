"""Create conversations, submit messages and generate synthetic chat images."""

import io

from PIL import Image, PngImagePlugin

from tests.fixtures.http import command


def registry(client):
    return {b["slug"]: b for b in client.get("/api/v1/bots").json()}


def conversation(client, bot_id, project="atlas"):
    r = command(
        client,
        "conversations",
        {"bot_id": bot_id, "project_id": project, "title": "Phase 1 测试"},
    )
    assert r.status_code == 201, r.text
    return r.json()


def image_bytes(with_metadata=False):
    out = io.BytesIO()
    info = PngImagePlugin.PngInfo()
    if with_metadata:
        info.add_text("Comment", "metadata-must-be-removed")
    Image.new("RGB", (24, 18), "#236444").save(out, format="PNG", pnginfo=info)
    return out.getvalue()


def send(client, chat, **values):
    return command(client, "conversations/" + chat["id"] + "/messages", values)


def messages(client, chat):
    return client.get(f"/api/v1/conversations/{chat['id']}/messages").json()
