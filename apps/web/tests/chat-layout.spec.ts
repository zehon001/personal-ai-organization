import { expect, test, type Page } from "@playwright/test";
import { fileURLToPath } from "node:url";
import type { Conv, LocalBot } from "../src/core-client";
import type { Version } from "../src/bot-profile";

const screenshots =
  process.env.PAO_E2E_SCREENSHOTS_DIR ??
  fileURLToPath(new URL("../../../reports/chat-layout/", import.meta.url));
const bot: LocalBot = {
  id: "reading-bot",
  slug: "reading-bot",
  display_name: "读书助手",
  description: "整理读书笔记",
  lifecycle: "active",
  current_profile_version_id: "reading-v1",
  default_conversation_id: "reading-chat",
};
const conversation: Conv = {
  id: "reading-chat",
  title: "本周读书笔记",
  bot_id: bot.id,
  project_id: null,
  scope: "organization",
  is_default: true,
  profile_version_id: "reading-v1",
  status: "open",
};
const profile = {
  role_card: {
    identity: { slug: bot.slug, display_name: bot.display_name },
    active_card_id: "default",
    cards: [
      {
        id: "default",
        name: "读书笔记",
        tags: [],
        lead: bot.description,
        sections: [],
      },
    ],
  },
  permissions: { project_allowlist: [] },
};

async function fixture(page: Page) {
  const state = { registryReads: 0, conversationReads: 0, failPublish: false };
  let draft = {
    profile,
    revision: 1,
    dirty: false,
    base_published_version_id: "reading-v1",
  };
  const versions: Version[] = [
    {
      id: "reading-v1",
      profile,
      version_number: 1,
      status: "published",
      change_reason: "初始配置",
      created_at: "2026-11-29T00:00:00Z",
    },
  ];
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace("/api/v1/", "");
    if (path === "bots") {
      state.registryReads++;
      return route.fulfill({ json: [bot] });
    }
    if (path === "bots/" + bot.id) return route.fulfill({ json: bot });
    if (path === "bots/" + bot.id + "/profile/draft") {
      if (request.method() === "PUT")
        draft = {
          ...draft,
          profile: request.postDataJSON().profile,
          revision: draft.revision + 1,
          dirty: true,
        };
      return route.fulfill({ json: draft });
    }
    if (path === "bots/" + bot.id + "/profile/publish") {
      if (state.failPublish)
        return route.fulfill({ status: 503, json: { detail: "发布暂不可用" } });
      const version = {
        ...versions[0],
        id: "reading-v2",
        version_number: 2,
        profile: draft.profile,
      };
      versions.unshift(version);
      draft = { ...draft, dirty: false, base_published_version_id: version.id };
      return route.fulfill({ json: version });
    }
    if (path === "bots/" + bot.id + "/profile/versions")
      return route.fulfill({ json: versions });
    if (path === "bots/" + bot.id + "/profile")
      return route.fulfill({ json: versions.at(-1) });
    if (path === "conversations") {
      state.conversationReads++;
      return route.fulfill({ json: [conversation] });
    }
    if (path === "plugins/dsh-agent")
      return route.fulfill({
        json: {
          connected: false,
          enabled: true,
          models: [],
          permissions: ["read-only"],
          message: "",
        },
      });
    if (path.endsWith("/messages"))
      return route.fulfill({
        json: [
          {
            id: "reading-note",
            sequence: 1,
            sender_type: "owner",
            sender_id: "owner",
            content: { text: "今天先整理第一章。" },
            created_at: "2026-11-29T00:00:00Z",
          },
        ],
      });
    if (path.endsWith("/agent-session")) return route.fulfill({ json: null });
    if (path.endsWith("/stream"))
      return route.fulfill({
        contentType: "text/event-stream",
        body: ": connected\n\n",
      });
    return route.fulfill({ json: [] });
  });
  return state;
}

async function edit(page: Page) {
  await page.getByRole("button", { name: "Bot 更多操作" }).click();
  await page.getByRole("button", { name: "编辑 Bot", exact: true }).click();
  const modal = page.getByRole("dialog", { name: "Bot 编辑", exact: true });
  await expect(
    modal.getByRole("textbox", { name: "开场", exact: true }),
  ).toBeVisible();
  return modal;
}

test("成员优先、最近会话默认折叠，搜索和加号菜单可用", async ({ page }) => {
  await fixture(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/#/chat/" + conversation.id);
  const recent = page.locator(".chat-recent");
  const session = recent.getByRole("link", { name: /本周读书笔记/ });
  await expect(page.locator(".phase-chat-page .page-title")).toHaveCount(0);
  await expect(session).not.toBeVisible();
  const members = page.locator(".chat-members");
  const memberLink = members.getByRole("link", { name: /读书助手/ });
  const memberToggle = members.locator("summary");
  await expect(memberLink).toBeVisible();
  const memberBounds = await members.boundingBox();
  const recentBounds = await recent.boundingBox();
  expect(recentBounds!.y).toBeGreaterThanOrEqual(
    memberBounds!.y + memberBounds!.height,
  );
  await memberToggle.click();
  await expect(memberLink).not.toBeVisible();
  await page.screenshot({
    path: screenshots + "/members-collapsed-desktop.png",
  });
  await memberToggle.press("Enter");
  await expect(memberLink).toBeVisible();
  await memberToggle.press("Space");
  await expect(memberLink).not.toBeVisible();
  const search = page.getByRole("textbox", { name: "搜索 Bot 或会话" });
  await search.fill("读书助手");
  await expect(memberLink).toBeVisible();
  await search.fill("");
  await recent.locator("summary").click();
  await expect(session).toBeVisible();
  await recent.locator("summary").click();
  await search.fill("本周");
  await expect(session).toBeVisible();
  await search.fill("");
  await expect(session).not.toBeVisible();
  const create = page.getByRole("button", {
    name: "新建 Bot 或会话",
    exact: true,
  });
  await create.click();
  await expect(
    page.getByRole("link", { name: "新建 Bot", exact: true }),
  ).toHaveAttribute("href", "#/bots/new/studio?return=chat");
  await page.screenshot({ path: screenshots + "/create-menu.png" });
  await create.press("Tab");
  await expect(
    page.getByRole("link", { name: "新建 Bot", exact: true }),
  ).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(create).toBeFocused();
  await expect(create).toHaveAttribute("aria-expanded", "false");
  await create.click();
  await search.click();
  await expect(create).toHaveAttribute("aria-expanded", "false");
  await create.click();
  await page.getByRole("button", { name: "新建会话", exact: true }).click();
  await expect(page.getByLabel("会话名称")).toBeVisible();
  await page.getByRole("button", { name: "返回", exact: true }).click();
  await expect(page.getByRole("log", { name: "会话消息" })).toContainText(
    "今天先整理第一章。",
  );
  await page.screenshot({ path: screenshots + "/chat-desktop.png" });
  await page.getByRole("button", { name: "关闭上下文", exact: true }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  await memberToggle.click();
  await expect(memberLink).not.toBeVisible();
  await expect(session).not.toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.screenshot({
    path: screenshots + "/members-collapsed-mobile.png",
    fullPage: true,
  });
  await memberToggle.click();
  await expect(memberLink).toBeVisible();
});

test("Bot 弹窗保留聊天，取消未保存关闭，发布后关闭才刷新", async ({ page }) => {
  const state = await fixture(page);
  await page.goto("/#/chat/" + conversation.id);
  const input = page.getByRole("textbox", { name: "消息", exact: true });
  await input.fill("这段输入在编辑后继续。");
  const reads = { bots: state.registryReads, chats: state.conversationReads };
  const modal = await edit(page);
  expect(await modal.evaluate((node) => node.matches(":modal"))).toBeTruthy();
  await expect(page).toHaveURL(/#\/chat\/reading-chat$/);
  expect((await modal.boundingBox())!.width).toBeGreaterThan(1200);
  await modal.getByRole("button", { name: "关闭 Bot 编辑" }).focus();
  await page.keyboard.press("Tab");
  expect(
    await modal.evaluate((node) => node.contains(document.activeElement)),
  ).toBeTruthy();
  const lead = modal.getByRole("textbox", { name: "开场", exact: true });
  await lead.fill("按章节整理读书笔记，列出要点。");
  page.once("dialog", (dialog) => dialog.dismiss());
  await modal.getByRole("button", { name: "关闭 Bot 编辑" }).click();
  await expect(modal).toBeVisible();
  await expect(lead).toHaveValue("按章节整理读书笔记，列出要点。");
  await modal.getByRole("button", { name: "发布", exact: true }).click();
  await page.getByLabel("变更理由").fill("更新笔记整理方式");
  await page.getByRole("button", { name: "确认发布" }).click();
  await expect(modal.locator(".studio-feedback")).toHaveText("已发布 v2");
  await expect(modal).toBeVisible();
  expect(state.registryReads).toBe(reads.bots);
  expect(state.conversationReads).toBe(reads.chats);
  await page.screenshot({ path: screenshots + "/bot-editor-desktop.png" });
  await modal.getByRole("button", { name: "关闭 Bot 编辑" }).click();
  await expect(modal).not.toBeVisible();
  await expect.poll(() => state.registryReads).toBe(reads.bots + 1);
  await expect.poll(() => state.conversationReads).toBe(reads.chats + 1);
  await expect(input).toHaveValue("这段输入在编辑后继续。");
  await expect(page.getByRole("log", { name: "会话消息" })).toContainText(
    "今天先整理第一章。",
  );
  await expect(
    page.getByRole("button", { name: "Bot 更多操作" }),
  ).toBeFocused();
  await expect(page).toHaveURL(/#\/chat\/reading-chat$/);
});

test("窄屏编辑和查看均留在原页，发布失败保留草稿，Escape 可返回", async ({
  page,
}) => {
  const state = await fixture(page);
  state.failPublish = true;
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/#/chat/" + conversation.id);
  await expect(
    page.getByRole("textbox", { name: "消息", exact: true }),
  ).toBeEditable();
  await page.screenshot({
    path: screenshots + "/chat-mobile.png",
    fullPage: true,
  });
  const modal = await edit(page);
  await modal
    .getByRole("textbox", { name: "开场", exact: true })
    .fill("保留发布失败的草稿。");
  await modal.getByRole("button", { name: "发布", exact: true }).click();
  await page.getByLabel("变更理由").fill("测试失败保留");
  await page.getByRole("button", { name: "确认发布" }).click();
  await expect(
    page
      .getByRole("dialog", { name: "发布 Bot Profile", exact: true })
      .getByRole("alert"),
  ).toHaveText("发布暂不可用");
  await page.keyboard.press("Escape");
  await expect(modal).toBeVisible();
  await expect(
    modal.getByRole("textbox", { name: "开场", exact: true }),
  ).toHaveValue("保留发布失败的草稿。");
  expect(
    await modal.evaluate((node) => node.scrollWidth <= node.clientWidth),
  ).toBeTruthy();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.screenshot({ path: screenshots + "/bot-editor-mobile.png" });
  const reads = state.registryReads;
  await page.keyboard.press("Escape");
  await expect(modal).not.toBeVisible();
  expect(state.registryReads).toBe(reads);
  await page.goto("/#/organization/" + bot.id);
  await page.getByRole("button", { name: "编辑 Bot", exact: true }).click();
  await expect(modal).toBeVisible();
  await expect(page).toHaveURL(/#\/organization\/reading-bot$/);
  await expect(
    modal.getByRole("textbox", { name: "开场", exact: true }),
  ).toHaveValue("保留发布失败的草稿。");
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "版本历史", exact: true }).click();
  await expect(
    modal.getByRole("heading", { name: "版本历史", exact: true }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
});

test("真实本地 API：从加号新建 Bot，聊天中弹窗发布并保留输入", async ({
  page,
  request,
}) => {
  test.skip(
    process.env.PAO_E2E_LOCAL !== "1",
    "使用隔离 PostgreSQL 和本地 API 验收",
  );
  test.setTimeout(60000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/#/chat");
  await page
    .getByRole("button", { name: "新建 Bot 或会话", exact: true })
    .click();
  await page.getByRole("link", { name: "新建 Bot", exact: true }).click();
  const name = "聊天布局验收 Bot";
  await page.getByLabel("显示名称").fill(name);
  await page
    .getByLabel("稳定标识")
    .fill("chat-layout-" + Date.now().toString(36));
  await page.getByRole("button", { name: "下一步", exact: true }).click();
  await page
    .getByRole("textbox", { name: "开场", exact: true })
    .fill("整理本地验收笔记。");
  await page.getByRole("button", { name: "下一步", exact: true }).click();
  await page.getByRole("button", { name: "继续配置发布" }).click();
  await page.getByRole("button", { name: "发布", exact: true }).click();
  await page.getByLabel("变更理由").fill("建立界面验收成员");
  await page.getByRole("button", { name: "确认发布" }).click();
  await expect(page).toHaveURL(/#\/chat\/[a-f0-9-]+$/);
  const url = page.url();
  const input = page.getByRole("textbox", { name: "消息", exact: true });
  await input.fill("编辑完成后继续这段草稿。");
  const modal = await edit(page);
  await modal
    .getByRole("textbox", { name: "开场", exact: true })
    .fill("整理本地验收笔记，逐条记录结论。");
  await modal.getByRole("button", { name: "发布", exact: true }).click();
  await page.getByLabel("变更理由").fill("验证弹窗发布及关闭刷新");
  await page.getByRole("button", { name: "确认发布" }).click();
  await expect(modal.locator(".studio-feedback")).toHaveText("已发布 v2");
  await expect(page).toHaveURL(url);
  await page.screenshot({ path: screenshots + "/live-bot-editor.png" });
  const refreshed = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/v1/bots") &&
      response.request().method() === "GET",
  );
  await modal.getByRole("button", { name: "关闭 Bot 编辑" }).click();
  await refreshed;
  await expect(modal).not.toBeVisible();
  await expect(input).toHaveValue("编辑完成后继续这段草稿。");
  await expect(page).toHaveURL(url);
  const registry = (await (
    await request.get("/api/v1/bots")
  ).json()) as LocalBot[];
  const record = registry.find((item) => item.display_name === name)!;
  const published = (await (
    await request.get("/api/v1/bots/" + record.id + "/profile")
  ).json()) as Version;
  expect(published.version_number).toBe(2);
  await page.screenshot({ path: screenshots + "/live-chat.png" });
});
