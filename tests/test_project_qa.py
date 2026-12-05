from datetime import UTC, datetime, timedelta
from uuid import uuid4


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
            "version": 1,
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
        "platform": "android",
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
    legacy = {key: value for key, value in body.items() if key != "target_version"}
    assert (
        receipt_result(
            capability(client, "project.qa.lookup", {**legacy, "sdk_version": "1"})
        )["data"]["status"]
        == "confirmed"
    )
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
    for change in [
        {"platform": "ios"},
        {"project_id": "field-notes"},
        {"target_version": "2"},
    ]:
        req = {**body, **change}
        data = receipt_result(capability(client, "project.qa.lookup", req))["data"]
        assert data["status"] == "unknown"
        assert (
            data["gap_id"]
            == receipt_result(capability(client, "project.qa.lookup", req))["data"][
                "gap_id"
            ]
        )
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
