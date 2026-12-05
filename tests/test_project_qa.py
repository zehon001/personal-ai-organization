from datetime import UTC, datetime, timedelta
from uuid import uuid4

from apps.api import db


def post(c, path, json_body):
    return c.post(
        "/api/v1/" + path, json=json_body, headers={"Idempotency-Key": uuid4().hex}
    )


def capability(client, ident, body):
    body = dict(body)
    project = body.pop("project_id", None)
    return post(
        client,
        "capability-invocations",
        {
            "capability_id": ident,
            "version": 2,
            "project_id": project,
            "input": body,
        },
    )


def receipt_result(response):
    assert response.status_code == 201, response.text
    return response.json()["result"]


def test_confirmed_unknown_and_scope(client):
    now = datetime.now(UTC)
    body = {
        "project_id": "atlas",
        "question": "统计范围？",
        "platform": "web",
        "target_version": "1",
    }
    assert (
        capability(
            client,
            "project.qa.confirm",
            {
                **body,
                "answer": "示例范围",
                "source_ref": "测试规范 §1",
                "valid_until": (now + timedelta(days=1)).isoformat(),
            },
        ).status_code
        == 201
    )
    listing = client.get("/api/v1/capabilities").json()
    qa = {
        entry["id"]: entry for entry in listing if entry["id"].startswith("project.qa.")
    }
    assert set(qa) == {"project.qa.lookup", "project.qa.confirm"}
    assert all(entry["version"] == 2 for entry in qa.values())
    assert set(qa["project.qa.lookup"]["input_schema"]["properties"]) == {
        "question",
        "platform",
        "target_version",
    }
    lookup = capability(client, "project.qa.lookup", body)
    assert receipt_result(lookup)["data"]["status"] == "confirmed"
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT version,input FROM capability_invocations WHERE id=%s",
            (lookup.json()["id"],),
        ).fetchone()
    assert row == {
        "version": 2,
        "input": {key: value for key, value in body.items() if key != "project_id"},
    }
    assert (
        capability(client, "project.qa.lookup", {"question": "统计范围？"}).status_code
        == 403
    )
    assert (
        capability(
            client, "project.qa.lookup", {**body, "project_id": "hidden"}
        ).status_code
        == 403
    )
    gaps = set()
    for change in [
        {"platform": "cli"},
        {"project_id": "field-notes"},
        {"target_version": "2"},
    ]:
        req = {**body, **change}
        data = receipt_result(capability(client, "project.qa.lookup", req))["data"]
        assert data["status"] == "unknown"
        gaps.add(data["gap_id"])
        assert (
            data["gap_id"]
            == receipt_result(capability(client, "project.qa.lookup", req))["data"][
                "gap_id"
            ]
        )
    assert len(gaps) == 3
    assert client.get("/api/v1/tasks").json() == []
    assert client.get("/api/v1/approvals?project_id=atlas").json() == []

    alternate = dict(body, target_version="2")
    receipt_result(
        capability(
            client,
            "project.qa.confirm",
            {
                **alternate,
                "answer": "另一适用版本",
                "source_ref": "测试规范 §2",
                "valid_until": (now + timedelta(days=1)).isoformat(),
            },
        )
    )
    for scope, expected in ((body, "示例范围"), (alternate, "另一适用版本")):
        assert (
            receipt_result(capability(client, "project.qa.lookup", scope))["data"][
                "answer"
            ]
            == expected
        )


def test_qa_revision_and_expiry_require_scope_and_new_evidence(client):
    body = {
        "project_id": "atlas",
        "question": "测试字段",
        "answer": "答案一",
        "source_ref": "规范 v1",
        "valid_until": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
    }
    first = receipt_result(capability(client, "project.qa.confirm", body))["data"]
    assert (
        receipt_result(capability(client, "project.qa.confirm", body))["status"]
        == "blocked"
    )
    revised = receipt_result(
        capability(
            client,
            "project.qa.confirm",
            {
                **body,
                "supersedes_id": first["id"],
                "answer": "答案二",
                "source_ref": "规范 v2",
            },
        )
    )
    assert revised["status"] == "handled" and revised["data"]["id"] != first["id"]
    lookup = receipt_result(
        capability(
            client,
            "project.qa.lookup",
            {
                "project_id": "atlas",
                "question": body["question"],
            },
        )
    )
    assert (
        lookup["data"]["answer"] == "答案二"
        and lookup["data"]["source_ref"] == "规范 v2"
    )
    expired = receipt_result(
        capability(
            client,
            "project.qa.confirm",
            {**body, "valid_until": "2020-01-01T00:00:00Z"},
        )
    )
    assert expired["status"] == "failed"
    assert (
        receipt_result(
            capability(
                client, "project.qa.confirm", {**body, "supersedes_id": first["id"]}
            )
        )["status"]
        == "blocked"
    )
