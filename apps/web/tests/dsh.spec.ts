import { expect, test } from "@playwright/test";
import { fileURLToPath } from "node:url";
import type { Conv, DshSettings, Msg } from "../src/core-client";

const reports = process.env.PAO_E2E_SCREENSHOTS_DIR
  ? process.env.PAO_E2E_SCREENSHOTS_DIR + "/"
  : fileURLToPath(
      new URL("../../../reports/dsh-agent-studio/", import.meta.url),
    );

test("真实 DSHAgent 配置、GitHub 来源及项目会话", async ({ page, request }) => {
  test.skip(!process.env.PAO_E2E_DSH, "需要可用的桌面 DSH 和网络连接");
  test.setTimeout(100_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  const endpoint = "/api/v1/plugins/dsh-agent";
  const initial = (await (await request.get(endpoint)).json()) as DshSettings;
  const model = initial.effective_selection;
  expect(model?.model).toBeTruthy();
  const url = "https://github.com/kadaliao/dsh-bots";
  const sources = (await (
    await request.get("/api/v1/plugins/sources")
  ).json()) as { id: string; url: string }[];
  const alreadyAdded = sources.some((source) => source.url === url);
  try {
    await page.goto("/#/chat");
    await page.getByRole("link", { name: "插件", exact: true }).click();
    await expect(page.getByRole("heading", { name: "DSHAgent" })).toBeVisible();
    await page.getByRole("button", { name: "配置", exact: true }).click();
    await page.getByLabel("启用 DSHAgent").check();
    await expect(page.getByLabel("DSH 模型")).toHaveCount(0);
    await page.screenshot({ path: reports + "plugins-dsh-agent.png" });
    await page.getByRole("button", { name: "保存配置" }).click();
    await expect(page.getByText("已保存 DSHAgent 配置")).toBeVisible();
    await expect
      .poll(async () => (await (await request.get(endpoint)).json()).selection)
      .toBeNull();

    await page.getByRole("button", { name: "插件市场" }).click();
    await expect(page.getByRole("heading", { name: "dsh-bots" })).toBeVisible();
    await page
      .getByRole("button", { name: "添加 GitHub 来源", exact: true })
      .click();
    await page.getByLabel("GitHub 来源地址").fill(url);
    await page.getByRole("button", { name: "读取并添加" }).click();
    await expect(page.getByText("已读取并保存 GitHub 来源")).toBeVisible();
    await expect(
      page
        .getByRole("region", { name: "GitHub 来源" })
        .getByRole("link", { name: url }),
    ).toBeVisible();
    await expect(
      page.getByRole("button", { name: "安装到本机 DSH" }),
    ).toBeEnabled();
    await page.getByRole("button", { name: "刷新来源", exact: true }).click();
    await expect(page.getByText("已刷新 GitHub 来源")).toBeVisible();
    await page.screenshot({ path: reports + "plugins-github-source.png" });

    await page.getByRole("link", { name: "聊天", exact: true }).click();
    await page.getByRole("button", { name: "新建 Bot 或会话", exact: true }).click();
    await page.getByRole("button", { name: "新建会话", exact: true }).click();
    await page
      .getByRole("combobox", { name: "成员", exact: true })
      .selectOption({ label: "Personal Assistant" });
    await page.getByLabel("会话范围").selectOption("dolphin");
    await expect(page.getByLabel("会话运行时")).toHaveValue(
      "DSHAgent · 跟随 DSH 默认",
    );
    await expect(
      page.getByText("在 DSH 项目工作区创建只读会话。"),
    ).toBeVisible();
    await page.getByLabel("会话名称").fill("DSH 本机会话验收");
    const created = page.waitForResponse(
      (response) =>
        response.url().endsWith("/api/v1/conversations") &&
        response.request().method() === "POST",
    );
    await page.getByRole("button", { name: "创建会话", exact: true }).click();
    const chat = (await (await created).json()) as Conv;
    expect(chat.dsh_session_id).toMatch(/^session-pao-/);
    expect(chat.dsh_workspace_id).toBeTruthy();
    expect(chat.dsh_model_id).toBe(model!.model);
    await expect(page.getByText("会话已建立", { exact: true })).toBeVisible();
    const main = page.getByRole("log", { name: "会话消息" });
    const input = page.getByRole("textbox", { name: "消息", exact: true });
    await input.fill("请用一句话解释彩虹是怎样形成的。");
    await input.press("Enter");
    const history = async () =>
      (await (
        await request.get("/api/v1/conversations/" + chat.id + "/messages")
      ).json()) as Msg[];
    await expect
      .poll(async () => (await history()).at(-1)?.content.generation_state, {
        timeout: 25_000,
      })
      .toBe("completed");
    expect((await history()).at(-1)?.content.runtime).toBe("dsh");
    await expect(main.getByText("DSH Agent", { exact: true })).toBeVisible();
    await expect(
      main.locator(".message.bot").last().getByText("已完成", { exact: true }),
    ).toBeVisible();
    await expect(main.locator(".message.bot .rich-text").last()).toHaveCSS(
      "background-color",
      "rgba(0, 0, 0, 0)",
    );
    await page.screenshot({ path: reports + "chat-native-dsh.png" });

    const png = await page.evaluate(() => {
      const canvas = document.createElement("canvas");
      canvas.width = 60;
      canvas.height = 40;
      const drawing = canvas.getContext("2d")!;
      drawing.fillStyle = "#526fd0";
      drawing.fillRect(0, 0, 60, 40);
      return canvas.toDataURL().split(",")[1];
    });
    await page.getByLabel("选择聊天图片", { exact: true }).setInputFiles({
      name: "dsh-synthetic.png",
      mimeType: "image/png",
      buffer: Buffer.from(png, "base64"),
    });
    await page
      .getByRole("checkbox", { name: /当前接收者无法理解图片/ })
      .check();
    await page.getByRole("button", { name: "发送消息", exact: true }).click();
    const image = main.getByRole("img", {
      name: "dsh-synthetic.png",
      exact: true,
    });
    await expect(image).toBeVisible();
    await expect
      .poll(() =>
        image.evaluate((node) => (node as HTMLImageElement).naturalWidth),
      )
      .toBe(60);
    await expect(
      main.getByText("图片已保存。DSH 会话目前支持文字输入。", { exact: true }),
    ).toBeVisible();

    await input.fill("@");
    await page.getByRole("option", { name: /Personal Assistant/ }).click();
    await input.fill("请简单解释天空的颜色。");
    await input.press("Enter");
    await expect(
      main.getByText("@Personal Assistant", { exact: true }),
    ).toBeVisible();
    await expect
      .poll(
        async () =>
          (await history()).filter(
            (item) =>
              item.content.runtime === "dsh" &&
              item.delivery_status === "completed",
          ).length,
        { timeout: 25_000 },
      )
      .toBe(2);

    const root = main.locator(".message.owner").first();
    await root.getByRole("button", { name: "消息操作", exact: true }).click();
    await root
      .getByRole("button", { name: "在 Thread 中讨论", exact: true })
      .click();
    const thread = page.getByRole("region", { name: "Thread" });
    await expect(thread.locator(".thread-root")).toContainText(
      "彩虹是怎样形成的",
    );
    await thread
      .getByRole("textbox", { name: "Thread 消息" })
      .fill("请用一句话解释彩虹为什么出现在下雨后。");
    await thread.getByRole("button", { name: "发送 Thread 消息" }).click();
    await expect(thread.getByText("DSH Agent", { exact: true })).toBeVisible({
      timeout: 25_000,
    });
    const threadId = new URLSearchParams(page.url().split("?")[1]).get(
      "thread",
    );
    await expect
      .poll(
        async () => {
          const detail = await request.get("/api/v1/threads/" + threadId, {
            params: { conversation_id: chat.id },
          });
          expect(detail.ok()).toBeTruthy();
          const replies = (await detail.json()).messages as Msg[];
          return replies.filter(
            (item) =>
              item.thread_id === threadId &&
              item.content.runtime === "dsh" &&
              item.delivery_status === "completed",
          ).length;
        },
        { timeout: 25_000 },
      )
      .toBe(1);
    await expect(thread.getByText("已完成", { exact: true })).toBeVisible();
    await page.screenshot({ path: reports + "chat-native-thread.png" });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.reload();
    await expect(
      thread.getByRole("textbox", { name: "Thread 消息" }),
    ).toBeVisible();
    await expect(thread.getByText("已完成", { exact: true })).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(390);
    await page.screenshot({
      path: reports + "chat-native-mobile.png",
      animations: "disabled",
    });
  } finally {
    await request.put(endpoint, {
      data: { enabled: initial.enabled, selection: initial.selection },
    });
    if (!alreadyAdded) {
      const updated = (await (
        await request.get("/api/v1/plugins/sources")
      ).json()) as { id: string; url: string }[];
      const source = updated.find((item) => item.url === url);
      if (source) await request.delete("/api/v1/plugins/sources/" + source.id);
    }
  }
});

test("Bot Studio 选择的 DSH 模型应用到沙盒和新会话", async ({
  page,
  request,
}) => {
  test.skip(!process.env.PAO_E2E_DSH, "需要本机 DSH 与模型");
  test.setTimeout(85_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  const { effective_selection, models } = (await (
    await request.get("/api/v1/plugins/dsh-agent")
  ).json()) as DshSettings;
  expect(effective_selection?.model).toBeTruthy();
  expect(models.every((model) => model.provider !== "pao-local")).toBe(true);
  const chosen =
    models.find(
      (model) =>
        model.model !== effective_selection?.model ||
        model.provider !== effective_selection?.provider,
    ) ?? models[0];
  expect(chosen).toBeDefined();
  await page.goto("/#/bots/new/studio");
  const slug = "dsh-studio-" + Date.now().toString(36);
  const name = "DSH 配置验收 Bot";
  await page.getByLabel("显示名称").fill(name);
  await page.getByLabel("稳定标识").fill(slug);
  await page.getByRole("button", { name: "下一步" }).click();
  await page
    .getByLabel("开场", { exact: true })
    .fill("验证选择桌面 DSH 模型，按用户请求简明回应。");
  await page.getByRole("button", { name: "下一步" }).click();
  await page.getByRole("button", { name: "继续配置发布" }).click();
  await expect(
    page.getByText("DSHAgent 已连接", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("navigation", { name: "Bot 配置分区" }).getByRole("button"),
  ).toHaveCount(9);
  await expect(
    page.getByRole("combobox", { name: "平台", exact: true }),
  ).toHaveText("DSH（DeepSeek Harness）");
  const modelField = page.getByRole("combobox", {
    name: "大模型",
    exact: true,
  });
  await expect(modelField).toHaveText("跟随 DSH 默认");
  await expect(modelField).toHaveCSS("border-radius", "10px");
  await expect(modelField).toHaveCSS("width", "320px");
  await expect(page.getByRole("button", { name: "保存本分区" })).toHaveCSS(
    "border-radius",
    "9px",
  );
  await modelField.press("Enter");
  const entries = page
    .getByRole("listbox", { name: "大模型" })
    .getByRole("option");
  await expect(entries).toHaveCount(models.length + 1);
  for (const model of models) {
    await expect(entries.filter({ hasText: model.label })).toBeVisible();
  }
  await page.screenshot({
    path: reports + "studio-dsh-default.png",
    animations: "disabled",
  });
  await modelField.press("Escape");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "收起摘要" }).click();
  await modelField.click();
  await expect(entries.first()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    390,
  );
  await page.screenshot({
    path: reports + "studio-dsh-default-mobile.png",
    animations: "disabled",
  });
  await entries.filter({ hasText: chosen.label }).click();
  await expect(modelField).toHaveText(chosen.label);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("button", { name: "展开摘要" }).click();
  await expect(page.getByLabel("API 地址")).toHaveCount(0);
  await expect(page.getByLabel("API 密钥")).toHaveCount(0);
  await page.screenshot({
    path: reports + "studio-dsh-model.png",
    animations: "disabled",
  });
  await expect(page.getByLabel("推理超时（秒）")).toHaveCount(0);
  if (chosen.efforts.includes("high")) {
    await page.getByRole("combobox", { name: "思考强度" }).click();
    await page.getByRole("option", { name: "高", exact: true }).click();
  }
  await expect(page.getByRole("combobox", { name: "权限" })).toHaveText("只读");
  await page.getByRole("button", { name: "保存本分区" }).click();
  await expect(page.getByText("已保存本分区", { exact: true })).toBeVisible();
  const botId = /bots\/([^/]+)\/studio/.exec(new URL(page.url()).hash)?.[1];
  expect(botId).toBeTruthy();
  const draftPath = "/api/v1/bots/" + botId + "/profile/draft";
  const draft = (await (await request.get(draftPath)).json()).profile;
  expect(draft.runtime.runtime_profile_id).toBe("dsh-agent-v1");
  expect(draft.model.model_profile_id).toBe(chosen.profile_id);
  expect(draft.model.reasoning_effort).toBe(
    chosen.efforts.includes("high") ? "high" : null,
  );

  await page.getByRole("button", { name: "沙盒测试", exact: true }).click();
  await page.getByLabel("测试消息").fill("请向本机验收人员问好。");
  await page.getByRole("button", { name: "运行测试", exact: true }).click();
  await expect(
    page.locator(".studio-summary").getByText("已完成", { exact: true }),
  ).toBeVisible({ timeout: 35_000 });
  await expect(page.locator(".studio-test-result").first()).not.toBeEmpty();
  await page
    .getByRole("group", { name: "配置分类" })
    .getByRole("button", { name: "管理" })
    .click();
  await page.getByRole("checkbox", { name: "Dolphin", exact: true }).check();
  await page.getByRole("button", { name: "发布", exact: true }).click();
  await page.getByLabel("变更理由").fill("使用桌面 DSH 目录中的模型");
  await page.getByRole("checkbox", { name: /确认项目授权变更/ }).check();
  await page.getByRole("button", { name: "确认发布", exact: true }).click();
  await expect(page).toHaveURL(/#\/chat\/[^/?]+$/);
  await expect(page.locator(".chat-top")).toContainText("组织全局");

  await page.goto("/#/chat?bot=" + botId);
  await expect(page.getByLabel("会话运行时")).toHaveValue(
    "DSHAgent · " + chosen.label,
  );
  await page.getByLabel("会话范围").selectOption("dolphin");
  await expect(page.getByText("在 DSH 项目工作区创建只读会话。")).toBeVisible();
  await page.getByLabel("会话名称").fill("从 Studio 直接使用 DSH 模型");
  const creation = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/v1/conversations") &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "创建会话", exact: true }).click();
  const chat = (await (await creation).json()) as Conv;
  expect(chat.dsh_model_id).toBe(chosen.model);
  expect(chat.dsh_session_id).toMatch(/^session-pao-/);
  const text = page.getByRole("textbox", { name: "消息", exact: true });
  await text.fill("请用一句话问好。");
  await text.press("Enter");
  await expect(
    page
      .getByRole("log", { name: "会话消息" })
      .getByText("已完成", { exact: true }),
  ).toBeVisible({ timeout: 30_000 });
  await page.screenshot({
    path: reports + "studio-dsh-chat.png",
    animations: "disabled",
  });
  const latestDefault = (await (
    await request.get("/api/v1/plugins/dsh-agent")
  ).json()) as DshSettings;
  expect(latestDefault.effective_selection).toEqual(effective_selection);
});
