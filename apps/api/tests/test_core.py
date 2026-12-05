"""End-to-end invariants using an isolated PostgreSQL schema."""

from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql

from apps.api import db, worker, workspace_domain
from apps.api.main import app
from tests.fixtures.desktop_dsh import stub_desktop_dsh
from tests.fixtures.organization import seed_organization


@pytest.fixture
def api(monkeypatch, tmp_path):
    monkeypatch.setattr(
        workspace_domain, "LEGACY_STUDIO_ROOT", (tmp_path / "workspaces").resolve()
    )
    stub_desktop_dsh(monkeypatch)
    schema = "pao_test_" + uuid4().hex
    dsn = db.dsn()
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    monkeypatch.setenv("PAO_WORKSPACE_ROOT", str((tmp_path / "managed").resolve()))
    monkeypatch.setenv("PGOPTIONS", "-c search_path=" + schema)
    try:
        seed_organization()
        with TestClient(
            app, base_url="http://localhost", client=("127.0.0.1", 4000)
        ) as client:
            yield client
    finally:
        with psycopg.connect(dsn, autocommit=True) as admin:
            admin.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema))
            )


def seeded_chat(api, slug="knowledge-member", project_id="atlas"):
    bots = api.get("/api/v1/bots").json()
    bot = next(b for b in bots if b["slug"] == slug)
    res = post(
        api,
        "/conversations",
        {"bot_id": bot["id"], "project_id": project_id, "title": "验收"},
    )
    assert res.status_code == 201, res.text
    return res.json()


def post(api, path, body, key=None):
    return api.post(
        "/api/v1" + path, json=body, headers={"Idempotency-Key": key or uuid4().hex}
    )


def create_task(api, conversation):
    msg = post(
        api,
        "/conversations/" + conversation["id"] + "/messages",
        {"text": "查看授权范围内的资料"},
    )
    assert msg.status_code == 201, msg.text
    data = {"objective": "整理消息"}
    key = uuid4().hex
    path = "/messages/" + msg.json()["id"] + "/create-task"
    task = post(api, path, data, key)
    replay = post(api, path, data, key)
    assert task.status_code == 201 and replay.json() == task.json(), task.text
    assert post(api, path, {"objective": "不同"}, key).status_code == 409
    return task.json()


def test_chat_worker_recovery_snapshot_and_history(api):
    chat = seeded_chat(api)
    task = create_task(api, chat)
    assert worker.claim_one()
    assert api.get("/api/v1/tasks/" + task["id"]).json()["status"] == "running"
    path = "/bots/" + chat["bot_id"] + "/profile"
    version = api.get("/api/v1" + path).json()
    draft = api.get("/api/v1" + path + "/draft").json()
    draft["profile"]["behavior_norms"]["lead"] = "严谨"
    saved = api.put(
        "/api/v1" + path + "/draft",
        json={"profile": draft["profile"], "expected_revision": draft["revision"]},
    )
    response = post(
        api,
        path + "/publish",
        {"expected_revision": saved.json()["revision"], "change_reason": "校对人设"},
    )
    assert response.status_code == 200, response.text
    assert worker.finish_one()
    assert not worker.finish_one()
    assert worker.deliver_events() > 0
    assert worker.deliver_events() == 0
    detail = api.get("/api/v1/tasks/" + task["id"]).json()
    assert detail["status"] == "completed"
    assert detail["runs"][0]["profile_version_id"] == version["id"]
    assert detail["runs"][0]["input_snapshot"]["scope"]["project_id"] == "atlas"
    assert len(detail["artifacts"]) == 1
    with db.transaction() as c:
        evidence = c.execute(
            "SELECT * FROM run_evidence WHERE task_id=%s", (task["id"],)
        ).fetchone()
        assert evidence["verification_status"] == "verified_local"
        assert evidence["artifact_checksum"] == detail["artifacts"][0]["checksum"]
        with pytest.raises(psycopg.DatabaseError), c.transaction():
            c.execute(
                "UPDATE task_runs SET input_snapshot='{}' WHERE task_id=%s",
                (task["id"],),
            )

    events = api.get("/api/v1/tasks/" + task["id"] + "/timeline").json()
    assert len({e["event_id"] for e in events}) == len(events)
    assert [e["event_type"] for e in events][-1] == "task.completed"
    assert (
        post(api, "/tasks/" + task["id"] + "/cancel", {"reason": "无效"}).status_code
        == 409
    )


def test_qa_unknown_is_only_a_message_and_scope_is_enforced(api):
    chat = seeded_chat(api, project_id="field-notes")
    key = uuid4().hex
    for _ in range(2):
        assert (
            post(
                api,
                "/conversations/" + chat["id"] + "/messages",
                {"text": "请修复未知问题"},
                key,
            ).status_code
            == 201
        )
    messages = api.get("/api/v1/conversations/" + chat["id"] + "/messages").json()
    assert [m["sequence"] for m in messages] == [1, 2]
    assert "未知" in messages[-1]["content"]["text"]
    assert api.get("/api/v1/tasks").json() == []
    bot = next(
        b for b in api.get("/api/v1/bots").json() if b["slug"] == "evidence-reviewer"
    )
    assert (
        post(
            api,
            "/conversations",
            {"bot_id": bot["id"], "project_id": "field-notes", "title": "无授权"},
        ).status_code
        == 403
    )
    assert (
        api.get("/api/v1/bots", headers={"Host": "attacker.invalid"}).status_code == 403
    )
    assert (
        api.get(
            "/api/v1/bots", headers={"Origin": "https://attacker.invalid"}
        ).status_code
        == 403
    )


def test_rollback_dag_cancel_unknown_and_cursor(api, monkeypatch):
    from apps.api.main import read_events

    chat = seeded_chat(api)
    first = create_task(api, chat)
    second = create_task(api, chat)
    assert (
        post(
            api,
            "/tasks/" + first["id"] + "/dependencies",
            {"prerequisite_id": second["id"]},
        ).status_code
        == 200
    )
    assert (
        post(
            api,
            "/tasks/" + second["id"] + "/dependencies",
            {"prerequisite_id": first["id"]},
        ).status_code
        == 409
    )
    assert worker.claim_one()
    with monkeypatch.context() as unavailable:
        unavailable.setattr(worker.adapter, "name", "unavailable")
        assert worker.finish_one()
    taskpath = "/tasks/" + second["id"]
    assert api.get("/api/v1" + taskpath).json()["status"] == "unknown_outcome"
    assert post(api, taskpath + "/retry", {"reason": "超时"}).status_code == 409
    assert (
        post(
            api,
            taskpath + "/reconcile",
            {"outcome": "no_effect", "reason": "外部回执确认没有副作用"},
        ).status_code
        == 200
    )
    assert post(api, taskpath + "/retry", {"reason": "执行本地演示"}).status_code == 200
    assert worker.claim_one()
    assert post(api, taskpath + "/cancel", {"reason": "所有者取消"}).status_code == 200
    assert not worker.finish_one()
    page = read_events(0, None)
    idx = len(page) // 2
    assert read_events(page[idx - 1]["cursor"], None) == page[idx:]
    first_event = read_events(0, chat["id"])
    assert all(e["aggregate_id"] == chat["id"] for e in first_event)


def test_atomic_events_and_concurrent_message_replay(api):
    from concurrent.futures import ThreadPoolExecutor

    chat = seeded_chat(api)
    data = {"text": "测试命令重放"}
    path = "/conversations/" + chat["id"] + "/messages"
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = list(
            pool.map(lambda _: post(api, path, data, "same-command").json(), range(3))
        )
    assert len({r["id"] for r in rows}) == 1
    assert len(api.get("/api/v1" + path).json()) == 2
    with pytest.raises(RuntimeError), db.transaction() as c:
        db.emit(c, "test.must_rollback", "bot", chat["bot_id"], project="atlas")
        raise RuntimeError
    assert all(
        e["event_type"] != "test.must_rollback"
        for e in api.get("/api/v1/events").json()
    )


def test_approval_input_resume_rechecks_grant_and_parameters(api, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from apps.api import gates
    from tests.test_a1_runtime_bindings import base, get, payload, save
    from tests.test_a2_agent_execution import controlled_instance

    monkeypatch.setenv("PAO_ENABLE_TURN_BASED", "1")
    project = "atlas"
    chat = seeded_chat(api, slug="personal-assistant", project_id=project)
    bot = {"id": chat["bot_id"]}
    instance = controlled_instance(api)
    binding = save(api, base(bot), payload(instance["id"], "等待与恢复验收"))
    request = save(
        api,
        "requests",
        {"title": "审批后复核", "objective": "检查回执", "project_id": project},
    )
    data = {
        "request_id": request["id"],
        "assignee_bot_id": bot["id"],
        "title": "只读复核",
        "objective": "生成复核记录",
        "execution_mode": "agent_runtime",
        "binding_id": binding["id"],
        "acceptance_criteria": ["记录合成范围"],
    }
    now = datetime.now(UTC)
    question = "观察的是哪一天？"
    answer = "本周一"
    parameters = {
        **{
            key: data[key]
            for key in (
                "title",
                "objective",
                "execution_mode",
                "binding_id",
                "acceptance_criteria",
            )
        },
        "binding_version_id": binding["version"]["id"],
    }

    def ticket(extra):
        return save(
            api,
            "approvals",
            {
                "project_id": project,
                "bot_id": bot["id"],
                "action": "task.execute",
                "resource_type": "request",
                "resource_id": request["id"],
                "risk": "R0",
                "summary": "仅在指定范围内复核",
                "reason": "核对同一次执行",
                "parameters": {**parameters, **extra},
                "execute_after": (now - timedelta(minutes=1)).isoformat(),
                "expires_at": (now + timedelta(hours=1)).isoformat(),
            },
        )

    def approve(proposal):
        result = save(
            api,
            f"approvals/{proposal['id']}/decision",
            {
                "decision": "approved",
                "reason": "按绑定参数复核",
                "digest": proposal["digest"],
            },
        )
        assert result["status"] == "approved"

    first = ticket({"input_question": question, "input_answer": answer})
    second = ticket({})
    a = save(
        api, "tasks", {**data, "approval_id": first["id"], "input_question": question}
    )
    b = save(api, "tasks", {**data, "approval_id": second["id"]})
    path = "tasks/" + a["id"]
    assert worker.claim_one()
    assert not worker.finish_one()
    before = get(api, path)
    assert before["status"] == "waiting_for_input" and before["runs"] == []
    assert before["requirements"]["input_question"] == question
    assert post(api, "/" + path + "/input", {}).status_code == 422
    assert post(api, "/" + path + "/input", {"text": "另一天"}).status_code == 403
    assert save(api, path + "/input", {"text": answer})["status"] == "waiting_approval"
    assert not worker.finish_one()
    approve(first)
    with db.command() as c:
        assert gates.resume_waiting(c)
    assert worker.claim_one()
    (run,) = get(api, path)["runs"]
    assert worker.finish_one() and worker.finish_one()
    result = get(api, path)
    assert result["status"] == "completed" and result["runs"][0]["id"] == run["id"]

    approve(second)
    assert worker.claim_one()
    with db.command() as c:
        c.execute("UPDATE tasks SET objective='超出获批参数' WHERE id=%s", (b["id"],))
    assert worker.finish_one()
    blocked = get(api, "tasks/" + b["id"])
    assert blocked["status"] == "blocked" and blocked["artifacts"] == []
    assert blocked["runs"][0]["agent_invocation_id"] is None

    other = save(api, "tasks", {**data, "input_question": "选择范围"})
    assert worker.claim_one()
    with db.command() as c:
        c.execute(
            "UPDATE bot_memberships SET valid_until=now() WHERE bot_id=%s AND project_id=%s",
            (bot["id"], project),
        )
        assert gates.resume_waiting(c)
    denied = get(api, "tasks/" + other["id"])
    assert denied["status"] == "blocked" and denied["runs"] == []


def test_reopen_bounded_retry_and_operator_unknown(api, monkeypatch):
    task = create_task(api, seeded_chat(api))
    path = "/tasks/" + task["id"]
    assert worker.claim_one()
    bad = post(
        api,
        path + "/report-unknown",
        {"reason": "会话状态未知", "evidence_ref": "local:supervisor-1"},
    )
    assert bad.json()["status"] == "unknown_outcome"
    assert not worker.finish_one()
    assert post(api, path + "/retry", {"reason": "禁止盲重试"}).status_code == 409
    assert (
        post(
            api,
            path + "/reconcile",
            {"outcome": "cancelled", "reason": "所有者确认停止"},
        ).json()["status"]
        == "cancelled"
    )
    assert (
        post(api, path + "/reopen", {"reason": "创建新的演示运行"}).json()["status"]
        == "queued"
    )

    def timeout(session, envelope):
        raise TimeoutError

    monkeypatch.setattr(worker.adapter, "dispatch", timeout)
    assert worker.claim_one() and worker.finish_one()
    assert api.get("/api/v1" + path).json()["status"] == "retrying"
    assert not worker.claim_one()
    with db.transaction() as c:
        c.execute("UPDATE tasks SET available_at=now() WHERE id=%s", (task["id"],))
    assert worker.claim_one() and worker.finish_one()
    final = api.get("/api/v1" + path).json()
    assert (
        final["status"] == "failed"
        and len(final["runs"]) == 3
        and final["artifacts"] == []
    )
    assert post(api, path + "/retry", {"reason": "超限"}).status_code == 409


def test_text_attachments_and_permission_audit(api):
    chat = seeded_chat(api, "personal-assistant")
    data = {"name": "说明.md", "mime_type": "text/markdown", "content": "# 工作记录"}
    response = post(
        api,
        "/conversations/" + chat["id"] + "/messages",
        {"text": "只读附件", "attachments": [data]},
    )
    assert response.status_code == 201, response.text
    msg = response.json()
    item = msg["attachments"][0]
    path = "/messages/" + msg["id"] + "/attachments"
    assert post(api, path, data).status_code == 405
    assert (
        api.get("/api/v1/attachments/" + item["id"]).json()["content"]
        == data["content"]
    )
    with db.transaction() as c:
        c.execute(
            "UPDATE bot_memberships SET valid_until=now() WHERE bot_id=%s AND project_id=%s",
            (chat["bot_id"], chat["project_id"]),
        )
    assert api.get("/api/v1/attachments/" + item["id"]).status_code == 403
    with db.transaction() as c:
        audit = c.execute(
            "SELECT * FROM core_access_audit ORDER BY occurred_at DESC LIMIT 1"
        ).fetchone()
        assert audit["decision"] == "deny" and audit["route_template"].endswith(
            "/attachments/{attachment_id}"
        )
        with pytest.raises(psycopg.DatabaseError), c.transaction():
            c.execute("DELETE FROM core_access_audit WHERE id=%s", (audit["id"],))


def test_verified_receipt_recovers_only_the_matching_readonly_run(api):
    from apps.api.runtime import demo_receipt, digest

    task = create_task(api, seeded_chat(api))
    assert worker.claim_one()
    path = "/tasks/" + task["id"]
    with db.transaction() as c:
        run = c.execute(
            "SELECT * FROM task_runs WHERE task_id=%s", (task["id"],)
        ).fetchone()
        expected = digest(demo_receipt(c, run).content)
    assert (
        post(
            api,
            path + "/report-unknown",
            {"reason": "监督进程退出", "evidence_ref": "supervisor:receipt"},
        ).status_code
        == 200
    )
    data = {"outcome": "verified_receipt", "reason": "核验本地原始回执"}
    assert (
        post(
            api, path + "/reconcile", {**data, "receipt_checksum": "a" * 64}
        ).status_code
        == 409
    )
    assert (
        post(api, path + "/reconcile", {**data, "receipt_checksum": expected}).json()[
            "status"
        ]
        == "running"
    )
    assert worker.finish_one()
    completed = api.get("/api/v1" + path).json()
    assert (
        len(completed["runs"]) == 1
        and completed["artifacts"][0]["checksum"] == expected
    )


def test_profile_rollback_draft_isolation_and_atomic_decomposition(api):
    chat = seeded_chat(api)
    bot_path = "/bots/" + chat["bot_id"]
    path = bot_path + "/profile"
    original = api.get("/api/v1" + path).json()
    draft = api.get("/api/v1" + path + "/draft").json()
    edited = draft["profile"]
    edited["behavior_norms"]["lead"] = "精简"
    patch = {"profile": edited, "expected_revision": draft["revision"]}
    saved = api.put("/api/v1" + path + "/draft", json=patch).json()
    update = post(
        api,
        path + "/publish",
        {"expected_revision": saved["revision"], "change_reason": "试用修订"},
    )
    assert update.json()["version_number"] == 2
    assert api.put("/api/v1" + path + "/draft", json=patch).status_code == 409
    reverted = post(
        api,
        path + "/rollback/" + original["id"],
        {"expected_revision": saved["revision"] + 1, "change_reason": "恢复旧版"},
    )
    assert (
        reverted.json()["version_number"] == 3
        and reverted.json()["profile"] == original["profile"]
    )
    edited["role_card"]["identity"]["slug"] = "draft-fixture"
    draft = post(
        api,
        "/bots",
        {"slug": "draft-fixture", "profile": edited, "change_reason": "所有者创建草稿"},
    )
    assert draft.status_code == 201 and draft.json()["lifecycle"] == "draft"
    assert api.get("/api/v1/projects?bot_id=" + draft.json()["id"]).json() == []
    req = post(
        api,
        "/requests",
        {
            "title": "合成目标",
            "objective": "检查拆解原子性",
            "project_id": "field-notes",
        },
    ).json()
    steps = "/requests/" + req["id"] + "/decompose"
    valid = {
        "assignee_bot_id": chat["bot_id"],
        "title": "只读回执",
        "objective": "验证拆解",
        "acceptance_criteria": ["带来源标注的回执"],
    }
    other = next(
        bot
        for bot in api.get("/api/v1/bots").json()
        if bot["slug"] == "evidence-reviewer"
    )
    assert (
        post(
            api, steps, {"tasks": [valid, {**valid, "assignee_bot_id": other["id"]}]}
        ).status_code
        == 403
    )
    assert api.get("/api/v1/tasks").json() == []
    record = post(
        api, steps, {"tasks": [valid, {**valid, "title": "第二项"}]}, "decompose-2"
    )
    assert record.status_code == 201 and len(record.json()) == 2
    assert (
        post(
            api, steps, {"tasks": [valid, {**valid, "title": "第二项"}]}, "decompose-2"
        ).json()
        == record.json()
    )
