import { expect, test } from "@playwright/test";
import { join } from "node:path";
import type { DshSettings } from "../src/core-client";

test("Studio 保存 DSH 原生权限并二次确认完全访问", async ({ page }) => {
  const botId = "permission-fixture";
  const profile = {
    identity: { display_name: "权限验收 Bot" },
    model: { model_profile_id: "dsh-default", dsh_permission: "read-only" },
    permissions: { project_allowlist: [] },
  };
  let draft = {
    profile,
    revision: 1,
    dirty: false,
    base_published_version_id: null,
  };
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
      case "/plugins/dsh-agent":
        return route.fulfill({ json: dsh });
      default:
        return route.fulfill({ json: [] });
    }
  });
  const screenshot = async (name: string) => {
    const folder = process.env.PAO_E2E_SCREENSHOTS_DIR;
    if (folder)
      await page.screenshot({
        path: join(folder, name),
        animations: "disabled",
      });
  };
  const mode = page.getByRole("combobox", { name: "权限", exact: true });
  const options = page.getByRole("listbox", { name: "权限", exact: true });
  const save = page.getByRole("button", { name: "保存本分区", exact: true });
  await page.goto(`/#/bots/${botId}/studio?section=model`);
  await expect(mode).toHaveText("只读");
  await mode.press("Enter");
  await expect(options.getByRole("option")).toHaveCount(3);
  await screenshot("studio-dsh-permission-modes.png");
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
  await screenshot("studio-dsh-permission-confirmation.png");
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
  await publish.getByLabel("变更理由").fill("浏览器验收");
  const activate = publish.getByRole("button", { name: "确认发布" });
  await expect(activate).toBeDisabled();
  await publish.getByLabel("确认完全访问作为 Bot 的默认权限").check();
  await expect(activate).toBeEnabled();
});
