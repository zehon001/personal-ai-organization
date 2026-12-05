import { screenshotDirectory } from "./screenshot-output";
import { test, expect, type Locator, type Page } from "@playwright/test";
import type { Conv, Msg } from "../src/core-client";

const reports = screenshotDirectory("studio");
test.use({ actionTimeout: 10000 });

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
    .selectOption({ label: "文档整理 Bot" });
  await page.getByLabel("会话范围").selectOption("atlas");
  await page.getByLabel("会话名称").fill("聊天与图片 " + nonce);
  const creation = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/v1/conversations") &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "创建会话" }).click();
  const conversation = (await (await creation).json()) as Conv;
  const messagePath = "/api/v1/conversations/" + conversation.id + "/messages";
  const main = page.getByRole("log", { name: "会话消息", exact: true });
  const box = page.getByRole("textbox", { name: "消息", exact: true });
  await box.fill("本机聊天验收");
  await box.press("Shift+Enter");
  expect(await box.inputValue()).toBe("本机聊天验收\n");
  await expect(page.getByRole("button", { name: "发送消息", exact: true })).toBeEnabled();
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
      .getByText("文档整理 Bot", { exact: true }),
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
    picker.getByRole("option", { name: /证据审核 Bot/ }),
  ).toBeVisible();
  await page.screenshot({ path: reports + "chat-mention-picker.png" });
  await box.fill("@evidence-reviewer");
  await box.press("ArrowDown");
  await box.press("Enter");
  await box.fill("这是仅发给排查 Bot 的定向回复验收。");
  await box.press("Enter");
  await expect(
    main
      .locator(".message.bot")
      .getByText("证据审核 Bot", { exact: true }),
  ).toHaveCount(1);
  await expect(
    main
      .locator(".message.bot")
      .getByText("文档整理 Bot", { exact: true }),
  ).toHaveCount(2);

  const chip = main.locator(".message .mention-chip");
  await expect(chip).toHaveText("@证据审核 Bot");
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
    panel.getByRole("alert").filter({ hasText: "测试发送回执丢失" }),
  ).toBeVisible();
  await expect(threadBox).toHaveValue("Thread 文字与两张图片");
  await panel.getByRole("button", { name: "核验／重试原消息" }).click();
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
      agent_session: { id: string };
      messages: Msg[];
      summary: { latest_reply: { sender_name: string; summary: string } };
    };
  };
  const firstTurn = await detail();
  expect(firstTurn.messages).toHaveLength(2);
  const threadSession = firstTurn.agent_session;
  expect(threadSession.id).toBeTruthy();
  const mainSession = await (await request.get(`/api/v1/conversations/${conversation.id}/agent-session`)).json();
  expect(mainSession.id).toBeTruthy();
  expect(threadSession.id).not.toBe(mainSession.id);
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
  expect((await detail()).agent_session.id).toBe(threadSession.id);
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
  await mobile.getByRole("option", { name: /证据审核 Bot/ }).click();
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
    mobile.getByRole("button", { name: /移除提及 证据审核 Bot/ }),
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
    "证据审核 Bot",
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
