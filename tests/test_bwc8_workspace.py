from uuid import uuid4

from tests.test_bot_profiles import command
from tests.test_bwc7_files import ready


def test_organization_workspace_isolated_from_projects(client):
    base, project, _ = ready(client)
    org = {**project, "project_id": None}
    url = "/api/v1/" + base
    filename = "shared/inbox/bwc8.txt"

    for body, text in ((org, "组织范围"), (project, "项目范围")):
        stage = command(
            client, base + "/files", {**body, "path": filename, "text": text}
        ).json()
        commit = base + "/files/" + stage["id"] + "/commit"
        other = project if body is org else org
        assert command(client, commit, other).status_code == 403
        assert command(client, commit, body).is_success

    for query, expected in (
        ({"scope": "organization"}, "组织范围"),
        ({"project_id": "atlas"}, "项目范围"),
    ):
        response = client.get(
            url + "/files/content", params={**query, "path": filename}
        )
        assert response.is_success and response.json()["text"] == expected
    assert (
        client.get(
            url + "/files", params={"scope": "organization", "project_id": "atlas"}
        ).status_code
        == 422
    )
    upload = client.post(
        url + "/upload",
        data={"generation": org["generation"]},
        files={"file": ("bwc8.txt", b"organization", "text/plain")},
        headers={"Idempotency-Key": uuid4().hex},
    )
    assert upload.is_success
    assert command(
        client, base + "/files/" + upload.json()["id"] + "/commit", org
    ).is_success
    assert (
        client.get(
            url + "/download",
            params={"scope": "organization", "path": "quarantine/bwc8.txt"},
        ).content
        == b"organization"
    )


def test_organization_session_files_and_artifact_are_bot_private(client, native_reply):
    from apps.api import chat_worker

    base, project, _ = ready(client)
    bot = base.split("/")[1]
    chat = command(client, "conversations", {"bot_id": bot, "title": "组织产物验收"})
    assert chat.is_success
    ident = chat.json()["id"]
    assert command(
        client, f"conversations/{ident}/messages", {"text": "建立工作会话"}
    ).is_success
    chat_worker.generate(chat_worker.claim())
    session = client.get(f"/api/v1/conversations/{ident}/agent-session").json()["id"]
    org = {**project, "project_id": None, "session_id": session}
    stage = command(
        client,
        base + "/files",
        {**org, "path": "output/bwc8.txt", "text": "组织产物"},
    ).json()
    assert command(client, base + "/files/" + stage["id"] + "/commit", org).is_success
    response = command(
        client,
        base + "/artifacts",
        {**org, "stage_id": stage["id"], "expected_sha256": stage["sha256"]},
    )
    assert response.is_success
    artifact = response.json()
    assert artifact["project_id"] is None and artifact["visibility"] == "bot_private"
    path = "/api/v1/" + base + "/artifacts/" + artifact["id"]
    assert (
        client.get(path + "/preview", params={"scope": "organization"}).json()["text"]
        == "组织产物"
    )
    assert (
        client.get(path + "/preview", params={"project_id": "atlas"}).status_code == 404
    )
    assert (
        command(
            client, base + "/artifacts/" + artifact["id"] + "/share", org
        ).status_code
        == 422
    )
