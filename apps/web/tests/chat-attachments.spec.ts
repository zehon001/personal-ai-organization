import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import type {
  Block,
  Conv,
  LocalBot,
  MessageAttachment,
  Msg,
  TextAttachmentInput,
} from "../src/core-client";

const screenshots = "../../reports/chat-attachments/";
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
  dsh_session_id: "native-attachment-session",
};
const historical: MessageAttachment = {
  id: "historical-attachment",
  message_id: "historical-message",
  name: "历史说明.md",
  mime_type: "text/markdown",
  byte_size: 18,
  checksum: "historical-checksum",
  scanned_at: stamp,
};
type SentBody = {
  content_json: Block[];
  attachments: TextAttachmentInput[];
  client_message_id: string;
};

async function fixture(page: Page, failFirst = false) {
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
      return route.fulfill({ json: [conv] });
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
            status: 503,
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
        messages.push(message);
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
  await expect(page.locator("#message-sent-message .author time")).toContainText("已提交");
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
  expect(
    await page.evaluate(() => JSON.stringify(sessionStorage)),
  ).not.toContain("附件里的核验词");
  state.hold();
  await send.click();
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

test("仅附件消息不发送空 content_json，移除失败消息的附件不残留原文缓存", async ({
  page,
}) => {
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
  expect(
    await page.evaluate(() => JSON.stringify(sessionStorage)),
  ).not.toContain("附件里的核验词");
  await page
    .getByLabel("选择聊天附件", { exact: true })
    .setInputFiles(textFile());
  await expect(send).toBeEnabled();
  await send.click();
  await expect(
    page.locator("#message-sent-message .message-attachment"),
  ).toHaveCount(1);
  await expect(page.getByLabel("待发送附件")).toHaveCount(0);
});
