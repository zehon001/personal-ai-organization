import { expect, test } from "@playwright/test";
import { fileURLToPath } from "node:url";
import { mkdirSync } from "node:fs";

test.use({ actionTimeout: 12000 });
const reports =
  process.env.PAO_E2E_SCREENSHOTS_DIR ??
  fileURLToPath(new URL("../../../reports/bwc/", import.meta.url));
test("真实会话、任务引用、工作区和离线草稿", async ({
  page,
  request,
  context,
}) => {
  test.skip(!process.env.PAO_E2E_BWC, "需要隔离数据库与桌面原生 DSH");
  test.setTimeout(120000);
  mkdirSync(reports, { recursive: true });
  const bot = (
    (await (await request.get("/api/v1/bots")).json()) as {
      id: string;
      slug: string;
    }[]
  ).find((b) => b.slug === "personal-assistant")!;
  await page.goto("/#/chat");
  await page.getByRole("button", { name: "新建 Bot 或会话", exact: true }).click();
  await page.getByRole("button", { name: "新建会话", exact: true }).click();
  await page
    .getByRole("combobox", { name: "成员", exact: true })
    .selectOption(bot.id);
  await page.getByLabel("会话范围").selectOption("dolphin");
  await page.getByLabel("会话名称").fill("读书笔记 · 独立会话验收");
  await page.getByRole("button", { name: "创建会话", exact: true }).click();
  const draft = page.getByRole("textbox", { name: "消息", exact: true });
  await draft.fill("为一份个人读书笔记建议三个简短栏目，只回复三个栏目名称。");
  await page.getByRole("button", { name: "发送消息", exact: true }).click();
  const log = page.getByRole("log", { name: "会话消息", exact: true });
  await expect(log.getByText("已完成", { exact: true })).toBeVisible({
    timeout: 45000,
  });
  await expect(log.getByText("DSH Agent", { exact: true })).toBeVisible();
  const chatUrl = page.url();
  await page.reload();
  await expect(log.getByText("已完成", { exact: true })).toBeVisible();
  await page.getByText("执行记录", { exact: true }).click();
  await expect(
    page.getByText("已收到最终回复", { exact: false }).first(),
  ).toBeVisible();
  await page.screenshot({ path: reports + "/chat-desktop.png" });
  await log
    .locator(".message.owner")
    .getByRole("button", { name: "消息操作", exact: true })
    .click();
  await page.getByRole("button", { name: "引用为任务", exact: true }).click();
  await page.getByRole("dialog", { name: "引用为任务" }).getByRole("button", { name: "创建任务" }).click();
  await page.getByRole("link", { name: "查看关联任务", exact: true }).click();
  await page
    .getByText("打开交付物 · agent-result.md", { exact: true })
    .click({ timeout: 45000 });
  await page.screenshot({ path: reports + "/task-result.png" });
  await page.goto(chatUrl);
  await expect(
    page.getByRole("link", { name: "查看关联任务", exact: true }),
  ).toBeVisible();
  await page.setViewportSize({ width: 375, height: 812 });
  await page.reload();
  await draft.fill("草稿保留验证");
  await context.setOffline(true);
  await expect(page.getByText(/离线 · 草稿已保留/)).toBeVisible();
  await expect(
    page.getByRole("button", { name: "发送消息", exact: true }),
  ).toBeDisabled();
  await expect(draft).toHaveValue("草稿保留验证");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.screenshot({ path: reports + "/chat-mobile-offline.png" });
  await context.setOffline(false);
  await expect(
    page.getByRole("button", { name: "发送消息", exact: true }),
  ).toBeEnabled();
  await page.setViewportSize({ width: 1440, height: 950 });
  await page.goto("/#/bots/" + bot.id + "/studio?section=workspace");
  const workspace = page.getByRole("region", { name: "组织工作区" });
  await workspace.getByRole("button", { name: "文件", exact: true }).click();
  await workspace.getByRole("button", { name: /^identity 目录/ }).click();
  await expect(workspace.getByText(/\.sha256/)).toBeVisible();
  await page.screenshot({ path: reports + "/bot-workspace.png" });
  await page.getByRole("button", { name: /Agent 会话/ }).click();
  await page
    .getByText(/任务 · .* · 就绪/)
    .first()
    .click();
  await page.screenshot({ path: reports + "/bot-sessions.png" });
  await page.getByRole("button", { name: /运行绑定/ }).click();
  await expect(page.getByText("当前绑定", { exact: true })).toBeVisible();
  await page.screenshot({ path: reports + "/runtime-binding.png" });
  await page.getByRole("button", { name: /Agent 会话/ }).click();
  await page
    .getByText(/任务 · .* · 就绪/)
    .first()
    .click();
  page.once("dialog", (d) => d.accept());
  await page
    .getByRole("button", { name: "关闭会话", exact: true })
    .first()
    .click();
  await expect(page.getByText(/任务 · .* · 已关闭/).first()).toBeVisible();
  await page.goto("/#/overview");
  await expect(page.getByText("成员正在处理", { exact: true })).toBeVisible();
  await expect(
    page.locator(".list-row").filter({ hasText: "Personal Assistant" }).first(),
  ).toBeVisible();
  await page.screenshot({ path: reports + "/organization-activity.png" });
});
test("报表 Bot 的「你是谁」得到真实 DSH 回复，报表命令查询项目数据", async ({
  page,
  request,
}, info) => {
  test.skip(!process.env.PAO_E2E_BWC, "需要隔离数据库与桌面原生 DSH");
  test.setTimeout(90000);
  mkdirSync(reports, { recursive: true });
  await page.goto("/#/chat");
  await page.getByRole("button", { name: "新建 Bot 或会话", exact: true }).click();
  await page.getByRole("button", { name: "新建会话", exact: true }).click();
  await page
    .getByRole("combobox", { name: "成员" })
    .selectOption({ label: "Dolphin 错误报表 Bot" });
  await page.getByLabel("会话范围").selectOption("dolphin");
  await page.getByLabel("会话名称").fill("报表成员 · 身份与报表查询");
  const creation = page.waitForResponse(
    (r) =>
      r.url().endsWith("/api/v1/conversations") &&
      r.request().method() === "POST" &&
      r.status() === 201,
  );
  await page.getByRole("button", { name: "创建会话", exact: true }).click();
  const chat = await (await creation).json();
  const draft = page.getByRole("textbox", { name: "消息", exact: true });
  const send = page.getByRole("button", { name: "发送消息", exact: true });
  const log = page.getByRole("log", { name: "会话消息" });
  await draft.fill("你是谁");
  await send.click();
  await expect(log.getByText("已完成", { exact: true })).toBeVisible({
    timeout: 45000,
  });
  await expect(log.getByText("DSH Agent", { exact: true })).toBeVisible();
  await expect(
    page.locator(".chat-bot-heading").getByText("DSH Agent"),
  ).toHaveCount(0);
  const path = "/api/v1/conversations/" + chat.id;
  const turns = await (await request.get(path + "/messages")).json();
  const reply = turns.at(-1);
  expect(reply.content.runtime).toBe("dsh");
  expect(reply.content.text).toMatch(/Dolphin|报表/i);
  expect(reply.content.text).not.toContain("可查已导入的最新窗口");
  const session = await (await request.get(path + "/agent-session")).json();
  const events = await (
    await request.get("/api/v1/agent-sessions/" + session.id + "/events")
  ).json();
  expect(session.runtime_session_ref).toBe(chat.dsh_session_id);
  expect(events).toEqual(
    expect.arrayContaining([
      expect.objectContaining({ event_type: "turn.started" }),
      expect.objectContaining({
        event_type: "invocation.completed",
        summary: expect.objectContaining({ output_tokens: expect.any(Number) }),
      }),
    ]),
  );
  const usage = events.find(
    (e: { event_type: string }) => e.event_type === "invocation.completed",
  ).summary.output_tokens;
  expect(usage).toBeGreaterThan(0);
  await info.attach("dsh-reporter.json", {
    body: JSON.stringify({
      prompt: "你是谁",
      runtime: reply.content.runtime,
      model: session.model_profile_id,
      session: session.runtime_session_ref,
      events: events.map((e: { event_type: string; created_at: string }) => ({
        type: e.event_type,
        at: e.created_at,
      })),
      answer: reply.content.text,
      output_tokens: usage,
    }),
    contentType: "application/json",
  });
  await draft.fill("最近报表");
  await send.click();
  await expect(
    log.getByText("Deterministic Service", { exact: true }),
  ).toBeVisible();
  await page.reload();
  await expect(log.getByText("DSH Agent", { exact: true })).toBeVisible();
  await expect(
    log.getByText("Deterministic Service", { exact: true }),
  ).toBeVisible();
  await page.screenshot({ path: reports + "/reporter-dsh.png" });
});

test("桌面 Runtime 离线时仍保存主会话和 Thread", async ({ page }) => {
  const url = process.env.PAO_E2E_OFFLINE_RUNTIME_URL;
  test.skip(!url, "需要指向缺失专用 socket 的隔离 API");
  mkdirSync(reports, { recursive: true });
  await page.goto(url + "/#/chat");
  await page.getByRole("button", { name: "新建 Bot 或会话", exact: true }).click();
  await page.getByRole("button", { name: "新建会话", exact: true }).click();
  await page
    .getByRole("combobox", { name: "成员", exact: true })
    .selectOption({ label: "Personal Assistant" });
  await page.getByLabel("会话名称").fill("运行时恢复验收");
  await page.getByRole("button", { name: "创建会话", exact: true }).click();
  await expect(
    page.getByText("DSH 暂不可用", { exact: true }).first(),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "重试连接", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("log", { name: "会话消息" }).getByText("会话已建立"),
  ).toBeVisible();
  await page.screenshot({ path: reports + "/runtime-offline.png" });
  const main = page.getByRole("log", { name: "会话消息" });
  await page
    .getByRole("textbox", { name: "消息", exact: true })
    .fill("离线时保存讨论根消息");
  await page.getByRole("button", { name: "发送消息", exact: true }).click();
  const root = main.locator(".message.owner");
  await root.getByRole("button", { name: "消息操作", exact: true }).click();
  await root
    .getByRole("button", { name: "在 Thread 中讨论", exact: true })
    .click();
  const thread = page.getByRole("region", { name: "Thread", exact: true });
  const branchText = "恢复后继续核对这条讨论";
  await thread.getByRole("textbox", { name: "Thread 消息" }).fill(branchText);
  await thread
    .getByRole("button", { name: "发送 Thread 消息", exact: true })
    .click();
  const replies = thread.getByRole("log", { name: "Thread 回复" });
  const branch = replies
    .locator(".message.owner .rich-text")
    .getByText(branchText, { exact: true });
  await expect(branch).toBeVisible();
  await expect(thread.getByText("DSH 暂不可用", { exact: true })).toBeVisible();
  await page.reload();
  await expect(branch).toBeVisible();
  await expect(thread.getByText("DSH 暂不可用", { exact: true })).toBeVisible();
  await expect(main.getByText(branchText, { exact: true })).toHaveCount(0);
});
