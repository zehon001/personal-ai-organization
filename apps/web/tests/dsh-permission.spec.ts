import { expect, test, type Page } from "@playwright/test";
import { join } from "node:path";
import type { DshSettings } from "../src/core-client";

async function screenshot(page: Page, name: string) {
  const folder = process.env.PAO_E2E_SCREENSHOTS_DIR;
  if (folder)
    await page.screenshot({ path: join(folder, name), animations: "disabled" });
}

test("Studio 保存 DSH 原生权限并二次确认完全访问", async ({ page }) => {
  const botId = "permission-fixture";
  const profile = {
    role_card: { identity: { display_name: "权限验收 Bot" } },
    model: { model_profile_id: "dsh-default", dsh_permission: "read-only" },
    permissions: { project_allowlist: [] },
  };
  let draft = {
    profile,
    revision: 1,
    dirty: false,
    base_published_version_id: null as string | null,
  };
  const versions: {
    id: string;
    version_number: number;
    profile: typeof profile;
  }[] = [];
  const writes: Record<string, unknown>[] = [];
  const model = {
    provider: "fixture",
    model: "fixture-model",
    reasoning: null,
  };
  const dsh: DshSettings = {
    enabled: true,
    connected: true,
    selection: null,
    effective_selection: model,
    permission: "read-only",
    default_permission: "read-only",
    permissions: ["read-only", "workspace-write", "danger-full-access"],
    models: [
      { ...model, profile_id: "fixture-model", label: "测试模型", efforts: [] },
    ],
    message: null,
  };
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname.slice(
      "/api/v1".length,
    );
    const base = `/bots/${botId}`;
    switch (path) {
      case base:
        return route.fulfill({
          json: {
            id: botId,
            slug: botId,
            display_name: "权限验收 Bot",
            lifecycle: "draft",
          },
        });
      case `${base}/profile/draft`:
        if (route.request().method() === "PUT") {
          const body = route.request().postDataJSON();
          writes.push(body);
          draft = {
            ...draft,
            revision: draft.revision + 1,
            profile: body.profile,
            dirty: true,
          };
        }
        return route.fulfill({ json: draft });
      case `${base}/profile/versions`:
        return route.fulfill({ json: versions });
      case "/plugins/dsh-agent":
        return route.fulfill({ json: dsh });
      default:
        return route.fulfill({ json: [] });
    }
  });
  const mode = page.getByRole("combobox", { name: "权限", exact: true });
  const options = page.getByRole("listbox", { name: "权限", exact: true });
  const save = page.getByRole("button", { name: "保存本分区", exact: true });
  await page.goto(`/#/bots/${botId}/studio?section=model`);
  await expect(mode).toHaveText("只读");
  await mode.press("Enter");
  await expect(options.getByRole("option")).toHaveCount(3);
  await screenshot(page, "studio-dsh-permission-modes.png");
  await options.getByRole("option", { name: /工作区可写/ }).click();
  await save.click();
  await expect(page.getByText("已保存本分区", { exact: true })).toBeVisible();
  expect(writes).toEqual([
    {
      expected_revision: 1,
      profile: {
        ...profile,
        model: { ...profile.model, dsh_permission: "workspace-write" },
      },
    },
  ]);

  const dialog = page.getByRole("dialog", { name: "确认开启完全访问" });
  await mode.click();
  await options.getByRole("option", { name: /完全访问/ }).click();
  await expect(dialog.getByText(/包括会话工作区外的文件/)).toBeVisible();
  await screenshot(page, "studio-dsh-permission-confirmation.png");
  await dialog.getByRole("button", { name: "取消", exact: true }).click();
  await expect(mode).toHaveText("工作区可写");
  expect(writes).toHaveLength(1);

  await mode.click();
  await options.getByRole("option", { name: /完全访问/ }).click();
  await dialog.getByRole("button", { name: "确认开启", exact: true }).click();
  await save.click();
  await expect(page.getByText("已保存本分区", { exact: true })).toBeVisible();
  expect(writes[1]).toEqual({
    expected_revision: 2,
    confirm_danger_full_access: true,
    profile: {
      ...profile,
      model: { ...profile.model, dsh_permission: "danger-full-access" },
    },
  });
  await page.reload();
  await expect(mode).toHaveText("完全访问");

  await page.getByRole("button", { name: "发布", exact: true }).click();
  const publish = page.getByRole("dialog", { name: "发布 Bot Profile" });
  await expect(publish.getByText(/同步到仍开放的聊天/)).toBeVisible();
  await publish.getByLabel("变更理由").fill("浏览器验收");
  const activate = publish.getByRole("button", { name: "确认发布" });
  await expect(activate).toBeDisabled();
  await publish.getByLabel("确认完全访问作为 Bot 的默认权限").check();
  await expect(activate).toBeEnabled();

  // A subsequent publication of a high-access Profile still requires consent.
  versions.push({
    id: "published-danger",
    version_number: 1,
    profile: draft.profile,
  });
  draft = {
    ...draft,
    base_published_version_id: "published-danger",
    profile: {
      ...draft.profile,
      role_card: { identity: { display_name: "权限验收 Bot（更新）" } },
    },
  };
  await page.reload();
  await expect(page.getByText("v1", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "发布", exact: true }).click();
  await expect(publish.getByText(/同步到仍开放的聊天/)).toBeVisible();
  await expect(activate).toBeDisabled();
  await expect(
    publish.getByLabel("确认完全访问作为 Bot 的默认权限"),
  ).not.toBeChecked();
});

test("开放聊天刷新已生效的 DSH 权限并显示建立时权限", async ({ page }) => {
  const bot = {
    id: "permission-fixture",
    slug: "permission-fixture",
    display_name: "权限验收 Bot",
    description: "",
    lifecycle: "active",
  };
  const conv = {
    id: "permission-chat",
    title: "权限验收聊天",
    bot_id: bot.id,
    project_id: "test-project",
    status: "open",
    agent_state: "ready",
  };
  const session = {
    id: "permission-session",
    kind: "chat",
    conversation_id: conv.id,
    project_id: conv.project_id,
    status: "ready",
    runtime_session_ref: "session-pao-permission-fixture",
    model_profile_id: "fixture-model",
    context_snapshot: {},
    permission_snapshot: { permission: "read-only" },
    effective_permission: "read-only",
    pending_permission: null as string | null,
    permission_sync_error: null as string | null,
    last_activity_at: "2026-11-29T00:00:00.000Z",
  };
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname.slice(
      "/api/v1".length,
    );
    const data: Record<string, unknown> = {
      "/bots": [bot],
      [`/bots/${bot.id}`]: bot,
      [`/bots/${bot.id}/profile/draft`]: {
        revision: 1,
        profile: {
          role_card: { identity: { display_name: bot.display_name } },
        },
      },
      [`/bots/${bot.id}/sessions`]: [session],
      "/conversations": [conv],
      [`/conversations/${conv.id}/agent-session`]: session,
    };
    await route.fulfill({ json: data[path] ?? [] });
  });
  await page.goto(`/#/chat/${conv.id}`);
  const details = page.getByRole("region", { name: "Agent 执行详情" });
  const current = details
    .locator("dl > div")
    .filter({ hasText: "当前 DSH 权限" });
  await expect(current.getByText("只读", { exact: true })).toBeVisible();
  session.pending_permission = "workspace-write";
  session.permission_sync_error = "DSH 暂未确认权限变更";
  await expect(details.getByText("待同步权限", { exact: true })).toBeVisible();
  await expect(
    details.getByText("DSH 暂未确认权限变更", { exact: true }),
  ).toBeVisible();
  await expect(current.getByText("只读", { exact: true })).toBeVisible();
  session.effective_permission = "workspace-write";
  session.pending_permission = null;
  session.permission_sync_error = null;
  await expect(current.getByText("工作区可写", { exact: true })).toBeVisible();
  await expect(details.getByText("待同步权限", { exact: true })).toHaveCount(0);
  const initial = details.locator("dl > div").filter({ hasText: "建立时权限" });
  await expect(initial.getByText("只读", { exact: true })).toBeVisible();
  await screenshot(page, "chat-dsh-permission-live.png");

  await page.goto(`/#/bots/${bot.id}/studio?section=sessions`);
  await page.getByText(/聊天 · test-project · 就绪/).click();
  await expect(page.getByText("当前 DSH 权限", { exact: true })).toBeVisible();
  await expect(page.getByText("工作区可写", { exact: true })).toBeVisible();
  await expect(page.getByText("建立时权限", { exact: true })).toBeVisible();
});
