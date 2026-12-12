"""Chrome over the built 2.0 app, real SQLite and a controlled in-process worker.

Build apps/web first, then use PAO_E2E=1 .venv/bin/python -m pytest
--confcutdir=tests/pao tests/pao/test_browser.py from the repository root.
"""

import asyncio
import os
import socket
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import parse_qs, urlsplit

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from apps.pao import adapters, main, store, worker

from .test_dispatch import Controlled, connections

pytestmark = pytest.mark.skipif(
    os.getenv("PAO_E2E") != "1", reason="Build apps/web and set PAO_E2E=1 for Chrome"
)


@contextmanager
def isolated_site(root, monkeypatch):
    assert (main.dist / "index.html").is_file(), "Build apps/web before the Chrome test"
    assert not store.initialized()
    data = root / "data"
    monkeypatch.setenv("PAO_LOCATOR", str(root / "location"))
    monkeypatch.setenv("PAO_DEFAULT_ROOT", str(data))
    monkeypatch.setenv("PAO_TEST_DATA_ROOT", str(data))
    monkeypatch.setenv("PAO_TEST_WORKSPACE_ROOT", str(data / "workspaces"))
    host = Controlled()
    monkeypatch.setattr(adapters, "discover", lambda: connections()[:1])
    monkeypatch.setattr(adapters, "run", host.run)
    monkeypatch.setattr(adapters, "verify", host.verify)
    monkeypatch.setattr(adapters, "archive", lambda _: True)

    async def controlled_worker():
        # The normal supervisor would spawn a process without these test adapters.
        while True:
            if store.initialized() and (row := worker.claim()):
                worker.execute(row)
            await asyncio.sleep(0.05)

    monkeypatch.setattr(main, "supervise", controlled_worker)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(
            uvicorn.Config(
                main.app, log_level="warning", proxy_headers=False, lifespan="on"
            )
        )
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while (
                not server.started and thread.is_alive() and time.monotonic() < deadline
            ):
                time.sleep(0.01)
            assert server.started
            yield f"http://127.0.0.1:{sock.getsockname()[1]}", host
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive() and not store.initialized()


def button(container, name):
    return container.get_by_role("button", name=name, exact=True)


def create_and_publish(page, data):
    expect(page.get_by_text("还没有 Bot", exact=True)).to_be_visible()
    button(page, "创建第一个 Bot").click()
    creation = page.get_by_role("dialog", name="创建 Bot")
    creation.get_by_label("显示名称").fill("评审搭档")
    creation.get_by_label("稳定标识").fill("review-bot")
    expect(creation.get_by_label("数据目录")).to_have_value(str(data))
    button(creation, "创建 Bot").click()
    expect(page.get_by_role("dialog", name="启用空数据目录")).to_be_visible()
    assert not data.exists()
    button(page, "启用并创建 Bot").click()
    expect(button(page, "新建会话")).to_be_disabled()
    button(page.get_by_role("main"), "编辑 Bot").click()
    editor = page.get_by_role("dialog", name="编辑 Bot", exact=True)
    expect(button(editor, "发布")).to_be_disabled()

    for tab, lead, section, heading in (
        ("角色卡", "开场", "角色定位", "【角色定位】"),
        ("行为规范", "前言", "沟通规则", "## 沟通规则"),
    ):
        button(editor, tab).click()
        fixed = editor.get_by_role("region", name=lead, exact=True)
        expect(button(fixed, "删除小节")).to_have_count(0)
        fixed.get_by_role("textbox").fill("合成" + lead)
        button(editor, "添加" + section).click()
        editor.get_by_role("textbox", name=section, exact=True).fill("合成" + section)
        button(editor, "整段").click()
        expect(editor.get_by_label("整段编辑")).to_have_value(
            f"合成{lead}\n\n{heading}\n合成{section}"
        )
        button(editor, "分节").click()
        if tab == "角色卡":
            button(editor, "保存本分区").click()
            expect(button(editor, "已保存")).to_be_visible()
    button(editor, "校验").click()
    button(page, "先保存草稿并校验").click()
    button(editor, "发布").click()
    button(page.get_by_role("dialog", name="发布 v1"), "取消").click()
    expect(editor.get_by_role("textbox", name="前言", exact=True)).to_have_value(
        "合成前言"
    )
    button(editor, "发布").click()
    button(page, "确认发布").click()
    expect(page.get_by_text("开始新对话", exact=True)).to_be_visible()
    expect(page.get_by_role("navigation", name="会话标签")).to_have_count(0)


def exercise_chat(page, host):
    box = page.get_by_role("textbox", name="消息", exact=True)
    tabs = page.get_by_role("navigation", name="会话标签")
    replies = page.get_by_role("article").get_by_text("答复 desktop", exact=True)
    box.fill("核对主线")
    button(page, "发送预览").click()
    preview = page.get_by_role("dialog", name="发送预览")
    button(preview, "待提交原文").click()
    expect(preview.locator(".st-body > div pre")).to_have_text("核对主线")
    preview.get_by_text("角色指令 · AGENTS.md", exact=True).click()
    expect(preview).to_contain_text("【角色定位】")
    expect(preview).to_contain_text("## 沟通规则")
    assert not host.sent
    button(preview, "确认发送").click()
    expect(replies).to_have_count(1)
    expect(button(tabs, "核对主线")).to_be_visible()
    box.fill("主线后续")
    box.press("Enter")
    expect(replies).to_have_count(2)

    box.fill("留在主线的草稿")
    first = page.get_by_role("article").filter(has_text="核对主线")
    button(first, "开启讨论串").click()
    expect(page.get_by_text("开始独立讨论", exact=True)).to_be_visible()
    expect(box).to_have_value("")
    box.fill("讨论串独有问题")
    button(page, "发送").click()
    expect(replies).to_have_count(1)
    first_request, continued, thread = host.sent
    assert continued["native"] == "session-" + first_request["key"]
    assert first_request["prompt"] == "核对主线"
    assert "合成开场" in first_request["instructions"]["text"]
    assert not thread["native"] and "核对主线" in thread["prompt"]
    assert (
        "主线后续" not in thread["prompt"] and "留在主线的草稿" not in thread["prompt"]
    )
    assert thread["prompt"].endswith("讨论串独有问题")
    box.fill("留在讨论串的草稿")
    button(page, "返回根消息").click()
    expect(box).to_have_value("留在主线的草稿")
    expect(replies).to_have_count(2)
    expect(page.get_by_text("讨论串独有问题", exact=True)).to_have_count(0)

    # The thread return anchor belongs only to the mainline. Closing the tab
    # must never send it to the blank composer or delete history.
    button(tabs, "关闭 核对主线").click()
    expect(tabs).to_have_count(0)
    expect(box).to_have_value("")
    button(page, "更多").click()
    button(page, "最近会话").click()
    expect(page.get_by_text("已关闭", exact=False)).to_be_visible()
    page.get_by_label("搜索标题或消息").fill("讨论串独有问题")
    button(page, "讨论串 · 讨论串独有问题").click()
    expect(box).to_have_value("留在讨论串的草稿")
    page.reload()
    expect(box).to_have_value("留在讨论串的草稿")
    button(page, "返回根消息").click()
    expect(box).to_have_value("留在主线的草稿")
    assert len(host.sent) == 3

    button(tabs, "核对主线").click(button="right")
    button(page, "重命名").click()
    page.get_by_label("会话标题").fill("改名后的主线")
    button(page, "保存").click()
    button(tabs, "改名后的主线").click(button="right")
    button(page, "永久删除").click()
    button(page, "继续确认").click()
    button(page.get_by_role("dialog", name="确认永久删除"), "永久删除").click()
    expect(tabs).to_have_count(0)
    expect(page.get_by_text("开始新对话", exact=True)).to_be_visible()
    button(page, "删除 Bot").click()
    button(page, "继续确认").click()
    button(page.get_by_role("dialog", name="确认永久删除"), "永久删除").click()
    expect(page.get_by_text("还没有 Bot", exact=True)).to_be_visible()


@pytest.fixture
def chrome(tmp_path, monkeypatch):
    problems = []

    def observe_request(request):
        parts = urlsplit(request.url)
        query = parse_qs(parts.query)
        if (
            parts.path == "/api/timeline"
            and "anchor" in query
            and "conversation_id" not in query
        ):
            problems.append("A conversation anchor leaked into the empty composer")

    def observe_response(response):
        if response.status >= 400 and urlsplit(response.url).path.startswith("/api/"):
            problems.append(f"{response.status} {response.url}")

    with TemporaryDirectory(dir=tmp_path.resolve()) as sandbox:
        root = Path(sandbox)
        with isolated_site(root, monkeypatch) as (url, host), sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome")
            try:
                page = browser.new_page(
                    locale="zh-CN", viewport={"width": 1440, "height": 960}
                )
                page.set_default_timeout(8000)
                page.route(
                    "**/*",
                    lambda route: (
                        route.continue_()
                        if route.request.url.startswith(url + "/")
                        else route.abort()
                    ),
                )
                page.on("pageerror", lambda e: problems.append(str(e)))
                page.on("request", observe_request)
                page.on("response", observe_response)
                page.goto(url)
                yield page, root, host
                assert not problems
            finally:
                browser.close()


def test_chat_workstation(chrome):
    page, root, host = chrome
    create_and_publish(page, root / "data")
    exercise_chat(page, host)
    page.reload()
    expect(page.get_by_text("还没有 Bot", exact=True)).to_be_visible()


def test_composer_menus_and_effort_order(chrome, monkeypatch):
    page, root, host = chrome
    agents = connections()
    agents[1]["available"] = False
    agents[0]["models"] = [
        {"id": "example", "efforts": ["low", "off", "high", "max"]},
        {"id": "alternate", "efforts": ["medium", "high"]},
    ]
    monkeypatch.setattr(adapters, "discover", lambda: agents)
    page.reload()
    create_and_publish(page, root / "data")
    box = page.get_by_role("textbox", name="消息", exact=True)
    box.fill("保留输入")
    editor = box.bounding_box()
    assert editor
    exposed_text = {"x": editor["width"] - 18, "y": editor["height"] / 2}
    model = page.locator(".tools .model")
    for trigger, name in (
        (button(page, "添加内容"), "tools"),
        (page.locator(".tools .select-agent"), "agent"),
        (button(page, "权限"), "permission"),
        (model, "model"),
    ):
        trigger.click()
        menu = page.locator(".pick." + name)
        expect(menu).to_be_visible()
        if name == "agent":
            expect(menu).not_to_contain_text(agents[0]["identity"])
            expect(menu).not_to_contain_text(agents[1]["detail"])
        if name == "model":
            # Hover waits for the opening transition to settle before measuring.
            menu.hover()
            panel = menu.bounding_box()
            anchor = trigger.bounding_box()
            assert panel and anchor
            assert panel["width"] == pytest.approx(255, abs=6)
            assert panel["height"] == pytest.approx(97, abs=5)
            gap = anchor["y"] - (panel["y"] + panel["height"])
            assert gap == pytest.approx(8, abs=2)
            assert panel["x"] + panel["width"] == pytest.approx(
                anchor["x"] + anchor["width"], abs=2
            )
        box.click(position=exposed_text)
        expect(menu).to_be_hidden()
        expect(box).to_be_focused()

    model.click()
    slider = page.get_by_role("slider", name="思考强度")
    expect(slider).to_have_value("1")
    expect(model).to_contain_text("低")
    slider.press("Home")
    expect(slider).to_have_value("0")
    expect(model).to_contain_text("关闭")
    picker = page.locator(".pick.model")
    button(picker, "选择模型").click()
    expect(picker.get_by_text("alternate", exact=True)).to_be_visible()
    box.click(position=exposed_text)
    expect(picker).to_be_hidden()
    expect(box).to_be_focused()
    model.click()
    expect(slider).to_have_attribute("aria-valuetext", "关闭")
    button(picker, "恢复默认思考强度").click()
    expect(slider).to_have_attribute("aria-valuetext", "低")
    button(picker, "选择模型").click()
    picker.get_by_text("alternate", exact=True).click()
    expect(model).to_contain_text("alternate")
    expect(model).to_contain_text("中")
    expect(box).to_have_value("保留输入")
    assert not host.sent


def test_group_dropdown_keyboard_and_pointer(chrome):
    page, _, host = chrome
    page.get_by_role("button", name="设置").click()
    settings = page.get_by_role("dialog", name="设置", exact=True)
    button(settings, "Bot 分组").click()
    button(settings, "新增分组").click()
    settings.get_by_label("分组 1 名称").fill("设计")
    button(settings, "保存设置").click()
    button(page, "启用并保存设置").click()
    expect(settings).to_be_hidden()

    button(page, "创建第一个 Bot").click()
    creation = page.get_by_role("dialog", name="创建 Bot")
    group = creation.get_by_role("combobox", name="Bot 分组", exact=True)
    menu = page.get_by_role("listbox")
    expect(group).to_have_text("未分组")
    group.click()
    expect(menu.get_by_role("option", selected=True)).to_have_text("未分组")
    box = group.bounding_box()
    arrow = group.locator("svg").bounding_box()
    assert box and arrow
    assert 10 <= box["x"] + box["width"] - arrow["x"] - arrow["width"] <= 18
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(menu).to_be_hidden()
    expect(group).to_have_text("设计")

    group.click()
    page.keyboard.press("ArrowUp")
    page.keyboard.press("Escape")
    expect(menu).to_be_hidden()
    expect(group).to_be_focused()
    expect(group).to_have_text("设计")
    group.click()
    menu.get_by_role("option", name="未分组", exact=True).click()
    expect(menu).to_be_hidden()
    expect(group).to_have_attribute("aria-expanded", "false")
    expect(group).to_have_text("未分组")
    assert not host.sent


def test_model_dropdown_in_short_viewport(chrome, monkeypatch):
    page, _, host = chrome
    agents = connections()[:1]
    agents[0]["models"] = [
        {"id": f"model-{i}", "efforts": ["low", "high"]} for i in range(24)
    ]
    monkeypatch.setattr(adapters, "discover", lambda: agents)
    page.set_viewport_size({"width": 812, "height": 375})
    page.reload()
    button(page, "我的 Bot").click()
    page.get_by_role("button", name="设置").click()
    settings = page.get_by_role("dialog", name="设置", exact=True)
    button(settings, "默认 Agent").click()
    button(settings, agents[0]["name"]).click()
    model = settings.get_by_role("combobox", name="模型", exact=True)
    model.click()
    menu = page.get_by_role("listbox")
    expect(menu).to_be_in_viewport(ratio=1)
    page.keyboard.press("End")
    expect(menu.get_by_role("option").last).to_be_in_viewport()
    page.keyboard.press("Enter")
    expect(model).to_have_text("model-23")
    effort = settings.get_by_role("combobox", name="思考强度")
    effort.click()
    page.keyboard.press("Tab")
    expect(menu).to_be_hidden()
    assert not host.sent


def test_mobile_skill_binding_survives_discarded_profile(chrome):
    page, root, host = chrome
    source = root / "review"
    (source / "references").mkdir(parents=True)
    (source / "SKILL.md").write_text(
        "---\nname: review\ndescription: 审校\n---\n请仔细审阅。"
    )
    (source / "references/style.md").write_text("使用简洁的表达。")
    data = root / "data"
    page.set_viewport_size({"width": 375, "height": 812})
    create_and_publish(page, data)
    button(page, "更多").click()
    button(page, "编辑 Bot").click()
    editor = page.get_by_role("dialog", name="编辑 Bot", exact=True)
    editor.get_by_label("专业方向").fill("尚未保存的修改")
    button(editor, "能力").click()
    button(editor, "添加技能").click()
    button(page, "前往设置中的技能库").click()
    settings = page.get_by_role("dialog", name="设置", exact=True)
    button(settings, "本地导入").click()
    page.get_by_label("本地技能目录").fill(str(source))
    button(page, "检查目录").click()
    button(page, "确认入库").click()
    expect(settings.get_by_text("review", exact=True)).to_be_visible()
    button(settings, "取消并返回技能选择").click()
    picker = page.get_by_role("dialog", name="添加技能", exact=True)
    picker.get_by_role("checkbox").check()
    button(picker, "添加所选技能 · 1").click()
    expect(button(editor, "移除")).to_be_visible()
    expect(editor.get_by_label("专业方向")).to_have_value("尚未保存的修改")
    button(editor, "关闭编辑 Bot").click()
    button(page, "放弃未保存内容").click()
    page.reload()
    button(page, "展开").click()
    expect(page.get_by_text("review", exact=True)).to_be_visible()
    expect(page.locator(".compose-wrap")).not_to_contain_text("项绑定")
    expect(page.locator(".compose-wrap")).not_to_contain_text("review")
    button(page, "编辑 Bot").click()
    expect(editor.get_by_label("专业方向")).to_have_value("")
    assert editor.evaluate("el => el.scrollWidth <= el.clientWidth")
    target = data / "workspaces/review-bot/.agents/skills/review"
    assert (target / "SKILL.md").read_bytes() == (source / "SKILL.md").read_bytes()
    assert (target / "references/style.md").read_text() == "使用简洁的表达。"
    assert not host.sent
