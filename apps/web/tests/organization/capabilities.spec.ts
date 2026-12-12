import { mkdirSync } from "node:fs";
import {
  expect,
  test,
  type APIRequestContext,
  type Page,
} from "@playwright/test";

const prefix = "/api/v1/";
const live = process.env.PAO_E2E_A4 === "1";
const screens = process.env.PAO_E2E_SCREENSHOTS_DIR;
const key = () => ({ "Idempotency-Key": crypto.randomUUID() });
const bots = (request: APIRequestContext) =>
  get<{ id: string; slug: string }[]>(request, "bots");

async function get<T>(request: APIRequestContext, path: string) {
  const response = await request.get(prefix + path);
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json() as Promise<T>;
}
async function post<T>(
  request: APIRequestContext,
  path: string,
  data: unknown,
) {
  const response = await request.post(prefix + path, { data, headers: key() });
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
async function skill(request: APIRequestContext, author: string) {
  const version = await post<{ version_id: string }>(
    request,
    "assets/versions",
    {
      project_id: "field-notes",
      author_bot_id: author,
      title: "Chrome 合成字段核对步骤",
      summary: "用于核对两个成员分别采用同一版本",
      body: {
        kind: "skill",
        applicability: ["抽取字段"],
        limitations: ["只处理合成数据"],
        preconditions: [],
        steps: ["选取数值"],
        stop_conditions: ["字段不匹配"],
        error_handling: "返回结构错误",
        risk: "R0",
        tools: ["builtin.select_fields"],
        dependencies: "builtin.select_fields@1",
        projection: { value: "n" },
        input_schema: {
          type: "object",
          properties: { n: { type: "integer" } },
          required: ["n"],
          additionalProperties: false,
        },
        output_schema: {
          type: "object",
          properties: { value: { type: "integer" } },
          required: ["value"],
          additionalProperties: false,
        },
        tests: [
          { name: "成功", input: { n: 2 }, expected: { value: 2 } },
          { name: "无效", input: { n: "x" }, expected: null },
        ],
      },
    },
  );
  for (const action of ["test", "review", "release"]) {
    await post(request, "assets/versions/" + version.version_id + "/review", {
      action,
      reason: "合成版本核对",
    });
  }
  const adoption = await post<{ id: string }>(
    request,
    "assets/versions/" + version.version_id + "/adoptions",
    { bot_id: author, reason: "共享测试方法" },
  );
  await post(request, "assets/adoption-requests/" + adoption.id + "/decide", {
    decision: "approve",
    reason: "现有成员确认采用",
  });
  return version.version_id;
}

test("项目问答用 Web 平台和适用版本提交确认与查询", async ({ page }) => {
  test.skip(!live, "需要独立 PostgreSQL 和 API");
  await page.goto("/#/knowledge?tab=questions&project=atlas");
  const action = page.getByRole("combobox", { name: "操作", exact: true });
  const question = "Web 项目的交付入口在哪里？";
  async function submit(ability: string, version: string) {
    await page.getByLabel("Question", { exact: true }).fill(question);
    await page.getByLabel("平台", { exact: true }).fill("web");
    const versionField = page.getByLabel("适用版本", { exact: true });
    await expect(versionField).toHaveAttribute("name", "input.target_version");
    await versionField.fill(version);
    const [response] = await Promise.all([
      page.waitForResponse(
        (item) =>
          item.url().endsWith("/capability-invocations") &&
          item.request().method() === "POST",
      ),
      page.getByRole("button", { name: "执行能力" }).click(),
    ]);
    expect(response.ok(), await response.text()).toBeTruthy();
    expect(response.request().postDataJSON()).toMatchObject({
      capability_id: ability,
      version: 2,
      project_id: "atlas",
      input: { question, platform: "web", target_version: version },
    });
  }

  const confirm = "project.qa.confirm";
  const lookup = "project.qa.lookup";
  await action.selectOption(confirm);
  for (const version of ["1.4", "2.0"]) {
    await page.getByLabel("Answer", { exact: true }).fill(`入口 ${version}`);
    await page
      .getByLabel("Source Ref", { exact: true })
      .fill(`合成手册 ${version}`);
    await page
      .getByLabel("Valid Until", { exact: true })
      .fill(new Date(Date.now() + 86_400_000).toISOString());
    await submit(confirm, version);
    await expect(page.getByRole("status")).toContainText("已保存项目确认记录");
  }
  await action.selectOption(lookup);
  for (const version of ["2.0", "1.4"]) {
    await submit(lookup, version);
    await expect(page.getByRole("status")).toContainText(`入口 ${version}`);
  }
  await capture(page, "project-qa-web-versions");
});

test("失效项目链接和读取中的撤权阻断写入，明确选择后按项目保存", async ({ page, request }) => {
  test.skip(!live, "需要独立 PostgreSQL 和 API");
  const projectA = await post<{ id: string }>(request, "projects", { title: "UX1 项目甲" });
  const projectB = await post<{ id: string }>(request, "projects", { title: "UX1 项目乙" });
  const title = "UX1 仅写入明确选择的项目";
  const link = "/#/knowledge?tab=documents";
  const bad = link + "&project=unavailable-ux1";
  const invalid = page.getByRole("heading", { name: "项目链接已失效或无权访问" });
  const loading = page.getByRole("heading", { name: "正在核验项目范围" });
  const submit = page.getByRole("button", { name: "保存文档版本" });
  const project = page.getByRole("combobox", { name: "项目", exact: true });
  const writes: string[] = [];
  page.on("request", (call) => {
    if (call.url().endsWith("/api/v1/documents") && call.method() === "POST")
      writes.push(call.postDataJSON().project_id);
  });

  let release: (() => void) | undefined;
  const delayed = new Promise<void>((resolve) => { release = resolve; });
  let withdrawn = false;
  await page.route("**/api/v1/projects", async (route) => {
    await delayed;
    const response = await route.fetch();
    const available = await response.json() as { id: string }[];
    await route.fulfill({
      response, json: withdrawn ? available.filter(({ id }) => id !== projectA.id) : available,
    });
  });
  await page.goto(bad);
  await expect(loading).toBeVisible();
  await expect(submit).toHaveCount(0);
  release?.();
  await expect(invalid).toBeVisible();
  await expect(project).toHaveValue("");
  await page.setViewportSize({ width: 375, height: 812 });
  await capture(page, "ux1-invalid-document-project");
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.getByRole("button", { name: "项目问答", exact: true }).click();
  await expect(invalid).toBeVisible();
  await expect(page.getByRole("button", { name: "执行能力" })).toHaveCount(0);
  await page.getByRole("button", { name: "知识记录", exact: true }).click();
  await expect(invalid).toBeVisible();
  await expect(page.getByText("创建知识或 Skill")).toHaveCount(0);
  expect(writes).toEqual([]);

  await page.goto(link + "&project=" + projectA.id);
  await expect(submit).toBeEnabled();
  await page.getByLabel("文档标题").fill("撤权前的草稿");
  await page.getByLabel("文档内容").fill("合成内容");
  withdrawn = true;
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(invalid).toBeVisible();
  await expect(submit).toHaveCount(0);
  await page.getByRole("button", { name: "重新加载" }).click();
  await expect(invalid).toBeVisible();
  expect(writes).toEqual([]);

  await project.selectOption(projectB.id);
  await expect(submit).toBeEnabled();
  await expect(page.getByLabel("文档标题")).toHaveValue("");
  await page.getByLabel("文档标题").fill(title);
  await page.getByLabel("文档内容").fill("合成归属核验");
  await submit.click();
  await expect(page.getByText(title, { exact: true })).toBeVisible();
  await capture(page, "ux1-saved-in-explicit-project");
  expect(writes).toEqual([projectB.id]);
  expect(await get(request, "documents?project_id=" + projectA.id)).toEqual([]);
  expect(await get(request, "documents?project_id=" + projectB.id)).toMatchObject([{ title, project_id: projectB.id }]);
  await page.goBack();
  await expect(invalid).toBeVisible();
  await expect(submit).toHaveCount(0);
  expect(writes).toEqual([projectB.id]);

  const assistant = (await bots(request)).find(({ slug }) => slug === "personal-assistant")!;
  await page.goto(`/#/bots/${assistant.id}/studio?section=workspace&project=unavailable-ux1`);
  await page.getByRole("button", { name: "文件", exact: true }).click();
  await expect(invalid).toBeVisible();
  await expect(page.getByRole("button", { name: "新建文本", exact: true })).toHaveCount(0);
  await page.goto(`/#/tasks?project=unavailable-ux1`);
  await page.getByText("创建任务", { exact: true }).click();
  await expect(invalid).toBeVisible();
  await expect(page.getByRole("button", { name: "提交任务", exact: true })).toBeDisabled();
});

test("普通成员创建、发布、共享 Skill 和能力、撤销具体工具", async ({
  page,
  request,
}) => {
  test.skip(!live, "需要独立 PostgreSQL、API 和 Worker");
  test.setTimeout(90000);
  page.setDefaultTimeout(12000);
  const sdk = (await bots(request)).find((item) => item.slug === "knowledge-member")!;
  const version = await skill(request, sdk.id);
  const slug = "browser-member-" + crypto.randomUUID();
  await page.goto("/#/bots/new/studio");
  await page.getByLabel("显示名称").fill("A4 独立资料成员");
  await page.getByText("高级选项", { exact: true }).click();
  await page.getByLabel("稳定标识").fill(slug);
  await page.getByLabel("开场与职责").fill("根据项目记录回答问题并列出证据。");
  await page.getByRole("button", { name: "保存草稿" }).click();
  await expect(page).toHaveURL(/#\/bots\/[0-9a-f-]+\/studio\?/);
  const id = page.url().match(/#\/bots\/([0-9a-f-]+)\/studio/)![1];
  const studio = "/#/bots/" + id + "/studio";
  await page.goto(studio + "?section=permissions");
  await page.getByRole("checkbox", { name: "现场笔记" }).check();
  await page.getByRole("button", { name: "发布", exact: true }).click();
  const modal = page.getByRole("dialog", { name: "发布 Bot Profile" });
  await modal.getByLabel("变更理由").fill("发布普通数字成员");
  await modal.getByRole("button", { name: "确认发布" }).click();
  await expect(page.getByText("已发布 v1", { exact: true })).toBeVisible();
  const access = await request.put(prefix + "projects/field-notes/members/" + id, { headers: key(),
    data: {enabled: true, expected_revision: 0, reason: "隔离验收项目授权"} });
  expect(access.ok(), await access.text()).toBeTruthy();

  await page.goto(studio + "?section=capabilities");
  await page.getByLabel("能力版本").selectOption("project.qa.lookup:2");
  await page.getByLabel("授予理由").fill("许可新成员检索项目问答");
  await page.getByRole("button", { name: "授予能力", exact: true }).click();
  await page.getByRole("button", { name: "授予工具", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "撤销工具", exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "打开 Skills 授权" }).click();
  await page.goto(`/#/skills?project=field-notes&bot=${id}&version=${version}`);
  await page.getByLabel("用途与适用性").fill("复用已有成员的版本");
  await page.getByRole("button", { name: "申请固定采用" }).click();
  await page.getByLabel("审批理由").fill("核对项目与采用成员");
  await page.getByRole("button", { name: "保存采用决定" }).click();
  await expect(page.getByText("已采用 v1", { exact: true })).toBeVisible();
  await capture(page, "a4-studio-authorizations");
  const project = "field-notes";
  const chat = await post<{ id: string }>(request, "conversations", {
    bot_id: id,
    project_id: project,
    title: "能力授权对话",
  });
  await page.goto("/#/chat/" + chat.id);
  await page.getByText("调用组织能力", { exact: true }).click();
  const grants = await get<{ id: string; capability_id: string }[]>(
    request,
    `bots/${id}/capability-bindings`,
  );
  const active = grants.find(
    (item) => item.capability_id === "project.qa.lookup",
  )!;
  await page.getByLabel("选择能力").selectOption(active.id);
  await page
    .getByLabel("Question", { exact: true })
    .fill("Chrome 独立样本问题");
  await page.getByRole("button", { name: "发送能力请求" }).click();
  await expect(
    page
      .getByRole("log", { name: "会话消息" })
      .getByText(/该项目范围内暂无匹配的已确认记录/),
  ).toBeVisible();
  await page.getByText("能力调用与证据", { exact: true }).click();
  await expect(page.getByText(/knowledge_gap · /)).toBeVisible();
  await capture(page, "a4-chat-capability-evidence");

  await page.goto(studio + "?section=capabilities");
  await page.getByRole("button", { name: "撤销工具", exact: true }).click();
  await page.getByRole("dialog", { name: "撤销工具授权" }).getByRole("button", { name: "确认撤销工具" }).click();
  await expect(page.getByRole("button", { name: "授予工具" })).toBeVisible();
  await page.getByRole("button", { name: "撤销能力", exact: true }).click();
  await page.getByRole("dialog", { name: "撤销能力授权" }).getByRole("button", { name: "确认撤销能力" }).click();
  await expect(page.getByText("已撤权", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "查看采用" }).click();
  await page.getByText("撤销采用", { exact: true }).click();
  await page.getByLabel("撤销理由").fill("撤销新成员对此版本的采用");
  await page.getByRole("button", { name: "撤销此授权", exact: true }).click();
  await page.getByRole("dialog", { name: "撤销 Skill 采用" }).getByRole("button", { name: "确认撤销采用" }).click();
  await expect(page.getByText("已采用 v1", { exact: true })).toHaveCount(0);
  const adopt = await get<{ bot_id: string; ended_at: string | null }[]>(
    request,
    "assets/adoptions?project_id=" + project,
  );
  expect(adopt.find((item) => item.bot_id === sdk.id)?.ended_at).toBeNull();
  expect(adopt.find((item) => item.bot_id === id)?.ended_at).toBeTruthy();
});

test("Chrome 通过文档事件交付任务与证据", async ({ page, request }) => {
  test.skip(!live, "需要独立 PostgreSQL、API 和 Worker");
  test.setTimeout(90000);
  page.setDefaultTimeout(12000);
  const assistant = (await bots(request)).find(
    (item) => item.slug === "personal-assistant",
  )!;
  const grants = await get<
    { id: string; capability_id: string; project_id: string }[]
  >(request, `bots/${assistant.id}/capability-bindings`);
  const document = grants.find(
    (item) =>
      item.project_id === "documents" &&
      item.capability_id === "document.excerpt",
  )!;
  await page.goto("/#/automations");
  await page
    .getByRole("combobox", { name: "项目", exact: true })
    .selectOption("documents");
  await page.getByLabel("执行能力").selectOption(document.id);
  await page.getByLabel("规则标题").fill("Chrome 文档事件验收");
  await page.getByLabel("触发方式").selectOption("event");
  await page.getByLabel("来源事件").selectOption("document.saved");
  await page.getByRole("button", { name: "保存规则" }).click();
  await page.getByText("Chrome 文档事件验收 · 已停用", { exact: true }).click();
  await page.getByRole("button", { name: "启用规则" }).click();
  await expect(page.getByText("Chrome 文档事件验收 · 已启用")).toBeVisible();
  await page.goto("/#/knowledge?tab=documents&project=documents");
  await page.getByLabel("文档标题").fill("Chrome 合成来源");
  await page.getByLabel("文档内容").fill("第一句。第二句。第三句留在原件。");
  await page.getByRole("button", { name: "保存文档版本" }).click();
  await expect(
    page.getByText("Chrome 合成来源", { exact: true }),
  ).toBeVisible();
  await page.goto("/#/automations");
  await page
    .getByRole("combobox", { name: "项目", exact: true })
    .selectOption("documents");
  await page.getByText("Chrome 文档事件验收 · 已启用", { exact: true }).click();
  await page.getByRole("link", { name: "查看任务" }).click();
  await expect(page.getByText("运行记录 · pao-capability")).toBeVisible();
  await expect(page.getByText("已完成", { exact: true }).first()).toBeVisible();
  await page.getByText("运行记录 · pao-capability").click();
  await page.getByText("能力调用与证据", { exact: true }).click();
  await expect(page.getByText(/document · /)).toBeVisible();
  await capture(page, "a4-document-task-evidence");
});

test("总览与审批卡展示实际执行范围，批准后才交付文档", async ({ page, request }) => {
  test.skip(!live, "需要独立 PostgreSQL、API 和 Worker");
  test.setTimeout(90000);
  const project = (await get<{ id: string; title: string }[]>(request, "projects"))
    .find(({ id }) => id === "documents")!;
  const member = (await get<{ id: string; slug: string; display_name: string }[]>(request, "bots"))
    .find(({ slug }) => slug === "personal-assistant")!;
  const grant = (await get<{ id: string; capability_id: string; project_id: string }[]>(
    request, "bots/" + member.id + "/capability-bindings",
  )).find(({ capability_id, project_id }) =>
    project_id === project.id && capability_id === "document.excerpt",
  )!;
  const source = await post<{ id: string; checksum: string }>(request, "documents", {
    project_id: project.id,
    title: "总览验收文档",
    body: "第一页摘要。第二句合成内容。第三句原文。",
  });
  const goal = await post<{ id: string }>(request, "requests", {
    project_id: project.id, title: "文档审批请求", objective: "核对工作范围",
  });
  const selection = {
    binding_id: grant.id,
    action: "execute",
    input: { source_id: source.id, source_digest: source.checksum },
  };
  const parameters = {
    title: "执行获批文档摘录",
    objective: "生成所选版本的摘要",
    acceptance_criteria: ["核对合成文档来源"],
    execution_mode: "capability",
    capability: { ...selection, id: grant.capability_id, version: 1 },
  };
  const summary = "文档任务参数审批";
  const ticket = await post<{ id: string }>(request, "approvals", {
    project_id: project.id,
    bot_id: member.id,
    action: "task.execute",
    resource_type: "request",
    resource_id: goal.id,
    parameters,
    summary,
    reason: "合成验收使用这一份文档",
    risk: "R0",
    execute_after: new Date(Date.now() - 60_000).toISOString(),
    expires_at: new Date(Date.now() + 1_800_000).toISOString(),
  });
  const task = await post<{ id: string }>(request, "tasks", {
    ...parameters,
    capability: selection,
    request_id: goal.id,
    assignee_bot_id: member.id,
    approval_id: ticket.id,
  });
  const readTask = () => get<{ status: string; runs: unknown[]; artifacts: { name: string }[] }>(
    request, "tasks/" + task.id,
  );
  await expect.poll(async () => (await readTask()).status).toBe("waiting_approval");
  expect((await readTask()).runs).toHaveLength(0);

  await page.goto("/#/overview");
  const row = page.getByRole("link", { name: new RegExp(summary) });
  await expect(row).toContainText(project.title + " · task.execute");
  await capture(page, "a4-premerge-overview");
  await row.click();
  await expect(page).toHaveURL(new RegExp("#/approvals/" + ticket.id + "$"));
  await expect(page.getByRole("heading", { name: summary })).toBeVisible();
  await expect(page.getByText("申请成员", { exact: true })).toBeVisible();
  await expect(page.getByText(member.display_name, { exact: true })).toBeVisible();
  await expect(page.getByText(member.id, { exact: true })).toBeHidden();
  await page.getByText("原始记录与审批参数", { exact: true }).click();
  await expect(page.getByText(member.id, { exact: true })).toBeVisible();
  const approvedParameters = page.locator("pre.approval-parameters");
  await expect(approvedParameters).toBeVisible();
  await expect(approvedParameters).toContainText(source.id);
  await expect(approvedParameters).toContainText(source.checksum);
  await expect(approvedParameters).toContainText(grant.id);
  await capture(page, "a4-premerge-task-approval");

  await page.getByLabel("决策理由").fill("确认成员、文档及摘要");
  await page.getByRole("button", { name: "批准", exact: true }).click();
  await expect(page.getByText("已批准", { exact: true })).toBeVisible();
  await expect.poll(async () => (await readTask()).status).toBe("completed");
  const completed = await readTask();
  expect(completed.runs).toHaveLength(1);
  expect(completed.artifacts[0]?.name).toBe("source-excerpt.md");
});
