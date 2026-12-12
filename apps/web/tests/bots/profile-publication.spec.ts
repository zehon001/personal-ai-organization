import { mkdirSync } from "node:fs";
import { expect, test, type APIResponse } from "@playwright/test";

const mode = process.env.PAO_E2E_A2_MODE;
const screenshots = process.env.PAO_E2E_SCREENSHOTS_DIR;
const v1 = "/api/v1/";
const headers = () => ({ "Idempotency-Key": crypto.randomUUID() });

async function json<T>(response: APIResponse): Promise<T> {
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json() as Promise<T>;
}

type Trial = {
  id: string;
  preview_kind: string;
  profile_version_id: string;
  binding_version_id: string;
  invocation_id: string;
  status: string;
  result: string;
};

test("A3 在 Studio 独立发布 Profile 和运行版本并执行只读预览", async ({ page, request }) => {
  test.skip(!mode, "需要独立 PostgreSQL、API 和 Worker");
  test.setTimeout(240_000);
  page.setDefaultTimeout(10_000);
  const member = await json<{ id: string }>(await request.post(v1 + "bots", {
    headers: headers(),
    data: {
      slug: "a3-browser-" + crypto.randomUUID(),
      change_reason: "Chrome 合成验收",
      profile: {
        role_card: {
          identity: { display_name: "A3 验收成员" },
          active_card_id: "default",
          cards: [{ id: "default", name: "默认角色卡", lead: "整理合成验收信息。", sections: [] }],
        },
      },
    },
  }));
  const studio = "/#/bots/" + member.id + "/studio";
  const bot = v1 + "bots/" + member.id;
  const bindingPath = bot + "/agent-runtime-bindings";
  await page.goto(studio);
  await page.getByRole("button", { name: "新增角色卡", exact: true }).click();
  await page.getByLabel("名字", { exact: true }).fill("验收角色卡");
  await page.getByRole("textbox", { name: "开场", exact: true }).fill("处理合成任务并标明来源。");
  await page.getByRole("button", { name: "设为当前", exact: true }).click();
  await page.getByRole("button", { name: "保存本分区", exact: true }).click();
  await expect(page.getByText("已保存本分区")).toBeVisible();
  await page.getByRole("button", { name: "行为规范", exact: true }).click();
  await page.getByRole("textbox", { name: "前言", exact: true }).fill(
    "按用户指定格式回答，并标注未知信息。合成验收编号为 PAO-A3-POLISH-7521。",
  );
  await page.getByRole("button", { name: "发布", exact: true }).click();
  const publishModal = page.getByRole("dialog", { name: "发布 Bot Profile" });
  await publishModal.getByLabel("变更理由").fill("独立发布 Profile");
  await publishModal.getByRole("button", { name: "确认发布" }).click();
  await expect(page.getByText("已发布 v1", { exact: true })).toBeVisible();
  await expect(page).toHaveURL(new RegExp(studio + "$"));
  const published = await json<{ id: string; version_number: number; profile: { behavior_norms: { lead: string } } }>(
    await request.get(bot + "/profile"),
  );
  expect(published.version_number).toBe(1);
  expect(published.profile.behavior_norms.lead).toContain("标注未知信息");
  expect((await json<{ bindings: unknown[] }>(await request.get(bindingPath))).bindings).toHaveLength(0);

  const instances = await json<{ id: string; adapter_id: string }[]>(await request.get(v1 + "agent-runtime/instances"));
  const desired = instances.find((item) => item.adapter_id === (mode === "desktop" ? "dsh-desktop" : "turn-based"))!;
  await page.goto(studio + "?section=bindings");
  await page.getByRole("button", { name: "新增运行绑定" }).click();
  await page.getByLabel("绑定名称").fill("A3 只读运行绑定");
  await page.getByRole("combobox", { name: "运行实例", exact: true }).selectOption(desired.id);
  await page.getByLabel("变更说明").fill("初次独立发布");
  await page.getByRole("button", { name: "创建运行绑定", exact: true }).click();
  await expect(page.getByRole("button", { name: "追加版本", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "追加版本", exact: true }).click();
  await page.getByLabel("绑定名称").fill("A3 独立修改绑定");
  await page.getByLabel("变更说明").fill("只变更运行绑定");
  await page.getByRole("button", { name: "发布新版本" }).click();
  await expect(page.getByRole("heading", { name: "A3 独立修改绑定" })).toBeVisible();
  await page.getByLabel("A3 独立修改绑定的版本历史").click();
  await page.getByRole("button", { name: "回滚到 v1" }).click();
  await page.getByLabel("回滚原因").fill("恢复绑定第一版");
  await page.getByRole("button", { name: "发布回滚版本" }).click();
  await expect(page.getByRole("heading", { name: "A3 只读运行绑定" })).toBeVisible();
  expect((await json<{ id: string }>(await request.get(bot + "/profile"))).id).toBe(published.id);
  const bindings = await json<{ bindings: { version: { id: string; version_number: number } }[] }>(
    await request.get(bindingPath),
  );
  const fixedBinding = bindings.bindings[0].version;
  expect(fixedBinding.version_number).toBe(3);
  if (screenshots) {
    mkdirSync(screenshots, { recursive: true });
    await page.screenshot({ path: screenshots + "/a3-binding-" + mode + ".png", animations: "disabled" });
  }

  await page.getByRole("button", { name: "角色与行为", exact: true }).click();
  await page.getByRole("button", { name: "行为规范", exact: true }).click();
  await expect(page.getByRole("textbox", { name: "前言", exact: true })).toHaveValue(
    published.profile.behavior_norms.lead,
  );
  await page.getByRole("button", { name: "沙盒测试", exact: true }).click();
  const preview = page.getByRole("dialog", { name: "沙盒测试" });
  const marker = "PAO-A3-7521";
  await preview.getByLabel("测试消息").fill("只回复合成编号 " + marker);
  await preview.getByRole("combobox", { name: "沙盒运行版本" }).selectOption(fixedBinding.id);
  const queued = page.waitForResponse((response) =>
    response.url().endsWith("/profile/test") && response.request().method() === "POST",
  );
  await preview.getByRole("button", { name: "运行测试" }).click();
  const receipt = await queued;
  expect(receipt.status(), await receipt.text()).toBe(202);
  const trials = () => request.get(bot + "/profile/tests").then(json<Trial[]>);
  await expect.poll(async () => (await trials())[0]?.status, { timeout: 120_000 }).toBe("completed");
  const sandbox = (await trials())[0];
  expect(sandbox.binding_version_id).toBe(fixedBinding.id);
  expect(sandbox.profile_version_id).not.toBe(published.id);
  expect(sandbox.result).toContain(mode === "desktop" ? marker : "受控逐轮回执");
  await expect(page.getByText("最近预览", { exact: true })).toBeVisible();
  await expect(page.getByText(sandbox.result, { exact: true })).toBeVisible();
  if (screenshots) {
    await page.screenshot({ path: screenshots + "/a3-preview-" + mode + ".png", animations: "disabled" });
  }
  await page.getByRole("combobox", { name: "润色运行版本" }).selectOption(fixedBinding.id);
  await page.getByRole("button", { name: "AI 润色", exact: true }).click();
  await expect(page.getByText("AI 润色版")).toBeVisible({ timeout: 120_000 });
  const polish = (await trials())[0];
  expect(polish.preview_kind).toBe("polish");
  if (mode === "desktop") expect(polish.result).toContain("PAO-A3-POLISH-7521");
  expect(polish.binding_version_id).toBe(fixedBinding.id);
  expect(polish.invocation_id).not.toBe(sandbox.invocation_id);
  if (screenshots) {
    await page.screenshot({ path: screenshots + "/a3-polish-" + mode + ".png", animations: "disabled" });
  }
  await page.getByRole("button", { name: "用润色版", exact: true }).click();
  await expect(page.getByRole("textbox", { name: "前言", exact: true })).toHaveValue(polish.result);
});
