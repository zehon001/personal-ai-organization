"""Integration checks for generic members, scoped Capability execution and evidence."""

import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock
from uuid import UUID, uuid4

import psycopg
import pytest

from apps.api import capabilities, chat_worker, db, gates, worker
from apps.extensions import assets, automation, pilot
from tests.test_a3_configuration import call, draft, publish_profile
from tests.test_assets import skill_body
from tests.test_pilot_changes import example


def post(client, path, body, *, status=201, key=None):
    return call(client, "POST", path, body, status=status, key=key)


def bot(client, slug):
    return next(row for row in call(client, "GET", "bots") if row["slug"] == slug)


def new_member(client, label, *projects):
    value = draft(client, label)
    profile = publish_profile(
        client,
        f"bots/{value['id']}/profile",
        "先确认记录和证据",
        projects=list(projects),
    )
    return value, profile


def grant(client, bot_id, project, capability_id):
    return post(
        client,
        f"bots/{bot_id}/capability-bindings",
        {
            "project_id": project,
            "capability_id": capability_id,
            "version": 1,
            "actions": ["execute"],
            "reason": "合成项目授权",
        },
    )


def invoke(
    client,
    capability_id,
    project,
    values,
    *,
    binding=None,
    tool=None,
    status=201,
    key=None,
    **extra,
):
    return post(
        client,
        "capability-invocations",
        {
            "capability_id": capability_id,
            "version": 1,
            "project_id": project,
            "input": values,
            "binding_id": binding,
            "tool_grant_id": tool,
            **extra,
        },
        status=status,
        key=key,
    )


def test_shared_asset_tool_and_profile_are_independent(client, monkeypatch):
    member, profile = new_member(client, "文本分析成员", "sdk-sandbox")
    existing = bot(client, "sdk-qa")
    project = "sdk-sandbox"
    ability = "project.qa.lookup"
    new_grant = grant(client, member["id"], project, ability)
    existing_grant = next(
        r
        for r in call(client, "GET", f"bots/{existing['id']}/capability-bindings")
        if (r["capability_id"], r["project_id"]) == (ability, project)
    )
    assert new_grant["id"] != existing_grant["id"]
    assert profile["profile"]["role_card"]["identity"]["display_name"] == "文本分析成员"
    extension_ids = [x["id"] for x in call(client, "GET", "domain-extensions")]
    assert extension_ids == ["dolphin-data"]
    memory = post(
        client,
        "memory/candidates",
        {
            "bot_id": member["id"],
            "project_id": project,
            "statement": "本人使用独立格式",
            "source_ref": "合成验收",
        },
    )
    assert (
        call(client, "GET", f"bots/{existing['id']}/memories?project_id={project}")
        == []
    )
    assert (
        call(client, "GET", f"bots/{member['id']}/memories?project_id={project}")[0][
            "id"
        ]
        == memory["id"]
    )
    version = post(
        client,
        "assets/versions",
        {
            "project_id": project,
            "author_bot_id": existing["id"],
            "title": "独立核对字段的步骤",
            "summary": "测试共享采用",
            "body": skill_body(),
        },
    )
    for action in ("test", "review", "release"):
        version = post(
            client,
            f"assets/versions/{version['version_id']}/review",
            {"action": action, "reason": "已复核合成数据"},
            status=200,
        )
    adopted = {}
    for participant in (existing, member):
        req = post(
            client,
            f"assets/versions/{version['version_id']}/adoptions",
            {"bot_id": participant["id"], "reason": "使用同一方法"},
        )
        post(
            client,
            f"assets/adoption-requests/{req['id']}/decide",
            {"decision": "approve", "reason": "批准该成员使用"},
            status=200,
        )
    for row in call(client, "GET", f"assets/adoptions?project_id={project}"):
        adopted[row["bot_id"]] = row["id"]
    with db.transaction() as conn:
        for participant in (existing, member):
            assert assets.pins(conn, participant["id"], project)[
                "skill_version_ids"
            ] == [version["version_id"]]
    post(
        client,
        f"assets/adoptions/{adopted[member['id']]}/revoke",
        {"reason": "只撤销新成员采用"},
        status=200,
    )
    with db.transaction() as conn:
        assert assets.pins(conn, member["id"], project)["skill_version_ids"] == []
        assert assets.pins(conn, existing["id"], project)["skill_version_ids"] == [
            version["version_id"]
        ]
    base = f"bots/{member['id']}/capability-bindings/{new_grant['id']}"
    tool = post(
        client,
        base + "/tools",
        {"tool_id": "knowledge.lookup", "reason": "指定可调用工具"},
    )
    lookup = Mock(wraps=pilot.lookup)
    monkeypatch.setattr(pilot, "lookup", lookup)
    key = str(uuid4())
    question = {"question": "  ＳＤＫ  版本如何确定？  "}
    first = invoke(
        client,
        ability,
        project,
        question,
        binding=new_grant["id"],
        tool=tool["id"],
        key=key,
    )
    assert first["actor"] == "tool"
    assert (
        first["bot_id"] == member["id"]
        and first["result"]["data"]["status"] == "unknown"
    )
    assert first["evidence"][0]["kind"] == "knowledge_gap"
    assert (
        invoke(
            client,
            ability,
            project,
            question,
            binding=new_grant["id"],
            tool=tool["id"],
            key=key,
        )
        == first
    )
    invoke(
        client,
        ability,
        project,
        {"question": "不同"},
        binding=new_grant["id"],
        tool=tool["id"],
        key=key,
        status=409,
    )
    invoke(
        client,
        ability,
        "dolphin",
        question,
        binding=new_grant["id"],
        tool=tool["id"],
        status=403,
    )
    invoke(
        client,
        ability,
        project,
        question,
        binding=new_grant["id"],
        actor="owner",
        status=422,
    )
    assert lookup.call_count == 1
    post(
        client, f"{base}/tools/{tool['id']}/revoke", {"reason": "工具收回"}, status=200
    )
    invoke(
        client,
        ability,
        project,
        question,
        binding=new_grant["id"],
        tool=tool["id"],
        status=403,
    )
    assert lookup.call_count == 1
    post(client, base + "/revoke", {"reason": "能力收回"}, status=200)
    invoke(client, ability, project, question, binding=new_grant["id"], status=403)
    assert lookup.call_count == 1
    received = invoke(
        client,
        ability,
        project,
        {"question": "sdk 版本如何确定？"},
        binding=existing_grant["id"],
    )
    assert received["result"]["data"]["gap_id"] == first["result"]["data"]["gap_id"]
    assert received["bot_id"] == existing["id"] and lookup.call_count == 2
    with db.transaction() as conn:
        assert (
            conn.execute("SELECT count(*) AS n FROM project_questions_gaps").fetchone()[
                "n"
            ]
            == 1
        )
        with pytest.raises(psycopg.errors.RaiseException, match="immutable history"):
            conn.execute(
                "UPDATE capability_versions SET manifest='{}' WHERE capability_id=%s",
                (ability,),
            )


def test_explicit_chat_and_report_disable_before_retrieval(
    client, tmp_path, monkeypatch
):
    archive = tmp_path / "fixture.json"
    archive.write_text(json.dumps(example()))
    with db.command() as conn:
        assert pilot.import_report(conn, archive, "archive", project_id="dolphin")
        assert not pilot.import_report(conn, archive, "archive", project_id="dolphin")
    reporter = bot(client, "dolphin-reporter")
    member, _ = new_member(client, "共享报表的成员", "dolphin")
    ability = "dolphin.reports.latest"
    grant_id = grant(client, member["id"], "dolphin", ability)["id"]
    retrieval = Mock(wraps=pilot.filtered_reports)
    monkeypatch.setattr(pilot, "filtered_reports", retrieval)
    conversation = post(
        client,
        "conversations",
        {"bot_id": member["id"], "title": "共享报表", "project_id": "dolphin"},
    )
    msg_path = f"conversations/{conversation['id']}/messages"
    post(
        client,
        msg_path,
        {"capability": {"binding_id": grant_id, "input": {"platform": "android"}}},
    )
    reply = call(client, "GET", msg_path)[-1]
    receipt = call(
        client,
        "GET",
        f"capability-invocations/{reply['invocation']['capability_invocation_id']}",
    )
    assert (
        reply["invocation"]["agent_invocation_id"] is None
        and receipt["bot_id"] == member["id"]
    )
    assert receipt["result"]["data"]["reports"][0]["event_total"] == 1000
    assert (
        receipt["evidence"][0]["sha256"]
        == receipt["result"]["data"]["reports"][0]["source_digest"]
    )
    wrong_conv = post(
        client,
        "conversations",
        {"bot_id": reporter["id"], "title": "成员隔离", "project_id": "dolphin"},
    )
    post(
        client,
        f"conversations/{wrong_conv['id']}/messages",
        {"capability": {"binding_id": grant_id}},
    )
    assert (
        call(client, "GET", f"conversations/{wrong_conv['id']}/messages")[-1][
            "content"
        ]["capability_status"]
        == "blocked"
    )
    call(
        client,
        "PUT",
        "domain-extensions/dolphin-data/enabled",
        {"enabled": False, "expected_revision": 1},
    )
    invoke(client, ability, "dolphin", {}, binding=grant_id, status=403)
    assert retrieval.call_count == 1
    assert (
        call(client, "GET", f"capability-invocations/{receipt['id']}")["evidence"]
        == receipt["evidence"]
    )
    assert not any(
        row["extension"] == "dolphin-data"
        for row in call(client, "GET", "capabilities")
    )
    for key, spec in tuple(capabilities.CATALOG.items()):
        if spec.extension == "dolphin-data":
            monkeypatch.delitem(capabilities.CATALOG, key)
    monkeypatch.delitem(capabilities.EXTENSIONS, "dolphin-data")
    assert call(client, "GET", "domain-extensions") == []
    assert (
        invoke(client, "project.progress", "dolphin", {})["result"]["status"]
        == "handled"
    )


def test_event_task_pins_document_and_rechecks_scope_at_worker(client, monkeypatch):
    member, _ = new_member(client, "文档成员", "dolphin", "documents")
    ability = "document.excerpt"
    doc_grant = grant(client, member["id"], "documents", ability)
    wrong = grant(client, member["id"], "dolphin", ability)
    rule = post(
        client,
        "automations",
        {
            "title": "收到文档生成摘录",
            "project_id": "documents",
            "bot_id": member["id"],
            "trigger_type": "event",
            "event_type": "document.saved",
            "capability": {"binding_id": doc_grant["id"]},
            "max_runs": 5,
        },
    )
    post(client, f"automations/{rule['id']}/enabled", {"enabled": True}, status=200)
    doc = post(
        client,
        "documents",
        {
            "project_id": "documents",
            "title": "合成观察",
            "body": "第一句。第二句。第三句不应摘录。",
        },
    )
    foreign = invoke(
        client, ability, "dolphin", {"source_id": doc["id"]}, binding=wrong["id"]
    )
    assert foreign["status"] == "failed" and foreign["evidence"] == []
    with db.command() as conn:
        assert automation.tick(conn)
        assert not automation.tick(conn)
    (job,) = call(client, "GET", f"automations/{rule['id']}/runs")
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from apps.api.main import initialize; from apps.api.worker import claim_one; initialize(); assert claim_one()",
        ],
        check=True,
    )
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from apps.api.main import initialize; from apps.api.worker import finish_one; initialize(); assert finish_one() and not finish_one()",
        ],
        check=True,
    )
    task = call(client, "GET", f"tasks/{job['task_id']}")
    (run,) = task["runs"]
    assert task["status"] == "completed" and run["agent_invocation_id"] is None
    assert (
        run["input_snapshot"]["capability"]["input"]["source_digest"] == doc["checksum"]
    )
    assert (
        "第一句。" in task["artifacts"][0]["content"]
        and "第三句" not in task["artifacts"][0]["content"]
    )
    receipt = call(
        client, "GET", f"capability-invocations/{run['capability_invocation_id']}"
    )
    assert receipt["evidence"][0]["sha256"] == doc["checksum"]
    post(
        client,
        "documents",
        {"project_id": "documents", "title": "撤权测试", "body": "只允许入队。"},
    )
    with db.command() as conn:
        assert automation.tick(conn)
    assert worker.claim_one()
    spy = Mock(wraps=capabilities.execute)
    monkeypatch.setattr(capabilities, "execute", spy)
    post(
        client,
        f"bots/{member['id']}/capability-bindings/{doc_grant['id']}/revoke",
        {"reason": "交付前撤权"},
        status=200,
    )
    assert worker.finish_one()
    latest = call(client, "GET", f"automations/{rule['id']}/runs")[0]
    pending = call(client, "GET", f"tasks/{latest['task_id']}")
    assert pending["status"] == "blocked" and pending["artifacts"] == []
    spy.assert_not_called()


def test_evaluation_uses_the_registered_authorization_and_does_not_create_gaps(client):
    member, _ = new_member(client, "独立评估成员", "sdk-sandbox")
    binding = grant(client, member["id"], "sdk-sandbox", "project.qa.lookup")
    scope = {
        "project_id": "sdk-sandbox",
        "bot_id": member["id"],
        "suite": "独立样本",
        "binding_id": binding["id"],
    }
    case = post(
        client,
        "evaluation/cases",
        {
            **scope,
            "name": "未知问题",
            "source_ref": "手工合成标注",
            "input": {"question": "版本验收时是否含有示例条目？"},
            "expected": {"status": "unknown"},
        },
    )
    assert case["capability_id"] == "project.qa.lookup"
    run = post(client, "evaluation/runs", scope)
    assert run["pass_count"] == 1
    recorded = call(
        client,
        "GET",
        f"capability-invocations/{run['results'][0]['capability_invocation_id']}",
    )
    assert recorded["actor"] == "evaluation"
    with db.transaction() as conn:
        assert not conn.execute("SELECT 1 FROM project_questions_gaps").fetchone()
    post(
        client,
        f"bots/{member['id']}/capability-bindings/{binding['id']}/revoke",
        {"reason": "撤销评估能力"},
        status=200,
    )
    post(client, "evaluation/runs", scope, status=403)


def test_hybrid_member_routes_sdk_prose_to_agent_and_explicit_questions_to_qa(
    client, monkeypatch
):
    from tests.test_a1_runtime_bindings import base, choices, get
    from tests.test_a2_agent_execution import controlled_instance
    from tests.test_a3_configuration import create_binding

    project = "sdk-sandbox"
    member = draft(client, "石榴记录员")
    publish_profile(
        client,
        f"bots/{member['id']}/profile",
        "根据用户请求整理材料",
        projects=[project],
        response_mode="hybrid",
    )
    monkeypatch.setenv("PAO_ENABLE_TURN_BASED", "1")
    runtime = create_binding(
        client, member, controlled_instance(client), projects=[project]
    )
    revision = get(client, base(member))["preferences"]["revision"]
    assert choices(client, member, runtime["id"], revision=revision).is_success
    binding = grant(client, member["id"], project, "project.qa.lookup")
    lookup = Mock(wraps=pilot.lookup)
    monkeypatch.setattr(pilot, "lookup", lookup)
    conversation = post(
        client,
        "conversations",
        {"bot_id": member["id"], "project_id": project, "title": "普通成员对话"},
    )
    path = f"conversations/{conversation['id']}"
    text = "帮我写一页 SDK 升级计划"
    post(client, path + "/messages", {"text": text})
    claim = chat_worker.claim()
    assert claim is not None
    chat_worker.generate(claim)
    reply = call(client, "GET", path + "/messages")[-1]
    assert reply["delivery_status"] == "completed"
    with db.transaction() as conn:
        assert conn.execute(
            """SELECT i.status,s.bot_id,s.project_id FROM agent_invocations i
               JOIN agent_sessions s ON s.id=i.agent_session_id WHERE i.id=%s""",
            (claim[1].invocation_id,),
        ).fetchone() == {
            "status": "completed",
            "bot_id": UUID(member["id"]),
            "project_id": project,
        }
        assert not conn.execute("SELECT 1 FROM project_questions_gaps").fetchone()
    lookup.assert_not_called()

    post(
        client,
        path + "/messages",
        {
            "text": text,
            "capability": {"binding_id": binding["id"], "input": {"question": text}},
        },
    )
    lookup.assert_called_once()
    assert chat_worker.claim() is None
    with db.transaction() as conn:
        invocation = conn.execute(
            "SELECT id,result FROM capability_invocations WHERE conversation_id=%s",
            (conversation["id"],),
        ).fetchone()
        gap_id = conn.execute(
            "SELECT id FROM project_questions_gaps WHERE project_id=%s", (project,)
        ).fetchone()["id"]
        assert invocation["result"]["data"]["gap_id"] == str(gap_id)
    response = call(client, "GET", f"capability-invocations/{invocation['id']}")
    assert response["bot_id"] == member["id"]
    assert response["evidence"][0]["kind"] == "knowledge_gap"


def test_approval_parameters_follow_existing_credential_redaction(client):
    now = datetime.now(UTC)
    body = {
        "project_id": "documents",
        "action": "fixture.read",
        "resource_type": "request",
        "resource_id": str(uuid4()),
        "parameters": {"source": {"token": "synthetic-value", "id": "readable"}},
        "summary": "验证审批参数脱敏",
        "reason": "合成记录",
        "risk": "R0",
        "execute_after": now.isoformat(),
        "expires_at": (now + timedelta(hours=1)).isoformat(),
    }
    post(client, "approvals", body, status=422)
    # Imported evidence may predate credential validation. Preserve the record
    # while returning only the presentation-safe values to the approvals page.
    with db.command() as conn:
        historical = conn.execute(
            """INSERT INTO approvals(owner_id,project_id,action,resource_type,resource_id,
                        parameters,summary,reason,risk,digest,status,execute_after,expires_at)
               VALUES(%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,'pending',%s,%s)
               RETURNING id""",
            (
                db.OWNER,
                body["project_id"],
                body["action"],
                body["resource_type"],
                body["resource_id"],
                json.dumps(body["parameters"]),
                body["summary"],
                body["reason"],
                body["risk"],
                "e" * 64,
                body["execute_after"],
                body["expires_at"],
            ),
        ).fetchone()
    detail = call(client, "GET", f"approvals/{historical['id']}")
    assert detail["parameters"] == {"source": {"token": "[已脱敏]", "id": "readable"}}
    assert detail["digest"] == "e" * 64
    listed = next(
        row for row in call(client, "GET", "approvals") if row["id"] == detail["id"]
    )
    assert listed["parameters"] == detail["parameters"]
    with db.transaction() as conn:
        stored = conn.execute(
            "SELECT parameters FROM approvals WHERE id=%s", (historical["id"],)
        ).fetchone()
        assert stored["parameters"] == body["parameters"]


def test_task_approval_seals_document_and_execution_window(client, monkeypatch):
    member, _ = new_member(client, "任务审批成员", "documents")
    other, _ = new_member(client, "另一个成员", "documents")
    binding = grant(client, member["id"], "documents", "document.excerpt")
    grant(client, other["id"], "documents", "document.excerpt")
    documents = [
        post(
            client,
            "documents",
            {"title": title, "body": title + "。合成来源。", "project_id": "documents"},
        )
        for title in ("文档 A", "文档 B")
    ]
    first, second = documents
    goal = post(
        client,
        "requests",
        {"title": "验收请求", "objective": "只做本地核对", "project_id": "documents"},
    )
    now = datetime.now(UTC)
    clock = now

    class GateClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock.astimezone(tz)

    monkeypatch.setattr(gates, "datetime", GateClock)
    selection = {
        "binding_id": binding["id"],
        "action": "execute",
        "input": {"source_id": first["id"]},
    }
    base = {
        "request_id": goal["id"],
        "assignee_bot_id": member["id"],
        "title": "审批任务",
        "objective": "验收",
        "execution_mode": "capability",
        "acceptance_criteria": ["按目标交付并记录来源"],
        "capability": selection,
    }
    submitted = {
        "project_id": "documents",
        "bot_id": member["id"],
        "risk": "R0",
        "summary": "核准文档 A 摘录",
        "reason": "核对授权",
        "action": "task.execute",
        "resource_type": "request",
        "resource_id": goal["id"],
        "execute_after": (now + timedelta(minutes=10)).isoformat(),
        "expires_at": (now + timedelta(hours=1)).isoformat(),
        "parameters": {
            **{
                key: base[key]
                for key in (
                    "title",
                    "objective",
                    "execution_mode",
                    "acceptance_criteria",
                )
            },
            "capability": {
                **selection,
                "id": "document.excerpt",
                "version": 1,
                "input": {"source_id": first["id"], "source_digest": first["checksum"]},
            },
        },
    }
    ticket = post(client, "approvals", submitted)
    target = submitted["parameters"]["capability"]
    for changed in (
        {"project_id": "dolphin", "bot_id": None},
        {"bot_id": None},
        {"action": "task.inspect"},
        {"risk": "R1"},
        {"resource_id": str(uuid4())},
        {"resource_version": "unrelated"},
        {
            "parameters": {
                **submitted["parameters"],
                "capability": {**target, "binding_id": str(uuid4())},
            }
        },
        {
            "parameters": {
                **submitted["parameters"],
                "capability": {**target, "version": 2},
            }
        },
        {
            "parameters": {
                **submitted["parameters"],
                "capability": {
                    **target,
                    "input": {**target["input"], "source_digest": "f" * 64},
                },
            }
        },
    ):
        invalid = post(client, "approvals", {**submitted, **changed})
        post(client, "tasks", {**base, "approval_id": invalid["id"]}, status=403)
    other_binding = next(
        row
        for row in call(client, "GET", f"bots/{other['id']}/capability-bindings")
        if row["capability_id"] == "document.excerpt"
    )
    base["approval_id"] = ticket["id"]
    post(
        client,
        "tasks",
        {
            **base,
            "assignee_bot_id": other["id"],
            "capability": {**selection, "binding_id": other_binding["id"]},
        },
        status=403,
    )
    task = post(client, "tasks", base)
    assert worker.claim_one()
    path = f"tasks/{task['id']}"
    pending = call(client, "GET", path)
    assert pending["status"] == "waiting_approval" and pending["runs"] == []
    post(
        client,
        f"approvals/{ticket['id']}/decision",
        {"decision": "approved", "reason": "合成", "digest": "f" * 64},
        status=409,
    )
    post(
        client,
        f"approvals/{ticket['id']}/decision",
        {"decision": "approved", "reason": "合成", "digest": ticket["digest"]},
        status=200,
    )
    assert [
        x["decision"]
        for x in call(client, "GET", f"approvals/{ticket['id']}")["decisions"]
    ] == ["requested", "denied", "approved"]
    attempt = Mock(wraps=capabilities.execute)
    monkeypatch.setattr(capabilities, "execute", attempt)
    post(
        client,
        "tasks",
        {**base, "capability": {**selection, "input": {"source_id": second["id"]}}},
        status=403,
    )
    with db.command() as conn:
        assert not gates.resume_waiting(conn)
        assert conn.execute("SELECT count(*) AS n FROM tasks").fetchone()["n"] == 1
        assert not conn.execute("SELECT 1 FROM task_runs").fetchone()
    assert not worker.claim_one() and not worker.finish_one()
    attempt.assert_not_called()
    clock = now + timedelta(minutes=11)
    with db.command() as conn:
        assert gates.resume_waiting(conn)
    assert worker.claim_one()
    changed = post(client, "tasks", base)
    expiring = post(client, "tasks", base)
    assert worker.finish_one()
    completed = call(client, "GET", path)
    assert completed["status"] == "completed" and len(completed["runs"]) == 1
    assert completed["runs"][0]["input_snapshot"]["capability"] == target
    assert completed["artifacts"][0]["name"] == "source-excerpt.md"
    attempt.assert_called_once()
    assert attempt.call_args.args[2] == target["input"]

    # A queued task is rechecked before it can create a Run.
    with db.command() as conn:
        conn.execute(
            "UPDATE tasks SET capability_input=%s::jsonb WHERE id=%s",
            (
                json.dumps(
                    {"source_id": second["id"], "source_digest": second["checksum"]}
                ),
                changed["id"],
            ),
        )
    assert worker.claim_one()
    blocked = call(client, "GET", f"tasks/{changed['id']}")
    assert blocked["status"] == "blocked" and blocked["runs"] == []
    attempt.assert_called_once()

    # A claimed run is rechecked after the execution window closes.
    assert worker.claim_one()
    clock = now + timedelta(hours=1)
    assert worker.finish_one()
    blocked = call(client, "GET", f"tasks/{expiring['id']}")
    assert blocked["status"] == "blocked" and len(blocked["runs"]) == 1
    assert blocked["artifacts"] == []
    attempt.assert_called_once()


def test_historical_change_release_and_run_identity(isolated_database):
    from psycopg.types.json import Jsonb

    from scripts.migrations.initialize_before_empty import migrate

    migrate(target_version=108)
    change_id, release_id = uuid4(), uuid4()
    change_digest, release_digest = "a" * 64, "b" * 64
    with db.command() as conn:
        report = conn.execute(
            """INSERT INTO pilot_reports(project_id,appname,app_label,platform,begin_time,end_time,
                event_total,error_total,distribution,source_digest,source_mode,collected_at)
               VALUES('dolphin','fixture','合成记录','ios',now()-interval '1 hour',now(),100,0,'{}',%s,'archive',now())
               RETURNING id""",
            ("c" * 64,),
        ).fetchone()["id"]
        finding = conn.execute(
            "INSERT INTO pilot_findings(report_id,project_id,issue,finding) VALUES(%s,'dolphin','合成历史','{}') RETURNING id",
            (report,),
        ).fetchone()["id"]
        conn.execute(
            """INSERT INTO change_proposals(id,finding_id,project_id,action,target,parameters,digest,summary,reason,
                 validation_plan,rollback_plan,risk,status,execute_after,expires_at)
               VALUES(%s,%s,'dolphin','sandbox.set_label',%s,'{"label":"已核对"}',%s,'合成原票据','验收历史',
                 '测试校验','恢复','R2','executed',now()-interval '1 hour',now()+interval '1 hour')""",
            (change_id, finding, finding, change_digest),
        )
        old_decision = conn.execute(
            """INSERT INTO change_actions(proposal_id,project_id,actor,decision,reason,digest)
               VALUES(%s,'dolphin',%s,'approve','批准历史标签',%s) RETURNING id""",
            (change_id, db.OWNER, change_digest),
        ).fetchone()["id"]
        conn.execute(
            "INSERT INTO change_results(proposal_id,verified_value,verified_at) VALUES(%s,'已核对',now())",
            (change_id,),
        )
        conn.execute(
            """INSERT INTO sandbox_releases(id,proposal_id,project_id,digest,reason,status,expires_at,recorded_at,
               decided_by,decision_reason) VALUES(%s,%s,'dolphin',%s,'发布审核','recorded',now()+interval '1 hour',now(),%s,'核对完毕')""",
            (release_id, change_id, release_digest, db.OWNER),
        )
        manifest = {"proposal_id": str(change_id), "verified_label": "已核对"}
        conn.execute(
            "INSERT INTO sandbox_release_manifests(release_id,manifest) VALUES(%s,%s)",
            (release_id, Jsonb(manifest)),
        )
    migrate()
    migrate()
    with db.command() as conn:
        change = conn.execute(
            "SELECT * FROM approvals WHERE id=%s", (change_id,)
        ).fetchone()
        release = conn.execute(
            "SELECT * FROM approvals WHERE id=%s", (release_id,)
        ).fetchone()
        assert change["status"] == "executed" and change["digest"] == change_digest
        assert release["status"] == "executed" and release["digest"] == release_digest
        assert change["resource_id"] == str(finding) and release["resource_id"] == str(
            change_id
        )
        assert (
            release["resource_version"] == change_digest
            and release["parameters"] == manifest
        )
        assert (
            conn.execute(
                "SELECT * FROM change_actions WHERE id=%s", (old_decision,)
            ).fetchone()["decision"]
            == "approve"
        )
        assert (
            conn.execute(
                "SELECT * FROM approval_decisions WHERE id=%s", (old_decision,)
            ).fetchone()["approval_id"]
            == change_id
        )
        assert (
            conn.execute(
                "SELECT * FROM sandbox_release_manifests WHERE release_id=%s",
                (release_id,),
            ).fetchone()["manifest"]
            == manifest
        )
