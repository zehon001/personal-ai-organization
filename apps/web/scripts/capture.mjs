import { chromium } from "@playwright/test";
import { existsSync, mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { join } from "node:path";
import assert from "node:assert/strict";

const directory = fileURLToPath(
  new URL("../../../test-results/screenshots/demo/", import.meta.url),
);
mkdirSync(directory, { recursive: true });
const systemChrome =
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const browser = await chromium.launch({
  executablePath:
    process.env.CHROME_BIN ||
    (existsSync(systemChrome) ? systemChrome : undefined),
});
try {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 960 },
    deviceScaleFactor: 1,
    reducedMotion: "reduce",
  });
  const url = "http://127.0.0.1:5173/#/";
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.addInitScript(() => localStorage.setItem("org-mode", "demo"));
  const routes = {
    overview: ["overview", "组织总览"],
    chat: ["chat/pa", "演示会话记录"],
    knowledge: ["knowledge", "知识进化"],
    experience: ["knowledge/k1", "核对交接文档版本"],
    task: ["tasks/t1", "复核交付材料的证据"],
  };
  for (const [name, [route, title]] of Object.entries(routes)) {
    await page.goto(url + route);
    await page
      .getByRole("heading", { name: title, exact: true, level: 1 })
      .waitFor();
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({
      path: join(directory, name + ".png"),
      fullPage: true,
    });
  }
  const widths = [
    { width: 375, height: 812 },
    { width: 812, height: 375 },
    { width: 768, height: 1024 },
    { width: 1024, height: 768 },
  ];
  for (const size of widths) {
    await page.setViewportSize(size);
    for (const route of [
      "overview",
      "chat/pa",
      "tasks/t1",
      "organization",
      "knowledge/k1",
      "memory",
      "growth",
      "approvals",
      "automations",
      "activity",
      "settings",
    ]) {
      await page.goto(url + route);
      await page.waitForFunction(
        (active) =>
          location.hash === active &&
          document
            .querySelector(".content")
            ?.classList.contains("page-" + active.split("/")[1]),
        "#/" + route,
      );
      assert.equal(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
        true,
        "页面横向溢出 " + size.width + " " + route,
      );
      if (size.width === 375 && route === "overview")
        await page.screenshot({
          path: join(directory, "overview-mobile.png"),
          fullPage: true,
        });
    }
  }
  assert.deepEqual(errors, []);
  console.log("已保存 6 张截图，4 种尺寸 × 11 个页面均无整页横向溢出。");
} finally {
  await browser.close();
}
