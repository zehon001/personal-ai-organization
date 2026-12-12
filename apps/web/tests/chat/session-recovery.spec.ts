import { expect, test } from "@playwright/test";
import type { AgentSession, Conv, LocalBot, Msg } from "../../src/core-client";

const stamp = "2026-11-29T02:00:00Z";
const bot: LocalBot = {
  id: "global-bot",
  slug: "global-bot",
  display_name: "读书笔记 Bot",
  description: "整理读书笔记",
  lifecycle: "active",
  current_profile_version_id: "profile-v1",
  default_conversation_id: "default-chat",
};
const conv: Conv = {
  id: "default-chat",
  title: "与读书笔记 Bot 聊天",
  status: "open",
  bot_id: bot.id,
  project_id: null,
  scope: "organization",
  is_default: true,
  profile_version_id: "profile-v1",
  agent_state: "ready",
};
const profile = {
  role_card: { identity: { slug: bot.slug, display_name: bot.display_name } },
  permissions: { project_allowlist: [] },
};
const version = {
  id: "profile-v1",
  profile,
  version_number: 1,
  status: "published",
  default_conversation_id: conv.id,
};

test("首发无项目 Bot 预检后打开默认聊天，也能另建组织会话", async ({ page }) => {
  let registry: LocalBot | undefined;
  const conversations: Conv[] = [];
  let manualCreations = 0;
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    if (path === "/api/v1/bots" && method === "POST") {
      expect(request.postDataJSON()).toMatchObject({ slug: bot.slug });
      registry = {
        ...bot,
        lifecycle: "draft",
        current_profile_version_id: null,
        default_conversation_id: null,
      };
      return route.fulfill({ status: 201, json: registry });
    }
    if (path === "/api/v1/bots") return route.fulfill({ json: registry ? [registry] : [] });
    const botPath = "/api/v1/bots/" + bot.id;
    if (path === botPath) return route.fulfill({ json: registry });
    if (path === botPath + "/profile/draft")
      return route.fulfill({ json: { profile, revision: 1, dirty: false, base_published_version_id: registry?.current_profile_version_id ?? null } });
    if (path === botPath + "/profile/publish") {
      registry = bot;
      conversations.push(conv);
      return route.fulfill({ json: version });
    }
    if (path === botPath + "/profile") return route.fulfill({ json: version });
    if (path === botPath + "/agent-runtime-preflight")
      return route.fulfill({ json: { binding_id: "example-binding", model: "synthetic", error: null } });
    if (path === botPath + "/agent-runtime-bindings")
      return route.fulfill({ json: { preferences: { chat: {} }, bindings: [] } });
    if (path === "/api/v1/conversations" && method === "POST") {
      expect(request.postDataJSON()).toMatchObject({
        bot_id: bot.id,
        scope: "organization",
        project_id: null,
      });
      manualCreations++;
      const other = { ...conv, id: "extra-chat", title: "另开读书笔记", is_default: false };
      conversations.push(other);
      return route.fulfill({ status: 201, json: other });
    }
    if (path === "/api/v1/conversations") return route.fulfill({ json: conversations });
    if (path.endsWith("/agent-session")) return route.fulfill({ json: null });
    if (path.endsWith("/stream")) return route.fulfill({ contentType: "text/event-stream", body: ": connected\n\n" });
    return route.fulfill({ json: [] });
  });

  await page.goto("/#/chat");
  await page.getByRole("button", { name: "新建 Bot 或会话", exact: true }).click();
  await page.getByRole("link", { name: "新建 Bot", exact: true }).click();
  await page.getByLabel("显示名称").fill(bot.display_name);
  await page.getByLabel("开场与职责").fill("帮我整理读书笔记。");
  await page.getByText("高级选项", { exact: true }).click();
  await page.getByLabel("稳定标识").fill(bot.slug);
  await page.getByRole("button", { name: "保存草稿", exact: true }).click();
  await page.getByRole("button", { name: "发布角色", exact: true }).click();
  await page.getByLabel("变更理由").fill("初次发布");
  await page.getByRole("button", { name: "确认发布" }).click();
  await page.getByRole("button", { name: "打开组织聊天", exact: true }).click();
  await expect(page).toHaveURL(/#\/chat\/default-chat$/);
  await expect(page.locator(".chat-top")).toContainText(/与读书笔记 Bot 聊天 · 组织全局/);
  await expect(page.getByRole("textbox", { name: "消息", exact: true })).toBeEditable();
  expect(manualCreations).toBe(0);

  await page.getByRole("button", { name: "新建 Bot 或会话", exact: true }).click();
  await page.getByRole("button", { name: "新建会话", exact: true }).click();
  await expect(page.getByLabel("会话范围")).toHaveValue("");
  await expect(page.getByLabel("会话范围").locator("option")).toHaveText(["组织全局"]);
  await page.getByLabel("会话名称").fill("另开读书笔记");
  await page.getByRole("button", { name: "创建会话", exact: true }).click();
  await expect(page).toHaveURL(/#\/chat\/extra-chat$/);
  expect(manualCreations).toBe(1);
});

test("外部归档需要重置且保留草稿，结果未知时禁止再次发送", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  let session: AgentSession = {
    id: "agent-original",
    bot_id: conv.bot_id,
    conversation_id: conv.id,
    kind: "chat",
    task_run_id: null,
    project_id: null,
    native_session_id: "native-original",
    status: "ready",
    last_activity_at: stamp,
    profile_version_id: version.id,
    model: "dsh-default",
    runtime_adapter: "dsh-desktop",
    generation: 1,
    resume_supported: true,
    failure_summary: null,
    permission_snapshot: { permission: "read-only" },
    context_snapshot: {},
  };
  const history: Msg[] = [{
    id: "historical-message",
    sequence: 1,
    sender_type: "owner",
    sender_id: "owner",
    content: { text: "昨天的读书笔记。" },
    created_at: stamp,
  }];
  let sends = 0;
  let retries = 0;
  let finishSend = () => {};
  const delivery = new Promise<void>((resolve) => { finishSend = resolve; });
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    switch (path) {
      case "/api/v1/bots": return route.fulfill({ json: [bot] });
      case "/api/v1/bots/mention-picker":
        return route.fulfill({ json: [{ ...bot, model_available: true, vision: false }] });
      case "/api/v1/conversations": return route.fulfill({ json: [conv] });
      case "/api/v1/bots/" + bot.id + "/profile": return route.fulfill({ json: version });
      case "/api/v1/conversations/" + conv.id + "/stream":
        return route.fulfill({ contentType: "text/event-stream", body: ": connected\n\n" });
      case "/api/v1/conversations/" + conv.id + "/agent-session":
        return route.fulfill({ json: session });
      case "/api/v1/conversations/" + conv.id + "/reset-agent-context":
        retries++;
        session = { ...session, id: "agent-successor", native_session_id: null, status: "ready", generation: 2 };
        return route.fulfill({ json: session });
      case "/api/v1/conversations/" + conv.id + "/messages":
        if (request.method() === "POST") {
          sends++;
          const body = request.postDataJSON();
          await delivery;
          const message = {
            ...history[0],
            id: "after-recovery",
            sequence: 2,
            content: { text: body.content_json[0].text },
          };
          history.push(message);
          session = { ...session, native_session_id: "native-successor", status: "ready" };
          return route.fulfill({ status: 201, json: message });
        }
        return route.fulfill({ json: history.filter((m) => m.sequence > Number(url.searchParams.get("after"))) });
      default: return route.fulfill({ json: [] });
    }
  });

  await page.goto("/#/chat/" + conv.id);
  const log = page.getByRole("log", { name: "会话消息" });
  const draft = page.getByRole("textbox", { name: "消息", exact: true });
  const send = page.getByRole("button", { name: "发送消息", exact: true });
  await expect(log).toContainText("昨天的读书笔记。");
  await draft.fill("继续整理下一章。");
  session = { ...session, status: "archived" };
  await expect(page.getByText("原生 Agent 会话已归档", { exact: true })).toBeVisible({ timeout: 7500 });
  await expect(send).toBeDisabled();
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "重置 Agent 上下文", exact: true }).first().click();
  await expect.poll(() => retries).toBe(1);
  await expect(draft).toHaveValue("继续整理下一章。");
  await page.reload();
  await expect(draft).toHaveValue("继续整理下一章。");

  await send.click();
  await expect.poll(() => sends).toBe(1);
  await draft.fill("保留这段草稿。");
  finishSend();
  await expect(log).toContainText("继续整理下一章。");
  await expect(log).toContainText("昨天的读书笔记。");
  await expect(page.getByText("Agent 就绪", { exact: true })).toBeVisible();
  await expect(page.getByText("桌面 DSH 连接失败，请重试。", { exact: true })).toHaveCount(0);
  await expect(draft).toHaveValue("保留这段草稿。");
  session = { ...session, status: "unknown_outcome" };
  await expect(page.getByText("Agent 执行结果待核验", { exact: true })).toBeVisible({ timeout: 7500 });
  await expect(send).toBeDisabled();
  await expect(draft).toHaveValue("保留这段草稿。");
  expect(sends).toBe(1);
  expect(retries).toBe(1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(375);
});
