"""Seed an isolated 111 checkout. Its imports refer to that revision's test layout."""

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from apps.extensions.pilot import import_report
from fastapi.testclient import TestClient
from tests.test_a3_configuration import call, draft, publish_profile
from tests.test_pilot_changes import example

from apps.api import db, main, worker
from apps.extensions import automation

EXTENSION = "domain-extensions/dolphin-data/enabled"
REPORT = "dolphin.reports.snapshot"


def grant(api, bot, project, ability, tool):
    binding = call(
        api,
        "POST",
        f"bots/{bot}/capability-bindings",
        {
            "capability_id": ability,
            "version": 1,
            "project_id": project,
            "actions": ["execute"],
            "reason": "合成恢复授权",
        },
        status=201,
    )
    if tool:
        return binding, call(
            api,
            "POST",
            f"bots/{bot}/capability-bindings/{binding['id']}/tools",
            {"tool_id": tool, "reason": "合成恢复工具"},
            status=201,
        )
    return binding, None


def approved_call(api, bot, project, ability, values, binding, tool):
    now = datetime.now(UTC)
    ticket = call(
        api,
        "POST",
        "approvals",
        {
            "project_id": project,
            "bot_id": bot,
            "action": "execute",
            "resource_type": "capability",
            "resource_id": ability,
            "resource_version": "1",
            "parameters": values,
            "summary": "合成审批",
            "reason": "合成恢复验收",
            "risk": "R0",
            "execute_after": (now - timedelta(minutes=1)).isoformat(),
            "expires_at": (now + timedelta(hours=1)).isoformat(),
        },
        status=201,
    )
    call(
        api,
        "POST",
        f"approvals/{ticket['id']}/decision",
        {"decision": "approved", "reason": "已核对", "digest": ticket["digest"]},
    )
    item = call(
        api,
        "POST",
        "capability-invocations",
        {
            "capability_id": ability,
            "version": 1,
            "project_id": project,
            "input": values,
            "binding_id": binding["id"],
            "tool_grant_id": tool["id"],
            "approval_id": ticket["id"],
        },
        status=201,
    )
    assert item["status"] == "completed" and item["evidence"]
    return item, call(api, "GET", f"approvals/{ticket['id']}")


def never_installed(api, project, bot):
    lookup = "project.qa.lookup"
    confirm = "project.qa.confirm"
    values = {"question": "验收资料放在哪里？", "platform": "ios", "sdk_version": "1.4"}
    call(
        api,
        "POST",
        "capability-invocations",
        {
            "capability_id": confirm,
            "version": 1,
            "project_id": project,
            "input": {
                **values,
                "answer": "已核对旧项目资料",
                "source_ref": "合成手册",
                "valid_until": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
            },
        },
        status=201,
    )
    binding, tool = grant(api, bot, project, lookup, "knowledge.lookup")
    receipt, approval = approved_call(api, bot, project, lookup, values, binding, tool)
    chat = call(
        api,
        "POST",
        "conversations",
        {"title": "旧组织回读", "bot_id": bot, "project_id": project},
        status=201,
    )
    messages = f"conversations/{chat['id']}/messages"
    call(
        api,
        "POST",
        messages,
        {
            "text": "合成历史聊天",
            "capability": {"binding_id": binding["id"], "input": values},
        },
        status=201,
    )
    history = call(api, "GET", messages)
    assert any("已核对旧项目资料" in row["content"]["text"] for row in history)
    manifests = {
        item["id"]: item
        for item in call(api, "GET", "capabilities")
        if item["id"] in (lookup, confirm)
    }
    return {
        "messages": messages,
        "history": history,
        "binding": binding,
        "receipt": receipt,
        "approval": approval,
        "manifests": manifests,
        "input": values,
    }


def scheduled(api, project, bot, fixture_path):
    fixture_path.write_text(json.dumps(example()))
    with db.command() as conn:
        assert import_report(conn, fixture_path, "archive", project_id=project)
        report = conn.execute("SELECT id FROM pilot_reports").fetchone()["id"]
    document = call(
        api,
        "POST",
        "documents",
        {
            "project_id": project,
            "title": "合成通用文档",
            "body": "通用规则应继续交付。",
        },
        status=201,
    )
    binding, tool = grant(api, bot, project, REPORT, "reports.snapshot")
    receipt, approval = approved_call(
        api, bot, project, REPORT, {"source_id": str(report)}, binding, tool
    )
    normal, _ = grant(api, bot, project, "document.excerpt", None)
    rules = []
    for role, item, source in (
        ("retired", binding, str(report)),
        ("normal", normal, document["id"]),
    ):
        rule = call(
            api,
            "POST",
            "automations",
            {
                "title": f"合成定时规则 {role}",
                "project_id": project,
                "bot_id": bot,
                "trigger_type": "schedule",
                "interval_minutes": 60,
                "first_run_at": (datetime.now(UTC) - timedelta(minutes=5)).isoformat(),
                "capability": {
                    "binding_id": item["id"],
                    "input": {"source_id": source},
                },
            },
            status=201,
        )
        call(api, "POST", f"automations/{rule['id']}/enabled", {"enabled": True})
        rules.append(rule["id"])

    with db.command() as conn:
        assert automation.tick(conn)
    for _ in rules:
        assert worker.claim_one() and worker.finish_one()
    history = {}
    for rule in rules:
        (run,) = call(api, "GET", f"automations/{rule}/runs")
        assert run["decision"] == "dispatched"
        assert call(api, "GET", f"tasks/{run['task_id']}")["status"] == "completed"
        history[rule] = run
    with db.command() as conn:
        conn.execute("UPDATE automations SET next_run_at=now()-interval '1 minute'")
    return {
        "rules": rules,
        "history": history,
        "binding": binding,
        "tool": tool,
        "receipt": receipt,
        "approval": approval,
    }


def seed(scenario, fixture_path):
    with TestClient(
        main.app, base_url="http://localhost", client=("127.0.0.1", 9100)
    ) as api:
        state = call(
            api,
            "PUT",
            EXTENSION,
            {"enabled": scenario != "disabled", "expected_revision": 0},
        )
        if scenario == "installed":
            return state
        project = call(api, "POST", "projects", {"title": "合成恢复项目"}, status=201)[
            "id"
        ]
        bot = draft(api, "合成恢复成员")["id"]
        publish_profile(
            api,
            f"bots/{bot}/profile",
            "回读历史资料",
            projects=[project],
            response_mode="hybrid",
        )
        if scenario == "disabled":
            data = never_installed(api, project, bot)
        else:
            data = scheduled(api, project, bot, fixture_path)
        return {"project": project, "bot": bot, "state": state, **data}


if __name__ == "__main__":
    print(json.dumps(seed(sys.argv[1], Path(sys.argv[2])), ensure_ascii=False))
