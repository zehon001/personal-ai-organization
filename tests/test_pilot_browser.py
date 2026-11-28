"""Exercise the console against a temporary PostgreSQL schema and a same-origin test server."""

import json
import os
import socket
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from threading import Thread
from zoneinfo import ZoneInfo

import pytest

from apps.api import db
from apps.extensions.pilot import import_report
from tests.test_pilot_changes import example

pytestmark = pytest.mark.skipif(
    not os.environ.get("PAO_UI_SMOKE"),
    reason="Set PAO_UI_SMOKE=1 and build apps/web first",
)


@contextmanager
def local_site():
    import uvicorn
    from starlette.staticfiles import StaticFiles

    from apps.api.main import app

    static = StaticFiles(
        directory=Path(__file__).resolve().parents[1] / "apps/web/dist", html=True
    )

    async def site(scope, receive, send):
        # The client fixture has already migrated the test schema.
        target = app if scope.get("path", "").startswith("/api/") else static
        await target(scope, receive, send)

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(
            uvicorn.Config(site, log_level="warning", lifespan="off")
        )
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 5
            while (
                not server.started and thread.is_alive() and time.monotonic() < deadline
            ):
                time.sleep(0.01)
            assert server.started
            yield "http://127.0.0.1:" + str(sock.getsockname()[1])
        finally:
            server.should_exit = True
            thread.join(timeout=8)
            assert not thread.is_alive()


def test_pilot_browser(client, tmp_path):
    from playwright.sync_api import expect, sync_playwright

    # App, source platform and precise second-level bounds all affect the result set.
    with db.transaction() as conn:
        assert (
            conn.execute("SELECT current_schema() AS s")
            .fetchone()["s"]
            .startswith("pao_pilot_")
        )
        for index, changes in enumerate(
            [
                {
                    "app_label": "合成验收应用",
                    "period": "2026-01-01 01:00:00 ~ 2026-01-01 01:59:59",
                },
                {"appname": "other", "app_label": "其他合成应用"},
                {"platform": "ios", "app_label": "合成 iOS 应用"},
            ]
        ):
            path = tmp_path / f"report-{index}.json"
            path.write_text(json.dumps({**example(), **changes}))
            assert import_report(conn, path, "archive")

    dest = Path(os.environ.get("PAO_SCREENSHOTS", tmp_path))
    dest.mkdir(parents=True, exist_ok=True)
    now = datetime.now(ZoneInfo("Asia/Shanghai"))
    with local_site() as base, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
            viewport={"width": 1440, "height": 960},
        )
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.goto(base + "/#/settings")
        page.get_by_role("button", name="本地服务", exact=False).click()
        page.get_by_role("link", name="知识进化", exact=True).click()
        page.get_by_role("button", name="Dolphin 报表与调查").click()
        expect(page.locator(".report-row")).to_have_count(3)
        page.get_by_role("combobox", name="平台").select_option("android")
        expect(page.locator(".report-row")).to_have_count(2)
        page.get_by_label("应用代码").fill("fixture")
        expect(page.locator(".report-row")).to_have_count(1)
        page.get_by_label("窗口起点").fill("2026-01-01T01:00:00")
        page.get_by_label("窗口终点").fill("2026-01-01T01:59:58")
        expect(page.get_by_text("此范围暂无报表")).to_be_visible()
        page.get_by_label("窗口终点").fill("2026-01-01T01:59:59")
        expect(
            page.get_by_role("heading", name="合成验收应用 · android")
        ).to_be_visible()
        page.get_by_label("待查问题").fill("核对合成样本的音频中断观察记录")
        page.get_by_role("button", name="核对证据").click()
        expect(page.get_by_text("待补充证据", exact=True)).to_be_visible()
        page.get_by_text("补充同范围日志证据", exact=True).click()
        page.get_by_role("textbox", name="脱敏日志节选", exact=False).fill(
            "2026-01-01 01:59:59.000 main I DolphinAudio : [TraceID:fixture] handle rtc device kicked\n"
            "synthetic unrecognized line"
        )
        page.get_by_role("button", name="提取时间线").click()
        expect(page.get_by_text("音频被抢占", exact=False)).to_be_visible()
        expect(page.get_by_text("1 行未纳入")).to_be_visible()
        page.get_by_label("调查处理决定").select_option("monitor")
        page.get_by_label("调查决定依据").fill("合成样本仅支持继续观察。")
        page.get_by_role("button", name="记录调查决定").click()
        expect(page.get_by_text("合成样本仅支持继续观察。", exact=True)).to_be_visible()
        assert (
            client.get("/api/v1/approvals/summary?project_id=dolphin").json()["pending"]
            == 0
        )
        page.reload()
        expect(page.get_by_text("合成样本仅支持继续观察。", exact=True)).to_be_visible()
        expect(page.get_by_text("音频被抢占", exact=False)).to_be_visible()
        page.evaluate("window.scrollTo(0,0)")
        page.screenshot(path=dest / "M3-pilot.png", full_page=True)
        page.get_by_role("link", name="提出开发沙盒变更").click()

        for label, value in {
            "变更摘要": "为合成调查补充复核标签",
            "变更理由与收益": "让 Owner 跟踪已核对的音频事件。",
            "目标标签值": "已核对合成样本",
            "验证计划": "读取本地调查标签并比较目标值。",
            "回滚计划": "恢复执行前的调查标签。",
            "最早执行时间": (now - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M"),
            "批准有效至": (now + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"),
        }.items():
            page.get_by_label(label).fill(value)
        page.get_by_role("button", name="提交审批").click()
        expect(page.get_by_text("待决策", exact=True)).to_be_visible()
        expect(page.get_by_role("button", name="执行沙盒变更")).to_have_count(0)
        page.get_by_text("关联调查与证据", exact=True).click()
        expect(
            page.get_by_text("核对合成样本的音频中断观察记录", exact=True)
        ).to_be_visible()
        expect(page.get_by_text("音频被抢占", exact=False)).to_be_visible()
        page.get_by_label("决策理由").fill("仅批准在开发沙盒更新调查标签。")
        page.screenshot(path=dest / "M5-approval.png", full_page=True)
        page.get_by_role("button", name="批准", exact=True).click()
        expect(page.get_by_text("已批准", exact=True)).to_be_visible()
        with db.transaction() as conn:
            assert not conn.execute("SELECT * FROM sandbox_labels").fetchall()
        page.get_by_role("button", name="执行沙盒变更").click()
        expect(page.get_by_text("已执行", exact=True)).to_be_visible()
        with db.transaction() as conn:
            assert (
                conn.execute("SELECT label FROM sandbox_labels").fetchone()["label"]
                == "已核对合成样本"
            )
        page.get_by_role("button", name="回滚沙盒标签").click()
        expect(page.get_by_text("已回滚", exact=True)).to_be_visible()
        page.reload()
        expect(page.get_by_text("已回滚", exact=True)).to_be_visible()
        page.set_viewport_size({"width": 375, "height": 812})
        page.get_by_text("关联调查与证据", exact=True).click()
        expect(page.get_by_text("音频被抢占", exact=False)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors
        browser.close()

    with db.transaction() as conn:
        assert not conn.execute("SELECT * FROM sandbox_labels").fetchall()
        assert (
            conn.execute("SELECT count(*) AS n FROM change_results").fetchone()["n"]
            == 1
        )
        events = {
            r["decision"] for r in conn.execute("SELECT decision FROM change_actions")
        }
        assert {"requested", "approved", "executed", "rolled_back"}.issubset(events)
