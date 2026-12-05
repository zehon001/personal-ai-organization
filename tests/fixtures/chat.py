"""Submit chat commands through the public API in synthetic organizations."""

from uuid import uuid4


def post(client, path, body=None):
    response = client.post(
        "/api/v1/" + path, json=body or {}, headers={"Idempotency-Key": uuid4().hex}
    )
    assert response.is_success, response.text
    return response.json()


def conversation(client):
    bot = next(
        b
        for b in client.get("/api/v1/bots").json()
        if b["slug"] == "personal-assistant"
    )
    chat = post(client, "conversations", {"bot_id": bot["id"], "title": "会话恢复验证"})
    return chat, f"conversations/{chat['id']}"
