import { screenshotDirectory } from "../screenshot-output";
import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import type {
  Block,
  Conv,
  LocalBot,
  MessageAttachment,
  Msg,
  TextAttachmentInput,
} from "../../src/core-client";

const stabilityScreenshots = screenshotDirectory("chat-stability");

const screenshots = screenshotDirectory("chat-attachments");
const stamp = "2026-11-29T03:00:00Z";
const bot: LocalBot = {
  id: "attachment-bot",
  slug: "attachment-bot",
  display_name: "附件验收 Bot",
  description: "只读取本轮提供的资料",
  lifecycle: "active",
  current_profile_version_id: "profile-v1",
  default_conversation_id: "attachment-chat",
};
const conv: Conv = {
  id: "attachment-chat",
  title: "聊天附件验收",
  status: "open",
  bot_id: bot.id,
  project_id: null,
  scope: "organization",
  is_default: true,
  profile_version_id: "profile-v1",
  agent_state: "ready",
};
const historical: MessageAttachment = {
  id: "historical-attachment",
  message_id: "historical-message",
  name: "历史说明.md",
  mime_type: "text/markdown",
  byte_size: 18,
  checksum: "a".repeat(64),
  scanned_at: stamp,
};
type SentBody = {
  content_json: Block[];
  attachments: TextAttachmentInput[];
  client_message_id: string;
};

async function fixture(
  page: Page,
  failFirst: boolean | number = false,
  lostResponse: boolean | number = false,
) {
  const messages: Msg[] = [
    {
      id: historical.message_id,
      sequence: 1,
      sender_type: "owner",
      sender_id: "owner",
      content: { text: "请整理这份资料。" },
      attachments: [historical],
      delivery_status: "sent",
      created_at: stamp,
    },
    {
      id: "historical-reply",
      sequence: 2,
      sender_type: "bot",
      sender_id: bot.id,
      content: { text: "已有附件继续保留，可查看和下载。" },
      created_at: stamp,
    },
  ];
  const sent: { body: SentBody; key: string }[] = [];
  let hold: Promise<void> | undefined;
  let finish = () => {};
  let imageFailures = 0;
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    if (path === "/api/v1/bots") return route.fulfill({ json: [bot] });
    if (path === "/api/v1/conversations")
      return route.fulfill({
        json: [
          conv,
          { ...conv, id: "other-chat", title: "另一个会话", is_default: false },
        ],
      });
    if (path.endsWith("/profile"))
      return route.fulfill({
        json: {
          id: "profile-v1",
          version_number: 1,
          status: "published",
          profile: {
            role_card: {
              identity: { slug: bot.slug, display_name: bot.display_name },
            },
            permissions: { project_allowlist: [] },
          },
        },
      });
    if (path.endsWith("/mention-picker"))
      return route.fulfill({
        json: [{ ...bot, vision: false, model_available: true }],
      });
    if (path.endsWith("/agent-session")) return route.fulfill({ json: null });
    if (path.endsWith("/stream"))
      return route.fulfill({
        contentType: "text/event-stream",
        body: ": connected\n\n",
      });
    if (path === "/api/v1/attachments/images") {
      imageFailures++;
      if (imageFailures === 1)
        return route.fulfill({
          status: 503,
          json: { detail: "测试图片上传失败" },
        });
      return route.fulfill({ status: 201, json: { id: "uploaded-image" } });
    }
    if (path === "/api/v1/conversations/" + conv.id + "/messages") {
      if (request.method() === "POST") {
        const body = request.postDataJSON() as SentBody;
        sent.push({ body, key: request.headers()["idempotency-key"] });
        if (failFirst && sent.length === 1)
          return route.fulfill({
            status: typeof failFirst === "number" ? failFirst : 503,
            json: { detail: "测试消息提交失败，资料尚未发送" },
          });
        if (hold) await hold;
        const message: Msg = {
          id: "sent-message",
          sequence: 3,
          sender_type: "owner",
          sender_id: "owner",
          content: {
            text: (body.content_json ?? [])
              .filter((b) => b.type === "text")
              .map((b) => b.text)
              .join("\n"),
          },
          content_json: body.content_json,
          delivery_status: "sent",
          created_at: stamp,
          attachments: body.attachments.map((item, i) => ({
            id: "sent-attachment-" + i,
            message_id: "sent-message",
            name: item.name,
            mime_type: item.mime_type,
            byte_size: Buffer.byteLength(item.content),
            checksum: "checksum-" + i,
            scanned_at: stamp,
          })),
        };
        if (!messages.some((m) => m.id === message.id)) messages.push(message);
        if (
          lostResponse &&
          sent.length === (typeof lostResponse === "number" ? lostResponse : 1)
        )
          return route.abort("connectionfailed");
        return route.fulfill({ status: 201, json: message });
      }
      return route.fulfill({
        json: messages.filter(
          (m) => m.sequence > Number(url.searchParams.get("after")),
        ),
      });
    }
    if (path.startsWith("/api/v1/attachments/"))
      return route.fulfill({
        json: { ...historical, content: "**历史资料仍可读**" },
      });
    return route.fulfill({ json: [] });
  });
  await page.goto("/#/chat/" + conv.id);
  await expect(
    page.getByRole("textbox", { name: "消息", exact: true }),
  ).toBeVisible();
  return {
    sent,
    messages,
    hold: () => {
      hold = new Promise<void>((resolve) => {
        finish = resolve;
      });
    },
    finish: () => finish(),
  };
}
const textFile = (
  name = "本轮资料.txt",
  content = "附件里的核验词：海风七三",
) => ({
  name,
  mimeType: name.endsWith(".md") ? "text/markdown" : "text/plain",
  buffer: Buffer.from(content),
});

for (const action of ["取消", "更换", "保留"])
  test(`局部收尾：引用恢复校验返回前${action}引用`, async ({ page }) => {
    const state = await fixture(page);
    const key = "pao-chat-draft:attachment-chat:main";
    await page.evaluate(
      ({ key, quote }) =>
        sessionStorage.setItem(
          key,
          JSON.stringify({
            text: "引用恢复的草稿",
            editId: "quote-revision",
            mentions: [],
            images: [],
            documents: [],
            consent: false,
            quote,
          }),
        ),
      { key, quote: state.messages[0] },
    );
    let finish = () => {};
    const delayed = new Promise<void>((resolve) => {
      finish = resolve;
    });
    let validating = false;
    await page.route(
      "**/api/v1/conversations/attachment-chat/messages/historical-message",
      async (route) => {
        validating = true;
        await delayed;
        return route.fulfill({
          status: 403,
          json: { detail: "旧引用无权读取" },
        });
      },
    );
    await page.reload();
    await expect.poll(() => validating).toBeTruthy();
    if (action === "取消")
      await page.getByRole("button", { name: "取消引用", exact: true }).click();
    if (action === "更换") {
      await page
        .locator("#message-historical-reply")
        .getByRole("button", { name: "消息操作", exact: true })
        .click();
      await page.getByRole("button", { name: "引用回复", exact: true }).click();
      await expect(page.locator(".composer-quote")).toContainText(
        state.messages[1].content.text!,
      );
    }
    finish();
    const send = page.getByRole("button", { name: "发送消息", exact: true });
    if (action === "保留") {
      await expect(page.getByRole("alert")).toContainText("引用消息当前不可用");
      await expect(send).toBeDisabled();
      return;
    }
    await expect(send).toBeEnabled();
    await expect(page.getByRole("alert")).toHaveCount(0);
    if (action === "取消")
      await expect(page.locator(".composer-quote")).toHaveCount(0);
    else {
      mkdirSync(stabilityScreenshots, { recursive: true });
      await page.screenshot({
        path: stabilityScreenshots + "local-quote-replaced.png",
      });
    }
    await send.click();
    await expect.poll(() => state.sent.length).toBe(1);
    expect(
      (state.sent[0].body as SentBody & { reply_to_message_id?: string })
        .reply_to_message_id,
    ).toBe(action === "取消" ? undefined : "historical-reply");
  });

test("输入框多文件选择、预览、移除后随消息提交，历史附件只读可下载", async ({
  page,
}) => {
  const state = await fixture(page);
  await expect(
    page.getByRole("button", { name: "消息附件", exact: true }),
  ).toHaveCount(0);
  await expect(page.getByLabel("添加文本附件", { exact: true })).toHaveCount(0);
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "添加附件", exact: true }).click();
  const picker = await chooser;
  expect(picker.isMultiple()).toBe(true);
  await picker.setFiles([
    textFile(),
    textFile("说明.md", "# 本轮说明"),
    textFile("移除.txt", "不发送"),
  ]);
  const pending = page.getByLabel("待发送附件", { exact: true });
  await expect(pending.locator(".pending-attachment")).toHaveCount(3);
  await expect(pending).toContainText("TXT");
  await expect(pending).toContainText("Markdown");
  await expect(pending).toContainText("字节");
  await page
    .getByRole("button", { name: "移除附件 移除.txt", exact: true })
    .click();
  await expect(pending.locator(".pending-attachment")).toHaveCount(2);
  await page
    .getByRole("textbox", { name: "消息", exact: true })
    .fill("请读取这两份附件。");
  await expect(pending).toContainText("待发送");
  mkdirSync(screenshots, { recursive: true });
  await page.screenshot({ path: screenshots + "after.png" });
  await page.getByRole("button", { name: "发送消息", exact: true }).click();
  await expect(
    page.getByRole("textbox", { name: "消息", exact: true }),
  ).toHaveValue("");
  await expect(pending).toHaveCount(0);
  expect(state.sent).toHaveLength(1);
  expect(state.sent[0].body.attachments).toEqual([
    {
      name: "本轮资料.txt",
      mime_type: "text/plain",
      content: "附件里的核验词：海风七三",
    },
    { name: "说明.md", mime_type: "text/markdown", content: "# 本轮说明" },
  ]);
  await expect(
    page.locator("#message-sent-message .message-attachment"),
  ).toHaveCount(2);
  await expect(
    page.locator("#message-sent-message .author time"),
  ).toContainText("已提交");
  await page.getByRole("button", { name: /^历史说明\.md/ }).click();
  await expect(page.locator(".attachment-list strong")).toHaveText(
    "历史资料仍可读",
  );
  const download = page.waitForEvent("download");
  await page
    .getByRole("button", { name: "下载附件 历史说明.md", exact: true })
    .click();
  expect((await download).suggestedFilename()).toBe("历史说明.md");
  await page
    .locator("#message-historical-message")
    .getByRole("button", { name: "消息操作", exact: true })
    .click();
  await expect(
    page.locator("#message-menu-main-historical-message"),
  ).toBeVisible();
  await expect(
    page.locator("#message-menu-main-historical-message"),
  ).not.toContainText("附件");
  await page.reload();
  await expect(
    page.locator("#message-historical-message .message-attachment"),
  ).toHaveCount(1);
  await expect(
    page.getByRole("button", { name: "消息附件", exact: true }),
  ).toHaveCount(0);
});

test("消息提交失败保留文字附件，同一请求重试且提交期间阻止重复发送", async ({
  page,
}) => {
  const state = await fixture(page, true);
  const box = page.getByRole("textbox", { name: "消息", exact: true });
  const send = page.getByRole("button", { name: "发送消息", exact: true });
  await box.fill("失败后继续保留。");
  await page
    .getByLabel("选择聊天附件", { exact: true })
    .setInputFiles(textFile());
  await expect(send).toBeEnabled();
  await send.click();
  await expect(page.getByRole("alert")).toContainText("测试消息提交失败");
  await expect(box).toHaveValue("失败后继续保留。");
  await expect(page.getByLabel("待发送附件")).toContainText("本轮资料.txt");
  await expect(page.locator("#message-sent-message")).toHaveCount(0);
  expect(await page.evaluate(() => JSON.stringify(sessionStorage))).toContain(
    "附件里的核验词",
  );
  state.hold();
  await page
    .getByRole("button", { name: "核验／重试原消息", exact: true })
    .click();
  await expect(send).toBeDisabled();
  await box.press("Enter");
  await expect.poll(() => state.sent.length).toBe(2);
  expect(state.sent[1]).toEqual(state.sent[0]);
  state.finish();
  await expect(box).toHaveValue("");
  await expect(page.getByLabel("待发送附件")).toHaveCount(0);
  await expect(page.locator("#message-sent-message")).toHaveCount(1);
});

test("不支持的类型、编码、大小和数量明确报错，读取失败可以重试", async ({
  page,
}) => {
  await fixture(page);
  const picker = page.getByLabel("选择聊天附件", { exact: true });
  await picker.setInputFiles({
    name: "资料.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("pdf"),
  });
  await expect(page.getByRole("alert")).toContainText("只支持");
  await picker.setInputFiles(textFile("x".repeat(117) + ".txt", "too long"));
  await expect(page.getByRole("alert")).toContainText("只支持");
  await expect(page.getByLabel("待发送附件")).toHaveCount(0);
  await picker.setInputFiles({
    name: "过大.txt",
    mimeType: "text/plain",
    buffer: Buffer.alloc(65537, 97),
  });
  await expect(page.getByRole("alert")).toContainText("64 KiB");
  await picker.setInputFiles({
    name: "错误编码.txt",
    mimeType: "text/plain",
    buffer: Buffer.from([0xff, 0xfe]),
  });
  await expect(page.getByRole("alert")).toContainText("UTF-8 编码");
  await page.getByRole("button", { name: "重试读取", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("UTF-8 编码");
  await page.getByRole("button", { name: "移除附件 错误编码.txt" }).click();
  await page.evaluate(() => {
    const read = File.prototype.arrayBuffer;
    let first = true;
    File.prototype.arrayBuffer = function () {
      if (this.name === "重试.txt" && first) {
        first = false;
        return Promise.reject(new Error("测试本地文件读取失败"));
      }
      return read.call(this);
    };
  });
  await picker.setInputFiles(textFile("重试.txt", "重试后能读到资料"));
  await expect(page.getByRole("alert")).toContainText("测试本地文件读取失败");
  await page.getByRole("button", { name: "重试读取", exact: true }).click();
  await expect(page.getByLabel("待发送附件")).toContainText("待发送");
  await expect(page.getByRole("alert")).toHaveCount(0);
  await page
    .getByRole("button", { name: "移除附件 重试.txt", exact: true })
    .click();
  await picker.setInputFiles(
    Array.from({ length: 5 }, (_, i) => ({
      name: i + ".txt",
      mimeType: "text/plain",
      buffer: Buffer.alloc(65536, 97),
    })),
  );
  await expect(page.getByRole("alert")).toContainText("256 KiB");
  await expect(page.locator(".pending-attachment")).toHaveCount(4);
  for (let i = 0; i < 4; i++)
    await page
      .getByRole("button", { name: "移除附件 " + i + ".txt", exact: true })
      .click();
  await picker.setInputFiles(
    Array.from({ length: 11 }, (_, i) => textFile(i + ".txt", "x")),
  );
  await expect(page.getByRole("alert")).toContainText("最多 10 个文件");
  await expect(page.locator(".pending-attachment")).toHaveCount(10);
});

test("图片上传失败保留输入及文本附件，重试成功前不会提交消息", async ({
  page,
}) => {
  const state = await fixture(page);
  const box = page.getByRole("textbox", { name: "消息", exact: true });
  await box.fill("保留文字和附件。");
  await page
    .getByLabel("选择聊天附件", { exact: true })
    .setInputFiles(textFile());
  await page.getByLabel("选择聊天图片", { exact: true }).setInputFiles({
    name: "图片.png",
    mimeType: "image/png",
    buffer: Buffer.from(
      "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jD2kAAAAASUVORK5CYII=",
      "base64",
    ),
  });
  await expect(page.getByRole("alert")).toContainText("测试图片上传失败");
  await expect(box).toHaveValue("保留文字和附件。");
  await expect(page.getByLabel("待发送附件")).toContainText("本轮资料.txt");
  await expect(
    page.getByRole("button", { name: "发送消息", exact: true }),
  ).toBeDisabled();
  expect(state.sent).toHaveLength(0);
  await page.getByRole("button", { name: "重试上传", exact: true }).click();
  await expect(page.getByText("已上传", { exact: true })).toBeVisible();
  await page.getByRole("checkbox", { name: /当前接收者无法理解图片/ }).check();
  await page.getByRole("button", { name: "发送消息", exact: true }).click();
  await expect.poll(() => state.sent.length).toBe(1);
  expect(state.sent[0].body.attachments).toHaveLength(1);
  expect(state.sent[0].body.content_json).toContainEqual({
    type: "image",
    attachment_id: "uploaded-image",
    alt_text: "图片.png",
  });
  await expect(box).toHaveValue("");
  await expect(page.getByLabel("待发送附件")).toHaveCount(0);
  await page.locator(".phase-composer").evaluate((element) => {
    const data = new DataTransfer();
    data.items.add(
      new File([new Uint8Array(10 * 1024 * 1024 + 1)], "过大.png", {
        type: "image/png",
      }),
    );
    data.items.add(new File(["保留文本"], "保留.txt", { type: "text/plain" }));
    element.dispatchEvent(
      new DragEvent("drop", { dataTransfer: data, bubbles: true }),
    );
  });
  await expect(page.getByRole("alert")).toContainText("10 MiB");
  await expect(page.getByLabel("待发送附件")).toContainText("保留.txt");
});

test("窄屏附件预览紧凑且无横向溢出", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await fixture(page);
  await page
    .getByLabel("选择聊天附件", { exact: true })
    .setInputFiles([
      textFile("很长的附件文件名需要在窄屏保持紧凑并支持完整下载.txt"),
      textFile("补充说明.md", "# 资料"),
    ]);
  await expect(page.getByLabel("待发送附件")).toContainText("待发送");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    375,
  );
  await expect(
    page.getByRole("button", { name: "添加附件", exact: true }),
  ).toBeVisible();
  mkdirSync(screenshots, { recursive: true });
  await page.locator(".compose-entry").scrollIntoViewIfNeeded();
  await expect(
    page.getByRole("button", { name: "添加附件", exact: true }),
  ).toBeInViewport();
  await expect(
    page.getByRole("button", { name: "发送消息", exact: true }),
  ).toBeInViewport();
  await page.screenshot({ path: screenshots + "mobile.png" });
});

test("仅附件消息响应未知时，后续草稿移除不会改变原请求", async ({ page }) => {
  const state = await fixture(page, true);
  await page
    .getByLabel("选择聊天附件", { exact: true })
    .setInputFiles(textFile());
  const send = page.getByRole("button", { name: "发送消息", exact: true });
  await expect(send).toBeEnabled();
  await send.click();
  await expect(page.getByRole("alert")).toContainText("测试消息提交失败");
  expect(state.sent[0].body).not.toHaveProperty("content_json");
  await page
    .getByRole("button", { name: "移除附件 本轮资料.txt", exact: true })
    .click();
  expect(await page.evaluate(() => JSON.stringify(sessionStorage))).toContain(
    "附件里的核验词",
  );
  await page
    .getByRole("button", { name: "核验／重试原消息", exact: true })
    .click();
  await expect.poll(() => state.sent.length).toBe(2);
  expect(state.sent[1]).toEqual(state.sent[0]);
  await expect(
    page.locator("#message-sent-message .message-attachment"),
  ).toHaveCount(1);
  await expect(page.getByLabel("待发送附件")).toHaveCount(0);
});

test("稳定性：完整图文提及引用草稿跨会话和刷新恢复", async ({ page }) => {
  await fixture(page);
  await page
    .locator("#message-historical-message")
    .getByRole("button", { name: "消息操作" })
    .click();
  await page.getByRole("button", { name: "引用回复", exact: true }).click();
  await page.getByRole("button", { name: "提及 Bot", exact: true }).click();
  await page.getByRole("option").first().click();
  await page
    .getByRole("textbox", { name: "消息", exact: true })
    .fill("保留这份完整草稿");
  await page
    .getByLabel("选择聊天附件", { exact: true })
    .setInputFiles(textFile());
  await page.getByLabel("选择聊天图片", { exact: true }).setInputFiles({
    name: "草稿.png",
    mimeType: "image/png",
    buffer: Buffer.from(
      "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jD2kAAAAASUVORK5CYII=",
      "base64",
    ),
  });
  await page.getByRole("button", { name: "重试上传" }).click();
  await expect(page.getByText("已上传", { exact: true })).toBeVisible();
  await page.evaluate(() => {
    location.hash = "/chat/other-chat";
  });
  await expect(
    page.getByRole("textbox", { name: "消息", exact: true }),
  ).toHaveValue("");
  await page.evaluate(() => {
    location.hash = "/chat/attachment-chat";
  });
  await expect(
    page.getByRole("textbox", { name: "消息", exact: true }),
  ).toHaveValue("保留这份完整草稿");
  await page.reload();
  await expect(
    page.getByRole("textbox", { name: "消息", exact: true }),
  ).toHaveValue("保留这份完整草稿");
  await expect(page.locator(".mention-chip")).toHaveText("@附件验收 Bot");
  await expect(page.locator(".composer-quote")).toContainText("请整理这份资料");
  await expect(page.getByLabel("待发送附件")).toContainText("本轮资料.txt");
  await expect(page.locator(".upload-preview img")).toBeVisible();
  expect(
    await page
      .locator(".upload-preview img")
      .evaluate((img: HTMLImageElement) => img.src.startsWith("blob:")),
  ).toBeTruthy();
  expect(
    await page.evaluate(() => JSON.stringify(sessionStorage)),
  ).not.toContain("data:image");
  mkdirSync(stabilityScreenshots, { recursive: true });
  await page.screenshot({
    path: stabilityScreenshots + "draft-desktop.png",
  });
  await page.setViewportSize({ width: 390, height: 844 });
  const closeContext = page.getByRole("button", {
    name: "关闭上下文",
    exact: true,
  });
  if (await closeContext.isVisible()) await closeContext.click();
  await page.locator(".phase-composer").scrollIntoViewIfNeeded();
  await expect(
    page.getByRole("textbox", { name: "消息", exact: true }),
  ).toBeInViewport();
  await page.screenshot({
    path: stabilityScreenshots + "draft-mobile.png",
  });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});

test("稳定性：响应丢失后刷新沿不可变完整请求核验且保留后续草稿", async ({
  page,
}) => {
  const state = await fixture(page, false, true);
  const box = page.getByRole("textbox", { name: "消息", exact: true });
  await box.fill("原请求");
  await page
    .getByLabel("选择聊天附件", { exact: true })
    .setInputFiles(textFile());
  await page.getByRole("button", { name: "发送消息", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("结果尚未确认");
  await box.fill("用户后续编辑");
  await page.reload();
  await expect(box).toHaveValue("用户后续编辑");
  await page
    .getByRole("button", { name: "核验／重试原消息", exact: true })
    .click();
  await expect.poll(() => state.sent.length).toBe(2);
  expect(state.sent[1]).toEqual(state.sent[0]);
  expect(state.messages.filter((m) => m.id === "sent-message")).toHaveLength(1);
  await expect(box).toHaveValue("用户后续编辑");
});

test("稳定性：历史附件进入输入框预览并随新消息引用", async ({ page }) => {
  const state = await fixture(page);
  await page.route(
    "**/api/v1/conversations/*/attachment-references/check",
    (route) =>
      route.fulfill({
        json: [
          {
            name: historical.name,
            mime_type: historical.mime_type,
            content: "历史资料仍可读",
          },
        ],
      }),
  );
  await page
    .getByRole("button", {
      name: "引用附件到输入框 " + historical.name,
      exact: true,
    })
    .click();
  const tray = page.getByLabel("待发送引用附件", { exact: true });
  await expect(tray).toContainText("历史消息附件");
  await tray.getByText("预览", { exact: true }).click();
  await expect(tray.locator("pre")).toContainText("历史资料仍可读");
  await page
    .getByRole("textbox", { name: "消息", exact: true })
    .fill("继续核对");
  await page.getByRole("button", { name: "发送消息", exact: true }).click();
  await expect.poll(() => state.sent.length).toBe(1);
  expect(
    (state.sent[0].body as unknown as { attachment_refs: unknown[] })
      .attachment_refs,
  ).toEqual([
    {
      kind: "history",
      attachment_id: historical.id,
      checksum: historical.checksum,
    },
  ]);
  await expect(tray).toHaveCount(0);
  expect(state.messages[0].attachments).toHaveLength(1);
});

test("稳定性：跨会话卸载再挂载后，迟到回执保留后续修订且不复活待确认请求", async ({
  page,
}) => {
  const state = await fixture(page);
  state.hold();
  const box = page.getByRole("textbox", { name: "消息", exact: true });
  await box.fill("正在提交的原内容");
  await page
    .getByLabel("选择聊天附件", { exact: true })
    .setInputFiles(textFile());
  await page.getByRole("button", { name: "发送消息", exact: true }).click();
  await expect.poll(() => state.sent.length).toBe(1);
  await page.evaluate(() => {
    location.hash = "/chat/other-chat";
  });
  await expect(box).toHaveValue("");
  await page.evaluate(() => {
    location.hash = "/chat/attachment-chat";
  });
  await expect(box).toHaveValue("正在提交的原内容");
  await box.fill("稍后写的新修订");
  await box.fill("正在提交的原内容");
  state.finish();
  await expect(
    page.getByRole("button", { name: "核验／重试原消息", exact: true }),
  ).toHaveCount(0);
  await expect(box).toHaveValue("正在提交的原内容");
  await page.reload();
  await expect(box).toHaveValue("正在提交的原内容");
  await expect(
    page.getByRole("button", { name: "核验／重试原消息", exact: true }),
  ).toHaveCount(0);
  expect(
    state.messages.filter((message) => message.id === "sent-message"),
  ).toHaveLength(1);
  expect(state.sent).toHaveLength(1);
});

test("稳定性：恢复时接收者撤权和图片缺失明确阻止发送", async ({ page }) => {
  await fixture(page);
  await page.getByRole("button", { name: "提及 Bot", exact: true }).click();
  await page.getByRole("option").first().click();
  const box = page.getByRole("textbox", { name: "消息", exact: true });
  await box.fill("可恢复的文字");
  await page
    .getByLabel("选择聊天附件", { exact: true })
    .setInputFiles(textFile());
  await page.getByLabel("选择聊天图片", { exact: true }).setInputFiles({
    name: "待恢复.png",
    mimeType: "image/png",
    buffer: Buffer.from(
      "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jD2kAAAAASUVORK5CYII=",
      "base64",
    ),
  });
  await expect(
    page.getByRole("button", { name: "重试上传", exact: true }),
  ).toBeVisible();
  await page.evaluate(async () => {
    await new Promise<void>((resolve) => {
      const request = indexedDB.open("pao-draft-blobs", 1);
      request.onsuccess = () => {
        const tx = request.result.transaction("blobs", "readwrite");
        tx.objectStore("blobs").clear();
        tx.oncomplete = () => {
          request.result.close();
          resolve();
        };
      };
    });
  });
  await page.route("**/api/v1/bots/mention-picker*", (route) =>
    route.fulfill({ json: [] }),
  );
  await page.reload();
  await expect(box).toHaveValue("可恢复的文字");
  await expect(page.getByLabel("待发送附件")).toContainText("本轮资料.txt");
  await expect(page.getByText(/原接收 Bot 已不可用/)).toBeVisible();
  await expect(page.getByText(/本地图片无法恢复/)).toBeVisible();
  await expect(
    page.getByRole("button", { name: "发送消息", exact: true }),
  ).toBeDisabled();
  await expect(page.locator(".mention-chip")).toHaveText("@附件验收 Bot");
});

test("稳定性：旧版只有请求摘要的回执先按原 ID 核验", async ({ page }) => {
  await fixture(page);
  await page.evaluate(() =>
    sessionStorage.setItem(
      "pao-chat-draft:attachment-chat:main",
      JSON.stringify({
        text: "旧版文字",
        editId: "old-revision",
        receipt: { uuid: "old-client-id", request: "old-digest" },
      }),
    ),
  );
  await page.reload();
  await expect(
    page.getByText(/旧版待确认请求只保存了文字与请求 ID/),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "发送消息", exact: true }),
  ).toBeDisabled();
  await page.getByRole("button", { name: "核验旧版请求", exact: true }).click();
  await expect(page.getByText(/原消息已确认入库/)).toBeVisible();
  expect(
    await page.evaluate(() =>
      sessionStorage.getItem("pao-chat-draft:attachment-chat:main:legacy"),
    ),
  ).toContain("old-client-id");
});

for (const lost of [false, true])
  test(`收尾：rejected 重试期间不能解除原身份，${lost ? "响应丢失后可核验" : "成功回执保留后续草稿"}`, async ({
    page,
  }) => {
    const state = await fixture(page, 409, lost ? 2 : false);
    const box = page.getByRole("textbox", { name: "消息", exact: true });
    await box.fill("原请求的正文");
    await page
      .getByLabel("选择聊天附件", { exact: true })
      .setInputFiles(textFile());
    await page.getByRole("button", { name: "发送消息", exact: true }).click();
    await expect(
      page.getByRole("button", { name: "继续修改草稿", exact: true }),
    ).toBeVisible();
    const key = "pao-chat-draft:attachment-chat:main:submitted";
    const original = await page.evaluate(
      (key) => JSON.parse(sessionStorage.getItem(key)!),
      key,
    );
    expect(original.status).toBe("rejected");
    state.hold();
    // Both clicks share one event turn, exercising the stale handler as well as the rendered UI.
    await page.evaluate(() => {
      const buttons = [...document.querySelectorAll("button")];
      const retry = buttons.find((b) => b.textContent === "核验／重试原消息")!;
      const release = buttons.find((b) => b.textContent === "继续修改草稿")!;
      retry.click();
      release.click();
    });
    await expect.poll(() => state.sent.length).toBe(2);
    await expect(
      page.getByRole("button", { name: "继续修改草稿", exact: true }),
    ).toHaveCount(0);
    expect(
      await page.evaluate(
        (key) => JSON.parse(sessionStorage.getItem(key)!),
        key,
      ),
    ).toEqual({ ...original, status: "unknown" });
    await box.fill("用户后续草稿");
    if (!lost) {
      mkdirSync(stabilityScreenshots, { recursive: true });
      await page.screenshot({
        path: stabilityScreenshots + "edge-retry-tracked.png",
      });
    }
    state.finish();
    if (lost) {
      await expect(page.getByRole("alert")).toContainText("结果尚未确认");
      await page.reload();
      await expect(box).toHaveValue("用户后续草稿");
      await page
        .getByRole("button", { name: "核验／重试原消息", exact: true })
        .click();
    }
    await expect(
      page.getByRole("button", { name: "核验／重试原消息", exact: true }),
    ).toHaveCount(0);
    await expect(box).toHaveValue("用户后续草稿");
    expect(state.sent).toHaveLength(lost ? 3 : 2);
    expect(
      state.sent.every(
        (attempt) => JSON.stringify(attempt) === JSON.stringify(state.sent[0]),
      ),
    ).toBeTruthy();
    expect(state.messages.filter((m) => m.id === "sent-message")).toHaveLength(
      1,
    );
    expect(
      await page.evaluate((key) => sessionStorage.getItem(key), key),
    ).toBeNull();
  });

test("收尾：图片恢复延迟期间移除图片和文本附件不会被迟到恢复覆盖", async ({
  page,
}) => {
  const state = await fixture(page);
  const key = "pao-chat-draft:attachment-chat:main";
  await page.evaluate(async (key) => {
    const open = indexedDB.open("pao-draft-blobs", 1);
    open.onupgradeneeded = () => open.result.createObjectStore("blobs");
    const database = await new Promise<IDBDatabase>((resolve) => {
      open.onsuccess = () => resolve(open.result);
    });
    const tx = database.transaction("blobs", "readwrite");
    tx.objectStore("blobs").put(
      new Blob(["附件正文"], { type: "text/plain" }),
      key + ":late-text",
    );
    await new Promise<void>((resolve) => {
      tx.oncomplete = () => resolve();
    });
    database.close();
    sessionStorage.setItem(
      key,
      JSON.stringify({
        editId: "before-removal",
        text: "仅发送恢复后的文字",
        mentions: [],
        consent: false,
        images: [
          {
            id: "late-image",
            attachment: "uploaded-image",
            progress: 100,
            name: "恢复图片.png",
            mime: "image/png",
            size: 128,
          },
        ],
        documents: [{ id: "late-text", name: "恢复文本.txt", size: 12 }],
      }),
    );
  }, key);
  let release = () => {};
  const delayed = new Promise<void>((resolve) => {
    release = resolve;
  });
  let checking = false;
  await page.route(
    "**/api/v1/attachments/images/uploaded-image/availability?*",
    async (route) => {
      checking = true;
      await delayed;
      return route.fulfill({ json: { id: "uploaded-image" } });
    },
  );
  await page.reload();
  await expect.poll(() => checking).toBeTruthy();
  await page
    .getByRole("button", { name: "移除图片 恢复图片.png", exact: true })
    .click();
  await page
    .getByRole("button", { name: "移除附件 恢复文本.txt", exact: true })
    .click();
  release();
  const send = page.getByRole("button", { name: "发送消息", exact: true });
  await expect(send).toBeEnabled();
  await expect(page.locator(".upload-item, .pending-attachment")).toHaveCount(
    0,
  );
  const draft = await page.evaluate(
    (key) => JSON.parse(sessionStorage.getItem(key)!),
    key,
  );
  expect(draft.images).toEqual([]);
  expect(draft.documents).toEqual([]);
  expect(draft.editId).not.toBe("before-removal");
  await page.reload();
  await expect(send).toBeEnabled();
  await expect(page.locator(".upload-item, .pending-attachment")).toHaveCount(
    0,
  );
  await send.click();
  await expect.poll(() => state.sent.length).toBe(1);
  expect(state.sent[0].body.attachments).toEqual([]);
  expect(state.sent[0].body.content_json).toEqual([
    { type: "text", text: "仅发送恢复后的文字" },
  ]);
});
