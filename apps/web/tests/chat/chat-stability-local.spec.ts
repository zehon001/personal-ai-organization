import { screenshotDirectory } from "../screenshot-output";
import { expect, test } from "@playwright/test";
import { mkdirSync } from "node:fs";

const stabilityScreenshots = screenshotDirectory("chat-stability");

test("稳定性真实本地 API：文件草稿、丢失回执与 Workspace 输入框", async ({
  page,
  request,
}) => {
  test.skip(
    process.env.PAO_STABILITY_LOCAL !== "1",
    "使用已构建的独占临时数据库服务",
  );
  test.setTimeout(45000);
  const bots = await (await request.get("/api/v1/bots")).json();
  const bot = bots.find(
    (item: { slug: string }) => item.slug === "personal-assistant",
  );
  const post = async (path: string, body: unknown) => {
    const response = await request.post("/api/v1/" + path, {
      data: body,
      headers: { "Idempotency-Key": crypto.randomUUID() },
    });
    expect(response.ok(), await response.text()).toBeTruthy();
    return response.json();
  };
  const chat = await post("conversations", {
    bot_id: bot.id,
    title: "稳定性 UI 隔离验收",
  });
  const base = `bots/${bot.id}/workspace`;
  const fileName = "local-proof-" + crypto.randomUUID().slice(0, 8) + ".txt";
  const filePath = "shared/inbox/" + fileName;
  const workspace = await (await request.get("/api/v1/" + base)).json();
  const scope = { project_id: null, generation: workspace.binding.generation };
  const stage = await post(base + "/files", {
    ...scope,
    path: filePath,
    text: "真实本地 API 的合成资料",
  });
  await post(base + `/files/${stage.id}/commit`, scope);
  await page.goto("/#/chat/" + chat.id);
  const openEditor = async () => {
    await page.getByRole("button", { name: "Bot 更多操作" }).click();
    await page.getByRole("button", { name: "编辑 Bot", exact: true }).click();
    const modal = page.getByRole("dialog", { name: "Bot 编辑", exact: true });
    await modal.getByRole("button", { name: "运行与会话", exact: true }).click();
    await modal.getByRole("button", { name: "工作区", exact: true }).click();
    await modal.getByRole("button", { name: "文件", exact: true }).click();
    const project = modal.getByRole("combobox", {
      name: "工作区范围",
      exact: true,
    });
    await project.click();
    await modal.getByRole("option", { name: "组织全局", exact: true }).click();
    await modal.getByRole("button", { name: "文件", exact: true }).click();
    return modal;
  };
  let modal = await openEditor();
  await modal.getByRole("button", { name: /^shared/ }).click();
  await modal.getByRole("button", { name: /^inbox/ }).click();
  await modal.getByRole("button", { name: new RegExp("^" + fileName) }).click();
  await modal.getByRole("button", { name: "编辑新版本" }).click();
  await modal.getByLabel("文件正文").fill("跨关闭保留的真实文件草稿");
  await modal.getByRole("button", { name: "概览", exact: true }).click();
  await modal.getByRole("button", { name: "文件", exact: true }).click();
  page.once("dialog", (dialog) => dialog.accept());
  await modal
    .getByRole("button", { name: "关闭 Bot 编辑", exact: true })
    .click();
  modal = await openEditor();
  await modal
    .getByRole("button", {
      name: new RegExp("shared/inbox/" + fileName + " · 第"),
    })
    .click();
  await expect(modal.getByLabel("文件正文")).toHaveValue(
    "跨关闭保留的真实文件草稿",
  );
  let commits = 0;
  await page.route(
    "**/api/v1/bots/*/workspace/files/*/commit",
    async (route) => {
      commits++;
      const response = await route.fetch();
      expect(response.ok()).toBeTruthy();
      if (commits === 1) return route.abort("connectionfailed");
      return route.fulfill({ response });
    },
  );
  await modal.getByRole("button", { name: "提交文件", exact: true }).click();
  await expect(modal.getByRole("alert")).toContainText("结果尚未确认");
  await modal
    .getByRole("button", { name: "核验／重试原操作", exact: true })
    .click();
  await expect(modal.getByRole("status")).toContainText("已提交至收件箱");
  await expect(modal.locator("pre")).toHaveText("跨关闭保留的真实文件草稿");
  expect(commits).toBe(2);
  mkdirSync(stabilityScreenshots, { recursive: true });
  await page.screenshot({
    path: stabilityScreenshots + "local-workspace-desktop.png",
  });
  await modal
    .getByRole("button", { name: "用于当前聊天", exact: true })
    .click();
  await modal
    .getByLabel("附件目标", { exact: true })
    .selectOption(chat.id + ":main");
  await modal.getByRole("button", { name: "加入输入框", exact: true }).click();
  await modal
    .getByRole("button", { name: "关闭 Bot 编辑", exact: true })
    .click();
  await expect(
    page.getByLabel("待发送引用附件", { exact: true }),
  ).toContainText("Workspace · " + filePath);
  await page.reload();
  await page
    .getByRole("textbox", { name: "消息", exact: true })
    .fill("发送前预览已选版本");
  const reference = page.getByLabel("待发送引用附件", { exact: true });
  await reference.getByText("预览", { exact: true }).click();
  await expect(reference.locator("pre")).toHaveText("跨关闭保留的真实文件草稿");
  await expect(
    page.getByRole("button", { name: "发送消息", exact: true }),
  ).toBeEnabled();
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
  await expect(reference.locator("pre")).toBeInViewport();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.screenshot({
    path: stabilityScreenshots + "local-composer-mobile.png",
  });
});
