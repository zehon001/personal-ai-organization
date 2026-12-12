import {
  expect,
  test,
  type APIRequestContext,
  type APIResponse,
  type Page,
} from "@playwright/test";
import { createHash } from "node:crypto";
import { mkdirSync } from "node:fs";
import type {
  AgentSession,
  Conv,
  LocalBot,
  Msg,
  Task,
} from "../../src/core-client";

const live =
  process.env.PAO_CODEX_LIVE === "1" &&
  process.env.PAO_E2E_A2_MODE === "desktop";
const screenshots = process.env.PAO_E2E_SCREENSHOTS_DIR;
const v1 = "/api/v1/";
type Binding = {
  id: string;
  runtime_instance_id: string;
  version: {
    id: string;
    purposes: string[];
    native_configuration: { tools: string[] };
  };
};
type Directory = { bindings: Binding[]; preferences: Record<"chat" | "task", { revision: number }> };
type SessionEvent = { event_type: string; invocation_id: string };

function exactMarker(marker: string) {
  return "请逐字输出代码块内唯一的一行。\n```\n" + marker + "\n```";
}

async function json<T>(response: APIResponse) {
  expect(response.ok(), await response.text()).toBeTruthy();
  return (await response.json()) as T;
}

function get<T>(request: APIRequestContext, path: string) {
  return request.get(v1 + path).then(json<T>);
}

function command<T>(
  request: APIRequestContext,
  path: string,
  data = {},
  method = "POST",
) {
  return request
    .fetch(v1 + path, {
      method,
      headers: { "Idempotency-Key": crypto.randomUUID() },
      data,
    })
    .then(json<T>);
}

async function capture(page: Page, name: string) {
  if (!screenshots) return;
  mkdirSync(screenshots, { recursive: true });
  await page.screenshot({
    path: screenshots + "/a6-" + name + ".png",
    animations: "disabled",
  });
}

test("同一组织用真实 DSH 和 Codex 完成会话、Thread、任务与换绑", async ({
  page,
  request,
}, info) => {
  test.skip(!live, "需要签入本机 Codex、DSH Desktop 及隔离的 API 和 Worker");
  test.setTimeout(540_000);
  page.setDefaultTimeout(15_000);
  page.on("dialog", (dialog) => dialog.accept());
  const bot = (await get<LocalBot[]>(request, "bots")).find(
    (item) => item.slug === "personal-assistant",
  )!;
  const botPath = "bots/" + bot.id;
  const directory = botPath + "/agent-runtime-bindings";
  const profilePath = botPath + "/profile";

  async function publish(reason: string) {
    const draft = await get<{
      revision: number;
      profile: {
        organization_permissions: { file_access_policy: string };
        behavior_norms: { lead: string };
      };
    }>(request, profilePath + "/draft");
    draft.profile.organization_permissions.file_access_policy =
      "workspace_readonly";
    draft.profile.behavior_norms.lead = reason;
    const edit = await command<{ revision: number }>(
      request,
      profilePath + "/draft",
      {
        profile: draft.profile,
        expected_revision: draft.revision,
      },
      "PUT",
    );
    return command<{ id: string }>(request, profilePath + "/publish", {
      expected_revision: edit.revision,
      change_reason: "A6 合成 Profile 固定验收",
    });
  }
  const fixed = await publish(
    "按用户指定格式回答。合成校验时逐字输出用户指定的编号。需要回忆时，沿用当前会话上一轮的编号。",
  );
  const memory = await command<{ id: string }>(request, "memory/candidates", {
    bot_id: bot.id,
    project_id: "atlas",
    statement: "A6 合成验收的格式为短句。",
    source_ref: "fixture:A6",
  });
  await command(request, "memories/" + memory.id + "/promote", {
    reason: "核对合成来源",
  });
  const knowledge = await command<{ version_id: string }>(
    request,
    "assets/versions",
    {
      project_id: "atlas",
      author_bot_id: bot.id,
      title: "A6 项目合成验收工作约定",
      summary: "合成项目记录",
      body: {
        kind: "knowledge",
        knowledge_type: "decision",
        content: "用复核过的合成记录交付。",
        source_refs: ["fixture:A6"],
        applicability: ["A6 合成验收"],
        limitations: [],
      },
    },
  );
  const proof = await command<{ id: string }>(request, "assets/evidence", {
    project_id: "atlas",
    kind: "authoritative_source",
    summary: "核对合成记录",
    source_ref: "fixture:A6",
    observed_at: new Date().toISOString(),
  });
  for (const action of ["validate", "propose", "approve", "publish"]) {
    await command(
      request,
      "assets/versions/" + knowledge.version_id + "/review",
      {
        action,
        reason: "合成验收核对",
        ...(action === "validate" ? { evidence_ids: [proof.id] } : {}),
      },
    );
  }
  const knowledgeQuery = {
    project_id: "atlas",
    bot_id: bot.id,
    query: "合成记录",
  };
  const beforeMemory = await get<{ id: string }[]>(
    request,
    botPath + "/memories?project_id=atlas",
  );
  expect(beforeMemory.some((entry) => entry.id === memory.id)).toBe(true);
  const beforeKnowledge = await command<{ version_id: string }[]>(
    request,
    "knowledge/retrieve",
    knowledgeQuery,
  );
  expect(
    beforeKnowledge.some((entry) => entry.version_id === knowledge.version_id),
  ).toBe(true);

  await page.goto("/#/runtime");
  await page.getByText("登记其他本机 Agent", { exact: true }).click();
  await page
    .getByRole("combobox", { name: "Agent 类型" })
    .selectOption("codex.app_server");
  await page.getByLabel("实例标识").fill("a6-codex");
  await page.getByLabel("显示名称").fill("A6 本机 Codex");
  await page.getByRole("button", { name: "登记实例" }).click();
  await expect(
    page.getByRole("heading", { name: "A6 本机 Codex", exact: true }),
  ).toBeVisible();
  const instances = await get<{ id: string; agent_type_id: string }[]>(
    request,
    "agent-runtime/instances",
  );
  const codex = instances.find(
    (item) => item.agent_type_id === "codex.app_server",
  )!;
  const dsh = instances.find((item) => item.agent_type_id === "dsh.desktop")!;
  const runtimePanel = page
    .locator(".runtime-instance")
    .filter({ hasText: "A6 本机 Codex" });
  await runtimePanel.getByRole("button", { name: "检测连接" }).click();
  await expect(runtimePanel.getByText("可用", { exact: true })).toBeVisible();
  await capture(page, "runtime-directory");

  await page.goto("/bots/" + bot.id + "/studio?section=bindings");
  const versions = page.locator("summary").filter({ hasText: /^运行绑定与版本$/ });
  await versions.waitFor();
  if (!(await versions.evaluate((element) => (element.parentElement as HTMLDetailsElement).open)))
    await versions.click();
  await page.getByRole("button", { name: "新增运行绑定" }).click();
  await page.getByLabel("绑定名称").fill("A6 Codex 只读");
  await page
    .getByRole("combobox", { name: "运行实例", exact: true })
    .selectOption(codex.id);
  const codexModel = "gpt-6.1-sol";
  const codexEffort = "low";
  const nativeSettings = page.getByRole("group", { name: "原生配置", exact: true });
  await nativeSettings.getByRole("combobox", { name: "模型", exact: true }).selectOption(codexModel);
  await nativeSettings.getByRole("combobox", { name: "思考强度", exact: true }).selectOption(codexEffort);
  await page
    .getByRole("checkbox", { name: "读取本会话文本", exact: false })
    .check();
  await page.getByRole("checkbox", { name: "任务", exact: true }).check();
  const projects = await get<{ id: string; title: string }[]>(
    request,
    "projects",
  );
  await page
    .getByRole("checkbox", {
      name: projects.find((item) => item.id === "atlas")!.title,
      exact: true,
    })
    .check();
  await page.getByLabel("变更说明").fill("正式 Chat、Task 和工作区读取");
  await capture(page, "binding-tools");
  const bindingSaved = page.waitForResponse((response) =>
    response.url().endsWith("/agent-runtime-bindings") && response.request().method() === "POST"
  );
  await page.getByRole("button", { name: "创建运行绑定", exact: true }).click();
  const savedResponse = await bindingSaved;
  expect(savedResponse.ok(), await savedResponse.text()).toBeTruthy();
  await expect(page.getByRole("button", { name: "创建运行绑定", exact: true })).toBeHidden();
  if (!(await versions.evaluate((element) => (element.parentElement as HTMLDetailsElement).open)))
    await versions.click();
  await expect(page.getByRole("heading", { name: "A6 Codex 只读" })).toBeVisible();

  const bindings = (await get<Directory>(request, directory)).bindings;
  const codexBinding = bindings.find(
    (item) => item.runtime_instance_id === codex.id,
  )!;
  const dshBinding = bindings.find(
    (item) =>
      item.runtime_instance_id === dsh.id &&
      item.version.purposes.includes("task"),
  )!;
  expect(codexBinding.version.native_configuration.tools).toEqual([
    "pao_read_workspace_text",
  ]);

  async function makeDefault(binding: Binding) {
    const previous = await get<Directory>(request, directory);
    for (const purpose of ["chat", "task"] as const) await command(
      request,
      botPath + "/agent-runtime-preferences",
      {
        purpose,
        default_binding_id: binding.id,
        backup_binding_id: null,
        expected_revision: previous.preferences[purpose].revision,
      },
      "PUT",
    );
  }
  await makeDefault(dshBinding);
  const chat = await command<Conv>(request, "conversations", {
    bot_id: bot.id,
    project_id: "atlas",
    title: "A6 两种 Agent 合成验收",
  });
  const chatPath = "conversations/" + chat.id;
  const chatUrl = "/#/chat/" + chat.id;
  const session = () => get<AgentSession>(request, chatPath + "/agent-session");
  const log = page.getByRole("log", { name: "会话消息" });
  const executionPanel = page.getByRole("region", { name: "Agent 执行详情" });

  async function send(text: string, marker: string) {
    const replies = async () =>
      (await get<Msg[]>(request, chatPath + "/messages?scope=main")).filter(
        (item) => item.sender_type === "bot",
      );
    const before = (await replies()).length;
    await page.getByRole("textbox", { name: "消息", exact: true }).fill(text);
    await page.getByRole("button", { name: "发送消息", exact: true }).click();
    await expect
      .poll(
        async () => {
          const history = await replies();
          const last = history.at(-1);
          return history.length > before &&
            last?.delivery_status === "completed"
            ? last.content.text
            : "";
        },
        { timeout: 120_000 },
      )
      .toContain(marker);
    await expect(
      log.locator(".message.bot").last().getByText(marker, { exact: true }),
    ).toBeVisible();
  }

  async function thread(marker: string, parent: AgentSession, shot: string) {
    const item = log.locator(".message.owner").last();
    await item.getByRole("button", { name: "消息操作", exact: true }).click();
    await item
      .getByRole("button", { name: "在 Thread 中讨论", exact: true })
      .click();
    const panel = page.getByRole("region", { name: "Thread" });
    await expect(panel).toBeVisible();
    await expect(page).toHaveURL(/thread=/);
    const id = new URLSearchParams(page.url().split("?")[1]).get("thread");
    const readThread = () =>
      get<{ agent_session: { id: string }; messages: Msg[] }>(
        request,
        "threads/" + id,
      );
    const replies = panel.locator(".messages .message.bot[id^='message-']");
    async function waitForThreadReply(count: number) {
      await expect
        .poll(
          async () =>
            (await readThread()).messages.filter(
              (item) =>
                item.sender_type === "bot" &&
                item.delivery_status === "completed",
            ).length,
          { timeout: 120_000 },
        )
        .toBe(count);
      await expect(
        replies.last().getByText(marker, { exact: true }),
      ).toBeVisible();
    }
    await panel
      .getByRole("textbox", { name: "Thread 消息", exact: true })
      .fill(exactMarker(marker));
    await panel
      .getByRole("button", { name: "发送 Thread 消息", exact: true })
      .click();
    await waitForThreadReply(1);
    const detail = await readThread();
    const verified = await get<AgentSession>(
      request,
      "agent-sessions/" + detail.agent_session.id,
    );
    expect(verified.runtime_adapter).toBe(parent.runtime_adapter);
    expect(verified.native_session_id).toBeTruthy();
    expect(verified.native_session_id).not.toBe(parent.native_session_id);
    expect(verified.model).toBe(parent.model);
    expect(verified.reasoning).toBe(parent.reasoning);
    expect(verified.native_configuration_confirmed).toBe(true);
    await panel
      .getByRole("textbox", { name: "Thread 消息", exact: true })
      .fill("请把本 Thread 上一轮的合成编号逐字复制到回复，只输出那一行。");
    await panel
      .getByRole("button", { name: "发送 Thread 消息", exact: true })
      .click();
    await waitForThreadReply(2);
    await expect(replies.getByText(marker, { exact: true })).toHaveCount(2);
    expect(
      (await get<AgentSession>(request, "agent-sessions/" + verified.id))
        .native_session_id,
    ).toBe(verified.native_session_id);
    await panel.getByRole("button", { name: "分支运行", exact: true }).click();
    const inspector = page.getByRole("dialog", { name: "分支运行与上下文" });
    await inspector.locator("summary").click();
    await expect(inspector.getByRole("region", { name: "本次固定与实际" })).toContainText(verified.model!);
    await capture(page, shot);
    await inspector.getByRole("button", { name: "关闭分支运行" }).click();
    await panel.getByRole("link", { name: "关闭 Thread" }).click();
    return verified;
  }

  async function task(
    binding: Binding,
    marker: string,
    adapter: string,
    shot: string,
  ) {
    await send(exactMarker(marker), marker);
    const item = log.locator(".message.owner").last();
    await item.getByRole("button", { name: "消息操作", exact: true }).click();
    await item.getByRole("button", { name: "引用为任务", exact: true }).click();
    const dialog = page.getByRole("dialog", { name: "引用为任务" });
    await dialog.getByLabel("运行绑定").selectOption(binding.id);
    const created = page.waitForResponse(
      (res) =>
        res.url().endsWith("/create-task") && res.request().method() === "POST",
    );
    await dialog.getByRole("button", { name: "创建任务", exact: true }).click();
    const result = (await (await created).json()) as Task;
    expect(result.id).toBeTruthy();
    await item.getByRole("link", { name: "查看关联任务" }).click();
    const path = "tasks/" + result.id;
    await expect
      .poll(async () => (await get<Task>(request, path)).status, {
        timeout: 120_000,
      })
      .toBe("completed");
    const detail = await get<Task>(request, path);
    const run = detail.runs![0];
    const artifact = detail.artifacts![0];
    expect(run.runtime_binding_version_id).toBe(binding.version.id);
    expect(run.runtime_adapter).toBe("pao-agent");
    expect(run.runtime_source).toBe(adapter);
    expect(run.agent_invocation_id).toBeTruthy();
    expect(artifact.content).toContain(marker);
    expect(createHash("sha256").update(artifact.content).digest("hex")).toBe(
      artifact.checksum,
    );

    const taskSession = await get<AgentSession>(
      request,
      "agent-sessions/" + run.pao_session_id,
    );
    const workspaceItems = await get<
      {
        id: string;
        sha256: string;
        invocation_id: string;
        validation_status: string;
      }[]
    >(
      request,
      botPath +
        "/workspace/artifacts?project_id=atlas&session_id=" +
        taskSession.id,
    );
    const workspaceArtifact = workspaceItems.find(
      (item) => item.sha256 === artifact.checksum,
    )!;
    expect(workspaceArtifact).toBeTruthy();
    expect(workspaceArtifact).toMatchObject({
      invocation_id: run.agent_invocation_id,
      validation_status: "verified_local",
    });
    const timeline = await get<
      {
        event_type: string;
        aggregate_id: string;
        payload: Record<string, string>;
      }[]
    >(request, "events?limit=200");
    const evidence = timeline.find(
      (entry) =>
        entry.event_type === "evidence.created" &&
        entry.aggregate_id === result.id,
    );
    expect(evidence?.payload).toMatchObject({
      evidence_id: expect.any(String),
      artifact_id: artifact.id,
      artifact_checksum: artifact.checksum,
    });
    const preview = await get<{ text: string; sha256: string }>(
      request,
      botPath +
        "/workspace/artifacts/" +
        workspaceArtifact.id +
        "/preview?project_id=atlas",
    );
    expect(preview).toEqual({
      text: artifact.content,
      sha256: artifact.checksum,
    });
    expect(taskSession.task_run_id).toBe(run.id);
    expect(taskSession.runtime_adapter).toBe(adapter);
    expect(taskSession.native_session_id).toBeTruthy();
    expect(taskSession.native_configuration_confirmed).toBe(true);
    expect(taskSession.native_turn_accepted_at).toBeTruthy();
    if (adapter === "codex-app-server") {
      expect(taskSession.model).toBe(codexModel);
      expect(taskSession.reasoning).toBe(codexEffort);
    }
    const delivery = page.getByText("打开交付物 · agent-result.md", { exact: true });
    await delivery.click();
    await expect(
      page.locator("details[open]").filter({ has: delivery }),
    ).toContainText(marker);
    await page
      .getByText("运行记录 · " + run.runtime_source, { exact: true })
      .click();
    await expect(page.getByText(taskSession.id, { exact: true })).toBeVisible();
    await page
      .getByText(taskSession.id, { exact: true })
      .scrollIntoViewIfNeeded();
    await page.getByText("本次运行配置", { exact: true }).click();
    await expect(page.getByRole("region", { name: "本次固定与实际" })).toContainText(taskSession.model!);
    await capture(page, shot);
    await page.goto(chatUrl);
    return {
      id: result.id,
      session: taskSession.id,
      native: taskSession.native_session_id,
      invocation: run.agent_invocation_id,
      evidence: evidence!.payload.evidence_id,
      sha256: artifact.checksum,
    };
  }

  async function saveChatArtifact(parent: AgentSession, marker: string) {
    const reply = log.locator(".message.bot").last();
    await reply.getByRole("button", { name: "消息操作", exact: true }).click();
    const committed = page.waitForResponse(
      (res) =>
        res.url().endsWith("/artifact") && res.request().method() === "POST",
    );
    await reply
      .getByRole("button", { name: "保存回复为文件", exact: true })
      .click();
    const response = await committed;
    expect(response.ok(), await response.text()).toBeTruthy();
    const entry = (await response.json()) as {
      id: string;
      sha256: string;
      session_id: string;
      invocation_id: string;
    };
    expect(entry.session_id).toBe(parent.id);
    expect(entry.invocation_id).toBeTruthy();
    const proof = await get<{ text: string; sha256: string }>(
      request,
      botPath +
        "/workspace/artifacts/" +
        entry.id +
        "/preview?project_id=atlas",
    );
    expect(proof.text).toContain(marker);
    expect(proof.sha256).toBe(
      createHash("sha256").update(proof.text).digest("hex"),
    );
    return entry;
  }

  async function switchTo(binding: Binding, prior: AgentSession) {
    await executionPanel.getByLabel("运行绑定").selectOption(binding.id);
    await executionPanel.getByRole("button", { name: "切换运行绑定" }).click();
    await expect
      .poll(async () => (await session()).runtime_binding_version_id)
      .toBe(binding.version.id);
    const current = await session();
    expect(current.generation).toBe(prior.generation + 1);
    expect(current.profile_version_id).toBe(fixed.id);
    expect(
      (await get<AgentSession>(request, "agent-sessions/" + prior.id)).status,
    ).toBe("closed");
    return current;
  }

  await page.goto(chatUrl);
  await send("请记住 PAO-A6-DSH-257，本轮只输出这个编号。", "PAO-A6-DSH-257");
  const dshMain = await session();
  expect(dshMain.native_session_id?.endsWith(dshMain.id)).toBe(true);
  await send("现在只回复我刚才告诉你的合成编号。", "PAO-A6-DSH-257");
  expect((await session()).native_session_id).toBe(dshMain.native_session_id);
  const dshChatArtifact = await saveChatArtifact(dshMain, "PAO-A6-DSH-257");
  const dshThread = await thread("PAO-A6-DSH-THREAD", dshMain, "dsh-thread");
  const dshTask = await task(
    dshBinding,
    "PAO-A6-DSH-TASK",
    "dsh-desktop",
    "dsh-task",
  );

  const latest = await publish("按用户指定格式回答，保留清晰证据。");
  expect(latest.id).not.toBe(fixed.id);
  await switchTo(codexBinding, dshMain);
  await makeDefault(codexBinding);
  await send(
    "请记住 PAO-A6-CODEX-937，本轮只输出这个编号。",
    "PAO-A6-CODEX-937",
  );
  const codexMain = await session();
  expect(codexMain).toMatchObject({
    runtime_adapter: "codex-app-server",
    connection: "A6 本机 Codex",
    provider: "openai",
    model: codexModel,
    reasoning: codexEffort,
    native_configuration_confirmed: true,
    permission_snapshot: { permission: "read-only" },
  });
  expect(codexMain.native_turn_accepted_at).toBeTruthy();
  await executionPanel.getByRole("button", { name: "重新预检" }).click();
  for (const title of ["已保存配置", "下次新执行预检", "本次固定与实际"]) {
    await expect(executionPanel.getByRole("region", { name: title })).toContainText(codexModel);
    await expect(executionPanel.getByRole("region", { name: title })).toContainText(codexEffort);
  }
  expect(codexMain.native_session_id).toMatch(/^[0-9a-f-]{36}$/);

  await json(await request.post("/_test/restart-chat-worker"));
  await command(request, "agent-sessions/" + codexMain.id + "/resume");
  await send("现在只回复我刚才告诉你的合成编号。", "PAO-A6-CODEX-937");
  await page.reload();
  expect((await session()).native_session_id).toBe(codexMain.native_session_id);
  expect((await session()).profile_version_id).toBe(fixed.id);
  const codexChatArtifact = await saveChatArtifact(
    codexMain,
    "PAO-A6-CODEX-937",
  );
  await executionPanel.getByText("执行记录", { exact: true }).click();
  await expect(
    executionPanel.getByText("执行已完成", { exact: false }).last(),
  ).toBeVisible();
  await capture(page, "codex-chat");
  const codexThread = await thread(
    "PAO-A6-CODEX-THREAD",
    codexMain,
    "codex-thread",
  );
  const codexTask = await task(
    codexBinding,
    "PAO-A6-CODEX-TASK",
    "codex-app-server",
    "codex-task",
  );
  expect(codexTask.native).not.toBe(codexMain.native_session_id);
  expect(codexTask.native).not.toBe(codexThread.native_session_id);

  await switchTo(dshBinding, codexMain);
  await send(exactMarker("PAO-A6-DSH-RETURN"), "PAO-A6-DSH-RETURN");
  const back = await session();
  expect(back.native_session_id?.endsWith(back.id)).toBe(true);
  expect(back.native_session_id).not.toBe(dshMain.native_session_id);
  await page.reload();
  await expect(
    log.getByText("PAO-A6-CODEX-937", { exact: true }).last(),
  ).toBeVisible();
  await expect(
    log
      .locator(".message.bot")
      .last()
      .getByText("PAO-A6-DSH-RETURN", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("正在建立 Agent 会话", { exact: true }),
  ).toHaveCount(0);
  await capture(page, "switch-back");
  expect(
    (await get<Task>(request, "tasks/" + dshTask.id)).artifacts![0].checksum,
  ).toBe(dshTask.sha256);
  expect(await get(request, botPath + "/memories?project_id=atlas")).toEqual(
    beforeMemory,
  );
  expect(await command(request, "knowledge/retrieve", knowledgeQuery)).toEqual(
    beforeKnowledge,
  );
  const events = await get<SessionEvent[]>(
    request,
    "agent-sessions/" + codexMain.id + "/events",
  );
  expect(events.some((event) => event.event_type === "output_delta")).toBe(
    true,
  );
  const accepted = events.filter(
    (event) => event.event_type === "execution_accepted",
  );
  expect(new Set(accepted.map((item) => item.invocation_id)).size).toBe(3);
  await info.attach("a6-verified-facts", {
    contentType: "application/json",
    body: JSON.stringify({
      botId: bot.id,
      fixedProfile: fixed.id,
      memory: memory.id,
      knowledge: knowledge.version_id,
      dshMain,
      dshThread,
      dshTask,
      dshChatArtifact,
      codexMain,
      codexThread,
      codexTask,
      codexChatArtifact,
      returned: back,
    }),
  });
});

test("DSH 保存显式模型后，新会话采用新配置，旧会话恢复原生固定值", async ({ page, request }) => {
  test.skip(process.env.PAO_E2E_A2_MODE !== "desktop", "需要真实 DSH Desktop");
  test.setTimeout(240_000);
  page.setDefaultTimeout(15_000);
  const bot = (await get<LocalBot[]>(request, "bots")).find(({ slug }) => slug === "personal-assistant")!;
  const studio = `/#/bots/${bot.id}/studio?section=bindings&project=atlas`;
  const models = [
    { label: "DeepSeek-V4.1-Flash", id: "deepseek-flash", effort: "low" },
    { label: "DeepSeek-V4-Pro", id: "deepseek-v4-pro", effort: "high" },
  ];

  async function configure(model: typeof models[number]) {
    await page.goto(studio);
    await page.getByRole("combobox", { name: "Agent", exact: true }).selectOption("dsh");
    const form = page.getByRole("group", { name: "聊天运行配置", exact: true });
    await form.getByRole("combobox", { name: "模型", exact: true }).selectOption({ label: model.label });
    await form.getByRole("combobox", { name: "推理强度" }).selectOption(model.effort);
    await form.getByRole("combobox", { name: "原生会话权限" }).selectOption("read-only");
    await page.getByRole("button", { name: "保存运行配置", exact: true }).click();
    await expect(page.getByText(/聊天运行配置已保存/)).toBeVisible();
  }
  const read = (id: string) => get<AgentSession>(request, `conversations/${id}/agent-session`);

  async function sendNative(id: string, marker: string, text = exactMarker(marker)) {
    const log = page.getByRole("log", { name: "会话消息" });
    const previous = await log.locator(".message.bot").count();
    await page.getByRole("textbox", { name: "消息", exact: true }).fill(text);
    await page.getByRole("button", { name: "发送消息", exact: true }).click();
    await expect(log.locator(".message.bot")).toHaveCount(previous + 1);
    await expect(log.locator(".message.bot").last().getByText(marker, { exact: true })).toBeVisible({ timeout: 90_000 });
    const items = await get<Msg[]>(request, `conversations/${id}/messages?scope=main`);
    expect(items.at(-1)?.invocation?.native_turn_accepted).toBe(true);
    return read(id);
  }

  await configure(models[0]);
  const first = await command<Conv>(request, "conversations", {
    bot_id: bot.id, project_id: "atlas", title: "DSH 模型 A 固定",
  });
  const firstPath = "/#/chat/" + first.id;
  await page.goto(firstPath);
  const original = await sendNative(first.id, "PAO-UX4-DSH-A");
  expect(original).toMatchObject({
    model: models[0].id, reasoning: models[0].effort,
    provider: "deepseek-account", native_configuration_confirmed: true,
    permission_snapshot: { permission: "read-only" },
  });

  await configure(models[1]);
  await page.goto(firstPath);
  const pane = page.getByRole("region", { name: "Agent 执行详情" });
  await expect(pane.getByRole("region", { name: "已保存配置" })).toContainText(models[1].label);
  await expect(pane.getByRole("region", { name: "下次新执行预检" })).toContainText(models[1].id);
  await expect(pane.getByRole("region", { name: "本次固定与实际" })).toContainText(models[0].id);
  await capture(page, "dsh-model-pinned");
  await command(request, "agent-sessions/" + original.id + "/resume");
  const repeated = await sendNative(first.id, "PAO-UX4-DSH-A", "只复述此前回复过的合成编号，不加解释。");
  expect(repeated.native_session_id).toBe(original.native_session_id);
  expect(repeated.runtime_binding_version_id).toBe(original.runtime_binding_version_id);

  const second = await command<Conv>(request, "conversations", {
    bot_id: bot.id, project_id: "atlas", title: "DSH 模型 B 新会话",
  });
  await page.goto("/#/chat/" + second.id);
  const current = await sendNative(second.id, "PAO-UX4-DSH-B");
  expect(current).toMatchObject({
    model: models[1].id, reasoning: models[1].effort,
    provider: "deepseek-account", native_configuration_confirmed: true,
    permission_snapshot: { permission: "read-only" },
  });
  expect(current.native_session_id).not.toBe(original.native_session_id);
  expect(current.runtime_binding_version_id).not.toBe(original.runtime_binding_version_id);
  await expect(pane.getByRole("region", { name: "本次固定与实际" })).toContainText("原生轮次已接收");
  await expect(page.getByText("正在建立 Agent 会话", { exact: true })).toHaveCount(0);
  await capture(page, "dsh-model-current");
});
