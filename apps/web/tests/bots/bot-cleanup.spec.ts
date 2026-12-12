import { expect, test } from "@playwright/test";

test("归档成员移出日常入口，旧会话与成员详情仍可读取", async ({ page }) => {
  const active = {
    id: "current-bot",
    slug: "personal-assistant",
    display_name: "保留助手",
    description: "保留的成员",
    lifecycle: "active",
    current_profile_version_id: "current-v1",
  };
  const archived = {
    ...active,
    id: "archived-bot",
    slug: "old-acceptance",
    display_name: "旧验收成员",
    lifecycle: "archived",
  };
  const chats = [archived, active].map((bot) => ({
    id: "chat-" + bot.id,
    title: bot.display_name + "的会话",
    bot_id: bot.id,
    scope: "organization",
    project_id: null,
    status: "open",
    profile_version_id: "current-v1",
  }));
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname.replace(
      "/api/v1/",
      "",
    );
    if (path === "bots") return route.fulfill({ json: [archived, active] });
    if (path === "conversations") return route.fulfill({ json: chats });
    if (path.endsWith("/profile"))
      return route.fulfill({
        json: {
          id: "current-v1",
          version_number: 1,
          profile: { role_card: { identity: { display_name: "保留的身份" } } },
        },
      });
    if (path.endsWith("/messages"))
      return route.fulfill({
        json: [
          {
            id: path.split("/")[1] + "-message",
            sequence: 1,
            sender_type: "owner",
            sender_id: "owner",
            content: { text: "历史消息继续保留。" },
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
    if (path === "approvals/summary")
      return route.fulfill({ json: { pending: 0 } });
    return route.fulfill({ json: [] });
  });
  await page.goto("/#/chat");
  const members = page.locator(".chat-members");
  await expect(members.getByRole("link")).toHaveCount(1);
  await expect(members).toContainText(active.display_name);
  await expect(members).not.toContainText(archived.display_name);
  await expect(page.locator(".chat-top")).toContainText(
    active.display_name + "的会话",
  );
  await page.locator(".chat-recent summary").click();
  await expect(page.locator(".chat-recent").getByRole("link")).toHaveCount(1);
  const archivedChats = page.locator(".chat-history");
  await expect(archivedChats.getByRole("link")).toHaveCount(0);
  await archivedChats.locator("summary").click();
  await archivedChats.getByRole("link", { name: /旧验收成员的会话/ }).click();
  await expect(page.getByRole("log", { name: "会话消息" })).toContainText(
    "历史消息继续保留。",
  );

  await page.goto("/#/organization");
  await expect(page.locator(".org-card")).toHaveCount(1);
  await expect(page.locator(".org-card")).toContainText(active.display_name);
  await page.goto("/#/overview");
  await expect(
    page.getByRole("link", { name: /组织成员.*已登记成员/ }).locator("strong"),
  ).toHaveText("1");

  await page.goto("/#/bots/new/studio");
  const copy = page.getByText("从已有 Bot 复制", { exact: true });
  await copy.click();
  const sources = page.locator(".wizard-options").filter({ has: copy });
  await expect(sources.getByRole("link")).toHaveCount(1);
  await expect(sources).not.toContainText(archived.display_name);

  await page.goto("/#/chat/" + chats[0].id);
  await expect(page.getByRole("log", { name: "会话消息" })).toContainText(
    "历史消息继续保留。",
  );
  await expect(
    page.getByText("该 Bot 已归档。可以查看会话历史。", { exact: true }),
  ).toBeVisible();
  await page.goto("/#/organization/" + archived.id);
  await expect(
    page.getByRole("heading", { name: archived.display_name, exact: true }),
  ).toBeVisible();
});
