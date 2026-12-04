import hashlib
from pathlib import Path

from apps.api import agent_sessions, db
from apps.api.agent_adapter import desktop
from apps.extensions import text_runtime
from tests.test_bot_profiles import command
from tests.test_bwc7_files import ready


def test_promotion_origin_version_integrity_and_access(
    client, desktop_dsh, monkeypatch
):
    base, scope, root = ready(client)
    bot = base.split("/")[1]

    def invoke(config, key, prompt, active):
        assert active()
        config["observe"]("dispatching")
        config["observe"]("accepted")
        return "受控产物定位回执", 3

    monkeypatch.setattr(desktop, "invoke", invoke)

    def session():
        c = command(
            client,
            "conversations",
            {"project_id": "dolphin", "bot_id": bot, "title": "产物测试"},
        ).json()
        assert (
            command(
                client,
                f"conversations/{c['id']}/messages",
                {"text": "准备合成产物范围"},
            ).status_code
            == 201
        )
        job = text_runtime.claim(compatible=True)
        assert job
        text_runtime.generate(None, job)
        with db.transaction() as conn:
            return agent_sessions.current(conn, c["id"], bot)

    a, b = session(), session()
    scope["session_id"] = str(a["id"])
    path = "output/verified.md"

    def stage(text, previous=None):
        body = {**scope, "path": path, "text": text}
        if previous:
            body.update(operation="replace_text", expected_sha256=previous)
        made = command(client, base + "/files", body).json()
        assert (
            command(
                client, base + "/files/" + made["id"] + "/commit", scope
            ).status_code
            == 200
        )
        return {**scope, "stage_id": made["id"], "expected_sha256": made["sha256"]}

    data = stage("原文")
    assert (
        command(
            client, base + "/artifacts", {**data, "session_id": str(b["id"])}
        ).status_code
        == 403
    )
    assert (
        command(
            client, base + "/artifacts", {**data, "expected_sha256": "0" * 64}
        ).status_code
        == 409
    )
    source = Path(a["working_directory"]) / path
    source.write_text("篡改")
    assert command(client, base + "/artifacts", data).status_code == 409
    source.write_text("原文")
    first = command(client, base + "/artifacts", data).json()
    assert (
        first["sha256"] == hashlib.sha256("原文".encode()).hexdigest()
        and first["version"] == 1
    )
    assert client.get("/api/v1/projects/dolphin/workspace-artifacts").json() == []
    assert first["session_id"] == str(a["id"]) and first["visibility"] == "bot_private"
    assert command(client, base + "/artifacts", data).json()["id"] == first["id"]
    second = command(
        client, base + "/artifacts", stage("第二版", first["sha256"])
    ).json()
    assert second["version"] == 2 and second["supersedes_artifact_id"] == first["id"]
    url = "/api/v1/" + base + "/artifacts/" + first["id"] + "/download"
    assert client.get(url, params={"project_id": "sdk-sandbox"}).status_code == 404
    assert client.get(url, params={"project_id": "dolphin"}).content == "原文".encode()
    assert (
        command(client, base + "/artifacts/" + first["id"] + "/share", scope).json()[
            "visibility"
        ]
        == "project"
    )
    assert [
        x["id"]
        for x in client.get("/api/v1/projects/dolphin/workspace-artifacts").json()
    ] == [first["id"]]
    saved = root / "artifacts" / first["id"] / "content"
    saved.chmod(0o600)
    saved.write_bytes(b"altered")
    assert client.get(url, params={"project_id": "dolphin"}).status_code == 409
