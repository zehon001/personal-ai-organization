import { expect, test, type BrowserContext } from "@playwright/test";
import { screenshotDirectory } from "./screenshot-output";
import type { DshBinding, DshProfile } from "../src/DshConnection";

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

function savedBinding(id: string, model: string, thinking: string | null) {
  return {
    id,
    runtime_instance_id: "profile-b",
    enabled: true,
    version: {
      id: `${id}-v1`,
      version_number: 1,
      display_name: `绑定 ${id.toUpperCase()}`,
      purposes: ["chat"],
      project_ids: [],
      allow_organization: true,
      native_configuration: {
        adapter_config_version: 1,
        model,
        thinking_level: thinking,
        native_permission: "read-only",
      },
    },
  } satisfies DshBinding & { version: { id: string; display_name: string } };
}

async function stub(context: BrowserContext, initiallyOffline = false) {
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
  const catalogs: string[] = [];
  const bindingDirectory = {
    editable: true,
    bindings: [] as ReturnType<typeof savedBinding>[],
    projects: [],
    preferences: {
      default_binding_id: null as string | null,
      backup_binding_id: null,
      revision: 0,
    },
    allowed_dsh_permissions: [
      "read-only",
      "workspace-write",
      "danger-full-access",
    ],
  };
  await context.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname.slice(
      "/api/v1".length,
    );
    const base = `/bots/${botId}`;
    if (path === "/agent-runtime/dsh/profiles")
      return route.fulfill({ json: discovery });
    if (path === "/agent-runtime/dsh/connections") {
      const profileId: string = route.request().postDataJSON().profile_id;
      const id = registrations.includes(profileId)
        ? `${profileId}-new`
        : profileId;
      registrations.push(profileId);
      discovery = {
        ...discovery,
        profiles: discovery.profiles.map((profile) =>
          profile.id === profileId
            ? { ...profile, runtime_instance_id: id }
            : profile,
        ),
      };
      return route.fulfill({
        json: {
          id,
          display_name: "DSH Desktop",
          agent_type_id: "dsh.desktop",
          enabled: true,
        },
      });
    }
    if (path === "/agent-runtime/instances") {
      return route.fulfill({
        json: discovery.profiles.flatMap((profile) =>
          profile.runtime_instance_id
            ? [
                {
                  id: profile.runtime_instance_id,
                  display_name: `DSH Desktop · ${profile.name}`,
                  enabled: true,
                  dsh_profile_id: profile.id,
                  agent_type_id: "dsh.desktop",
                  revision: 2,
                  declared_capabilities: {},
                  effective_capabilities: {},
                  health: { status: "unknown", reason: "not_checked" },
                },
              ]
            : [],
        ),
      });
    }
    const instance = path.match(
      /^\/agent-runtime\/instances\/([^/]+)(?:\/(.*))?$/,
    );
    if (instance && route.request().method() === "DELETE") {
      discovery = {
        ...discovery,
        profiles: discovery.profiles.map((profile) =>
          profile.runtime_instance_id === instance[1]
            ? { ...profile, runtime_instance_id: null }
            : profile,
        ),
      };
      return route.fulfill({ json: { preserved: false } });
    }
    if (instance?.[2] === "dependencies") {
      return route.fulfill({
        json: {
          bots: [],
          tasks: [],
          unsettled_sessions: 0,
          has_history: false,
          has_hidden_tasks: false,
        },
      });
    }
    if (instance?.[2] === "configuration") {
      catalogs.push(instance[1]);
      if (
        !discovery.profiles.some(
          (profile) => profile.runtime_instance_id === instance[1],
        )
      ) {
        return route.fulfill({
          status: 404,
          json: { detail: "未找到运行实例" },
        });
      }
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
    if (path === `${base}/dsh-configuration`) {
      saves.push(route.request().postDataJSON());
      return route.fulfill({ json: {} });
    }
    if (path === `${base}/agent-runtime-preferences`) {
      const { default_binding_id, backup_binding_id, expected_revision } = route
        .request()
        .postDataJSON();
      bindingDirectory.preferences = {
        default_binding_id,
        backup_binding_id,
        revision: expected_revision + 1,
      };
      return route.fulfill({ json: bindingDirectory.preferences });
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
    catalogs,
    bindings: bindingDirectory,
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
  context,
}) => {
  const { registrations, saves } = await stub(context);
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
  await save.click();
  await expect(page.getByText("运行配置已保存")).toBeVisible();
  await expect(page.getByRole("link", { name: "打开聊天" })).toHaveAttribute(
    "href",
    "#/chat/chat-test",
  );
  expect(registrations).toEqual(["profile-b"]);
  expect(saves).toEqual([
    {
      runtime_instance_id: "profile-b",
      expected_preferences_revision: 0,
      expected_binding_revision: 0,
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
  context,
}) => {
  const fixture = await stub(context, true);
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

test("同一连接切换两个 v1 默认绑定后按新绑定显示并提交", async ({
  page,
  context,
}) => {
  const fixture = await stub(context);
  fixture.makeAvailable("profile-b");
  fixture.bindings.bindings = [
    savedBinding("a", "fixture-model", "high"),
    savedBinding("b", "short-model", null),
  ];
  fixture.bindings.preferences = {
    default_binding_id: "a",
    backup_binding_id: null,
    revision: 1,
  };
  await page.goto(`/#/bots/${botId}/studio?section=bindings`);
  const model = page.getByRole("combobox", { name: "模型", exact: true });
  await expect(model).toHaveValue("fixture-model");
  await page.getByText("运行绑定与版本", { exact: true }).click();
  await page
    .getByRole("combobox", { name: "默认绑定", exact: true })
    .selectOption("b");
  await page.getByRole("button", { name: "保存运行选择" }).click();
  await expect(model).toHaveValue("short-model");
  await expect(
    page.getByRole("combobox", { name: "推理强度", exact: true }),
  ).toBeDisabled();
  await page.getByRole("button", { name: "保存运行配置" }).click();
  await expect(page.getByText("运行配置已保存")).toBeVisible();
  expect(fixture.saves).toEqual([
    {
      runtime_instance_id: "profile-b",
      expected_preferences_revision: 2,
      expected_binding_revision: 1,
      native_configuration: {
        adapter_config_version: 1,
        model: "short-model",
        provider: "fixture",
        thinking_level: null,
        native_permission: "read-only",
      },
      confirm_high_permission: false,
    },
  ]);
  await page.screenshot({
    path: screenshotDirectory("dsh") + "dsh-default-binding-v1-switch.png",
  });
});

test("另一标签页移除自动登记后，重新检测可按新实例连接", async ({
  page,
  context,
}) => {
  const fixture = await stub(context);
  fixture.makeAvailable();
  await page.goto(`/#/bots/${botId}/studio?section=bindings`);
  await page
    .getByRole("combobox", { name: "Agent", exact: true })
    .selectOption("dsh");
  await expect(page.getByText("已连接", { exact: true })).toBeVisible();
  expect(fixture.registrations).toEqual(["profile-b"]);
  const registry = await context.newPage();
  await registry.goto("/#/runtime");
  await registry.getByRole("button", { name: "移除连接", exact: true }).click();
  await registry
    .getByRole("button", { name: "确认移除连接", exact: true })
    .click();
  await expect(
    registry.getByText("暂无运行连接", { exact: true }),
  ).toBeVisible();
  await page.bringToFront();
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  const reconnect = page.getByRole("button", {
    name: "连接 团队",
    exact: true,
  });
  await expect(reconnect).toBeVisible();
  await expect(page.getByText("未找到运行实例")).toHaveCount(0);
  const catalogs = fixture.catalogs.length;
  const rechecked = page.waitForResponse((response) =>
    response.url().endsWith("/agent-runtime/dsh/profiles"),
  );
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await rechecked;
  await expect(reconnect).toBeVisible();
  expect(fixture.catalogs).toHaveLength(catalogs);
  await page.screenshot({
    path: screenshotDirectory("dsh") + "dsh-removed-reconnect.png",
  });
  await reconnect.click();
  await expect(page.getByText("已连接", { exact: true })).toBeVisible();
  expect(fixture.catalogs.at(-1)).toBe("profile-b-new");
  expect(fixture.registrations).toEqual(["profile-b", "profile-b"]);
});
