import { expect, test } from "@playwright/test";
import { screenshotDirectory } from "../screenshot-output";

test("窄屏导航隔离焦点并在跳转后恢复可键盘操作", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.route("**/api/v1/**", (route) => route.fulfill({ json: [] }));
  await page.goto("/#/projects");
  const toggle = page.getByRole("button", { name: "打开导航" });
  await toggle.focus();
  await page.keyboard.press("Enter");
  const drawer = page.getByRole("dialog", { name: "工作区导航" });
  await expect(
    drawer.getByRole("link", { name: "项目", exact: true }),
  ).toBeFocused();
  for (let i = 0; i < 18; i++) {
    await page.keyboard.press("Tab");
    expect(
      await drawer.evaluate((panel) => panel.contains(document.activeElement)),
    ).toBeTruthy();
  }
  await page.screenshot({
    path: screenshotDirectory("navigation") + "keyboard-drawer.png",
  });
  await page.keyboard.press("Escape");
  await expect(toggle).toBeFocused();
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await page.keyboard.press("Enter");
  await drawer.getByRole("link", { name: "聊天", exact: true }).click();
  await expect(page).toHaveURL(/#\/chat$/);
  await expect(drawer).toHaveCount(0);
  await expect(page.getByRole("main")).not.toHaveAttribute("inert");
});

test("跳转入口按页面分组，设置区分 Worker 迟滞与 API 离线", async ({
  page,
}) => {
  let offline = false;
  await page.route("**/api/v1/**", (route) => {
    const isHealth = route.request().url().endsWith("/api/v1/health");
    if (offline && isHealth) return route.abort();
    return route.fulfill({
      json: isHealth
        ? {
            api: "ready",
            db: "postgresql",
            worker: "stale",
            worker_last_seen: "2026-12-06T00:00:00Z",
            chat_worker: "ready",
            chat_worker_last_seen: "2026-12-06T00:00:00Z",
          }
        : [],
    });
  });
  await page.goto("/#/overview");
  await expect(page.getByRole("button", { name: "跳转到页面" })).toBeVisible();
  await page.keyboard.press("ControlOrMeta+k");
  const jump = page.getByRole("dialog", { name: "跳转到页面" });
  await jump.getByRole("textbox", { name: "搜索词" }).fill("设置");
  await jump.getByRole("link", { name: /设置/ }).click();
  await expect(page).toHaveURL(/#\/settings$/);
  await expect(page.getByText(/心跳已延迟/)).toBeVisible();
  await expect(
    page.getByRole("link", { name: "本地服务", exact: true }),
  ).toBeVisible();
  offline = true;
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(
    page.getByRole("heading", { name: "无法访问本地 API" }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "本地服务离线", exact: true }),
  ).toBeVisible();
});
