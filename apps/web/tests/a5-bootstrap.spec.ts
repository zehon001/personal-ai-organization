import { mkdirSync } from "node:fs";
import {
  expect,
  test,
  type APIRequestContext,
  type Page,
} from "@playwright/test";

const mode = process.env.PAO_E2E_A5_MODE;
const screens = process.env.PAO_E2E_SCREENSHOTS_DIR;
const base = "/api/v1/";

async function get<T>(request: APIRequestContext, path: string) {
  const response = await request.get(base + path);
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json() as Promise<T>;
}

async function capture(page: Page, name: string) {
  if (!screens) return;
  mkdirSync(screens, { recursive: true });
  await page.screenshot({
    path: screens + "/" + name + ".png",
    animations: "disabled",
  });
}

test("空白组织从创建项目到 Agent Worker 交付", async ({ page, request }) => {
  test.skip(mode !== "blank");
  test.setTimeout(150000);
  page.setDefaultTimeout(12000);
  expect(await get(request, "projects")).toEqual([]);
  expect(await get(request, "bots")).toEqual([]);
  expect(await get(request, "agent-runtime/instances")).toEqual([]);
  await page.goto("/#/overview");
  await expect(
    page.getByRole("heading", { name: "开始设置组织" }),
  ).toBeVisible();
  await capture(page, "a5-blank-overview");

  const projectTitle = "A5 科普剪辑项目";
  await page.getByRole("link", { name: "创建项目" }).click();
  await page.getByLabel("项目名称").fill(projectTitle);
  await page.getByRole("button", { name: "创建项目", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "项目成员授权" }),
  ).toBeVisible();
  const project = (await get<{ id: string }[]>(request, "projects"))[0];
  expect(project.id).toMatch(/^[0-9a-f-]{36}$/);
  await page.goto("/#/bots/new/studio?return=projects");
  await page.getByLabel("显示名称").fill("A5 科普资料成员");
  await page.getByLabel("稳定标识").fill("science-curator");
  await page.getByRole("button", { name: "下一步" }).click();
  await page.getByLabel("开场").fill("整理科普材料，写明来源与要核实的信息。");
  await page.getByRole("button", { name: "下一步" }).click();
  await page.getByRole("button", { name: "保存草稿" }).click();
  await expect(page).toHaveURL(/#\/bots\/[0-9a-f-]+\/studio\?/);
  const bot = page.url().match(/#\/bots\/([0-9a-f-]+)\/studio/)![1];
  const studio = "/#/bots/" + bot + "/studio";
  await page.goto(studio + "?section=permissions");
  await page.getByRole("checkbox", { name: projectTitle }).check();
  await page.getByRole("button", { name: "发布", exact: true }).click();
  const publish = page.getByRole("dialog", { name: "发布 Bot Profile" });
  await publish.getByLabel("变更理由").fill("发布角色与项目范围上限");
  await publish.getByRole("button", { name: "确认发布" }).click();
  await expect(page).toHaveURL(/#\/chat\//);
  expect(await get(request, "projects?bot_id=" + bot)).toEqual([]);

  await page.goto("/#/projects");
  await page.getByRole("combobox", { name: "选择成员" }).selectOption(bot);
  await page.getByLabel("授权理由").fill("允许整理项目资料");
  await page.getByRole("button", { name: "授予项目访问" }).click();
  await expect(page.getByText("可访问", { exact: true })).toBeVisible();
  await capture(page, "a5-project-acl");

  await page.goto(studio + "?section=workspace");
  await expect(page.getByRole("heading", { name: "Bot 工作区" })).toBeVisible();
  const state = await get<{ binding: { status: string } }>(
    request,
    `bots/${bot}/workspace`,
  );
  if (state.binding.status === "provisioning") {
    await page.getByRole("button", { name: "创建工作区" }).click();
  }
  await expect
    .poll(
      async () =>
        (
          await get<{ binding: { status: string } }>(
            request,
            `bots/${bot}/workspace`,
          )
        ).binding.status,
    )
    .toBe("ready");

  await page.goto("/#/chat");
  await page.getByRole("button", { name: "新建 Bot 或会话" }).click();
  await page.getByRole("button", { name: "新建会话", exact: true }).click();
  await page
    .getByRole("combobox", { name: "会话范围" })
    .selectOption(project.id);
  await page.getByLabel("会话名称").fill("科普项目对话");
  await page.getByRole("button", { name: "创建会话" }).click();
  await expect(page).toHaveURL(/#\/chat\//);
  const chatUrl = page.url();
  await page
    .getByRole("textbox", { name: "消息", exact: true })
    .fill("这条消息用于核对空白组织的项目聊天。");
  await page.getByRole("button", { name: "发送消息", exact: true }).click();
  await expect(
    page.getByRole("log", { name: "会话消息" }).getByText(/请为此成员配置/),
  ).toBeVisible();

  await page.goto("/#/runtime");
  await expect(
    page.getByText("暂无运行连接", { exact: true }),
  ).toBeVisible();
  await page.getByText("登记其他本机 Agent", { exact: true }).click();
  await page
    .getByRole("combobox", { name: "Agent 类型" })
    .selectOption("pao.turn_based");
  await page.getByLabel("实例标识").fill("a5-controlled");
  await page.getByLabel("显示名称").fill("A5 受控逐轮实例");
  await page.getByRole("button", { name: "登记实例" }).click();
  await expect(
    page.getByRole("heading", { name: "A5 受控逐轮实例" }),
  ).toBeVisible();
  const instances = await get<{ id: string }[]>(
    request,
    "agent-runtime/instances",
  );
  expect(instances).toHaveLength(1);

  await page.goto(studio + "?section=bindings");
  await page.getByRole("button", { name: "新增运行绑定" }).click();
  await page.getByLabel("绑定名称").fill("A5 科普项目绑定");
  await page
    .getByRole("combobox", { name: "运行实例", exact: true })
    .selectOption(instances[0].id);
  await page.getByRole("checkbox", { name: "任务", exact: true }).check();
  await page.getByRole("checkbox", { name: projectTitle, exact: true }).check();
  await page.getByLabel("变更说明").fill("授权本机受控 Chat 和 Task");
  await page.getByRole("button", { name: "创建运行绑定", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "A5 科普项目绑定" }),
  ).toBeVisible();
  const bind = await get<{
    bindings: { id: string }[];
    preferences: Record<"chat" | "task", { default_binding_id: string | null }>;
  }>(request, `bots/${bot}/agent-runtime-bindings`);
  for (const purpose of ["chat", "task"] as const) {
    const label = purpose === "chat" ? "聊天" : "任务";
    if (!bind.preferences[purpose].default_binding_id) {
      await page.getByRole("combobox", { name: label + "默认绑定", exact: true })
        .selectOption(bind.bindings[0].id);
      await page.getByRole("button", { name: "保存" + label + "运行选择" }).click();
    }
    await expect.poll(async () =>
      (await get<typeof bind>(request, `bots/${bot}/agent-runtime-bindings`))
        .preferences[purpose].default_binding_id,
    ).toBe(bind.bindings[0].id);
  }

  await page.goto(chatUrl);
  await page
    .getByRole("textbox", { name: "消息", exact: true })
    .fill("请开始科普项目的合成交付。");
  await page.getByRole("button", { name: "发送消息", exact: true }).click();
  await expect(
    page.getByRole("log", { name: "会话消息" }).getByText(/受控逐轮回执/),
  ).toBeVisible();
  await capture(page, "a5-blank-chat");

  await page.goto("/#/tasks");
  await page.getByText("创建任务", { exact: true }).click();
  await page.getByRole("combobox", { name: "项目", exact: true }).selectOption({ label: projectTitle });
  await page.getByLabel("标题", { exact: true }).fill("整理科普卡片");
  await page
    .getByLabel("任务目标", { exact: true })
    .fill("生成合成材料的正文与来源摘要。");
  await page.getByRole("button", { name: "提交任务" }).click();
  await expect(page).toHaveURL(/#\/tasks\/[-\w]+/);
  await expect(page.getByText("已完成", { exact: true }).first()).toBeVisible({
    timeout: 20000,
  });
  const task = page.url().split("/").at(-1)!;
  const result = await get<{
    artifacts: { content: string; checksum: string }[];
    runs: { agent_invocation_id: string }[];
  }>(request, "tasks/" + task);
  expect(result.artifacts[0].content).toContain("受控逐轮");
  expect(result.artifacts[0].checksum).toMatch(/^[0-9a-f]{64}$/);
  expect(result.runs[0].agent_invocation_id).toBeTruthy();
  await page.getByText("运行记录 · turn-based", { exact: true }).click();
  await capture(page, "a5-blank-task-artifact");
  expect(await get(request, "domain-extensions")).toEqual([]);
  expect(
    (await get<{ id: string }[]>(request, "capabilities")).map(({ id }) => id),
  ).toEqual([
    "project.qa.lookup",
    "project.qa.confirm",
    "document.excerpt",
    "document.text_excerpt",
    "project.progress",
  ]);
});

test("独立组织安装、重放、升级、停用、恢复及卸载演示包", async ({
  page,
  request,
}) => {
  test.skip(mode !== "pack");
  test.setTimeout(120000);
  page.setDefaultTimeout(12000);
  const slug = "personal-organization-demo";
  expect(await get(request, "projects")).toEqual([]);
  await page.goto("/#/settings");
  await page.getByRole("button", { name: "预览演示包" }).click();
  await expect(page.getByText("合成项目手记", { exact: true })).toBeVisible();
  await capture(page, "a5-pack-preview");
  await page.getByLabel("操作理由").fill("确认安装受控例子");
  const original = page.waitForRequest(
    (item) =>
      item.url().endsWith(`/demo-packs/${slug}/install`) &&
      item.method() === "POST",
  );
  await page.getByRole("button", { name: "安装演示包" }).click();
  const command = await original;
  await expect(page.getByText("已安装 · v1", { exact: true })).toBeVisible();
  const replay = await request.post(command.url(), {
    data: command.postDataJSON(),
    headers: { "Idempotency-Key": command.headers()["idempotency-key"] },
  });
  expect(replay.ok()).toBeTruthy();
  expect((await replay.json()).revision).toBe(1);
  const members = await get<{ id: string; slug: string }[]>(request, "bots");
  expect(members).toHaveLength(4);
  expect(await get(request, "agent-runtime/instances")).toEqual([]);
  expect(await get(request, "domain-extensions")).toEqual([]);
  const bot = members.find((item) => item.slug === "demo-dolphin-reporter")!;
  const before = await get<{ resource_id: string; item_key: string }[]>(
    request,
    `demo-packs/${slug}/items`,
  );

  await page.goto(`/#/bots/${bot.id}/studio?section=behavior_norms`);
  await page
    .getByRole("textbox", { name: "前言", exact: true })
    .fill("Owner 修改的复核顺序。");
  await page.getByRole("button", { name: "发布", exact: true }).click();
  const modal = page.getByRole("dialog", { name: "发布 Bot Profile" });
  await modal.getByLabel("变更理由").fill("保存独立的 Owner 编辑");
  await modal.getByRole("button", { name: "确认发布" }).click();
  await expect(page.getByText("已发布 v2", { exact: true })).toBeVisible();
  const edit = await get<{ id: string }>(request, `bots/${bot.id}/profile`);

  await page.goto("/#/settings");
  await page.getByRole("combobox", { name: "演示包版本" }).selectOption("2");
  await page.getByRole("button", { name: "预览演示包" }).click();
  await expect(page.getByText("合成交接记录", { exact: true })).toBeVisible();
  await page.getByLabel("操作理由").fill("仅追加版本二的文档");
  await page.getByRole("button", { name: "升级演示包" }).click();
  await expect(page.getByText("已安装 · v2", { exact: true })).toBeVisible();
  const after = await get<typeof before>(request, `demo-packs/${slug}/items`);
  expect(after).toHaveLength(before.length + 1);
  expect(after).toEqual(expect.arrayContaining(before));
  for (const [action, label] of [
    ["停用演示包", "已停用 · v2"],
    ["恢复演示包", "已安装 · v2"],
    ["卸载演示包", "已卸载 · v2"],
  ]) {
    await page.getByLabel("操作理由").fill("验证 " + action);
    await page.getByRole("button", { name: action, exact: true }).click();
    await expect(page.getByText(label, { exact: true })).toBeVisible();
  }
  await capture(page, "a5-pack-uninstalled");
  expect(
    (await get<{ id: string }>(request, `bots/${bot.id}/profile`)).id,
  ).toBe(edit.id);
  await page.getByRole("button", { name: "预览演示包" }).click();
  await page.getByLabel("操作理由").fill("恢复同一批来源");
  await page.getByRole("button", { name: "安装演示包" }).click();
  await expect(page.getByText("已安装 · v2", { exact: true })).toBeVisible();
  expect(await get(request, `demo-packs/${slug}/items`)).toEqual(after);

  await page.goto("/#/knowledge?tab=integrations");
  await expect(page.getByText("暂无可选集成")).toBeVisible();
  await expect(page.getByRole("button", { name: "报表与调查" })).toHaveCount(0);
  await capture(page, "a5-pack-integrations");
});
