import { expect, test } from "@playwright/test";

test("查看任务、知识证据，浏览器返回恢复导航", async ({ page }) => {
  await page.goto("/#/overview");
  await expect(
    page.getByRole("heading", { name: "组织总览", exact: true }),
  ).toBeVisible();
  await page
    .getByRole("link", { name: "执行中任务", exact: false })
    .first()
    .click();
  await expect(page.getByRole("heading", { name: "需求与任务" })).toBeVisible();
  await page.goBack();
  await page.getByRole("link", { name: "知识进化", exact: true }).click();
  await page
    .getByRole("link", { name: /贯穿.*过滤条件|核对报表过滤条件/ })
    .first()
    .click();
  await page.getByText("观察证据", { exact: true }).click();
  await expect(
    page.getByText("DEMO-EV-02", { exact: false }).first(),
  ).toBeVisible();
});

test("聊天消息保留，会话上下文可以切换", async ({ page }) => {
  await page.goto("/#/chat/pa");
  await page.getByRole("textbox", { name: "消息" }).fill("查询过滤条件");
  await page.getByRole("button", { name: "发送消息" }).click();
  await expect(page.getByText("查询过滤条件", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByText("查询过滤条件", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "收起上下文" }).click();
  await expect(page.getByRole("button", { name: "展开上下文" })).toBeVisible();
});

test("手机导航、详情和状态页无横向溢出", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  for (const route of [
    "overview",
    "chat/pa",
    "tasks/t1",
    "knowledge/k1",
    "settings?state=error",
  ]) {
    await page.goto("/#/" + route);
    await expect(page.locator("h1")).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(375);
  }
  await page.getByRole("button", { name: "打开导航" }).click();
  await page.getByRole("link", { name: "组织总览", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "组织总览", exact: true }),
  ).toBeVisible();
});

test("十一项导航及五种通用状态均可呈现；搜索和筛选可恢复", async ({ page }) => {
  await page.goto("/#/overview");
  await expect(page.locator("nav a")).toHaveCount(11);
  await page.getByRole("button", { name: "搜索工作区", exact: true }).click();
  await page.getByRole("textbox", { name: "搜索词" }).fill("口径");
  await page
    .getByRole("dialog")
    .getByRole("link", { name: /核对组件错误报表口径/ })
    .click();
  await expect(page.locator("h1")).toHaveText("核对组件错误报表口径");
  for (const [state, text] of Object.entries({
    empty: "暂无记录",
    loading: "加载中",
    denied: "无权访问",
    offline: "服务未接入",
    error: "读取失败",
  })) {
    await page.goto("/#/tasks?state=" + state);
    await expect(
      page.getByRole("heading", { name: text, exact: true }),
    ).toBeVisible();
  }
  await page.getByRole("button", { name: "重新加载" }).click();
  await expect(page.getByText("任务看板", { exact: true })).toBeVisible();
});

test("本地服务错误保持在本地模式，允许重试", async ({ page }) => {
  await page.route("**/api/v1/bots", (route) =>
    route.fulfill({
      status: 403,
      contentType: "application/json",
      body: JSON.stringify({ detail: "范围未授权" }),
    }),
  );
  await page.goto("/#/settings");
  await page.getByRole("button", { name: /本地服务/ }).click();
  await page.getByRole("link", { name: "组织成员", exact: true }).click();
  await expect(page.getByRole("heading", { name: "无权访问" })).toBeVisible();
  await expect(page.getByRole("link", { name: "本地服务" })).toBeVisible();
  await expect(
    page.getByText("Personal Assistant", { exact: true }),
  ).toHaveCount(0);
});

test("真实本地 API：会话持久化、跨标签消息、引用创建任务并查看交付", async ({
  page,
  context,
}) => {
  test.skip(
    !process.env.PAO_E2E_LOCAL,
    "设置 PAO_E2E_LOCAL=1 并启动本机开发库、API 和 Worker。",
  );
  const title = "控制台联调 · " + new Date().toISOString();
  await page.goto("/#/settings");
  await page.getByRole("button", { name: /本地服务/ }).click();
  await page.getByRole("link", { name: "聊天", exact: true }).click();
  await page.getByRole("button", { name: "新建会话" }).click();
  await page
    .getByRole("combobox", { name: "成员", exact: true })
    .selectOption({ label: "Dolphin 错误报表 Bot" });
  await page.getByLabel("会话名称").fill(title);
  await page.getByRole("button", { name: "创建会话" }).click();
  await expect(page.getByText("会话已建立", { exact: true })).toBeVisible();
  const other = await context.newPage();
  await other.goto(page.url());
  await expect(other.getByText("会话已建立", { exact: true })).toBeVisible();
  const message = "验收 **固定版本** 并产生本地演示回执";
  await page.getByRole("textbox", { name: "消息" }).fill(message);
  await page.getByRole("button", { name: "发送消息" }).click();
  await expect(
    other.locator(".rich-text strong", { hasText: "固定版本" }),
  ).toBeVisible();
  await page.reload();
  await expect(
    page.locator(".rich-text strong", { hasText: "固定版本" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "消息附件" }).click();
  await page.getByLabel("添加文本附件", { exact: true }).setInputFiles({
    name: "acceptance.md",
    mimeType: "text/markdown",
    buffer: Buffer.from("**文本附件验收**"),
  });
  await expect(
    page.locator(".attachment-list strong", { hasText: "文本附件验收" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "引用为任务" }).click();
  await page.getByRole("link", { name: "查看关联任务" }).click();
  await expect(page.getByRole("heading", { name: "事件时间线" })).toBeVisible();
  await expect(page.getByText(/打开交付物/)).toBeVisible({ timeout: 20000 });
  await page.getByText(/打开交付物/).click();
  await expect(page.getByText(/SHA-256 ·/)).toBeVisible();
  await other.close();
});

test("本地总览按真实提案总数显示待审，阻塞任务独立定位", async ({ page }) => {
  // The server can return a paginated subset of proposals and an independent total.
  const data: Record<string, unknown> = {
    bots: [
      {
        id: "b",
        slug: "dolphin-investigator",
        display_name: "排查成员",
        lifecycle: "active",
      },
    ],
    tasks: [
      {
        id: "t",
        title: "等待补充证据",
        assignee_bot_id: "b",
        project_id: "dolphin",
        status: "waiting_for_input",
        updated_at: "2026-11-28T12:00:00Z",
      },
    ],
    "approvals/summary": { pending: 137 },
    approvals: [{ id: "p", status: "pending", summary: "决定执行窗口" }],
    "knowledge/experience-cards": [],
  };
  await page.route("**/api/v1/**", (route) => {
    const path = new URL(route.request().url()).pathname.replace(
      "/api/v1/",
      "",
    );
    return route.fulfill({
      contentType: "application/json",
      body: JSON.stringify(data[path] ?? []),
    });
  });
  await page.goto("/#/settings");
  await page.getByRole("button", { name: /本地服务/ }).click();
  await page.getByRole("link", { name: "组织总览", exact: true }).click();
  await expect(
    page.locator(".metric", { hasText: "待我决策" }).getByText("137"),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: /决定执行窗口/ }),
  ).toHaveAttribute("href", "#/approvals");
  await expect(
    page.getByRole("link", { name: /等待补充证据/ }).last(),
  ).toHaveAttribute("href", "#/tasks/t");
});

test("本地 Profile 的资料更新携带完整快照和并发版本", async ({ page }) => {
  const bot = {
    id: "a",
    slug: "personal-assistant",
    display_name: "Personal Assistant",
    description: "总助手",
    lifecycle: "active",
    current_profile_version_id: "v1",
  };
  const profile = {
    identity: { display_name: bot.display_name, description: "总助手" },
    persona: { tone: "简洁", style_rules: ["给出依据"] },
    role: {
      responsibilities: ["澄清需求"],
      non_responsibilities: [],
      quality_bar: ["支持复查"],
      escalation_rules: ["高风险需审批"],
    },
    expertise: { project_ids: ["dolphin"], domain_ids: [] },
    memory_policy: { read: ["private_bot"], write: ["private_bot"] },
    capability_refs: [],
    model_policy: { default: "local" },
  };
  let updated:
    | {
        expected_version: number;
        profile: typeof profile;
        change_reason: string;
      }
    | undefined;
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (route.request().method() === "PATCH")
      updated = route.request().postDataJSON();
    const value = path.endsWith("profile-versions")
      ? [
          {
            id: "v1",
            version_number: 3,
            profile,
            change_reason: "原始资料",
            created_at: "2026-11-28T12:00:00Z",
          },
        ]
      : path.endsWith("bots")
        ? [bot]
        : {};
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify(value),
    });
  });
  await page.goto("/#/settings");
  await page.getByRole("button", { name: /本地服务/ }).click();
  await page.goto("/#/organization/a");
  await page.getByRole("button", { name: "编辑资料" }).click();
  await page.getByLabel("沟通风格").fill("简练且给出证据");
  await page.getByLabel("修改理由").fill("统一输出风格");
  await page.getByRole("button", { name: "保存新版本" }).click();
  await expect.poll(() => updated?.expected_version).toBe(3);
  expect(updated?.profile.model_policy).toEqual(profile.model_policy);
  expect(updated?.profile.persona.tone).toBe("简练且给出证据");
});

test("同序号生成事件替换占位，重连与停止保留单条回复", async ({ page }) => {
  await page.addInitScript(() => {
    class TestStream extends EventTarget {
      onopen: (() => void) | null = null;
      onerror: (() => void) | null = null;
      update = () =>
        this.dispatchEvent(
          new MessageEvent("message.updated", {
            data: JSON.stringify({
              payload: { sequence: 2, message_id: "response" },
            }),
          }),
        );
      connect = () => this.onopen?.();
      constructor() {
        super();
        window.addEventListener("test-update", this.update);
        window.addEventListener("test-reconnect", this.connect);
        queueMicrotask(this.connect);
      }
      close() {
        window.removeEventListener("test-update", this.update);
        window.removeEventListener("test-reconnect", this.connect);
      }
    }
    Object.defineProperty(window, "EventSource", { value: TestStream });
  });
  const bot = {
    id: "bot",
    display_name: "Personal Assistant",
    slug: "personal-assistant",
    lifecycle: "active",
  };
  let state = "queued",
    text = "",
    stops = 0;
  await page.route("**/api/v1/**", async (route) => {
    const url = new URL(route.request().url()),
      path = url.pathname;
    let body: unknown = [];
    if (path.endsWith("/stop")) {
      state = "cancelled";
      text = "已停止本次回复";
      stops++;
      body = { id: "response" };
    } else if (path.endsWith("/bots")) body = [bot];
    else if (path.endsWith("/conversations"))
      body = [
        { id: "c", bot_id: "bot", title: "生成验收", project_id: "dolphin" },
      ];
    else if (path.endsWith("/messages"))
      body = [
        {
          id: "owner",
          sender_type: "owner",
          sequence: 1,
          content: { text: "问题" },
        },
        {
          id: "response",
          sender_type: "bot",
          sequence: 2,
          content: { source: "local_model", generation_state: state, text },
        },
      ]
        .filter((m) => m.sequence > Number(url.searchParams.get("after")))
        .slice(0, Number(url.searchParams.get("limit")));
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify(body),
    });
  });
  await page.goto("/#/settings");
  await page.getByRole("button", { name: /本地服务/ }).click();
  await page.goto("/#/chat/c");
  await expect(page.getByText("等待生成", { exact: true })).toBeVisible();
  state = "generating";
  await page.evaluate(() => window.dispatchEvent(new Event("test-update")));
  await expect(page.getByText("生成中", { exact: true })).toBeVisible();
  state = "completed";
  text = "恢复后读到了生成结果";
  await page.evaluate(() => window.dispatchEvent(new Event("test-reconnect")));
  await expect(page.getByText(text, { exact: true })).toBeVisible();
  await expect(page.locator(".message.bot")).toHaveCount(1);
  state = "generating";
  text = "";
  await page.evaluate(() => window.dispatchEvent(new Event("test-update")));
  await page.getByRole("button", { name: "停止生成" }).click();
  await expect(page.getByText("已停止", { exact: true })).toBeVisible();
  expect(stops).toBe(1);
  await expect(page.locator(".message.bot")).toHaveCount(1);
});
