"""PostgreSQL integration tests for knowledge versions, memory ACL and fixed-version use."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker
from psycopg import sql

from apps.api import chat_worker, db, workspace_domain
from apps.api.main import app
from apps.extensions import assets
from tests.fixtures.organization import seed_organization


@pytest.fixture
def api(monkeypatch, tmp_path):
    monkeypatch.setattr(
        workspace_domain, "LEGACY_STUDIO_ROOT", (tmp_path / "studio").resolve()
    )
    monkeypatch.setenv("PAO_WORKSPACE_ROOT", str((tmp_path / "managed").resolve()))
    schema = "asset_test_" + uuid4().hex
    with psycopg.connect(db.dsn(), autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    monkeypatch.setenv("PGOPTIONS", "-c search_path=" + schema)
    try:
        seed_organization()
        with TestClient(
            app, base_url="http://localhost", client=("127.0.0.1", 1234)
        ) as client:
            yield client
    finally:
        with psycopg.connect(db.dsn(), autocommit=True) as conn:
            conn.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema))
            )


def post(api, path, body, code=201, key=None):
    response = api.post(
        "/api/v1" + path, json=body, headers={"Idempotency-Key": key or uuid4().hex}
    )
    assert response.status_code == code, response.text
    return response.json()


def get(api, path):
    response = api.get("/api/v1" + path)
    assert response.status_code == 200, response.text
    return response.json()


def test_private_recall_correction_and_sensitive_guard(api):
    a, b = [
        r["id"]
        for r in get(api, "/bots")
        if r["slug"] in ("knowledge-member", "document-editor")
    ]
    data = {
        "bot_id": a,
        "project_id": "atlas",
        "statement": "表格使用周一窗口",
        "source_ref": "owner:review",
    }
    record = post(api, "/memory/candidates", data)
    action = {"reason": "核对来源"}
    post(api, f"/memories/{record['id']}/promote", action, 200)
    search = {"bot_id": a, "project_id": "atlas", "query": "周一"}
    assert len(post(api, "/memory/retrieve", search, 200)) == 1
    assert post(api, "/memory/retrieve", dict(search, bot_id=b), 200) == []
    corrected = post(
        api,
        f"/memories/{record['id']}/correct",
        dict(data, statement="表格使用周三窗口"),
    )
    assert corrected["supersedes_id"] == record["id"]
    assert post(api, "/memory/retrieve", search, 200) == []
    post(
        api, "/memory/candidates", dict(data, statement="password=example-fixture"), 422
    )
    post(api, "/memory/retrieve", dict(search, project_id="forbidden"), 403)


def card_body():
    return {
        "kind": "experience",
        "problem_context": "两张示例报表口径不同",
        "observations": ["窗口边界不同"],
        "root_cause": {"statement": "尚需核对", "certainty": "hypothesis"},
        "recommended_steps": ["核对窗口"],
        "applicability": ["对照样本"],
        "limitations": ["单项目"],
        "risks": [],
        "source_refs": ["example:window"],
    }


def skill_body():
    def shape(name):
        return {
            "type": "object",
            "properties": {name: {"type": "integer"}},
            "required": [name],
            "additionalProperties": False,
        }

    return {
        "kind": "skill",
        "applicability": ["含数字字段的记录"],
        "limitations": ["本地"],
        "preconditions": [],
        "steps": ["选取数值"],
        "stop_conditions": ["不匹配则结束"],
        "error_handling": "返回结构错误",
        "risk": "R0",
        "tools": ["builtin.select_fields"],
        "dependencies": "builtin.select_fields@1",
        "projection": {"value": "n"},
        "input_schema": shape("n"),
        "output_schema": shape("value"),
        "tests": [
            {"name": "成功", "input": {"n": 2}, "expected": {"value": 2}},
            {"name": "非法字段", "input": {"n": "x"}, "expected": None},
        ],
    }


def create(api, bot, content, **extra):
    return post(
        api,
        "/assets/versions",
        dict(
            project_id="atlas",
            author_bot_id=bot,
            title="示例记录窗口核对方法",
            summary="先核对窗口",
            body=content,
            **extra,
        ),
    )


def review(api, v, action, code=200, **extra):
    return post(
        api,
        f"/assets/versions/{v['version_id']}/review",
        dict(action=action, reason="人工核对", **extra),
        code,
    )


def test_evidence_before_publish_and_card_contract(api):
    bot = get(api, "/bots")[0]["id"]
    v = create(api, bot, card_body())
    review(api, v, "publish", 409)
    review(api, v, "validate", 422)
    observed = datetime.now(UTC) - timedelta(days=2)
    evidence = {
        "kind": "case",
        "source_ref": "fixture:table",
        "observed_at": observed.isoformat(),
        "summary": "人工核对两个窗口",
    }
    other = post(api, "/assets/evidence", dict(evidence, project_id="field-notes"))
    expired = post(
        api,
        "/assets/evidence",
        dict(
            evidence,
            project_id="atlas",
            valid_until=(observed + timedelta(days=1)).isoformat(),
        ),
    )
    for bad in (other, expired):
        review(api, v, "validate", 422, evidence_ids=[bad["id"]])
    ok = post(api, "/assets/evidence", dict(evidence, project_id="atlas"))
    review(api, v, "validate", evidence_ids=[ok["id"]])
    for act in ("propose", "approve", "publish"):
        v = review(api, v, act)
    card = get(api, "/knowledge/experience-cards?project_id=atlas")[0]
    schema = json.loads(
        (
            Path(__file__).resolve().parents[1]
            / "docs/contracts/schemas/experience-card.schema.json"
        ).read_text()
    )
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(card)
    assert card["evidence_refs"] == [ok["id"]] and card["scope_id"] == "atlas"
    with (
        db.transaction() as c,
        pytest.raises(psycopg.errors.RaiseException, match="immutable history"),
    ):
        c.execute(
            "UPDATE asset_versions SET title='modified' WHERE id=%s",
            (v["version_id"],),
        )


def test_skill_markdown_import_only_previews_safe_mapped_content(api):
    markdown = """---
name: local-project-projection
description: >
  Confirm the fields this project uses.
allowed-tools: [Shell]
---
# Confirm selected project fields
## Steps
1. Read the authorized field.
```text
This block is source material.
```
"""
    body = {"project_id": "atlas", "markdown": markdown}
    before = get(api, "/assets/versions?project_id=atlas")
    preview = post(api, "/assets/skills/import-preview", body, 200)
    assert preview["mapped"]["steps"] == ["Read the authorized field."]
    assert preview["unsupported"] == ["allowed-tools", "代码块与命令"]
    assert preview["source"]["name"] == "SKILL.md"
    assert "输入与输出映射" in preview["missing"]
    assert get(api, "/assets/versions?project_id=atlas") == before
    post(
        api, "/assets/skills/import-preview", {**body, "project_id": "unknown-ux3"}, 403
    )
    post(
        api,
        "/assets/skills/import-preview",
        {**body, "markdown": "---\nname: &x example\nvalue: *x\n---\ntext"},
        422,
    )
    post(
        api,
        "/assets/skills/import-preview",
        {**body, "markdown": "# Settings\npassword=synthetic-secret"},
        422,
    )


def test_chat_skill_uses_one_fixed_receipt_and_checks_project_and_history(
    client, native_reply
):
    api = client
    bot = next(row for row in get(api, "/bots") if row["slug"] == "personal-assistant")

    def chat(project="atlas"):
        return post(
            api,
            "/conversations",
            {"bot_id": bot["id"], "project_id": project, "title": "项目字段"},
        )

    older = chat()
    path = f"/conversations/{older['id']}/messages"
    post(api, path, {"text": "旧上下文"})
    chat_worker.generate(chat_worker.claim())
    v = create(api, bot["id"], skill_body())
    for state in ("test", "review", "release"):
        v = review(api, v, state)
    version = v["version_id"]
    request_path = f"/assets/versions/{version}/adoptions"
    body = {"bot_id": bot["id"], "reason": "同一项目适用"}
    pending = post(api, request_path, body)
    assert post(api, request_path, body)["id"] == pending["id"]
    post(
        api,
        f"/assets/adoption-requests/{pending['id']}/decide",
        {"decision": "approve", "reason": "核对项目与版本"},
        200,
    )
    adoption = get(api, "/assets/adoptions?project_id=atlas")[0]
    use = {
        "text": "请回读字段",
        "skill": {"adoption_id": adoption["id"], "input": {"n": 1403}},
    }
    assert not get(api, f"/conversations/{older['id']}/skills")[0]["fixed"]
    post(api, path, use, 409)
    other = chat("documents")
    post(api, f"/conversations/{other['id']}/messages", use, 403)
    current = chat()
    path = f"/conversations/{current['id']}/messages"
    failed = post(api, path, {**use, "skill": {**use["skill"], "input": {"n": "无效"}}})
    failure = get(api, "/assets/invocations/" + failed["content"]["skill_receipt_id"])
    assert failure["outcome"] == "failed" and failure["output"] is None
    assert chat_worker.claim() is None
    message = post(api, path, use, key="skill-chat-retry")
    assert post(api, path, use, key="skill-chat-retry") == message
    receipt = get(api, "/assets/invocations/" + message["content"]["skill_receipt_id"])
    assert receipt["output"] == {"value": 1403}
    assert receipt["version_id"] == version and not receipt["agent_received_projection"]
    chat_worker.generate(chat_worker.claim())
    _, prompts = native_reply
    assert '"value": 1403' in prompts[-1][-1]["content"]
    persisted = get(api, "/assets/invocations/" + receipt["id"])
    assert (
        persisted["agent_received_projection"]
        and persisted["agent_status"] == "completed"
    )
    assert get(api, f"/assets/versions/{version}/impact")["count"] == 1
    history = get(api, f"/assets/versions/{version}/history")["invocations"]
    assert {item["id"] for item in history} == {failure["id"], receipt["id"]}
    post(api, f"/assets/adoptions/{adoption['id']}/revoke", {"reason": "停止采用"}, 200)
    post(api, path, use, 403)
    assert get(api, f"/assets/invocations/{receipt['id']}") == persisted


def test_skill_release_use_feedback_and_rollback(api):
    bot = get(api, "/bots")[0]["id"]
    bad = skill_body()
    bad["tests"][0]["expected"]["value"] = 77
    broken = create(api, bot, bad)
    assert review(api, broken, "test")["stage"] == "drafted"
    review(api, broken, "release", 409)
    h = get(api, f"/assets/versions/{broken['version_id']}/history")
    assert not h["reviews"][-1]["detail"]["passed"]
    one = create(api, bot, skill_body())

    def release(v):
        for act in ("test", "review", "release"):
            v = review(api, v, act)
        return v

    one = release(one)

    def adopt(v, previous):
        req = post(
            api,
            f"/assets/versions/{v['version_id']}/adoptions",
            {"bot_id": bot, "reason": "此项目适用", "expected_adoption_id": previous},
        )
        post(
            api,
            f"/assets/adoption-requests/{req['id']}/decide",
            {"decision": "approve", "reason": "已评估版本和适用性"},
            200,
        )
        return next(
            r
            for r in get(api, "/assets/adoptions?project_id=atlas")
            if r["ended_at"] is None
        )

    old = adopt(one, None)
    two = release(
        create(api, bot, skill_body(), asset_id=one["asset_id"], expected_version=1)
    )
    with db.transaction() as c:
        assert assets.pins(c, bot, "atlas")["skill_version_ids"] == [one["version_id"]]
    req = post(
        api,
        "/requests",
        {"title": "字段投影", "objective": "确认输出", "project_id": "atlas"},
    )
    task = post(
        api,
        "/tasks",
        {
            "request_id": req["id"],
            "assignee_bot_id": bot,
            "title": "验证样例",
            "objective": "运行一次",
        },
    )
    body = {"task_id": task["id"], "input": {"n": 7}}
    key = uuid4().hex
    used = post(api, f"/assets/adoptions/{old['id']}/use", body, key=key)
    assert used["output"] == {"value": 7}
    assert (
        post(api, f"/assets/adoptions/{old['id']}/use", body, key=key)["id"]
        == used["id"]
    )
    new = adopt(two, old["id"])
    assert new["replaces_id"] == old["id"]
    post(api, f"/assets/adoptions/{old['id']}/use", body, 409)
    fb = post(
        api,
        f"/assets/invocations/{used['id']}/feedback",
        {"outcome": "success", "notes": "核对了样例"},
    )
    assert (
        fb["id"]
        == get(api, f"/assets/versions/{one['version_id']}/history")["feedback"][0][
            "id"
        ]
    )
    back = adopt(one, new["id"])
    assert back["replaces_id"] == new["id"] and back["version_id"] == one["version_id"]
    assert len(get(api, "/assets/adoptions?project_id=atlas")) == 3


def test_assets_browser(api, tmp_path):
    """Run with PAO_UI_SMOKE=1 after building apps/web. Uses only the test PostgreSQL schema."""
    import os

    if not os.environ.get("PAO_UI_SMOKE"):
        pytest.skip("Set PAO_UI_SMOKE=1 to check the built interface in Chrome")
    import socket
    from threading import Thread

    import uvicorn
    from playwright.sync_api import expect, sync_playwright
    from starlette.staticfiles import StaticFiles

    root = Path(__file__).resolve().parents[1]
    frontend = StaticFiles(directory=root / "apps/web/dist", html=True)

    async def site(scope, receive, send):
        handler = (
            app
            if scope["type"] == "lifespan" or scope.get("path", "").startswith("/api/")
            else frontend
        )
        await handler(scope, receive, send)

    # Make listening atomic while choosing a free port on shared developer machines.
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(site, log_level="warning"))
    thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    dest = Path(
        os.environ.get(
            "PAO_SCREENSHOTS",
            Path(__file__).resolve().parents[1] / "test-results/screenshots/assets",
        )
    )
    dest.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome")
            page = browser.new_page(
                viewport={"width": 1440, "height": 1000}, locale="zh-CN"
            )
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(base + "/#/settings")
            page.get_by_role("button", name="本地服务", exact=False).click()
            page.get_by_role("link", name="私有记忆", exact=True).click()
            page.get_by_text("记录记忆候选", exact=True).click()
            page.get_by_label("需要记住的内容").fill("验收样例使用统一的原始时间窗口")
            page.get_by_label("来源", exact=True).fill("UI 验收 · 人工核对记录")
            page.get_by_role("button", name="保存候选").click()
            expect(
                page.get_by_role("heading", name="验收样例使用统一的原始时间窗口")
            ).to_be_visible()
            page.get_by_text("处理记忆", exact=True).click()
            page.get_by_label("理由", exact=True).fill("来源已核对")
            page.get_by_role("button", name="保存决定").click()
            expect(page.get_by_text("已生效", exact=True).last).to_be_visible()
            page.get_by_text("记录记忆候选", exact=True).click()
            page.evaluate("window.scrollTo(0,0)")
            page.screenshot(path=dest / "M4-memory.png", full_page=True)

            bot = get(api, "/bots")[0]["id"]
            v = create(api, bot, card_body())
            e = post(
                api,
                "/assets/evidence",
                {
                    "project_id": "atlas",
                    "kind": "case",
                    "source_ref": "fixture:独立验收样表",
                    "summary": "重新核对后，两份示例统计的时间窗边界一致。",
                    "observed_at": datetime.now(UTC).isoformat(),
                },
            )
            review(api, v, "validate", evidence_ids=[e["id"]])
            review(api, v, "propose")
            page.get_by_role("link", name="知识进化", exact=True).click()
            expect(
                page.get_by_role("heading", name="示例记录窗口核对方法")
            ).to_be_visible()
            page.get_by_label("决定依据").fill("已检查示例来源与共享范围")
            page.get_by_role("button", name="提交本次操作").click()
            expect(page.get_by_text("已批准", exact=True).first).to_be_visible()
            page.get_by_label("决定依据").fill("发布已审核的项目版本")
            page.get_by_role("button", name="提交本次操作").click()
            expect(page.get_by_text("已发布", exact=True).first).to_be_visible()
            page.get_by_text("证据、验证记录与反馈", exact=True).click()
            expect(
                page.get_by_text(
                    "重新核对后，两份示例统计的时间窗边界一致。", exact=False
                )
            ).to_be_visible()
            page.evaluate("window.scrollTo(0,0)")
            page.screenshot(path=dest / "M4-knowledge.png", full_page=True)
            proofs, _ = two_project_artifacts(api)
            pa = next(
                b["id"] for b in get(api, "/bots") if b["slug"] == "personal-assistant"
            )
            page.get_by_text("跨项目共享与采用", exact=True).click()
            page.get_by_text("管理共享范围", exact=True).click()
            page.get_by_label("范围名称").fill("验收资料团队")
            page.locator(f'input[value="atlas/{bot}"]').check()
            page.locator(f'input[value="documents/{pa}"]').check()
            page.get_by_role("button", name="创建共享范围").click()
            expect(
                page.get_by_text("团队 · 验收资料团队（2 项成员授权）", exact=True)
            ).to_be_visible()
            page.get_by_text("管理共享范围", exact=True).click()
            page.get_by_text("申请发布脱敏版本", exact=True).click()
            expect(page.get_by_label("共享给")).to_be_visible()
            page.get_by_label("消费项目", exact=True).select_option("documents")
            page.get_by_label("消费方维护者").select_option(pa)
            for field, value in {
                "对方可见的标题（至少八个字符）": "跨项目核对来源和时间范围",
                "脱敏结论／用途": "核对源记录与目标文档的时间范围。",
                "脱敏步骤或正文（每行一条）": "核对采集窗口\n保存验证结果",
                "共享方法的适用条件": "已确认相同的窗口口径",
                "源项目运行产物原文引用": "目标项目样例",
                "消费项目运行产物原文引用": "只读样例",
                "源项目复核结论（仅 Owner 可见）": "文档摘录可以追溯到独立任务。",
                "消费项目复核结论（仅 Owner 可见）": "文档摘录保留了源记录。",
                "共享理由": "让共同团队成员复用核对方法。",
            }.items():
                page.get_by_label(field, exact=True).fill(value)
            page.get_by_label("源项目独立运行").select_option(proofs["atlas"]["id"])
            page.get_by_label("消费项目独立运行").select_option(
                proofs["documents"]["id"]
            )
            page.get_by_role("button", name="提交跨项目共享审批").click()
            pending = page.get_by_text("跨项目核对来源和时间范围 · 待审批", exact=True)
            expect(pending).to_be_visible()
            page.get_by_text("申请发布脱敏版本", exact=True).click()
            pending.click()
            review_form = page.locator("form").filter(
                has=page.get_by_role("button", name="保存共享决定")
            )
            review_form.get_by_label("决定依据").fill(
                "已核对两侧运行、脱敏正文和接收成员。"
            )
            review_form.get_by_role("button", name="保存共享决定").click()
            published = page.get_by_text(
                "跨项目核对来源和时间范围 · 已发布", exact=True
            )
            expect(published).to_be_visible()
            published.click()
            page.get_by_text(
                "跨项目共享与采用", exact=True
            ).scroll_into_view_if_needed()
            page.screenshot(path=dest / "M4-sharing.png")
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert errors == []
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()


def test_published_knowledge_filter_and_version_regression(api):
    bot = next(b["id"] for b in get(api, "/bots") if b["slug"] == "knowledge-member")
    item = create(
        api,
        bot,
        {
            "kind": "knowledge",
            "knowledge_type": "decision",
            "content": "本项目采用已复核的自然日时间范围。",
            "source_refs": ["fixture:自然日"],
            "applicability": ["项目记录"],
            "limitations": ["其他项目另行验证"],
        },
    )
    query = {"project_id": "atlas", "bot_id": bot, "query": "自然日"}
    assert post(api, "/knowledge/retrieve", query, 200) == []
    ev = post(
        api,
        "/assets/evidence",
        {
            "project_id": "atlas",
            "kind": "authoritative_source",
            "summary": "Owner 已核对样例记录",
            "source_ref": "fixture:项目决定",
            "observed_at": datetime.now(UTC).isoformat(),
        },
    )
    review(api, item, "validate", evidence_ids=[ev["id"]])
    for stage in ("propose", "approve", "publish"):
        review(api, item, stage)
    assert (
        post(api, "/knowledge/retrieve", query, 200)[0]["version_id"]
        == item["version_id"]
    )
    assert (
        post(api, "/knowledge/retrieve", dict(query, project_id="field-notes"), 200)
        == []
    )
    isolated_bot = next(
        b["id"] for b in get(api, "/bots") if b["slug"] == "evidence-reviewer"
    )
    post(
        api,
        "/knowledge/retrieve",
        dict(query, bot_id=isolated_bot, project_id="field-notes"),
        403,
    )

    one = create(api, bot, skill_body())
    for stage in ("test", "review", "release"):
        review(api, one, stage)
    # V2 drops a previously supported input column even though its own new tests pass.
    changed = skill_body()
    changed["input_schema"]["properties"] = {"x": {"type": "integer"}}
    changed["input_schema"]["required"] = ["x"]
    changed["projection"]["value"] = "x"
    changed["tests"][0]["input"] = {"x": 2}
    two = create(api, bot, changed, asset_id=one["asset_id"], expected_version=1)
    assert review(api, two, "test")["stage"] == "drafted"
    history = get(api, f"/assets/versions/{two['version_id']}/history")
    assert history["reviews"][-1]["detail"]["baseline_version_id"] == one["version_id"]


def two_project_artifacts(api):
    from apps.api import worker

    bots = {bot["slug"]: bot["id"] for bot in get(api, "/bots")}
    proofs, docs = {}, {}
    for project, slug, content in (
        ("documents", "personal-assistant", "只读样例，含未审批的内部资料。第二句。"),
        ("atlas", "document-editor", "目标项目样例，引用已固定的交接版本。第二句。"),
    ):
        doc = post(
            api,
            "/documents",
            {"project_id": project, "title": "验收源文档", "body": content},
        )
        bot = bots[slug]
        grant = next(
            item
            for item in get(api, f"/bots/{bot}/capability-bindings")
            if item["project_id"] == project
            and item["capability_id"] == "document.excerpt"
        )
        rule = post(
            api,
            "/automations",
            {
                "title": "共享验证样例",
                "project_id": project,
                "bot_id": bot,
                "trigger_type": "manual",
                "capability": {
                    "binding_id": grant["id"],
                    "input": {"source_id": doc["id"]},
                },
            },
        )
        post(api, f"/automations/{rule['id']}/enabled", {"enabled": True}, 200)
        run = post(api, f"/automations/{rule['id']}/run", {})
        assert worker.claim_one() and worker.finish_one()
        proof = get(api, f"/sharing/validation-artifacts?project_id={project}")[0]
        assert proof["task_id"] == run["task_id"]
        proofs[project], docs[project] = proof, doc
    return proofs, docs["documents"]


def test_cross_project_share_requires_two_runs_and_current_membership(api):
    members = {b["slug"]: b["id"] for b in get(api, "/bots")}
    pa, reporter, outsider = (
        members[s]
        for s in ("personal-assistant", "document-editor", "knowledge-member")
    )
    source, target = "documents", "atlas"
    proofs, doc = two_project_artifacts(api)
    content = card_body()
    content["source_refs"] = ["private-only-source"]
    v = post(
        api,
        "/assets/versions",
        {
            "project_id": source,
            "author_bot_id": pa,
            "title": "仅供维护人员核对的原始经验",
            "summary": "私有项目工作内容",
            "body": content,
        },
    )
    ev = post(
        api,
        "/assets/evidence",
        {
            "project_id": source,
            "kind": "case",
            "source_ref": "owner-only-citation",
            "summary": "只在源项目可见",
            "observed_at": datetime.now(UTC).isoformat(),
        },
    )
    review(api, v, "validate", evidence_ids=[ev["id"]])
    for operation in ("propose", "approve", "publish"):
        review(api, v, operation)
    producer = {"project_id": source, "bot_id": pa}
    consumer = {"project_id": target, "bot_id": reporter}
    group = post(
        api,
        "/sharing/audiences",
        {"name": "数据核对组", "kind": "team", "members": [producer, consumer]},
    )
    for kind in ("domain", "organization"):
        assert (
            post(
                api,
                "/sharing/audiences",
                {"name": "授权资料", "kind": kind, "members": [producer, consumer]},
            )["kind"]
            == kind
        )
    spec = {
        "audience_id": group["id"],
        "target_project": target,
        "steward_bot_id": reporter,
        "snapshot": {
            "title": "验证数据摘要的来源和窗口",
            "summary": "比较前先核对原始窗口。",
            "applicability": ["已确认的汇总记录"],
            "limitations": ["只读"],
            "steps": ["核对采集窗口", "确认字段含义"],
        },
        "source_artifact_id": proofs[source]["id"],
        "target_artifact_id": proofs[target]["id"],
        "source_excerpt": "只读样例",
        "target_excerpt": "目标项目样例",
        "source_result": "文档摘录遵循原始记录的边界。",
        "target_result": "摘录保留了交接资料的引用。",
        "reason": "共享可复用方法",
    }
    path = f"/assets/versions/{v['version_id']}/sharing"
    post(api, path, dict(spec, target_artifact_id=proofs[source]["id"]), 422)
    post(api, path, dict(spec, source_excerpt="此文本从未出现在运行产物中"), 422)
    req = post(api, path, spec)
    query = {"project_id": target, "bot_id": reporter, "query": "比较前先核对"}
    assert post(api, "/knowledge/retrieve", query, 200) == []
    approved = post(
        api,
        f"/sharing/requests/{req['id']}/decision",
        {"decision": "approve", "reason": "已比对两项运行记录和脱敏范围。"},
        200,
    )
    pub = approved["public_version_id"]
    hit = post(api, "/knowledge/retrieve", query, 200)[0]
    assert hit["version_id"] == pub and hit["project_id"] == target
    assert not any(
        private in json.dumps(hit, ensure_ascii=False)
        for private in [
            "private-only-source",
            "owner-only-citation",
            v["version_id"],
            doc["id"],
            "仅供维护人员",
        ]
    )
    assert post(api, "/knowledge/retrieve", dict(query, bot_id=outsider), 200) == []
    post(
        api,
        f"/assets/versions/{pub}/adoptions",
        {"bot_id": outsider, "reason": "成员不符"},
        403,
    )
    adoption = post(
        api,
        f"/assets/versions/{pub}/adoptions",
        {"bot_id": reporter, "reason": "项目窗口核对"},
    )
    post(
        api,
        f"/assets/adoption-requests/{adoption['id']}/decide",
        {"decision": "approve", "reason": "采用脱敏版本"},
        200,
    )
    with db.transaction() as c:
        assert assets.pins(c, reporter, target)["knowledge_refs"] == [pub]
    # A sanitized executable version has its own target ID and independent evaluation gate.
    source_skill = post(
        api,
        "/assets/versions",
        {
            "project_id": source,
            "author_bot_id": pa,
            "title": "本项目方法的字段投影工具",
            "summary": "在样例上投影字段。",
            "body": skill_body(),
        },
    )
    for step in ("test", "review", "release"):
        review(api, source_skill, step)
    shared_skill = post(
        api,
        f"/assets/versions/{source_skill['version_id']}/sharing",
        dict(
            spec,
            snapshot=dict(
                spec["snapshot"], skill=skill_body(), title="跨项目字段投影的脱敏方法"
            ),
        ),
    )
    prepared = shared_skill["public_version_id"]
    prepared_row = next(
        x
        for x in get(api, f"/assets/versions?project_id={target}")
        if x["version_id"] == prepared
    )
    case = {
        "asset_id": prepared_row["asset_id"],
        "bot_id": reporter,
        "project_id": target,
        "suite": "skill_regression",
        "name": "独立回归输入",
        "input": {"n": 55},
        "expected": {"output": {"value": 55}},
        "source_ref": "Owner 独立样例",
    }
    post(api, "/evaluation/cases", case)
    approve_skill = f"/sharing/requests/{shared_skill['id']}/decision"
    decision = {"decision": "approve", "reason": "检查脱敏清单与独立回归"}
    post(api, approve_skill, decision, 409)
    post(
        api,
        "/evaluation/runs",
        {
            "bot_id": reporter,
            "project_id": target,
            "suite": "skill_regression",
            "skill_version_id": prepared,
        },
    )
    assert post(api, approve_skill, decision, 200)["public_version_id"] == prepared

    change = api.put(
        f"/api/v1/sharing/audiences/{group['id']}/members",
        headers={"Idempotency-Key": uuid4().hex},
        json={
            "expected_revision": 1,
            "members": [producer],
            "reason": "撤销消费者范围",
        },
    )
    assert change.status_code == 200
    assert post(api, "/knowledge/retrieve", query, 200) == []
    with db.transaction() as c:
        assert assets.pins(c, reporter, target)["knowledge_refs"] == []
    active = get(api, f"/assets/adoptions?project_id={target}")[0]
    post(
        api,
        f"/assets/adoptions/{active['id']}/use",
        {"task_id": proofs[target]["task_id"]},
        403,
    )
