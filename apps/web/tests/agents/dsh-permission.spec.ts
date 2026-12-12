import { expect, test, type Page } from "@playwright/test";
import { screenshotDirectory } from "../screenshot-output";
import type { DshProfile } from "../../src/DshConnection";

const botId = "desktop-config-test";
const profiles: DshProfile[] = [
  {
    id: "profile-a",
    name: "个人",
    directory: "/synthetic/personal",
    plugin_version: "0.2.2",
    runtime_instance_id: null,
  },
  {
    id: "profile-b",
    name: "团队",
    directory: "/synthetic/team",
    plugin_version: "0.2.2",
    runtime_instance_id: null,
  },
];
const marketplace =
  "https://raw.githubusercontent.com/zehon001/dsh-plugins/main/marketplace.json";

async function stub(page: Page, initiallyOffline = false) {
  let discovery = initiallyOffline
    ? {
        profiles: [] as typeof profiles,
        issues: [
          {
            profile_id: null,
            code: "bridge/not-found",
            message: "未发现 DSH 本机会话桥接",
            action: "在 DSH Desktop 启用本机会话桥接。",
          },
        ],
        marketplace,
      }
    : { profiles, issues: [], marketplace };
  const registrations: string[] = [];
  const saves: Record<string, unknown>[] = [];
  const emptyRoute = { default_binding_id: null, backup_binding_id: null, revision: 0 };
  const bindingDirectory = {
    editable: true,
    bindings: [
      ["task-a", "项目任务专用", 3] as const,
      ["task-b", "项目任务备用", 1] as const,
    ].map(([id, display_name, version_number]) => ({
      id, enabled: true, runtime_instance_id: "task-instance",
      version: { display_name, version_number, purposes: ["task"], project_ids: ["atlas"] },
    })),
    projects: [],
    preferences: {
      chat: emptyRoute,
      task: { default_binding_id: "task-a", backup_binding_id: "task-b", revision: 4 },
    },
    allowed_dsh_permissions: [
      "read-only",
      "workspace-write",
      "danger-full-access",
    ],
  };
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname.slice(
      "/api/v1".length,
    );
    const base = `/bots/${botId}`;
    if (path === "/agent-runtime/dsh/profiles")
      return route.fulfill({ json: discovery });
    if (path === "/agent-runtime/dsh/connections") {
      const id = route.request().postDataJSON().profile_id;
      registrations.push(id);
      return route.fulfill({
        json: {
          id,
          display_name: "DSH Desktop",
          agent_type_id: "dsh.desktop",
          enabled: true,
        },
      });
    }
    if (path === "/agent-runtime/instances/profile-b/configuration") {
      return route.fulfill({
        json: {
          choices: {
            model: [
              {
                value: "dsh-default",
                label: "跟随 DSH 默认",
                thinking_levels: ["high"],
              },
              {
                value: "fixture-model",
                label: "团队模型",
                provider: "fixture",
                thinking_levels: ["low", "high"],
              },
              {
                value: "short-model",
                label: "快捷模型",
                provider: "fixture",
                thinking_levels: [],
              },
            ],
            native_permission: ["read-only", "danger-full-access"],
            default_model_label: "团队默认模型",
          },
        },
      });
    }
    if (path === `${base}/dsh-configuration/preview`)
      return route.fulfill({ json: {
        preferences: bindingDirectory.preferences,
        scope_version_id: null, current_configuration: null,
        allow_organization: true, project_ids: [], pending_task_count: 2,
      }});
    if (path === `${base}/dsh-configuration`) {
      saves.push(route.request().postDataJSON());
      return route.fulfill({ json: {} });
    }
    const data: Record<string, unknown> = {
      [base]: {
        id: botId,
        slug: botId,
        display_name: "DSH 配置验收 Bot",
        lifecycle: "active",
        default_conversation_id: "chat-test",
      },
      [`${base}/profile/draft`]: {
        revision: 1,
        profile: {
          role_card: { identity: { display_name: "DSH 配置验收 Bot" } },
        },
      },
      [`${base}/agent-runtime-bindings`]: bindingDirectory,
    };
    return route.fulfill({ json: data[path] ?? [] });
  });
  return {
    registrations,
    saves,
    makeAvailable: (registration: string | null = null) => {
      discovery = {
        profiles: [{ ...profiles[1], runtime_instance_id: registration }],
        issues: [],
        marketplace,
      };
    },
  };
}

test("Bot 编辑页选择 DSH Profile 并保存模型、档位与已确认权限", async ({
  page,
}) => {
  const { registrations, saves } = await stub(page);
  await page.goto(`/#/bots/${botId}/studio?section=bindings`);
  await page
    .getByRole("combobox", { name: "Agent", exact: true })
    .selectOption("dsh");
  await expect(
    page.getByRole("combobox", { name: "DSH Profile", exact: true }),
  ).toBeVisible();
  expect(registrations).toEqual([]);
  await page
    .getByRole("combobox", { name: "DSH Profile", exact: true })
    .selectOption("profile-b");
  await expect(page.getByText("已连接", { exact: true })).toBeVisible();
  await expect(page.getByText("项目任务专用 · v3", { exact: true })).toBeVisible();
  await expect(page.getByText("项目任务备用 · v1", { exact: true })).toBeVisible();
  await expect(page.getByText(/待执行 Agent 任务 2 项/)).toBeVisible();
  await page
    .getByRole("combobox", { name: "模型", exact: true })
    .selectOption("short-model");
  await expect(
    page.getByRole("combobox", { name: "推理强度", exact: true }),
  ).toBeDisabled();
  await page
    .getByRole("combobox", { name: "模型", exact: true })
    .selectOption("fixture-model");
  await page
    .getByRole("combobox", { name: "推理强度", exact: true })
    .selectOption("high");
  const permission = page.getByRole("combobox", {
    name: "原生会话权限",
    exact: true,
  });
  await expect(permission.getByRole("option")).toHaveText(["只读", "完全访问"]);
  await permission.selectOption("danger-full-access");
  const save = page.getByRole("button", { name: "保存运行配置" });
  await expect(save).toBeDisabled();
  await page.getByRole("checkbox", { name: /确认完全访问/ }).check();
  await save.scrollIntoViewIfNeeded();
  await page.screenshot({ path: screenshotDirectory("dsh") + "dsh-save-impact.png" });
  await save.click();
  await expect(page.getByText("运行配置已保存")).toBeVisible();
  await expect(page.getByRole("link", { name: "查看已有会话" })).toHaveAttribute(
    "href",
    "#/chat/chat-test",
  );
  await expect(page.getByRole("link", { name: "新建会话" })).toHaveAttribute("href", /chat\?bot=/);
  expect(registrations).toEqual(["profile-b"]);
  expect(saves).toEqual([
    {
      runtime_instance_id: "profile-b",
      expected_preferences_revision: 0,
      expected_scope_version_id: null,
      native_configuration: {
        adapter_config_version: 1,
        model: "fixture-model",
        provider: "fixture",
        thinking_level: "high",
        native_permission: "danger-full-access",
      },
      confirm_high_permission: true,
    },
  ]);
});

test("未发现桥接时显示操作和正式索引，重试后自动连接唯一 Profile", async ({
  page,
}) => {
  const fixture = await stub(page, true);
  await page.goto(`/#/bots/${botId}/studio?section=bindings`);
  await page
    .getByRole("combobox", { name: "Agent", exact: true })
    .selectOption("dsh");
  await expect(page.getByText("未发现 DSH 本机会话桥接")).toBeVisible();
  await expect(
    page.getByRole("link", { name: "DSH 正式市场索引" }),
  ).toHaveAttribute("href", marketplace);
  await expect(
    page.getByRole("link", { name: "插件", exact: true }),
  ).toHaveCount(0);
  fixture.makeAvailable();
  await page.getByRole("button", { name: "重新检测" }).click();
  await expect(page.getByText("已连接", { exact: true })).toBeVisible();
  await expect(
    page.getByRole("combobox", { name: "DSH Profile", exact: true }),
  ).toHaveCount(0);
  expect(fixture.registrations).toEqual(["profile-b"]);
  await page.screenshot({
    path: screenshotDirectory("dsh") + "bot-dsh-single-profile.png",
  });
});

test("页面重新检测时保留已移除的登记状态", async ({ page }) => {
  const fixture = await stub(page);
  fixture.makeAvailable("profile-b");
  await page.goto(`/#/bots/${botId}/studio?section=bindings`);
  await page
    .getByRole("combobox", { name: "Agent", exact: true })
    .selectOption("dsh");
  await expect(page.getByText("已连接", { exact: true })).toBeVisible();
  fixture.makeAvailable();
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(
    page.getByRole("button", { name: "连接 团队", exact: true }),
  ).toBeVisible();
  expect(fixture.registrations).toEqual([]);
});
