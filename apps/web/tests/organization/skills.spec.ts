import { expect, test, type APIRequestContext } from "@playwright/test";
import { screenshotDirectory } from "../screenshot-output";
import type { RuntimePreferences } from "../../src/core-client";

const native = process.env.PAO_UX3_NATIVE === "1";
const prefix = "/api/v1/";

async function get<T>(request: APIRequestContext, path: string) {
  const response = await request.get(prefix + path);
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json() as Promise<T>;
}

async function create<T>(
  request: APIRequestContext,
  path: string,
  data: object,
) {
  const response = await request.post(prefix + path, {
    data,
    headers: { "Idempotency-Key": crypto.randomUUID() },
  });
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json() as Promise<T>;
}

test("Skill 导入、发布、独立采用、聊天实用与撤销均可回查", async ({
  page,
  request,
}) => {
  test.skip(
    process.env.PAO_UX3 !== "1",
    "使用隔离 PostgreSQL、Worker 与指定 Agent",
  );
  test.setTimeout(150000);
  page.setDefaultTimeout(12000);
  const bot = (await get<{ id: string; slug: string }[]>(request, "bots")).find(
    ({ slug }) => slug === "personal-assistant",
  )!;
  const instance = await create<{ id: string }>(
    request,
    "agent-runtime/instances",
    {
      agent_type_id: native ? "codex.app_server" : "pao.turn_based",
      instance_key: "ux3-skill-proof",
      display_name: native ? "UX3 实机 Codex" : "UX3 受控逐轮 Agent",
    },
  );
  const configuration = await get<{
    choices: { model?: { value: string; thinking_levels: string[] }[] };
  }>(request, `agent-runtime/instances/${instance.id}/configuration`);
  const models = configuration.choices.model ?? [];
  const model = models.find(({ value }) => value.includes("mini")) ?? models[0];
  if (native) expect(model).toBeTruthy();
  const directory = `bots/${bot.id}/agent-runtime-bindings`;
  const prefs = (
    await get<{ preferences: RuntimePreferences }>(request, directory)
  ).preferences;
  const binding = await create<{ version: { id: string } }>(
    request,
    directory,
    {
      runtime_instance_id: instance.id,
      display_name: "UX3 聊天",
      native_configuration: {
        adapter_config_version: 1,
        ...(native && {
          model: model.value,
          thinking_level: model.thinking_levels.includes("low")
            ? "low"
            : model.thinking_levels[0],
        }),
      },
      purposes: ["chat"],
      allow_organization: false,
      project_ids: ["atlas"],
      chat_default_revision: prefs.chat.revision,
      change_reason: "验证 Skill 结果进入本轮请求",
    },
  );
  const skillHome = "/#/skills?project=atlas&bot=" + bot.id;
  await page.goto(skillHome);
  await page.getByText("创建或导入 Skill", { exact: true }).click();
  await page.getByText("导入 SKILL.md", { exact: true }).click();
  const file = process.env.PAO_UX3_SKILL_FILE;
  if (native) expect(file).toBeTruthy();
  await page.getByLabel("选择 SKILL.md").setInputFiles(
    file || {
      name: "SKILL.md",
      mimeType: "text/markdown",
      buffer: Buffer.from(
        [
          "---",
          "name: local-window",
          "description: Read the confirmed record.",
          'allowed-tools: ["Shell"]',
          "---",
          "# 本地交付字段核对方法",
          "## Steps",
          "1. Read only a selected input field.",
          "```text",
          "illustrative command",
          "```",
        ].join("\n"),
      ),
    },
  );
  await expect(page.getByRole("heading", { name: "导入预检" })).toBeVisible();
  await expect(page.getByText(/超出内置投影范围.*代码块/)).toBeVisible();
  expect(await get(request, "assets/versions?project_id=atlas")).not.toEqual(
    expect.arrayContaining([
      expect.objectContaining({ title: "本地交付字段核对方法" }),
    ]),
  );
  await page.screenshot({
    path: screenshotDirectory("skills") + "import-preview.png",
  });
  await page.getByRole("button", { name: "确认映射到草稿" }).click();
  await page
    .getByLabel("用途（每行一项）")
    .fill("从已确认的项目记录选取展示字段");
  await page
    .getByLabel("处理步骤（每行一项）")
    .fill("读取 value，作为 result 交给 Bot");
  await page.getByLabel("停止或拒绝条件（每行一项）").fill("字段缺失时拒绝");
  await page.getByLabel("value · 文本", { exact: true }).fill("合成字段");
  await page.getByLabel("result · 文本", { exact: true }).fill("合成字段");
  await page.getByRole("button", { name: "保存 Skill 草稿" }).click();
  await expect(page).toHaveURL(/version=/);
  await expect(page.getByText("来源为经预检确认的 SKILL.md")).toBeVisible();
  const version = new URLSearchParams(page.url().split("?")[1]).get("version")!;

  const stage = async (id: string) => {
    const versions = await get<{ version_id: string; stage: string }[]>(
      request,
      "assets/versions?project_id=atlas",
    );
    return versions.find(({ version_id }) => version_id === id)?.stage;
  };
  async function review(id: string, action: string, expected: string) {
    await page
      .getByRole("combobox", { name: "操作", exact: true })
      .selectOption(action);
    await page.getByLabel("决定依据").fill("核对本版本用途和独立样本");
    await page.getByRole("button", { name: "提交本次操作" }).click();
    if (action === "deprecate")
      await page.getByRole("dialog", { name: "停用此版本" }).getByRole("button", { name: "确认停用" }).click();
    await expect.poll(() => stage(id)).toBe(expected);
  }
  async function release(id: string) {
    for (const [action, expected] of Object.entries({
      test: "sandbox_tested",
      review: "reviewed",
      release: "released",
    }))
      await review(id, action, expected);
  }
  await release(version);
  async function adopt(number: number) {
    await page.getByLabel("用途与适用性").fill("允许此成员在当前项目核对字段");
    await page.getByRole("button", { name: "申请固定采用" }).click();
    await expect(page.getByText("待决定的采用申请")).toBeVisible();
    await expect(
      page.getByText("已采用 v" + number, { exact: true }),
    ).toHaveCount(0);
    await page.getByLabel("审批理由").fill("确认采用此固定版本");
    await page.getByRole("button", { name: "保存采用决定" }).click();
    await expect(
      page.getByText("已采用 v" + number, { exact: true }),
    ).toBeVisible();
  }
  await adopt(1);
  const detailUrl = page.url();

  const chat = await create<{ id: string }>(request, "conversations", {
    project_id: "atlas",
    bot_id: bot.id,
    title: "UX3 Skill 真实使用验收",
  });
  const chatPath = `conversations/${chat.id}`;
  const choices = await get<{ adoption_id: string; version_id: string }[]>(
    request,
    chatPath + "/skills",
  );
  const choice = choices.find(({ version_id }) => version_id === version)!;
  await page.goto("/#/chat/" + chat.id);
  await page.getByText("使用 Skill", { exact: true }).click();
  await page
    .getByRole("combobox", { name: "Skill 版本", exact: true })
    .selectOption(choice.adoption_id);
  const proof = "PAO_SKILL_" + crypto.randomUUID().slice(0, 8).toUpperCase();
  await page.getByLabel("value · 文本", { exact: true }).fill(proof);
  await page
    .getByLabel("给 Bot 的消息")
    .fill("请只回复本轮投影资料中 result 字段的完整值。");
  await page.getByRole("button", { name: "发送并使用 Skill" }).click();
  await page.getByText("Skill 使用回执", { exact: true }).click();
  await expect(page.getByText("Agent 已使用本次投影并完成回复")).toBeVisible({
    timeout: 90000,
  });
  if (native)
    await expect(
      page
        .getByRole("log", { name: "会话消息" })
        .getByText(proof, { exact: true }),
    ).toBeVisible();
  const session = await get<{
    runtime_instance_id: string;
    runtime_binding_version_id: string;
  }>(request, chatPath + "/agent-session");
  expect(session.runtime_instance_id).toBe(instance.id);
  expect(session.runtime_binding_version_id).toBe(binding.version.id);
  const history = await get<{
    invocations: {
      id: string;
      agent_status: string;
      agent_received_projection: boolean;
      output: object;
    }[];
  }>(request, `assets/versions/${version}/history`);
  expect(history.invocations).toMatchObject([
    {
      agent_status: "completed",
      agent_received_projection: true,
      output: { result: proof },
    },
  ]);
  await page.screenshot({
    path:
      screenshotDirectory("skills") +
      (native ? "native-skill-receipt.png" : "controlled-skill-receipt.png"),
  });
  await page.getByRole("link", { name: "查看 Skill 版本" }).click();
  await expect(page.getByRole("heading", { name: "使用记录" })).toBeVisible();
  await page.getByText("Skill 使用回执", { exact: true }).click();
  await expect(page.getByText("Agent 已使用本次投影并完成回复")).toBeVisible();
  await page.getByText("撤销采用", { exact: true }).click();
  await page.getByLabel("撤销理由").fill("结束此成员对测试版本的采用");
  await page.getByRole("button", { name: "撤销此授权", exact: true }).click();
  await page.getByRole("dialog", { name: "撤销 Skill 采用" }).getByRole("button", { name: "确认撤销采用" }).click();
  await expect(page.getByText("已采用 v1", { exact: true })).toHaveCount(0);
  expect(await get(request, chatPath + "/skills")).toEqual([]);
  expect(
    await get(request, "assets/invocations/" + history.invocations[0].id),
  ).toMatchObject({ output: { result: proof } });
  await page.goto(detailUrl);
  await expect(page.getByRole("heading", { name: "使用记录" })).toBeVisible();
  await page.getByText("修订并创建新版本", { exact: true }).click();
  await page
    .getByRole("textbox", { name: "摘要", exact: true })
    .fill("改进此项目对固定字段的使用说明。");
  await page.getByRole("button", { name: "保存为新草稿版本" }).click();
  await expect
    .poll(() => new URLSearchParams(page.url().split("?")[1]).get("version"))
    .not.toBe(version);
  const updated = new URLSearchParams(page.url().split("?")[1]).get("version")!;
  await release(updated);
  await adopt(2);
  expect(await get(request, chatPath + "/skills")).toMatchObject([
    { version_id: updated, fixed: false },
  ]);
  await review(updated, "deprecate", "deprecated");
  expect(await get(request, chatPath + "/skills")).toEqual([]);
  expect(await stage(version)).toBe("released");
});
