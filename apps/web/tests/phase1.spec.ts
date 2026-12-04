import { test, expect, type Locator, type Page } from "@playwright/test";
import { fileURLToPath } from "node:url";
import type { Conv, Msg } from "../src/core-client";

const reports = process.env.PAO_E2E_SCREENSHOTS_DIR
  ? process.env.PAO_E2E_SCREENSHOTS_DIR + "/"
  : fileURLToPath(
      new URL("../../../reports/phase-1-bot-chat/", import.meta.url),
    );
test.use({ actionTimeout: 10000 });

async function chooseStudioOption(
  page: Page,
  field: string,
  option: string | RegExp,
) {
  const trigger = page.getByRole("combobox", { name: field, exact: true });
  await trigger.click();
  await page
    .getByRole("listbox", { name: field, exact: true })
    .getByRole("option", { name: option, exact: true })
    .click();
}

test("真实 Bot Studio 创建、分区草稿、沙盒、发布、Diff 和回滚", async ({
  page,
}) => {
  test.skip(!process.env.PAO_E2E_LOCAL, "启动本地开发服务后运行");
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/#/settings");
  await page.getByRole("button", { name: /本地服务/ }).click();
  await page.goto("/#/organization");
  await page.getByRole("link", { name: "新建 Bot" }).click();
  const nonce = Date.now().toString(36);
  const name = "验收 Bot " + nonce;
  await page.getByLabel("显示名称").fill(name);
  await page.getByLabel("稳定标识").fill("phase-one-" + nonce);
  await page.getByRole("button", { name: "下一步" }).click();
  await page
    .getByRole("textbox", { name: "开场", exact: true })
    .fill("验证本机 Bot 对话与版本");
  await page.getByRole("button", { name: "下一步" }).click();
  await page.getByRole("button", { name: "保存草稿" }).click();
  const panel = page.getByRole("navigation", { name: "Bot 配置分区" });
  const groups = page.getByRole("group", { name: "配置分类" });
  const sections = {
    资料: ["角色卡", "行为规范"],
    能力: [
      "模型",
      "工作区",
      "Agent 会话",
      "运行绑定",
      "运行时",
      "上下文",
      "记忆策略",
      "知识与技能",
      "工具",
    ],
    管理: ["权限", "行为", "通知", "外观", "高级", "版本历史"],
  };
  for (const [group, names] of Object.entries(sections)) {
    await groups.getByRole("button", { name: group, exact: true }).click();
    await expect(panel.getByRole("button")).toHaveText(names);
  }
  await groups.getByRole("button", { name: "资料", exact: true }).click();
  await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
  await page.getByLabel("标签", { exact: true }).fill("本机验收");
  await page.getByRole("button", { name: "保存本分区" }).click();
  await expect(page.getByText("已保存本分区")).toBeVisible();
  await page.locator(".studio-role-card-head").scrollIntoViewIfNeeded();
  await page.screenshot({ path: reports + "studio-role-card.png" });
  const section = async (name: string) => {
    const group = Object.entries(sections).find(([, names]) =>
      names.includes(name),
    )![0];
    const item = groups.getByRole("button", { name: group, exact: true });
    if ((await item.getAttribute("aria-pressed")) !== "true")
      await item.click();
    await panel.getByRole("button", { name, exact: true }).click();
  };
  const saveSection = () =>
    page.getByRole("button", { name: "保存本分区" }).click();
  await section("行为规范");
  await page
    .getByRole("button", { name: "添加工作质量标准", exact: true })
    .click();
  await page
    .getByRole("textbox", { name: "工作质量标准", exact: true })
    .fill("说明证据范围");
  await section("角色卡");
  await page
    .getByRole("button", { name: "添加性格与人设", exact: true })
    .click();
  await page
    .getByRole("textbox", { name: "性格与人设", exact: true })
    .fill("专业、直接");
  const activeGroup = groups.getByRole("button", { name: "资料", exact: true });
  await expect(activeGroup).toHaveAttribute("aria-pressed", "true");
  await expect(activeGroup).toHaveCSS("color", "rgb(91, 140, 255)");
  await expect(activeGroup).toHaveCSS("background-color", /\/ 0\.2\)$/);
  await expect(
    panel.getByRole("button", { name: "角色卡", exact: true }),
  ).toHaveCSS("color", "rgb(91, 140, 255)");
  await page.getByRole("button", { name: "整段", exact: true }).click();
  const whole = page.getByLabel("整段编辑", { exact: true });
  const body = await whole.inputValue();
  expect(body).toContain("【性格与人设】\n专业、直接");
  await whole.fill("标题格式错误");
  await expect(page.getByRole("button", { name: "保存本分区" })).toBeDisabled();
  await whole.fill(body.replace("专业、直接", "专业、直接，说明依据"));
  await whole.evaluate((node) => {
    node.scrollTop = 0;
    node.blur();
  });
  await page.screenshot({
    path: reports + "studio-role-card-whole.png",
    animations: "disabled",
  });
  await page.getByRole("button", { name: "分节", exact: true }).click();
  const split = page.getByRole("button", { name: "分节", exact: true });
  await expect(split).toHaveCSS("color", "rgb(112, 154, 252)");
  await expect(split).toHaveCSS("background-color", /\/ 0\.2\)$/);
  await expect(
    page.getByRole("textbox", { name: "性格与人设", exact: true }),
  ).toHaveValue("专业、直接，说明依据");
  await saveSection();
  await expect(page.getByText("已保存本分区")).toBeVisible();
  await section("行为规范");
  await page.getByRole("button", { name: "添加沟通规则", exact: true }).click();
  await page
    .getByRole("textbox", { name: "沟通规则", exact: true })
    .fill("明确区分事实与推测");
  await page.getByRole("button", { name: "添加禁止行为", exact: true }).click();
  await page
    .getByRole("textbox", { name: "禁止行为", exact: true })
    .fill("信息不足时避免给出未经核验的结论");
  await expect
    .poll(() =>
      page
        .locator(".studio-text-cards .studio-card-head")
        .evaluateAll((labels) =>
          labels.map(
            (head) =>
              getComputedStyle(head.querySelector("label") ?? head, "::before")
                .backgroundColor,
          ),
        ),
    )
    .toEqual([
      "rgb(91, 140, 255)",
      "rgb(79, 154, 140)",
      "rgb(138, 123, 192)",
      "rgb(192, 138, 74)",
    ]);
  await saveSection();
  await expect(page.getByText("已保存本分区")).toBeVisible();
  await page.locator(".studio-role-card-head").scrollIntoViewIfNeeded();
  await page.screenshot({
    path: reports + "studio-behavior-norms.png",
    animations: "disabled",
  });
  await groups.getByRole("button", { name: "能力", exact: true }).click();
  await groups.getByRole("button", { name: "资料", exact: true }).click();
  await expect(
    panel.getByRole("button", { name: "行为规范", exact: true }),
  ).toHaveAttribute("aria-current", "true");
  await expect(
    page.getByRole("textbox", { name: "工作质量标准", exact: true }),
  ).toHaveValue("说明证据范围");
  await section("模型");
  await expect(
    page.getByRole("combobox", { name: "平台", exact: true }),
  ).toHaveText("DSH（DeepSeek Harness）");
  await expect(
    page.getByRole("combobox", { name: "大模型", exact: true }),
  ).toHaveText("跟随 DSH 默认");
  await expect(page.getByRole("combobox", { name: "思考强度" })).toHaveText(
    "跟随 DSH 默认",
  );
  await expect(page.getByRole("combobox", { name: "权限" })).toHaveText("只读");
  await saveSection();
  await expect(page.getByText("已保存本分区")).toBeVisible();
  await page.locator(".studio-title").scrollIntoViewIfNeeded();
  await page.screenshot({ path: reports + "studio-model.png" });
  await section("工作区");
  const sessionTitle = page.getByRole("textbox", { name: "会话标题" });
  await sessionTitle.fill("本机验收会话");
  await sessionTitle.press("Enter");
  await expect(page.getByText("会话标题已保存")).toBeVisible();
  await page.getByRole("button", { name: "构建工作区", exact: true }).click();
  await expect(page.getByText("工作区已构建")).toBeVisible();
  await expect(page.getByRole("switch", { name: "复用会话" })).toBeChecked();
  await page.screenshot({ path: reports + "studio-workspace.png" });
  await section("运行时");
  await expect(page.getByLabel("Runtime 适配器")).toHaveValue("DSHAgent");
  await saveSection();
  await expect(page.getByText("已保存本分区")).toBeVisible();
  await page.locator(".studio-title").scrollIntoViewIfNeeded();
  await page.screenshot({ path: reports + "studio-runtime.png" });
  await section("上下文");
  await page.getByLabel("系统指令").fill("请用 {{language}} 提供简明信息。");
  const optionalContext = page.getByRole("group", { name: "可选上下文" });
  await optionalContext.getByRole("checkbox", { name: "项目上下文" }).check();
  await optionalContext.getByRole("checkbox", { name: "最近消息" }).check();
  await page.getByRole("checkbox", { name: "包含授权工具结果" }).check();
  await saveSection();
  await expect(page.getByText("已保存本分区")).toBeVisible();
  await section("记忆策略");
  await page.getByRole("checkbox", { name: "semantic", exact: true }).check();
  await saveSection();
  await expect(page.getByText("已保存本分区")).toBeVisible();
  await section("知识与技能");
  await page.getByLabel("知识范围引用").fill("project:dolphin");
  await saveSection();
  await expect(page.getByText("已保存本分区")).toBeVisible();
  await page.locator(".studio-title").scrollIntoViewIfNeeded();
  await page.screenshot({ path: reports + "studio-knowledge.png" });
  await section("工具");
  await page.getByRole("button", { name: "添加项目上下文工具" }).click();
  await page.getByRole("checkbox", { name: "启用工具" }).check();
  await chooseStudioOption(page, "执行模式", "读取已授权的项目元数据");
  await saveSection();
  await expect(page.getByText("已保存本分区")).toBeVisible();
  await page.locator(".studio-title").scrollIntoViewIfNeeded();
  await page.screenshot({ path: reports + "studio-tools.png" });
  await section("权限");
  await page.getByRole("checkbox", { name: "Dolphin", exact: true }).check();
  await page
    .getByRole("checkbox", { name: "读取项目元数据", exact: true })
    .check();
  await page.getByRole("checkbox", { name: "项目上下文", exact: true }).check();
  await saveSection();
  await expect(page.getByText("已保存本分区")).toBeVisible();
  await page.locator(".studio-title").scrollIntoViewIfNeeded();
  await page.screenshot({ path: reports + "studio-permissions.png" });
  await section("行为");
  await page.getByRole("checkbox", { name: "回复末尾总结" }).check();
  await saveSection();
  await expect(page.getByText("已保存本分区")).toBeVisible();
  await section("通知");
  await page.getByLabel("事件", { exact: true }).fill("message_received");
  await saveSection();
  await expect(page.getByText("已保存本分区")).toBeVisible();
  await section("外观");
  await chooseStudioOption(page, "主题色", "琥珀");
  await saveSection();
  await expect(page.getByText("已保存本分区")).toBeVisible();
  await section("高级");
  await page.getByLabel("备注", { exact: true }).fill("Phase 1 浏览器验收");
  await page.getByRole("checkbox", { name: "显示沙盒输入预览" }).check();
  page.once("dialog", (dialog) => dialog.dismiss());
  await page.getByRole("link", { name: "返回工作区" }).click();
  await expect(page.getByLabel("备注", { exact: true })).toHaveValue(
    "Phase 1 浏览器验收",
  );
  await saveSection();
  await expect(page.getByText("已保存本分区")).toBeVisible();
  await page.getByRole("button", { name: "校验", exact: true }).click();
  await expect(page.locator(".studio-feedback")).toHaveText("校验通过");
  await page.getByRole("button", { name: "沙盒测试", exact: true }).click();
  await page.getByLabel("测试消息").fill("用一句简单中文和我打招呼。");
  await page.getByRole("button", { name: "运行测试" }).click();
  await expect(
    page.locator(".studio-summary").getByText("已完成", { exact: true }),
  ).toBeVisible({ timeout: 40_000 });
  await expect(page.locator("p.studio-test-result")).not.toBeEmpty();
  await page.getByText("查看输入快照", { exact: true }).click();
  await expect(page.locator("pre.studio-test-result")).toContainText(
    "用一句简单中文和我打招呼。",
  );
  await page.getByRole("button", { name: "发布", exact: true }).click();
  await page.getByLabel("变更理由").fill("浏览器首发");
  await page.getByRole("checkbox", { name: /确认项目授权变更/ }).check();
  const studioUrl = page.url();
  await page.getByRole("button", { name: "确认发布" }).click();
  await expect(page).toHaveURL(/#\/chat\/[^/?]+$/);
  await page.goto(studioUrl);
  await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
  await section("角色卡");
  await page
    .getByRole("textbox", { name: "开场", exact: true })
    .fill("清晰且简练");
  await page.getByRole("button", { name: "发布", exact: true }).click();
  await page.getByLabel("变更理由").fill("改进表达");
  await page.getByRole("button", { name: "确认发布" }).click();
  await expect(page.getByText("已发布 v2", { exact: true })).toBeVisible();
  await section("版本历史");
  await page.getByLabel("起始版本").selectOption({ label: "v1" });
  await page.getByLabel("目标版本").selectOption({ label: "v2" });
  await expect(
    page.getByText("role_card.cards.0.lead", { exact: true }),
  ).toBeVisible();
  await page.screenshot({ path: reports + "studio-history.png" });
  await page.getByRole("button", { name: "回滚到 v1" }).click();
  await page.getByLabel("变更理由").fill("检查回滚产生新版本");
  await page.getByRole("button", { name: "确认回滚" }).click();
  await expect(page.getByText("已发布 v3", { exact: true })).toBeVisible();
  await section("角色卡");
  await expect(
    page.getByRole("textbox", { name: "开场", exact: true }),
  ).toHaveValue("验证本机 Bot 对话与版本");
  await page.setViewportSize({ width: 1024, height: 768 });
  await page.screenshot({ path: reports + "studio-tablet.png" });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "收起摘要", exact: true }).click();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await page.screenshot({ path: reports + "studio-mobile.png" });

  const id = /bots\/([^/]+)\/studio/.exec(new URL(page.url()).hash)?.[1];
  expect(id).toBeTruthy();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/#/organization/" + id);
  await page.getByRole("link", { name: "新建成员会话" }).click();
  await page.getByLabel("会话名称").fill("Phase 1 模型对话 " + nonce);
  await expect(page.getByLabel("会话运行时")).toHaveValue(
    "DSHAgent · 跟随 DSH 默认",
  );
  await page.getByRole("button", { name: "创建会话" }).click();
  await expect(page.getByText("会话已建立", { exact: true })).toBeVisible();
  await page
    .getByRole("textbox", { name: "消息", exact: true })
    .fill("请用一句简短中文解释什么是固定版本。");
  await page.getByRole("button", { name: "发送消息", exact: true }).click();
  await expect(
    page.locator(".message.bot").getByText("已完成", { exact: true }),
  ).toBeVisible({ timeout: 35_000 });
  await expect(page.locator(".message.bot .rich-text")).not.toBeEmpty();
  await page.screenshot({ path: reports + "chat-dsh-default.png" });
  await page.getByRole("button", { name: "Bot 更多操作" }).click();
  await page.screenshot({ path: reports + "chat-menu.png" });
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "暂停 Bot" }).click();
  await expect(page.locator(".chat-top").getByText(/已暂停/)).toBeVisible();
  await page.getByRole("button", { name: "Bot 更多操作" }).click();
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "恢复 Bot" }).click();
  await expect(page.locator(".chat-top").getByText(/可用/)).toBeVisible();
  const message = page.getByRole("textbox", { name: "消息", exact: true });
  await message.fill("请列出中国传统节气并逐个介绍。");
  await page.getByRole("button", { name: "发送消息", exact: true }).click();
  await page.getByRole("button", { name: "停止生成", exact: true }).click();
  await expect(
    page.locator(".message.bot").getByText("已停止", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Bot 更多操作" }).click();
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "归档 Bot", exact: true }).click();
  await expect(
    page.getByText("该 Bot 已归档。可以查看会话历史。", { exact: true }),
  ).toBeVisible();
  await page.goto("/bots/" + id + "/studio?section=history");
  await expect(
    page.locator(".studio-history").getByText("当前发布", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "发布", exact: true }),
  ).toHaveCount(0);
});

async function sampleImage(page: Page) {
  const uri = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 440;
    canvas.height = 220;
    const c = canvas.getContext("2d")!;
    c.fillStyle = "#e7f1ea";
    c.fillRect(0, 0, 440, 220);
    c.fillStyle = "#255b45";
    c.font = "bold 25px system-ui";
    c.fillText("Phase 1 · Image upload", 28, 45);
    [78, 121, 96, 140, 108, 126].forEach((height, i) => {
      c.fillStyle = i % 2 ? "#72967e" : "#367458";
      c.fillRect(32 + i * 63, 195 - height, 43, height);
    });
    return canvas.toDataURL("image/png");
  });
  return Buffer.from(uri.split(",")[1], "base64");
}

async function messageAction(message: Locator, name: string) {
  await message.getByRole("button", { name: "消息操作", exact: true }).click();
  await message.getByRole("button", { name, exact: true }).click();
}

test("真实聊天：图片选取、粘贴、拖拽、重试、@Bot、引用和 Thread", async ({
  page,
  context,
  request,
}) => {
  test.skip(!process.env.PAO_E2E_LOCAL, "启动本地开发服务后运行");
  test.setTimeout(150_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  const nonce = Date.now().toString(36);
  await page.goto("/#/chat");
  await expect(page.getByRole("link", { name: "本地服务" })).toBeVisible();
  await page.getByRole("button", { name: "新建 Bot 或会话", exact: true }).click();
  await page.getByRole("button", { name: "新建会话", exact: true }).click();
  await page
    .getByRole("combobox", { name: "成员", exact: true })
    .selectOption({ label: "Dolphin 错误报表 Bot" });
  await page.getByLabel("会话范围").selectOption("dolphin");
  await page.getByLabel("会话名称").fill("Phase 1 聊天与图片 " + nonce);
  await expect(page.getByLabel("会话运行时")).toHaveValue(
    "DSHAgent · 跟随 DSH 默认",
  );
  const creation = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/v1/conversations") &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "创建会话" }).click();
  const conversation = (await (await creation).json()) as Conv;
  const messagePath = "/api/v1/conversations/" + conversation.id + "/messages";
  await expect(page.getByText("会话已建立", { exact: true })).toBeVisible();
  const main = page.getByRole("log", { name: "会话消息", exact: true });
  const box = page.getByRole("textbox", { name: "消息", exact: true });
  await box.fill("本机聊天验收");
  await box.press("Shift+Enter");
  expect(await box.inputValue()).toBe("本机聊天验收\n");
  await box.dispatchEvent("compositionstart");
  await box.press("Enter");
  await expect(main.locator(".message")).toHaveCount(0);
  await box.dispatchEvent("compositionend");
  await box.press("Enter");
  await expect(
    main
      .locator(".message.owner .rich-text")
      .getByText("本机聊天验收", { exact: true }),
  ).toBeVisible();
  await expect(
    main
      .locator(".message.bot")
      .getByText("Dolphin 错误报表 Bot", { exact: true }),
  ).toBeVisible();

  const png = await sampleImage(page);
  let broken = true;
  await page.route("**/api/v1/attachments/images", (route) => {
    if (broken) {
      broken = false;
      return route.fulfill({ status: 503, json: { detail: "测试上传失败" } });
    }
    return route.continue();
  });
  await page.getByLabel("选择聊天图片", { exact: true }).setInputFiles({
    name: "phase-one-upload.png",
    mimeType: "image/png",
    buffer: png,
  });
  await page.getByRole("button", { name: "重试上传", exact: true }).click();
  await expect(page.getByText("已上传", { exact: true })).toBeVisible();
  await expect(
    page.getByRole("button", { name: "发送消息", exact: true }),
  ).toBeDisabled();
  await page.getByRole("checkbox", { name: /当前接收者无法理解图片/ }).check();
  await page.getByRole("button", { name: "发送消息", exact: true }).click();
  const img = main.getByRole("img", {
    name: "phase-one-upload.png",
    exact: true,
  });
  await expect(img).toBeVisible();
  await expect
    .poll(() => img.evaluate((node) => (node as HTMLImageElement).naturalWidth))
    .toBe(440);
  await page
    .getByRole("button", { name: "放大图片 phase-one-upload.png" })
    .click();
  const lightbox = page.getByRole("dialog", { name: "图片预览" });
  await expect(lightbox.getByRole("img")).toBeVisible();
  await page.screenshot({ path: reports + "chat-image-preview.png" });
  await page.getByRole("button", { name: "关闭图片预览" }).click();

  await box.fill("@");
  const picker = page.getByRole("listbox", { name: "可提及的 Bot" });
  await expect(
    picker.getByRole("option", { name: /Dolphin 问题排查 Bot/ }),
  ).toBeVisible();
  await page.screenshot({ path: reports + "chat-mention-picker.png" });
  await box.fill("@dolphin-investigator");
  await box.press("ArrowDown");
  await box.press("Enter");
  await box.fill("这是仅发给排查 Bot 的定向回复验收。");
  await box.press("Enter");
  await expect(
    main
      .locator(".message.bot")
      .getByText("Dolphin 问题排查 Bot", { exact: true }),
  ).toHaveCount(1);
  await expect(
    main
      .locator(".message.bot")
      .getByText("Dolphin 错误报表 Bot", { exact: true }),
  ).toHaveCount(2);

  const chip = main.locator(".message .mention-chip");
  await expect(chip).toHaveText("@Dolphin 问题排查 Bot");
  expect((await chip.boundingBox())?.width).toBeGreaterThan(80);
  const root = main.locator(".message.owner").first();
  const rootId = (await root.getAttribute("id"))!.replace(/^message-/, "");
  const panel = page.getByRole("region", { name: "Thread", exact: true });
  await context.grantPermissions(["clipboard-read", "clipboard-write"], {
    origin: new URL(page.url()).origin,
  });
  await messageAction(root, "复制消息");
  await expect
    .poll(() => page.evaluate(() => navigator.clipboard.readText()))
    .toBe("本机聊天验收");
  await messageAction(root, "引用回复");
  await expect(page.locator(".composer-quote")).toContainText("本机聊天验收");
  await expect(panel).toHaveCount(0);
  await box.fill("这是主会话引用");
  const quoted = page.waitForResponse(
    (response) =>
      response.url().endsWith(messagePath) &&
      response.request().method() === "POST",
  );
  await box.press("Enter");
  expect(await (await quoted).json()).toMatchObject({
    reply_to_message_id: rootId,
    thread_id: null,
  });
  const quote = main
    .locator(".message.owner")
    .filter({ hasText: "这是主会话引用" });
  await quote
    .getByRole("button", { name: "本机聊天验收", exact: true })
    .click();
  await expect(root).toHaveClass(/message-highlight/);
  const mainUrl = page.url();
  const observer = await context.newPage();
  await observer.goto(mainUrl);
  const observerRoot = observer.locator("#message-" + rootId);
  await expect(observerRoot).toBeVisible();
  await messageAction(root, "在 Thread 中讨论");
  const threadBox = panel.getByRole("textbox", { name: "Thread 消息" });
  await expect(panel.locator(".thread-root")).toContainText("本机聊天验收");
  await expect(panel.locator(".composer-quote")).toHaveCount(0);
  await expect(
    observerRoot.getByText("开始讨论", { exact: true }),
  ).toBeVisible();
  const threadUrl = page.url();
  const threadId = new URLSearchParams(threadUrl.split("?")[1]).get("thread");
  expect(threadId).toBeTruthy();
  const threadPath = "/api/v1/threads/" + threadId;
  await messageAction(panel.locator(".thread-root"), "引用回复");
  await expect(panel.locator(".composer-quote")).toContainText("本机聊天验收");
  function transfer(name: string) {
    return page.evaluateHandle(
      ({ bytes, name }) => {
        const transfer = new DataTransfer();
        transfer.items.add(
          new File([new Uint8Array(bytes)], name, { type: "image/png" }),
        );
        return transfer;
      },
      { bytes: Array.from(png), name },
    );
  }
  await threadBox.fill("Thread 文字与两张图片");
  const clip = await transfer("pasted.png");
  await threadBox.evaluate((input, clipboardData) => {
    input.dispatchEvent(
      new ClipboardEvent("paste", {
        clipboardData,
        bubbles: true,
        cancelable: true,
      }),
    );
  }, clip);
  await expect(
    panel.getByRole("img", { name: "pasted.png", exact: true }),
  ).toBeVisible();
  const dragged = await transfer("dragged.png");
  await panel
    .locator(".composer")
    .dispatchEvent("drop", { dataTransfer: dragged });
  await expect(panel.getByText("已上传", { exact: true })).toHaveCount(2);
  await panel.getByRole("checkbox", { name: /当前接收者无法理解图片/ }).check();
  const sendThread = panel.getByRole("button", {
    name: "发送 Thread 消息",
    exact: true,
  });
  const deliveryKeys: string[] = [];
  const messageUrl = "**" + messagePath;
  await page.route(messageUrl, async (route) => {
    const sent = route.request().postDataJSON() as {
      client_message_id: string;
      thread_id: string;
      reply_to_message_id: string;
    };
    expect(sent.thread_id).toBe(threadId);
    expect(sent.reply_to_message_id).toBe(rootId);
    deliveryKeys.push(sent.client_message_id);
    if (deliveryKeys.length === 1) {
      const committed = await route.fetch();
      expect(committed.status()).toBe(201);
      await route.fulfill({
        status: 503,
        json: { detail: "测试发送回执丢失" },
      });
    } else {
      await route.continue();
    }
  });
  await sendThread.click();
  await expect(
    panel.getByText("测试发送回执丢失", { exact: true }),
  ).toBeVisible();
  await expect(threadBox).toHaveValue("Thread 文字与两张图片");
  await sendThread.click();
  await expect(threadBox).toHaveValue("");
  expect(deliveryKeys).toHaveLength(2);
  expect(deliveryKeys[0]).toBe(deliveryKeys[1]);
  await page.unroute(messageUrl);
  const replies = panel.getByRole("log", { name: "Thread 回复" });
  await expect(
    replies
      .locator(".message.owner .rich-text")
      .getByText("Thread 文字与两张图片", { exact: true }),
  ).toHaveCount(1);
  await expect(
    replies.getByRole("img", { name: "pasted.png", exact: true }),
  ).toBeVisible();
  const dropped = replies.getByRole("img", {
    name: "dragged.png",
    exact: true,
  });
  await expect(dropped).toBeVisible();
  await expect
    .poll(() =>
      dropped.evaluate((node) => (node as HTMLImageElement).naturalWidth),
    )
    .toBe(440);
  await expect(
    replies.locator(".message.bot").getByText("已完成", { exact: true }),
  ).toBeVisible({ timeout: 45000 });
  await expect(replies.getByText("DSH Agent", { exact: true })).toBeVisible();
  await replies
    .getByRole("button", { name: "本机聊天验收", exact: true })
    .click();
  await expect(root).toHaveClass(/message-highlight/);
  await expect(panel).toBeVisible();
  await expect(
    main.getByText("Thread 文字与两张图片", { exact: true }),
  ).toHaveCount(0);
  const detail = async () => {
    const response = await request.get(threadPath, {
      params: { conversation_id: conversation.id },
    });
    expect(response.ok()).toBeTruthy();
    return (await response.json()) as {
      agent_session: { id: string; native_session_id: string };
      messages: Msg[];
      summary: { latest_reply: { sender_name: string; summary: string } };
    };
  };
  const firstTurn = await detail();
  expect(firstTurn.messages).toHaveLength(2);
  const nativeSession = firstTurn.agent_session;
  expect(nativeSession.native_session_id).toMatch(/^session-pao-/);
  const mainSession = await (await request.get(`/api/v1/conversations/${conversation.id}/agent-session`)).json();
  expect(nativeSession.native_session_id).not.toBe(mainSession?.native_session_id);
  await expect(observerRoot.getByText(/讨论 · 2 条回复/)).toBeVisible();
  await expect(observerRoot).toContainText(
    firstTurn.summary.latest_reply.sender_name,
  );
  await expect(observerRoot).toContainText(
    firstTurn.summary.latest_reply.summary,
  );
  await expect(observerRoot.getByText(/最近活动/)).toBeVisible();
  await observer.close();

  await page.reload();
  await expect(threadBox).toBeVisible();
  await expect(
    replies.getByRole("img", { name: "pasted.png", exact: true }),
  ).toBeVisible();
  expect((await detail()).agent_session).toEqual(nativeSession);
  const mainBounds = (await main.boundingBox())!;
  const threadBounds = (await panel.boundingBox())!;
  expect(mainBounds.width).toBeGreaterThan(480);
  expect(threadBounds.x).toBeGreaterThanOrEqual(
    mainBounds.x + mainBounds.width - 1,
  );
  const openDiscussion = root.getByText(/讨论 · 2 条回复/);
  await openDiscussion.scrollIntoViewIfNeeded();
  await replies.evaluate((log) => {
    log.scrollTop = 0;
  });
  await page.screenshot({
    path: reports + "thread-special-desktop.png",
    animations: "disabled",
  });

  const closeDiscussion = panel.getByRole("link", {
    name: "关闭 Thread",
    exact: true,
  });
  await closeDiscussion.click();
  await expect(panel).toHaveCount(0);
  await openDiscussion.scrollIntoViewIfNeeded();
  const desktopScroll = await main.evaluate((log) => log.scrollTop);
  await openDiscussion.click();
  await expect(threadBox).toBeVisible();
  expect(page.url()).toBe(threadUrl);
  await closeDiscussion.click();
  await expect(panel).toHaveCount(0);
  await expect
    .poll(() => main.evaluate((log) => log.scrollTop))
    .toBe(desktopScroll);

  const reopened = await context.newPage();
  await reopened.setViewportSize({ width: 390, height: 844 });
  await reopened.goto(threadUrl);
  const mobile = reopened.getByRole("region", { name: "Thread", exact: true });
  const mobileBox = mobile.getByRole("textbox", { name: "Thread 消息" });
  const mobileReplies = mobile.getByRole("log", { name: "Thread 回复" });
  const mobileMain = reopened.getByRole("log", {
    name: "会话消息",
    exact: true,
  });
  await expect(
    mobileReplies.getByRole("img", { name: "pasted.png", exact: true }),
  ).toBeVisible();
  await expect(mobileMain).toBeHidden();
  expect(
    await reopened.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  const mobileOwner = mobileReplies.locator(".message.owner").first();
  await messageAction(mobileOwner, "在 Thread 中继续讨论");
  expect(reopened.url()).toBe(threadUrl);
  await messageAction(mobileOwner, "引用回复");
  await mobileBox.fill("@");
  await mobile.getByRole("option", { name: /Dolphin 问题排查 Bot/ }).click();
  const mobileText = "请用一句话说明下一步该核对哪些指标。";
  await mobileBox.fill(mobileText);
  const goBack = mobile.getByRole("link", { name: "返回主会话", exact: true });
  await goBack.click();
  await expect(mobile).toHaveCount(0);
  const mobileSummary = mobileMain
    .locator("#message-" + rootId)
    .getByText(/讨论 · 2 条回复/);
  await mobileSummary.scrollIntoViewIfNeeded();
  const mobileScroll = await mobileMain.evaluate((log) => log.scrollTop);
  const mobilePageScroll = await reopened.evaluate(() => window.scrollY);
  await mobileSummary.click();
  await expect(mobileBox).toHaveValue(mobileText);
  await expect(mobile.locator(".composer-quote")).toContainText(
    "Thread 文字与两张图片",
  );
  await expect(
    mobile.getByRole("button", { name: /移除提及 Dolphin 问题排查 Bot/ }),
  ).toBeVisible();
  await mobile.getByLabel("选择 Thread 图片", { exact: true }).setInputFiles({
    name: "mobile-trend.png",
    mimeType: "image/png",
    buffer: png,
  });
  await expect(mobile.getByText("已上传", { exact: true })).toBeVisible();
  await mobile
    .getByRole("checkbox", { name: /当前接收者无法理解图片/ })
    .check();
  await mobile
    .getByRole("button", { name: "发送 Thread 消息", exact: true })
    .click();
  const followUp = mobileReplies
    .locator(".message.owner")
    .filter({ hasText: mobileText });
  await expect(
    followUp.getByRole("img", { name: "mobile-trend.png", exact: true }),
  ).toBeVisible();
  await followUp
    .getByRole("button", { name: "Thread 文字与两张图片", exact: true })
    .click();
  await expect(mobileOwner).toHaveClass(/message-highlight/);
  await expect(mobileReplies.locator(".message.bot")).toHaveCount(2);
  await expect(mobileReplies.locator(".message.bot").last()).toContainText(
    "Dolphin 问题排查 Bot",
  );
  await expect(
    mobileReplies
      .locator(".message.bot")
      .last()
      .getByText("已完成", { exact: true }),
  ).toBeVisible({ timeout: 45_000 });
  await followUp.evaluate((message) =>
    message.scrollIntoView({ block: "start" }),
  );
  await reopened.screenshot({
    path: reports + "thread-special-mobile.png",
    animations: "disabled",
  });
  await goBack.click();
  await expect(mobile).toHaveCount(0);
  await expect
    .poll(() => mobileMain.evaluate((log) => log.scrollTop))
    .toBe(mobileScroll);
  await expect
    .poll(() => reopened.evaluate(() => window.scrollY))
    .toBe(mobilePageScroll);
  await expect(mobileMain.getByText(/讨论 · 4 条回复/)).toBeVisible();
  const mainHistory = await request.get(messagePath, {
    params: { scope: "main" },
  });
  expect(mainHistory.ok()).toBeTruthy();
  expect(
    ((await mainHistory.json()) as Msg[]).every(
      (message) => !message.thread_id,
    ),
  ).toBeTruthy();
  expect((await detail()).messages.map((message) => message.thread_id)).toEqual(
    Array(4).fill(threadId),
  );
  await reopened.setViewportSize({ width: 1024, height: 768 });
  await reopened.screenshot({ path: reports + "chat-tablet.png" });
  await reopened.close();
});
