import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from apps.api import db
from apps.extensions.pilot import import_report, projection


def example():
    return {
        "appname": "fixture",
        "app_label": "合成应用",
        "platform": "android",
        "period": "2026-01-01 01:00:00 ~ 2026-01-01 02:00:00",
        "validation": {"all_pass": True},
        "overview": {"event_total": 1000, "error_total": 10, "error_rate": "1.00%"},
        "breakdown": {
            "RTC 异常": {"total": 4},
            "网络异常": {"total": 6},
            "轮唱流程异常": {"total": 0},
        },
    }


def post(c, path, json_body):
    return c.post(
        "/api/v1/" + path, json=json_body, headers={"Idempotency-Key": uuid4().hex}
    )


def test_golden_boundaries():
    original = example()
    assert projection(original)[-2] == 10
    for patch in [
        {"platform": "other"},
        {"appname": ""},
        {"validation": {"all_pass": False}},
        {"overview": {"event_total": 500, "error_total": 10, "error_rate": "1.00%"}},
        {"period": "2026-01-01 02:00:01 ~ 2026-01-01 02:00:00"},
    ]:
        with pytest.raises(ValueError):
            projection({**original, **patch})


def test_confirmed_unknown_and_scope(client):
    now = datetime.now(UTC)
    body = {
        "project_id": "dolphin",
        "question": "统计范围？",
        "platform": "android",
        "sdk_version": "1",
    }
    assert (
        post(
            client,
            "pilot/confirmed-records",
            {
                **body,
                "answer": "示例范围",
                "source_ref": "测试规范 §1",
                "valid_until": (now + timedelta(days=1)).isoformat(),
            },
        ).status_code
        == 201
    )
    assert post(client, "pilot/qa", body).json()["status"] == "confirmed"
    assert (
        post(client, "pilot/qa", {"question": "统计范围？"}).json()["status"]
        == "needs_input"
    )
    assert post(client, "pilot/qa", {**body, "project_id": "hidden"}).status_code == 403
    for change in [
        {"platform": "ios"},
        {"project_id": "sdk-sandbox"},
        {"sdk_version": "2"},
    ]:
        req = {**body, **change}
        result = post(client, "pilot/qa", req).json()
        assert (
            result["status"] == "unknown"
            and result["gap_id"] == post(client, "pilot/qa", req).json()["gap_id"]
        )
    assert client.get("/api/v1/tasks").json() == []
    assert client.get("/api/v1/approvals?project_id=dolphin").json() == []


def test_report_to_decision_and_rollback(client, tmp_path):
    path = tmp_path / "counts.result.json"
    path.write_text(json.dumps(example()))
    with db.transaction() as c:
        assert import_report(c, path, "archive")
        assert not import_report(c, path, "archive")

    def get(query):
        return client.get("/api/v1/pilot/reports?project_id=dolphin" + query)

    assert get("&platform=ios").json() == [] and get("&appname=other").json() == []
    assert get("&begin=2026-01-01T01:00:01").json() == []
    assert get("&end=2026-01-01T01:59:59").json() == []
    (report,) = get("&begin=2026-01-01T01:00:00&end=2026-01-01T02:00:00").json()
    result = post(
        client,
        "pilot/investigations",
        {"project_id": "dolphin", "report_id": report["id"], "issue": "核对异常"},
    ).json()
    assert result["repair_needed"] == "unknown" and result["root_cause"] is None
    now = datetime.now(UTC)
    proposal = {
        "project_id": "dolphin",
        "finding_id": result["id"],
        "summary": "补充调查标签",
        "reason": "已核对窗口",
        "validation_plan": "读取本地行",
        "rollback_plan": "恢复旧值",
        "sandbox_label": "待取证",
        "execute_after": (now - timedelta(minutes=1)).isoformat(),
        "expires_at": (now + timedelta(hours=1)).isoformat(),
    }
    p = post(client, "changes", proposal).json()
    target = "changes/" + p["id"] + "/"
    ticket = {"digest": p["digest"]}
    assert post(client, target + "execute", ticket).status_code == 403
    decision = "approvals/" + p["id"] + "/decision"
    assert (
        post(
            client,
            decision,
            {"digest": "a" * 64, "decision": "approved", "reason": "错票"},
        ).status_code
        == 409
    )
    assert (
        post(
            client, decision, {**ticket, "decision": "deferred", "reason": "核对范围"}
        ).status_code
        == 200
    )
    assert (
        post(
            client,
            decision,
            {**ticket, "decision": "approved", "reason": "仅限本地标签"},
        ).status_code
        == 200
    )
    assert post(client, target + "execute", {"digest": "a" * 64}).status_code == 403
    assert post(client, target + "execute", ticket).json()["replay"] is False
    assert post(client, target + "execute", ticket).json()["replay"] is True
    release = post(
        client,
        target + "release-tickets",
        {"reason": "仅验证沙盒发布", "expires_at": proposal["expires_at"]},
    ).json()
    release_path = "release-tickets/" + release["id"] + "/"
    release_ticket = {"digest": release["digest"]}
    assert release_ticket != ticket
    assert post(client, release_path + "record", ticket).status_code == 403
    assert post(client, release_path + "record", release_ticket).status_code == 403
    assert (
        post(
            client,
            release_path + "review",
            {
                **release_ticket,
                "decision": "approved",
                "reason": "已检查独立的沙盒范围",
            },
        ).status_code
        == 200
    )
    assert (
        post(client, release_path + "record", release_ticket).json()["status"]
        == "recorded"
    )
    assert (
        post(client, release_path + "record", release_ticket).json()["status"]
        == "recorded"
    )
    assert post(client, target + "rollback", ticket).json()["status"] == "rolled_back"
    with db.transaction() as c:
        assert not c.execute("SELECT * FROM sandbox_labels").fetchall()
        assert c.execute("SELECT count(*) n FROM change_results").fetchone()["n"] == 1
        assert (
            c.execute(
                "SELECT count(*) n FROM change_actions WHERE decision='denied'"
            ).fetchone()["n"]
            == 3
        )


def test_log_evidence_uses_pinned_skill_and_retains_only_semantics(client, tmp_path):
    from fastapi import HTTPException

    from apps.extensions.logs import parser_source

    try:
        parser_source()
    except HTTPException as err:
        if err.status_code == 503:
            pytest.skip("本机未配置固定版本的 Dolphin 解析器")
        raise
    path = tmp_path / "counts.result.json"
    path.write_text(json.dumps(example()))
    with db.transaction() as c:
        import_report(c, path, "archive")
    (report,) = client.get("/api/v1/pilot/reports?project_id=dolphin").json()
    finding = post(
        client,
        "pilot/investigations",
        {"project_id": "dolphin", "report_id": report["id"], "issue": "确认播放链路"},
    ).json()
    path = "pilot/investigations/" + finding["id"] + "/log-evidence"
    raw = "2026-01-01 02:00:00.999 main I DolphinAudio : [TraceID:sensitive-ident] handle rtc device kicked | userID=private-id"
    request = {
        "project_id": "dolphin",
        "appname": "fixture",
        "platform": "android",
        "excerpt": raw + "\n" + "other input",
    }
    assert post(client, path, {**request, "platform": "ios"}).status_code == 422
    result = post(client, path, request).json()
    assert result["timeline"] == [
        {
            "time": "2026-01-01 02:00:00.999",
            "line": 1,
            "observation": "音频被抢占（RTC 被挤下线）",
        }
    ]
    assert (
        result["ignored_lines"] == 1
        and "private-id" not in str(result)
        and "sensitive-ident" not in str(result)
    )
    assert post(client, path, request).json()["id"] == result["id"]
    assert (
        post(
            client, path, {**request, "excerpt": raw.replace("02:00:00", "02:00:01")}
        ).status_code
        == 422
    )
    assert client.get("/api/v1/" + path + "?project_id=sdk-sandbox").status_code == 403


def test_qa_revision_and_expiry_require_scope_and_new_evidence(client):
    body = {
        "project_id": "dolphin",
        "question": "测试字段",
        "answer": "答案一",
        "source_ref": "规范 v1",
        "valid_until": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
    }
    first = post(client, "pilot/confirmed-records", body).json()
    assert post(client, "pilot/confirmed-records", body).status_code == 409
    assert (
        post(
            client,
            "pilot/confirmed-records",
            {
                **body,
                "supersedes_id": first["id"],
                "answer": "答案二",
                "source_ref": "规范 v2",
            },
        ).status_code
        == 201
    )
    assert (
        post(
            client, "pilot/qa", {"project_id": "dolphin", "question": body["question"]}
        ).json()["answer"]
        == "答案二"
    )
    assert (
        post(
            client,
            "pilot/confirmed-records",
            {**body, "valid_until": "2020-01-01T00:00:00Z"},
        ).status_code
        == 422
    )
    assert (
        post(
            client, "pilot/confirmed-records", {**body, "supersedes_id": first["id"]}
        ).status_code
        == 409
    )
