"""Browser smoke test for the real local text runtime, on synthetic chat text."""

import os
from pathlib import Path
from uuid import uuid4

import httpx
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    with httpx.Client(base_url="http://127.0.0.1:8875/api/v1/", trust_env=False) as c:
        if not c.get("runtime/local-text").json()["available"]:
            raise SystemExit("本地模型服务未接入")
        bot = next(b for b in c.get("bots").json() if b["slug"] == "personal-assistant")
        answer = c.post(
            "conversations",
            json={
                "bot_id": bot["id"],
                "project_id": "documents",
                "title": "本机模型 · 浏览器验收",
            },
            headers={"Idempotency-Key": uuid4().hex},
        )
        answer.raise_for_status()
        chat = answer.json()["id"]
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.environ.get(
                    "CHROME_BIN",
                    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                )
            )
            page = browser.new_page(viewport={"width": 1380, "height": 960})
            page.add_init_script("localStorage.setItem('org-mode','local')")
            page.goto("http://127.0.0.1:5173/#/chat/" + chat)
            page.get_by_role("textbox", name="消息", exact=True).fill(
                "请用中文写一句话解释阅读笔记的用途。"
            )
            page.get_by_role("button", name="发送消息", exact=True).click()
            page.get_by_text("已完成", exact=True).wait_for(timeout=45000)
            assert page.get_by_text("本地模型 · 候选回复", exact=True).is_visible()
            rows = c.get("conversations/" + chat + "/messages").json()
            out = rows[-1]["content"]
            assert (
                out["generation_state"] == "completed"
                and out["source"] == "local_model"
                and len(out["text"]) > 3
            )
            page.reload()
            page.get_by_text("本地模型 · 候选回复", exact=True).wait_for()
            page.screenshot(path=ROOT / "reports/screenshots/M2-local-model.png")
            page.get_by_role("textbox", name="消息", exact=True).fill(
                "请依次描述二十个中国传统节气，每个节气单独写一段。"
            )
            page.get_by_role("button", name="发送消息", exact=True).click()
            page.get_by_role("button", name="停止生成", exact=True).click(timeout=10000)
            page.get_by_text("已停止", exact=True).wait_for(timeout=5000)
            assert (
                c.get("conversations/" + chat + "/messages").json()[-1]["content"][
                    "generation_state"
                ]
                == "cancelled"
            )
            browser.close()
        print("真实本机模型：浏览器发送、流式完成、刷新来源和停止均通过。")


if __name__ == "__main__":
    main()
