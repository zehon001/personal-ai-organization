import { chromium, expect, test, type Page } from "@playwright/test";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { nav } from "../src/data";
import { screenshotDirectory } from "./screenshot-output";

const images = screenshotDirectory("ux-6-routes");
const headings: Record<string, string> = {
  overview: "组织总览",
  tasks: "需求与任务",
  approvals: "组织审批",
  projects: "项目",
  organization: "组织成员",
  skills: "Skills",
  memory: "私有记忆",
  growth: "成长评估",
  runtime: "运行连接",
  capabilities: "能力中心",
  automations: "自动化",
  activity: "组织动态",
  settings: "设置",
};

async function visitNavigation(page: Page, screenshotLabel: string) {
  const navigation = page.getByRole("navigation", { name: "主导航" });
  const openMenu = page.getByRole("button", { name: "打开导航" });
  const narrow = await openMenu.isVisible();
  for (const item of nav) {
    if (narrow) await openMenu.click();
    await navigation
      .getByRole("link", { name: item.label, exact: true })
      .click();
    await expect(page).toHaveURL(new RegExp("#/" + item.id + "$"));
    if (item.id === "chat") {
      await expect(
        page.getByRole("complementary", { name: "会话列表" }),
      ).toBeVisible();
    } else if (item.id === "knowledge") {
      await expect(
        page.getByRole("button", { name: "知识记录", exact: true }),
      ).toBeVisible();
    } else {
      await expect(
        page
          .getByRole("heading", { name: headings[item.id], exact: true })
          .first(),
      ).toBeVisible();
    }
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
      item.id,
    ).toBe(true);
    if (["overview", "chat", "skills", "runtime", "settings"].includes(item.id))
      await page.screenshot({
        path: images + `${item.id}-${screenshotLabel}.png`,
      });
  }
}

test("正式导航各页面可读，旧链接和窄屏返回保持作用域", async ({ page }) => {
  test.skip(
    process.env.PAO_UX6_ROUTES !== "1",
    "需要隔离的本地 API 和合成组织",
  );
  test.setTimeout(100_000);
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/#/overview");
  for (const size of [
    { width: 1440, height: 960 },
    { width: 375, height: 812 },
  ]) {
    await page.setViewportSize(size);
    await visitNavigation(page, String(size.width));
  }

  await page.goto("/#/projects/ux6-absent-project");
  await expect(
    page.getByRole("heading", { name: "项目链接已失效或无权访问" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "项目成员授权" }),
  ).toBeHidden();
  await page.goto("/#/approvals/00000000-0000-4000-8000-000000000001");
  await expect(page.getByRole("heading", { name: "记录不可用" })).toBeVisible();
  await page.getByRole("link", { name: "返回审批列表" }).click();
  await expect(page.getByRole("heading", { name: "组织审批" })).toBeVisible();
  await page.goto("/#/ux6-absent-route");
  await expect(
    page.getByRole("heading", { name: "找不到这个页面" }),
  ).toBeVisible();
  expect(errors).toEqual([]);
});

test("Chrome 网页缩放 200% 后正式导航和页面仍可操作", async ({ baseURL }) => {
  test.skip(process.env.PAO_UX6_ROUTES !== "1", "需要隔离的本地 API 和 Chrome");
  test.setTimeout(100_000);
  const profile = await mkdtemp(join(tmpdir(), "pao-ux6-zoom-"));
  try {
    const context = await chromium.launchPersistentContext(profile, {
      channel: "chrome",
      executablePath: process.env.CHROME_BIN,
      viewport: { width: 1440, height: 960 },
    });
    try {
      const page = context.pages()[0];
      const url = new URL("/#/overview", baseURL).href;
      await page.goto(url);
      const before = await page.evaluate(() => ({
        width: innerWidth,
        ratio: devicePixelRatio,
      }));
      await page.goto("chrome://settings/appearance");
      const zoom = page.locator("settings-appearance-page #zoomLevel");
      await zoom.selectOption({ label: "200%" });
      await expect(zoom).toHaveValue("2");
      await page.goto(url);
      const scaled = await page.evaluate(() => ({
        width: innerWidth,
        ratio: devicePixelRatio,
        pinch: visualViewport?.scale,
      }));
      expect(scaled).toEqual({
        width: before.width / 2,
        ratio: before.ratio * 2,
        pinch: 1,
      });
      await visitNavigation(page, "zoom-200");
    } finally {
      await context.close();
    }
  } finally {
    await rm(profile, { recursive: true, force: true });
  }
});
