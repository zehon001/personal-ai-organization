"""Capture the real browser workflow against an isolated, temporary PostgreSQL schema.

From project root, build apps/web and run python -m apps.api.tests.capture_growth.
"""

import os
import socket
import threading
import time
from pathlib import Path
from uuid import uuid4

import psycopg
import uvicorn
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import expect, sync_playwright
from psycopg import sql

from apps.api import db
from apps.api.main import app
from apps.api.tests.test_transport import process


def capture(base):
    dest = Path("reports/screenshots")
    dest.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(
            viewport={"width": 1440, "height": 980},
            device_scale_factor=1,
            reduced_motion="reduce",
        )
        page.add_init_script("localStorage.setItem('org-mode','local')")
        page.goto(base + "/#/growth")
        page.get_by_role("button", name="独立样本", exact=True).click()
        page.get_by_label("样本名称").fill("跨项目知识缺口")
        page.get_by_label("客户问题").fill("隔离验收样本：尚未登记的版本如何处理？")
        page.get_by_label("标注来源").fill("合成验收 · Owner 独立标注")
        page.get_by_role("button", name="保存样本", exact=True).click()
        expect(page.get_by_text("独立标注样本已保存")).to_be_visible()
        page.get_by_role("button", name="评估记录", exact=True).click()
        page.get_by_role("button", name="运行套件", exact=True).click()
        expect(page.get_by_text("评估结果和反思候选已保存")).to_be_visible()
        page.get_by_role("button", name="1/1 通过", exact=False).click()
        page.get_by_text("通过 · 跨项目知识缺口").click()
        page.screenshot(path=dest / "M6-evaluation.png", full_page=True)
        page.goto(base + "/#/automations")
        page.get_by_role("button", name="来源文档", exact=True).click()
        page.get_by_label("标题", exact=True).fill("迭代会议记录 · 合成验收")
        page.get_by_label("正文", exact=True).fill(
            "收集本周反馈。核对权限边界。第三句留在来源。"
        )
        page.get_by_role("button", name="保存来源", exact=True).click()
        expect(page.get_by_text("已保存文档及其来源校验和")).to_be_visible()
        page.get_by_role("button", name="创建规则", exact=True).click()
        page.get_by_label("规则名称").fill("提取会议记录前两句")
        page.get_by_label("固定文档").select_option(label="迭代会议记录 · 合成验收")
        page.get_by_role("button", name="建立规则", exact=True).click()
        page.get_by_role("button", name="启用", exact=True).click()
        page.get_by_role("button", name="触发一次", exact=True).click()
        expect(page.get_by_role("link", name="查看任务")).to_be_visible()
        page.screenshot(path=dest / "M7-automation.png", full_page=True)
        page.get_by_role("link", name="查看任务").click()
        deadline = time.monotonic() + 10
        while not page.get_by_text("task.completed", exact=True).count():
            assert time.monotonic() < deadline, "Worker 未交付"
            page.wait_for_timeout(200)
            page.reload()
        for url in ("/#/growth", "/#/automations"):
            page.set_viewport_size({"width": 375, "height": 812})
            page.goto(base + url)
            page.wait_for_selector("main .panel")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        browser.close()


def main():
    schema = "growth_ui_" + uuid4().hex
    with psycopg.connect(db.dsn(), autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    os.environ["PGOPTIONS"] = "-c search_path=" + schema
    app.mount("/", StaticFiles(directory="apps/web/dist", html=True))
    try:
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            port = listener.getsockname()[1]
            server = uvicorn.Server(
                uvicorn.Config(app, log_level="error", proxy_headers=False)
            )
            thread = threading.Thread(
                target=server.run, kwargs={"sockets": [listener]}, daemon=True
            )
            thread.start()
            try:
                with process(["apps.api.worker"]):
                    capture(f"http://127.0.0.1:{port}")
            finally:
                server.should_exit = True
                thread.join(timeout=5)
    finally:
        with psycopg.connect(db.dsn(), autocommit=True) as admin:
            admin.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema))
            )


if __name__ == "__main__":
    main()
