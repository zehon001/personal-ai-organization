"""Verify Studio settings in Chrome with an isolated database and workspace."""

import os
import re
from pathlib import Path

import pytest

from apps.api import bot_workspaces
from tests.fixtures.browser import local_site
from tests.test_phase1_chat import registry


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
        assert saved["profile"]["organization_context"]["context_sections"] == []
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
def test_studio_workspace_move_build_and_reset(client, monkeypatch, tmp_path):
    from playwright.sync_api import expect, sync_playwright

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
        page.goto(url + "/#/" + base + "/studio?section=workspace")
        page.get_by_role("button", name="选择目录", exact=True).click()
        plan = page.get_by_role("region", name="工作区迁移")
        expect(plan.get_by_role("heading", name="迁移计划")).to_be_visible()
        plan.get_by_role("button", name="应用迁移").click()
        expect(page.get_by_text("迁移已完成，工作区已切换到新目录。")).to_be_visible()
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
        reset_button = page.get_by_role("button", name="重置工作区偏好", exact=True)
        reset_button.click()
        reset = page.get_by_role("dialog", name="重置工作区偏好")
        reset.get_by_role("button", name="取消").click()
        assert state.read_text() == "验收进度"
        reset_button.click()
        reset.get_by_role("button", name="重置工作区偏好").click()
        expect(
            page.get_by_text("工作区偏好已重置，文件与既有 Session 保留")
        ).to_be_visible()
        assert state.read_text() == "验收进度"
        assert not errors
        browser.close()
