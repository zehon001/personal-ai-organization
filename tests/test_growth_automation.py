from datetime import UTC, datetime, timedelta
from uuid import uuid4, uuid5

from apps.api import db, worker
from apps.api.tests.test_core import post

pytest_plugins = ["apps.api.tests.test_core"]
from apps.extensions import automation


def ok(res):
    assert 200 <= res.status_code < 300, res.text
    return res.json()


def document(api, text="整理版本记录。保留回滚路径。第三句。"):
    return ok(
        post(
            api,
            "/documents",
            {"project_id": "documents", "title": "工作手记", "body": text},
        )
    )


def create_rule(api, trigger, extra):
    bot = str(uuid5(db.OWNER, "personal-assistant"))
    binding = next(
        item
        for item in ok(api.get(f"/api/v1/bots/{bot}/capability-bindings"))
        if item["capability_id"] == "document.excerpt"
        and item["project_id"] == "documents"
    )
    extra = dict(extra)
    source = extra.pop("document_id", None)
    cfg = {
        "project_id": "documents",
        "bot_id": bot,
        "capability": {
            "binding_id": binding["id"],
            "input": {"source_id": source} if source else {},
        },
        "title": "文档摘录",
        "trigger_type": trigger,
        **extra,
    }
    rule = ok(post(api, "/automations", cfg))
    ok(post(api, f"/automations/{rule['id']}/enabled", {"enabled": True}))
    return rule


def tick():
    with db.transaction() as c:
        return automation.tick(c)


def test_manual_document_real_run_quota_replay_and_reflection(api):
    doc = document(api)
    rule = create_rule(api, "manual", {"document_id": doc["id"], "max_runs": 1})
    path = f"/automations/{rule['id']}/run"
    key = uuid4().hex
    r = ok(post(api, path, {}, key))
    assert r["decision"] == "dispatched"
    assert ok(post(api, path, {}, key))["id"] == r["id"]
    assert ok(post(api, path, {}))["decision"] == "skipped"
    assert worker.claim_one()
    assert worker.finish_one()
    task = ok(api.get("/api/v1/tasks/" + r["task_id"]))
    assert task["runs"][0]["runtime_adapter"] == "pao-capability"
    assert task["runs"][0]["input_snapshot"]["capability"]["input"] == {
        "source_id": doc["id"],
        "source_digest": doc["checksum"],
    }
    assert task["runs"][0]["input_snapshot"]["scope"]["project_id"] == "documents"
    assert "第三句" not in task["artifacts"][0]["content"]
    assert doc["id"] in task["artifacts"][0]["content"]
    refs = ok(api.get("/api/v1/growth/reflections?project_id=documents"))
    assert (
        refs[0]["stage"] == "candidate"
        and task["artifacts"][0]["id"] in refs[0]["evidence_refs"]
    )


def test_event_schedule_restart_stop_and_revoke(api):
    event = create_rule(api, "event", {"event_type": "document.saved"})
    doc = document(api)
    assert tick()
    assert not tick()
    runs = ok(api.get(f"/api/v1/automations/{event['id']}/runs"))
    assert len(runs) == 1 and runs[0]["source_event_id"]
    assert worker.claim_one()
    ok(post(api, "/automation/control", {"stopped": True}))
    unchanged = ok(post(api, "/automation/control", {"max_runs_per_day": 7}))
    assert unchanged["stopped"] and unchanged["max_runs_per_day"] == 7
    assert not worker.finish_one()
    assert ok(api.get("/api/v1/tasks/" + runs[0]["task_id"]))["status"] == "cancelled"
    ok(post(api, "/automation/control", {"stopped": False}))
    rule = create_rule(
        api,
        "schedule",
        {
            "first_run_at": (datetime.now(UTC) - timedelta(days=1)).isoformat(),
            "interval_minutes": 10,
            "document_id": doc["id"],
        },
    )
    assert tick()
    assert not tick()
    records = ok(api.get(f"/api/v1/automations/{rule['id']}/runs"))
    assert len(records) == 1
    with db.transaction() as c:
        c.execute(
            "UPDATE bot_memberships SET valid_until=now() WHERE project_id='documents'"
        )
    assert worker.claim_one()
    assert ok(api.get("/api/v1/tasks/" + records[0]["task_id"]))["status"] == "blocked"


def test_owner_goldens_fail_and_do_not_create_gaps(api):
    bot = str(uuid5(db.OWNER, "knowledge-member"))
    binding = next(
        item
        for item in ok(api.get(f"/api/v1/bots/{bot}/capability-bindings"))
        if item["capability_id"] == "project.qa.lookup"
        and item["project_id"] == "field-notes"
    )
    args = {
        "bot_id": bot,
        "project_id": "field-notes",
        "suite": "sdk_qa",
        "binding_id": binding["id"],
    }
    scope = "/evaluation"
    for name, expected in [
        ("未收录问题应未知", {"status": "unknown"}),
        (
            "人为留出的失败用例",
            {"status": "confirmed", "answer": "指定答案", "source_ref": "owner:g1"},
        ),
    ]:
        row = {
            **args,
            "name": name,
            "input": {"question": name},
            "expected": expected,
            "source_ref": "holdout:owner-2026",
        }
        ok(post(api, scope + "/cases", row))
    assert post(api, scope + "/cases", {**row, "name": "重复标注"}).status_code == 409
    first = ok(post(api, scope + "/runs", args))
    assert (first["pass_count"], first["sample_count"]) == (1, 2)
    assert not first["results"][0]["passed"]
    second = ok(post(api, scope + "/runs", args))
    assert second["signature"] == first["signature"]
    with db.transaction() as c:
        assert (
            c.execute("SELECT count(*) AS n FROM project_questions_gaps").fetchone()[
                "n"
            ]
            == 0
        )
    result = ok(api.get("/api/v1/evaluation/runs/" + first["id"]))
    assert result == first
    assert len(ok(api.get("/api/v1/growth/reflections?project_id=field-notes"))) == 2
    assert (
        post(
            api,
            "/evaluation/runs",
            {**args, "bot_id": str(uuid5(db.OWNER, "evidence-reviewer"))},
        ).status_code
        == 403
    )


def test_skill_regression_uses_independent_oracle(api):
    from tests.test_assets import skill_body

    # Independent holdout case is not copied from the manifest tests.
    bot = str(uuid5(db.OWNER, "knowledge-member"))
    version_body = {
        "project_id": "atlas",
        "author_bot_id": bot,
        "title": "独立评估的字段投影",
        "summary": "校验输出值",
        "body": skill_body(),
    }
    version = ok(post(api, "/assets/versions", version_body))
    projection = version_body["body"]["projection"]
    target, source = next(iter(projection.items()))
    field_type = version_body["body"]["input_schema"]["properties"][source]["type"]
    value = {"string": "holdout", "number": 37, "integer": 37, "boolean": True}[
        field_type
    ]
    args = {"bot_id": bot, "project_id": "atlas", "suite": "skill_regression"}
    ok(
        post(
            api,
            "/evaluation/cases",
            {
                **args,
                "name": "独立输入",
                "asset_id": version["asset_id"],
                "input": {source: value},
                "expected": {"output": {target: value}},
                "source_ref": "owner:holdout-2",
            },
        )
    )
    review = "/assets/versions/" + version["version_id"] + "/review"
    for stage in ("test", "review"):
        ok(post(api, review, {"action": stage, "reason": "独立用例检查"}))
    assert (
        post(api, review, {"action": "release", "reason": "等待回归"}).status_code
        == 409
    )
    measured = ok(
        post(
            api, "/evaluation/runs", {**args, "skill_version_id": version["version_id"]}
        )
    )
    assert (
        measured["pass_count"] == 1
        and measured["skill_version_id"] == version["version_id"]
    )
    assert (
        ok(post(api, review, {"action": "release", "reason": "独立留出样本通过"}))[
            "stage"
        ]
        == "released"
    )


def test_project_budget_and_prevent_reopen_bypass(api):
    doc = document(api)
    rule = create_rule(api, "manual", {"document_id": doc["id"]})
    second = create_rule(api, "manual", {"document_id": doc["id"]})
    ok(
        post(
            api,
            "/automation/budgets",
            {"project_id": "documents", "max_runs_per_day": 1},
        )
    )
    one = ok(post(api, f"/automations/{rule['id']}/run", {}))
    assert worker.claim_one() and worker.finish_one()
    assert (
        post(
            api, "/tasks/" + one["task_id"] + "/reopen", {"reason": "尝试绕过配额"}
        ).status_code
        == 409
    )
    two = ok(post(api, f"/automations/{second['id']}/run", {}))
    assert two["decision"] == "skipped" and "项目" in two["reason"]


def test_major_events_and_daily_consolidation_are_candidates_once(api):
    from apps.extensions import growth

    doc = document(api)
    rule = create_rule(api, "manual", {"document_id": doc["id"]})
    r = ok(post(api, f"/automations/{rule['id']}/run", {}))
    assert worker.claim_one() and worker.finish_one()
    with db.transaction() as c:
        c.execute(
            "UPDATE reflections SET created_at=created_at-interval '1 day' WHERE task_id=%s",
            (r["task_id"],),
        )
        db.emit(c, "approval.rejected", "approval", uuid4(), project="documents")
        assert growth.tick(c)
        assert not growth.tick(c)
    rows = ok(api.get("/api/v1/growth/reflections?project_id=documents"))
    assert {v["summary"] for v in rows} == {
        "任务运行复盘候选",
        "每日复盘整理候选",
        "重大事件复核候选",
    }
    assert all(v["stage"] == "candidate" and v["evidence_refs"] for v in rows)
