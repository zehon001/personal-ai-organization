import { expect, test } from "@playwright/test";

test("页面切换和数据模式切换共享深色主题", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/#/settings");
  await page.getByRole("button", { name: /演示工作区/ }).click();
  const primary = page.getByRole("navigation", { name: "主导航" });
  async function assertDark() {
    await expect(page.locator("html")).toHaveCSS("color-scheme", "dark");
    await expect(page.locator("html")).toHaveCSS(
      "background-color",
      "rgb(11, 12, 14)",
    );
    await expect(page.locator(".topbar")).toHaveCSS(
      "background-color",
      "rgb(17, 18, 21)",
    );
    expect(
      await page.locator("main").evaluate((root) =>
        Array.from(
          root.querySelectorAll(
            "section, article, div, aside, header, input, textarea, select",
          ),
        )
          .filter(
            (element) =>
              element.getClientRects().length &&
              element.getBoundingClientRect().width > 90 &&
              /^rgb\(2[0-5][0-9], 2[0-5][0-9], 2[0-5][0-9]\)$/.test(
                getComputedStyle(element).backgroundColor,
              ),
          )
          .map((element) => element.className),
      ),
    ).toEqual([]);
  }
  async function go(link: ReturnType<typeof primary.getByRole>) {
    const route = (await link.getAttribute("href"))!.split("/").at(-1);
    await link.click();
    await expect(link).toHaveAttribute("aria-current", "page");
    await expect(link).toHaveCSS("color", "rgb(91, 140, 255)");
    await expect(
      page.locator(
        ".page-" +
          route +
          " .page-title h1" +
          (route === "chat" ? ", .page-chat .chat-search input" : ""),
      ),
    ).toBeVisible();
    await assertDark();
  }
  for (const entry of await primary.getByRole("link").allTextContents()) {
    const link = primary.getByRole("link", {
      name: entry.trim().replace(/1$/, ""),
      exact: false,
    });
    await go(link);
  }

  if (process.env.PAO_E2E_LOCAL) {
    await primary.getByRole("link", { name: "设置", exact: true }).click();
    await page.getByRole("button", { name: /本地服务/ }).click();
    for (const entry of await primary.getByRole("link").allTextContents()) {
      await go(primary.getByRole("link", { name: entry, exact: true }));
      if (
        process.env.PAO_E2E_SCREENSHOTS_DIR &&
        (entry === "组织总览" || entry === "插件")
      ) {
        if (entry === "插件")
          await expect(
            page.getByRole("heading", { name: "DSHAgent" }),
          ).toBeVisible();
        await page.screenshot({
          path:
            process.env.PAO_E2E_SCREENSHOTS_DIR +
            "/" +
            (entry === "组织总览" ? "overview-dark.png" : "plugins-dark.png"),
          animations: "disabled",
        });
      }
    }
    await page.getByRole("button", { name: "搜索工作区" }).click();
    await expect(page.getByRole("dialog", { name: "搜索工作区" })).toHaveCSS(
      "background-color",
      "rgb(25, 27, 33)",
    );
  }
});
