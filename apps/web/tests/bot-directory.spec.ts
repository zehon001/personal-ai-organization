import { expect, test, type Page } from "@playwright/test";

async function directory(page: Page) {
  const bots = [
    {
      id: "assistant",
      slug: "personal-assistant",
      display_name: "保留助手",
      lifecycle: "active",
    },
    {
      id: "reporter",
      slug: "dolphin-reporter",
      display_name: "报表成员",
      lifecycle: "active",
    },
    {
      id: "old-bot",
      slug: "old-acceptance",
      display_name: "旧验收成员",
      lifecycle: "archived",
    },
  ];
  await page.route("**/api/v1/**", async (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname.replace("/api/v1/", "");
    const current = bots.filter((bot) => bot.lifecycle !== "archived");
    if (path === "bots")
      return route.fulfill({
        json:
          url.searchParams.get("include_archived") === "true" ? bots : current,
      });
    if (path.endsWith("/lifecycle")) {
      const bot = bots.find((bot) => path === "bots/" + bot.id + "/lifecycle")!;
      bot.lifecycle = "archived";
      return route.fulfill({ json: bot });
    }
    if (path === "projects")
      return route.fulfill({ json: [{ id: "dolphin", title: "Dolphin" }] });
    if (path === "sharing/membership-options")
      return route.fulfill({
        json: current.map((bot) => ({
          bot_id: bot.id,
          project_id: "dolphin",
          project_name: "Dolphin",
          display_name: bot.display_name,
        })),
      });
    if (path === "automation/control")
      return route.fulfill({ json: { stopped: false, max_runs_per_day: 50 } });
    return route.fulfill({ json: [] });
  });
  return async (id: string) => {
    await page.evaluate(async (id) => {
      const response = await fetch("/api/v1/bots/" + id + "/lifecycle", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Idempotency-Key": crypto.randomUUID(),
        },
        body: JSON.stringify({ lifecycle: "archived", reason: "移除成员" }),
      });
      if (!response.ok) throw new Error("归档失败");
      document.dispatchEvent(new Event("visibilitychange"));
    }, id);
  };
}

for (const route of ["memory", "knowledge"]) {
  test(`${route} 的成员选项随归档更新，失效选择切换到可用成员或空态`, async ({
    page,
  }) => {
    const archive = await directory(page);
    await page.goto("/#/" + route);
    const member = page.getByRole("combobox", { name: "成员", exact: true });
    await expect(member.locator("option")).toHaveText(["保留助手", "报表成员"]);
    await member.selectOption("reporter");
    await archive("reporter");
    await expect(member.locator("option")).toHaveText(["保留助手"]);
    await expect(member).toHaveValue("assistant");
    if (route === "knowledge") {
      await page.getByText("跨项目共享与采用", { exact: true }).click();
      await page.getByText("管理共享范围", { exact: true }).click();
      await expect(page.getByRole("checkbox")).toHaveCount(1);
      await expect(
        page.getByRole("checkbox", { name: /保留助手/ }),
      ).toBeVisible();
    }
    await archive("assistant");
    await expect(member.locator("option")).toHaveCount(0);
    await expect(
      page.getByRole("heading", { name: "暂无获准的成员", exact: true }),
    ).toBeVisible();
    await expect(page.locator(".module-form")).toHaveCount(0);
  });
}

test("成长评估丢弃已归档的已选成员，空名单禁止运行", async ({ page }) => {
  const archive = await directory(page);
  await page.goto("/#/growth");
  await page
    .getByRole("combobox", { name: "套件", exact: true })
    .selectOption("skill_regression");
  const member = page.getByRole("combobox", { name: "成员", exact: true });
  await expect(member.locator("option")).toHaveText(["保留助手", "报表成员"]);
  await member.selectOption("reporter");
  await archive("reporter");
  await expect(member.locator("option")).toHaveText(["保留助手"]);
  await expect(member).toHaveValue("assistant");
  await archive("assistant");
  await expect(member.locator("option")).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "运行套件", exact: true }),
  ).toBeDisabled();
});

test("自动化目标和成员预算不再列出已归档成员", async ({ page }) => {
  const archive = await directory(page);
  await page.goto("/#/automations");
  await page.getByText("每日预算与范围", { exact: true }).click();
  await page
    .getByRole("combobox", { name: "预算层级", exact: true })
    .selectOption("bot");
  const member = page.getByRole("combobox", { name: "成员", exact: true });
  await expect(member.locator("option")).toHaveText(["保留助手", "报表成员"]);
  await archive("assistant");
  await expect(member.locator("option")).toHaveText(["报表成员"]);
  await expect(member).toHaveValue("dolphin");
  await page.getByRole("button", { name: "创建规则", exact: true }).click();
  const target = page.getByRole("combobox", { name: "目标", exact: true });
  await expect(target.locator("option")).toHaveText(["报表成员 · 统计快照"]);
  await archive("reporter");
  await expect(target.locator("option")).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "建立规则", exact: true }),
  ).toBeDisabled();
  await page.getByRole("button", { name: "运行规则", exact: true }).click();
  await page.getByText("每日预算与范围", { exact: true }).click();
  await expect(
    page.getByRole("button", { name: "保存每日预算", exact: true }),
  ).toBeEnabled();
});

test("真实本地 API：归档已选 Bot 后，记忆、知识与成长入口同步移除", async ({
  page,
  request,
}) => {
  test.skip(
    process.env.PAO_E2E_LOCAL !== "1",
    "使用隔离 PostgreSQL 与本地 API",
  );
  const response = await request.get("/api/v1/bots");
  const bots = (await response.json()) as {
    id: string;
    slug: string;
    display_name: string;
  }[];
  const bot = bots.find((bot) => bot.slug === "sdk-qa")!;
  await page.goto("/#/memory");
  const member = page.getByRole("combobox", { name: "成员", exact: true });
  await expect(member.locator("option")).toHaveCount(4);
  await member.selectOption(bot.id);
  const archived = await request.post("/api/v1/bots/" + bot.id + "/lifecycle", {
    data: { lifecycle: "archived", reason: "归档成员跨页回归" },
    headers: { "Idempotency-Key": crypto.randomUUID() },
  });
  expect(archived.ok()).toBeTruthy();
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(member.locator("option")).toHaveCount(3);
  await expect(member.locator("option")).not.toContainText([bot.display_name]);
  await expect(member).not.toHaveValue(bot.id);
  await page.goto("/#/knowledge");
  await expect(member.locator("option")).toHaveCount(3);
  await page.goto("/#/growth");
  await page
    .getByRole("combobox", { name: "套件", exact: true })
    .selectOption("skill_regression");
  await expect(member.locator("option")).toHaveCount(3);
  await expect(member.locator("option")).not.toContainText([bot.display_name]);
  const current = (await (await request.get("/api/v1/bots")).json()) as {
    id: string;
  }[];
  expect(current.some((item) => item.id === bot.id)).toBeFalsy();
  expect((await request.get("/api/v1/bots/" + bot.id)).ok()).toBeTruthy();
  expect(
    (await (await request.get("/api/v1/bots?include_archived=true")).json())
      .length,
  ).toBe(bots.length);
});
