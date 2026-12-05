"""Verify Studio settings in Chrome with an isolated database and workspace."""

import os
import re
from pathlib import Path

import pytest

from apps.api import bot_workspaces, dsh_agent
from tests.test_bot_profiles import command
from tests.test_phase1_chat import registry
from tests.fixtures.browser import local_site


@pytest.mark.skipif(
    not os.environ.get("PAO_UI_SMOKE"), reason="Build apps/web and set PAO_UI_SMOKE"
)
def test_studio_required_context_browser(client, desktop_dsh, tmp_path):
    from playwright.sync_api import expect, sync_playwright

    bot_id = registry(client)["personal-assistant"]["id"]
    base = f"bots/{bot_id}"
    dest = Path(
        os.environ.get(
            "PAO_STUDIO_SCREENSHOTS",
            Path(__file__).resolve().parents[1] / "test-results/screenshots/studio",
        )
    )
    dest.mkdir(parents=True, exist_ok=True)
    with local_site() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(
            locale="zh-CN", viewport={"width": 1440, "height": 1080}
        )
        page.goto(url + "/#/" + base + "/studio?section=context")
        required = page.get_by_text("生效角色卡和行为规范是必需上下文", exact=False)
        expect(required).to_be_visible()
        optional = page.get_by_role("group", name="可选上下文")
        expect(optional.get_by_role("checkbox")).to_have_count(6)
        expect(
            optional.get_by_role(
                "checkbox", name=re.compile("角色卡|行为规范|当前消息")
            )
        ).to_have_count(0)
        recent = optional.get_by_role("checkbox", name="最近消息")
        project = optional.get_by_role("checkbox", name="项目上下文")
        expect(recent).to_be_checked()
        recent.press("Space")
        project.check()
        save = page.get_by_role("button", name="保存本分区")
        save.click()
        expect(page.get_by_text("已保存本分区", exact=True)).to_be_visible()
        page.reload()
        expect(project).to_be_checked()
        expect(recent).not_to_be_checked()
        project.uncheck()
        save.click()
        expect(page.get_by_text("已保存本分区", exact=True)).to_be_visible()
        saved = client.get("/api/v1/" + base + "/profile/draft").json()
        assert saved["profile"]["context"]["context_sections"] == []
        page.get_by_role("button", name="校验", exact=True).click()
        expect(page.locator(".studio-feedback")).to_have_text("校验通过")
        required.scroll_into_view_if_needed()
        page.screenshot(
            path=dest / "studio-required-context.png", animations="disabled"
        )
        page.set_viewport_size({"width": 390, "height": 844})
        expect(optional).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        browser.close()


@pytest.mark.skipif(
    not os.environ.get("PAO_UI_SMOKE"), reason="Build apps/web and set PAO_UI_SMOKE"
)
def test_studio_model_and_workspace_browser(client, monkeypatch, tmp_path):
    from playwright.sync_api import expect, sync_playwright

    live = os.environ.get("PAO_STUDIO_LIVE_DSH") == "1"
    if live:
        status = dsh_agent.status(None)
    else:
        model = dsh_agent.ModelOption(
            provider="test-desktop",
            model="test-model",
            label="测试模型",
            efforts=["low", "high"],
        )
        status = dsh_agent.Status(
            enabled=True,
            connected=True,
            effective_selection=model,
            models=[model],
            permissions=["read-only"],
        )
        monkeypatch.setattr(dsh_agent, "status", lambda _: status)
    assert status.connected and status.effective_selection
    chosen = next(model for model in reversed(status.models) if "low" in model.efforts)

    bot = registry(client)["document-editor"]
    bot_id = bot["id"]
    base = f"bots/{bot_id}"
    chosen_parent = tmp_path / "workspace-parent"
    chosen_parent.mkdir()
    monkeypatch.setattr(
        bot_workspaces,
        "choose_directory",
        lambda: bot_workspaces.DirectoryChoice(directory=str(chosen_parent)),
    )
    dest = Path(
        os.environ.get(
            "PAO_STUDIO_SCREENSHOTS",
            Path(__file__).resolve().parents[1] / "test-results/screenshots/studio",
        )
    )
    dest.mkdir(parents=True, exist_ok=True)
    with local_site() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
            viewport={"width": 1440, "height": 1020},
        )
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url + "/#/" + base + "/studio?section=model")
        expect(page.get_by_text("DSHAgent 已连接", exact=True)).to_be_visible()
        nav = page.get_by_role("navigation", name="Bot 配置分区")
        assert nav.get_by_role("button").all_text_contents()[:5] == [
            "模型",
            "工作区",
            "Agent 会话",
            "运行绑定",
            "运行时",
        ]
        expect(page.get_by_label("推理超时（秒）")).to_have_count(0)
        model_control = page.get_by_role("combobox", name="大模型", exact=True)
        model_control.press("Enter")
        models = page.get_by_role("listbox", name="大模型")
        for model in status.models:
            expect(
                models.get_by_role(
                    "option", name=re.compile("^" + re.escape(model.label))
                )
            ).to_be_visible()
        models.get_by_role(
            "option", name=re.compile("^" + re.escape(chosen.label))
        ).click()
        effort = page.get_by_role("combobox", name="思考强度")
        effort.click()
        page.screenshot(path=dest / "studio-dsh-reasoning.png", animations="disabled")
        page.get_by_role("option", name="低", exact=True).click()
        permission = page.get_by_role("combobox", name="权限", exact=True)
        expect(permission).to_have_text("只读")
        permission.click()
        page.screenshot(path=dest / "studio-dsh-permissions.png", animations="disabled")
        page.get_by_role("option", name=re.compile("^只读")).click()
        page.get_by_role("button", name="保存本分区").click()
        expect(page.get_by_text("已保存本分区", exact=True)).to_be_visible()
        saved = client.get("/api/v1/" + base + "/profile/draft").json()
        assert saved["profile"]["model"]["reasoning_effort"] == "low"
        assert saved["profile"]["model"]["dsh_permission"] == "read-only"

        nav.get_by_role("button", name="工作区", exact=True).click()
        page.get_by_role("button", name="选择目录", exact=True).click()
        expect(page.get_by_text("迁移计划已生成")).to_be_visible()
        page.get_by_role("button", name=re.compile("^应用迁移")).click()
        expect(page.get_by_text("迁移已核验")).to_be_visible()
        title = page.get_by_role("textbox", name="会话标题")
        title.fill("本机工作区验收")
        title.press("Enter")
        expect(page.get_by_text("会话标题已保存")).to_be_visible()
        reuse = page.get_by_role("switch", name="复用会话")
        reuse.click()
        expect(reuse).not_to_be_checked()
        archive = page.get_by_role("switch", name="执行完毕归档会话")
        archive.click()
        expect(archive).to_be_checked()
        page.get_by_role("button", name="构建工作区").click()
        expect(page.get_by_text("工作区已构建")).to_be_visible()
        expect(page.get_by_text("生效根目录", exact=True)).to_be_visible()
        page.screenshot(path=dest / "studio-workspace.png", animations="disabled")

        workspace_endpoint = "/api/v1/" + base + "/workspace"
        active = Path(client.get(workspace_endpoint).json()["active_directory"])
        assert active.parent == chosen_parent
        state = active / "STATE.md"
        state.write_text("验收进度", encoding="utf-8")
        state.chmod(0o600)
        page.get_by_role("button", name="重置工作区", exact=True).click()
        reset = page.get_by_role("dialog", name="重置工作区")
        expect(reset).to_be_visible()
        reset.get_by_role("button", name="取消").click()
        assert state.read_text(encoding="utf-8") == "验收进度"
        page.get_by_role("button", name="重置工作区", exact=True).click()
        reset.get_by_role("button", name="重置工作区").click()
        expect(page.get_by_text("工作区已重置")).to_be_visible()
        assert state.read_text(encoding="utf-8") == "验收进度"

        page.set_viewport_size({"width": 390, "height": 844})
        page.reload()
        # The URL selects the starting sectional view. Navigate again to check persisted settings.
        nav.get_by_role("button", name="工作区", exact=True).click()
        expect(reuse).not_to_be_checked()
        expect(archive).to_be_checked()
        expect(title).to_have_value("本机工作区验收")
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        page.screenshot(
            path=dest / "studio-workspace-mobile.png", animations="disabled"
        )
        assert not errors
        browser.close()

    if live:
        published = command(
            client,
            base + "/profile/publish",
            {
                "expected_revision": saved["revision"],
                "change_reason": "工作区浏览器验收",
            },
        )
        assert published.status_code == 200, published.text
        created = command(
            client,
            "conversations",
            {
                "bot_id": bot_id,
                "project_id": "atlas",
                "title": "验证模型与工作区绑定",
            },
        )
        assert created.status_code == 201, created.text
        chat = created.json()
        session = {
            "sessionId": chat["dsh_session_id"],
            "workspaceId": chat["dsh_workspace_id"],
        }
        try:
            projection = dsh_agent.call("session/projections", session)["values"]
            assert chat["dsh_model_id"] == chosen.model
            assert projection["permissions"]["currentValue"] == "read-only"
            assert Path(projection["workingDirectory"]).parts[-4:-1] == (
                "sessions",
                "chat",
                chat["id"],
            )
            assert projection.get("title") == "本机工作区验收"
        finally:
            assert dsh_agent.call("session/archive", session)["archived"]
