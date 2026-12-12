import { expect, test, type Page } from "@playwright/test";
import { screenshotDirectory } from "../screenshot-output";

const images = screenshotDirectory("feedback-and-layout");
const bot = {
  id: "visual-bot",
  slug: "visual-bot",
  display_name: "整理研究资料与项目交付记录的合成成员长名称",
  description: "整理资料并在每次交付中附核对记录。",
  lifecycle: "active",
  current_profile_version_id: "visual-profile",
  default_conversation_id: "visual-chat",
};
const project = { id: "visual-project", title: "视觉验收项目" };
const ticket = {
  id: "visual-ticket",
  summary: "核对本次交付授权",
  reason: "使用合成文档验证审批详情。",
  status: "pending",
  digest: "synthetic",
  action: "task.execute",
  resource_type: "task",
  resource_id: "synthetic-approval-resource-with-a-long-identifier",
  resource_version: null,
  project_id: project.id,
  bot_id: bot.id,
  parameters: { reference: "synthetic-record".repeat(16) },
  risk: "R0",
  execute_after: "2026-12-06T04:00:00.000Z",
  expires_at: "2026-12-06T08:00:00.000Z",
};

async function seed(page: Page) {
  const access = { enabled: true, revision: 1, requests: 0 };
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace("/api/v1/", "");
    if (path === "projects") return route.fulfill({ json: [project] });
    if (path === "bots") return route.fulfill({ json: [bot] });
    if (path === "bots/" + bot.id + "/profile") {
      return route.fulfill({
        json: {
          id: bot.current_profile_version_id,
          version_number: 1,
          profile: {
            role_card: {
              identity: { display_name: bot.display_name, slug: bot.slug },
              active_card_id: "review",
              cards: [
                {
                  id: "review",
                  name: "资料复核",
                  tags: ["来源核对"],
                  lead: "我负责整理项目资料，并记录交付物的证据出处。",
                  sections: [
                    {
                      id: "responsibilities",
                      title: "职责",
                      text: "复核项目资料，标注待确认的信息并保存结论。",
                    },
                  ],
                },
              ],
            },
          },
        },
      });
    }
    if (path === `projects/${project.id}/members/${bot.id}`) {
      access.requests++;
      const body = request.postDataJSON();
      expect(body).toMatchObject({
        enabled: false,
        expected_revision: access.revision,
      });
      access.enabled = false;
      access.revision++;
      return route.fulfill({ json: access });
    }
    if (path === `projects/${project.id}/members`) {
      return route.fulfill({
        json: [
          {
            bot_id: bot.id,
            enabled: access.enabled,
            effective: access.enabled,
            revision: access.revision,
          },
        ],
      });
    }
    if (path === "approvals/" + ticket.id)
      return route.fulfill({ json: ticket });
    if (path === "approvals") return route.fulfill({ json: [ticket] });
    return route.fulfill({ json: [] });
  });
  return access;
}

test("项目撤权支持键盘取消，保留表单草稿并读取确认结果", async ({
  page,
  context,
}) => {
  await page.setViewportSize({ width: 375, height: 812 });
  const access = await seed(page);
  await page.goto("/#/projects/" + project.id);
  const name = page.getByRole("textbox", { name: "项目名称", exact: true });
  await name.fill("   ");
  await page.getByRole("button", { name: "创建项目", exact: true }).click();
  await expect(name).toHaveAttribute("aria-invalid", "true");
  await expect(name).toBeFocused();
  await name.fill("准备后续创建的项目草稿");
  await context.setOffline(true);
  await expect(
    page.getByText(/网络已离线，当前页面和草稿仍可查看/),
  ).toBeVisible();
  await expect(name).toHaveValue("准备后续创建的项目草稿");
  await context.setOffline(false);
  const revoke = page.getByRole("button", {
    name: "撤销项目授权",
    exact: true,
  });
  await revoke.click();
  const dialog = page.getByRole("dialog", { name: "撤销项目访问" });
  await expect(dialog).toContainText(project.title);
  await expect(dialog.getByRole("button", { name: "取消" })).toBeFocused();
  await page.screenshot({ path: images + "project-confirm-375.png" });
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(revoke).toBeFocused();
  expect(access.requests).toBe(0);
  await revoke.click();
  await dialog.getByRole("button", { name: "确认撤销项目访问" }).click();
  await expect(page.getByText("项目授权变更已确认。")).toBeVisible();
  await expect(page.getByText("已结束", { exact: true })).toBeVisible();
  expect(access.requests).toBe(1);
  await expect(name).toHaveValue("准备后续创建的项目草稿");
});

test("审批读取区分等待、服务故障、权限拒绝和失效地址", async ({ page }) => {
  await seed(page);
  let release!: () => void;
  const hold = new Promise<void>((resolve) => {
    release = resolve;
  });
  let calls = 0;
  await page.route("**/api/v1/approvals/fault", async (route) => {
    if (++calls === 1) {
      await hold;
      return route.fulfill({
        status: 503,
        json: { detail: "合成服务暂不可用" },
      });
    }
    return route.fulfill({ status: 403, json: { detail: "内部调试标识" } });
  });
  await page.route("**/api/v1/approvals/missing", (route) =>
    route.fulfill({ status: 404, json: { detail: "内部记录" } }),
  );
  await page.goto("/#/approvals/fault");
  await expect(page.locator(".state-skeleton")).toBeVisible();
  await expect(page.getByText("暂无审批票据")).toBeHidden();
  release();
  await expect(page.getByText("合成服务暂不可用")).toBeVisible();
  await page.getByRole("button", { name: "重新加载", exact: true }).click();
  await expect(page.getByRole("heading", { name: "无权访问" })).toBeVisible();
  await expect(page.getByText("内部调试标识")).toBeHidden();
  await expect(page.getByRole("link", { name: "返回审批列表" })).toBeVisible();
  await page.goto("/#/approvals/missing");
  await expect(page.getByRole("heading", { name: "记录不可用" })).toBeVisible();
  await page.getByRole("link", { name: "返回审批列表" }).click();
  await expect(
    page.getByRole("heading", { name: ticket.summary }),
  ).toBeVisible();
});

test("静态演示是独立入口，退出后返回原本地详情", async ({ page }) => {
  await seed(page);
  const local = "/#/organization/" + bot.id;
  await page.goto(local);
  await expect(
    page.getByRole("heading", { name: bot.display_name }),
  ).toBeVisible();
  await page.getByRole("link", { name: "本地服务", exact: true }).click();
  await page.getByRole("button", { name: /演示工作区/ }).click();
  await expect(page).toHaveURL(/#\/overview$/);
  await expect(page.getByText(/静态演示使用示例组织/)).toBeVisible();
  await expect(page.getByText(bot.display_name, { exact: true })).toBeHidden();
  await page
    .getByRole("navigation", { name: "主导航" })
    .getByRole("link", { name: "聊天", exact: true })
    .click();
  await expect(page).toHaveURL(/#\/chat$/);
  await page
    .getByRole("button", { name: "返回本地工作区", exact: true })
    .click();
  await expect(page).toHaveURL(new RegExp(bot.id + "$"));
  await expect(
    page.getByRole("heading", { name: bot.display_name }),
  ).toBeVisible();
});

test("成员操作和审批详情在每个目标宽度内重排", async ({
  page,
  browser,
  baseURL,
}) => {
  await seed(page);
  const overflow = async (target: Page) =>
    expect(
      await target.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
  for (const width of [375, 667, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: width === 667 ? 650 : 900 });
    await page.goto("/#/organization/" + bot.id);
    for (const action of ["编辑 Bot", "版本历史", "打开聊天", "新建成员会话"]) {
      await expect(
        page.getByRole(
          action.includes("聊天") || action.includes("会话")
            ? "link"
            : "button",
          { name: action, exact: true },
        ),
      ).toBeInViewport({ ratio: 0.85 });
    }
    await overflow(page);
    await page.screenshot({ path: images + `member-${width}.png` });
    await page.goto("/#/approvals/" + ticket.id);
    const details = page.getByText("原始记录与审批参数", { exact: true });
    await expect(details).toBeVisible();
    await expect(
      page.getByText(ticket.resource_id, { exact: false }),
    ).toBeHidden();
    await details.click();
    await expect(page.locator(".approval-parameters")).toContainText(
      ticket.parameters.reference,
    );
    await overflow(page);
    if (width === 375 || width === 1440)
      await page.screenshot({ path: images + `approval-${width}.png` });
    if (width === 1440) {
      await page
        .context()
        .grantPermissions(["clipboard-read", "clipboard-write"]);
      await page
        .getByRole("button", { name: "复制原始记录", exact: true })
        .click();
      await expect(
        page.getByRole("status").filter({ hasText: "已复制审批记录" }),
      ).toBeVisible();
      expect(
        await page.evaluate(() => navigator.clipboard.readText()),
      ).toContain(ticket.resource_id);
    }
  }

  const enlarged = await browser.newContext({
    baseURL,
    viewport: { width: 720, height: 450 },
    deviceScaleFactor: 2,
  });
  try {
    const view = await enlarged.newPage();
    await seed(view);
    await view.goto("/#/organization/" + bot.id);
    await expect(
      view.getByRole("button", { name: "编辑 Bot", exact: true }),
    ).toBeVisible();
    await overflow(view);
    expect(await view.evaluate(() => devicePixelRatio)).toBe(2);
    await view.screenshot({
      path: images + "member-2x-scale.png",
      fullPage: true,
    });
  } finally {
    await enlarged.close();
  }
});

test("项目提交结果未知时保留草稿，并用同一提交身份重试", async ({ page }) => {
  await seed(page);
  const keys: string[] = [];
  await page.route("**/api/v1/projects", async (route, request) => {
    if (request.method() !== "POST") return route.fallback();
    keys.push(request.headers()["idempotency-key"]);
    if (keys.length === 1) return route.abort("failed");
    expect(request.postDataJSON()).toEqual({ title: project.title });
    return route.fulfill({ status: 201, json: project });
  });
  await page.goto("/#/projects");
  const name = page.getByRole("textbox", { name: "项目名称", exact: true });
  await name.fill(project.title);
  await page.getByRole("button", { name: "创建项目", exact: true }).click();
  await expect(
    page.getByText(/结果待核验。重试原操作会沿用同一提交身份/),
  ).toBeVisible();
  await expect(name).toHaveValue(project.title);
  await page.getByRole("button", { name: "创建项目", exact: true }).click();
  await expect(page).toHaveURL(new RegExp(project.id + "$"));
  expect(keys).toHaveLength(2);
  expect(keys[0]).toBeTruthy();
  expect(keys[1]).toBe(keys[0]);
});
