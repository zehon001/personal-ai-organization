import { screenshotDirectory } from "../screenshot-output";
import { expect, test, type APIResponse, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import type {
  AgentSession,
  Conv,
  LocalBot,
  Msg,
  Task,
} from "../../src/core-client";

const mode = process.env.PAO_E2E_A2_MODE;
const reports = screenshotDirectory("agent-execution");
const v1 = "/api/v1/";

async function json<T>(response: APIResponse): Promise<T> {
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json() as Promise<T>;
}

type EventData = { event_id: string; cursor: number; event_type: string };

async function resumeEvent(page: Page, path: string, cursor: number) {
  return page.evaluate(
    async ({ path, cursor }) => {
      const response = await fetch(path, {
        headers: { "Last-Event-ID": String(cursor) },
        signal: AbortSignal.timeout(5_000),
      });
      if (!response.ok || !response.body) throw new Error("无法续读事件流");
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      try {
        for (;;) {
          const { done, value } = await reader.read();
          if (done) throw new Error("事件流在事件到达前已结束");
          buffer += decoder.decode(value, { stream: true });
          const first = buffer.match(/(?:^|\n)data: (.+)\n\n/);
          if (first) return JSON.parse(first[1]) as EventData;
        }
      } finally {
        await reader.cancel();
      }
    },
    { path, cursor },
  );
}

test("A2 正式 Chat 在重启和刷新后保留会话", async ({ page, request }) => {
  test.skip(!mode, "需要独立 API、数据库和 Worker");
  test.setTimeout(240_000);
  mkdirSync(reports, { recursive: true });
  const bots = await json<LocalBot[]>(await request.get(v1 + "bots"));
  const bot = bots.find((item) => item.slug === "personal-assistant")!;
  const secondary = bots.find((item) => item.slug === "evidence-reviewer")!;
  const instances = await json<{ id: string; agent_type_id: string }[]>(
    await request.get(v1 + "agent-runtime/instances"),
  );
  const instance = instances.find(
    (item) => item.agent_type_id === "pao.turn_based",
  )!;
  async function turnBinding(
    member: LocalBot,
    displayName: string,
    makeDefault = false,
  ) {
    const directory = "bots/" + member.id + "/agent-runtime-bindings";
    const binding = await json<{ id: string; version: { id: string } }>(
      await request.post(v1 + directory, {
        headers: { "Idempotency-Key": crypto.randomUUID() },
        data: {
          runtime_instance_id: instance.id,
          native_configuration: { adapter_config_version: 1 },
          display_name: displayName,
          purposes: ["chat", "task"],
          allow_organization: true,
          project_ids: ["atlas"],
          change_reason: "A2 合成流程",
        },
      }),
    );
    if (makeDefault) {
      const config = await json<{ preferences: Record<"chat" | "task", { revision: number }> }>(
        await request.get(v1 + directory),
      );
      for (const purpose of ["chat", "task"] as const) await json(
        await request.put(
          v1 + "bots/" + member.id + "/agent-runtime-preferences",
          {
            headers: { "Idempotency-Key": crypto.randomUUID() },
            data: {
              purpose,
              default_binding_id: binding.id,
              backup_binding_id: null,
              expected_revision: config.preferences[purpose].revision,
            },
          },
        ),
      );
    }
    return binding;
  }
  const binding = await turnBinding(
    mode === "turn" ? bot : secondary,
    "受控逐轮验收",
    true,
  );
  const alternative =
    mode === "turn" ? await turnBinding(bot, "第二个逐轮绑定") : null;
  if (mode === "turn") {
    const desktop = instances.find((item) => item.agent_type_id === "dsh.desktop")!;
    expect(
      (
        await json<{ status: string }>(
          await request.get(v1 + "agent-runtime/instances/" + desktop.id + "/health"),
        )
      ).status,
    ).toBe("unavailable");
  }

  await page.goto("/#/chat");
  await page
    .getByRole("button", { name: "新建 Bot 或会话", exact: true })
    .click();
  await page.getByRole("button", { name: "新建会话", exact: true }).click();
  await page
    .getByRole("combobox", { name: "成员", exact: true })
    .selectOption(bot.id);
  await page.getByLabel("会话范围").selectOption("atlas");
  await page.getByLabel("会话名称").fill("A2 合成会话");
  const created = page.waitForResponse(
    (response) =>
      response.url().endsWith(v1 + "conversations") &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "创建会话", exact: true }).click();
  const chat = (await (await created).json()) as Conv;
  expect(chat.id).toBeTruthy();

  const path = v1 + "conversations/" + chat.id;
  const session = async () =>
    json<AgentSession>(await request.get(path + "/agent-session"));
  const history = async () =>
    json<Msg[]>(await request.get(path + "/messages?scope=main"));
  const log = page.getByRole("log", { name: "会话消息" });
  const input = page.getByRole("textbox", { name: "消息", exact: true });
  const panels = page.getByRole("region", { name: "Agent 执行详情" });
  page.on("dialog", (dialog) => dialog.accept());
  if (mode === "turn") {
    await panels.getByLabel("运行绑定").selectOption(binding.id);
    await panels.getByRole("button", { name: "应用运行绑定" }).click();
    await expect
      .poll(async () => (await session())?.runtime_binding_version_id)
      .toBe(binding.version.id);
  }

  async function send(text: string, round: number) {
    await input.fill(text);
    const submitted = page.waitForResponse(
      (response) =>
        response.url().endsWith(path + "/messages") &&
        response.request().method() === "POST",
    );
    await page.getByRole("button", { name: "发送消息", exact: true }).click();
    const response = await submitted;
    expect(response.status(), await response.text()).toBe(201);
    await expect
      .poll(
        async () => {
          const replies = (await history()).filter(
            (item) => item.sender_type === "bot",
          );
          return [
            replies.length,
            replies.at(-1)?.delivery_status,
            replies.at(-1)?.content.text,
          ];
        },
        { timeout: 120_000 },
      )
      .toEqual([round, "completed", expect.any(String)]);
    await expect(
      log.locator(".message.bot").last().getByText("已完成", { exact: true }),
    ).toBeVisible();
    return (await history()).at(-1)!;
  }

  const marker = "PAO-A2-6827";
  const recall = "请只回复这次会话之前提供的合成校验词。";
  const firstReply = await send(`请记住合成校验词 ${marker}，并原样复述。`, 1);
  const first = await session();
  expect(first.runtime_adapter).toBe(
    mode === "turn" ? "turn-based" : "dsh-desktop",
  );
  if (mode === "desktop") {
    expect(first.native_session_id?.endsWith(first.id)).toBe(true);
    expect(first.permission_snapshot.permission).toBe("read-only");
    expect(firstReply.content.text).toContain(marker);
  } else {
    expect(first.native_session_id).toBeNull();
    expect(firstReply.content.text).toContain("受控逐轮回执");
  }

  await json(await request.post("/_test/restart-chat-worker"));
  const second = await send(recall, 2);
  await page.reload();
  expect((await session()).id).toBe(first.id);
  if (mode === "desktop") {
    await page.getByRole("button", { name: "提及 Bot", exact: true }).click();
    await page
      .getByRole("option", { name: new RegExp(secondary.display_name) })
      .click();
    const mentioned = await send("请接收这条验收消息。", 3);
    expect(mentioned.sender_id).toBe(secondary.id);
    expect(mentioned.content.text).toContain("受控逐轮回执");
    const secondarySessions = await json<AgentSession[]>(
      await request.get(v1 + "bots/" + secondary.id + "/sessions"),
    );
    expect(
      secondarySessions.find((row) => row.conversation_id === chat.id),
    ).toMatchObject({
      native_session_id: null,
      runtime_adapter: "turn-based",
    });
  }
  const third = await send(recall, mode === "desktop" ? 4 : 3);
  const finalSession = await session();
  expect(finalSession.id).toBe(first.id);
  expect(finalSession.native_session_id).toBe(first.native_session_id);
  expect(finalSession.generation).toBe(first.generation);
  for (const reply of [second, third]) {
    expect(reply.content.text).toContain(
      mode === "turn" ? "受控逐轮回执" : marker,
    );
  }
  const events = await json<{ event_type: string }[]>(
    await request.get(v1 + "agent-sessions/" + first.id + "/events"),
  );
  expect(
    events.filter((event) => event.event_type === "session.created"),
  ).toHaveLength(1);
  const outbox = await json<EventData[]>(
    await request.get(
      v1 + "events?after_cursor=0&conversation_id=" + chat.id + "&limit=200",
    ),
  );
  const consumed = outbox.find(
    (item) => item.event_type === "agent.execution_accepted",
  )!;
  expect(consumed).toBeTruthy();
  expect(await resumeEvent(page, path + "/stream", consumed.cursor)).toEqual(
    outbox.find((item) => item.cursor > consumed.cursor),
  );
  await panels.getByText("执行记录", { exact: true }).click();
  await expect(
    panels.getByText("执行已完成", { exact: false }).last(),
  ).toBeVisible();
  if (mode === "turn") {
    await panels
      .getByText("执行已完成", { exact: false })
      .last()
      .scrollIntoViewIfNeeded();
    await page.screenshot({
      path: reports + "a2-5-events-chat.png",
      animations: "disabled",
    });
  }
  await page.screenshot({
    path: reports + "a2-3-chat-" + mode + ".png",
    animations: "disabled",
  });

  if (mode === "turn") {
    await panels.getByLabel("运行绑定").selectOption(alternative!.id);
    await panels.getByRole("button", { name: "切换运行绑定" }).click();
    await expect
      .poll(async () => (await session()).runtime_binding_version_id)
      .toBe(alternative!.version.id);
    expect((await session()).generation).toBe(first.generation + 1);
    await send("显式换代后的当前轮次。", 4);
  }

  const root = log.locator(".message.owner").first();
  await root.getByRole("button", { name: "消息操作", exact: true }).click();
  await root
    .getByRole("button", { name: "在 Thread 中讨论", exact: true })
    .click();
  const thread = page.getByRole("region", { name: "Thread" });
  await expect(thread).toBeVisible();
  await expect(page).toHaveURL(/thread=/);
  const threadId = new URLSearchParams(page.url().split("?")[1]).get("thread");
  expect(threadId).toBeTruthy();
  const fileName = "a2-thread.txt";
  const fileMarker = "PAO-FILE-6245";
  await thread.getByLabel("选择 Thread 附件").setInputFiles({
    name: fileName,
    mimeType: "text/plain",
    buffer: Buffer.from(fileMarker),
  });
  await thread
    .getByRole("textbox", { name: "Thread 消息", exact: true })
    .fill("请读取随消息上传的文件，只回复文件中的合成校验词。");
  await thread
    .getByRole("button", { name: "发送 Thread 消息", exact: true })
    .click();
  await expect(thread.getByText("已完成", { exact: true })).toBeVisible({
    timeout: 60_000,
  });
  if (mode === "desktop")
    await expect(thread.getByText(fileMarker, { exact: true })).toBeVisible();
  const detail = await json<{ agent_session: AgentSession; messages: Msg[] }>(
    await request.get(v1 + "threads/" + threadId),
  );
  expect(detail.agent_session.id).not.toBe(first.id);
  expect(
    detail.agent_session.native_session_id === first.native_session_id,
  ).toBe(mode === "turn");
  expect(
    detail.messages.some((message) =>
      message.attachments?.some((file) => file.name === fileName),
    ),
  ).toBe(true);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.reload();
  await expect(
    thread.getByRole("textbox", { name: "Thread 消息", exact: true }),
  ).toBeVisible();
  await expect(
    thread.getByText("运行实例暂不可用", { exact: true }),
  ).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    390,
  );
  await page.screenshot({
    path: reports + "a2-3-thread-" + mode + ".png",
    animations: "disabled",
  });

  if (mode === "turn") {
    const directory = v1 + "bots/" + bot.id + "/agent-runtime-bindings";
    const nativeInstance = instances.find(
      (item) => item.agent_type_id === "dsh.desktop",
    )!;
    const settings = await json<{
      preferences: { chat: { revision: number } };
      bindings: { id: string; runtime_instance_id: string }[];
    }>(await request.get(directory));
    const offline = settings.bindings.find(
      (item) => item.runtime_instance_id === nativeInstance.id,
    )!;
    await json(
      await request.put(v1 + "bots/" + bot.id + "/agent-runtime-preferences", {
        headers: { "Idempotency-Key": crypto.randomUUID() },
        data: {
          purpose: "chat",
          expected_revision: settings.preferences.chat.revision,
          default_binding_id: offline.id,
          backup_binding_id: binding.id,
        },
      }),
    );
    const backupChat = await json<Conv>(
      await request.post(v1 + "conversations", {
        headers: { "Idempotency-Key": crypto.randomUUID() },
        data: { bot_id: bot.id, title: "A2 备用选路", project_id: "atlas" },
      }),
    );
    const backupPath = v1 + "conversations/" + backupChat.id;
    await json(
      await request.post(backupPath + "/messages", {
        headers: { "Idempotency-Key": crypto.randomUUID() },
        data: { text: "请记录备用运行实例的合成校验。" },
      }),
    );
    await page.goto("/#/chat/" + backupChat.id);
    await expect(log.getByText(/受控逐轮回执/)).toBeVisible();
    const backup = await json<AgentSession>(
      await request.get(backupPath + "/agent-session"),
    );
    expect(backup).toMatchObject({
      runtime_binding_id: binding.id,
      runtime_adapter: "turn-based",
      native_session_id: null,
    });
  }
});

test("A2 任务引用显式绑定并打开真实交付物", async ({ page, request }) => {
  test.skip(!mode, "需要独立 Task Worker");
  test.setTimeout(180_000);
  mkdirSync(reports, { recursive: true });
  const bots = await json<LocalBot[]>(await request.get(v1 + "bots"));
  const bot = bots.find((item) => item.slug === "personal-assistant")!;
  const directory = v1 + "bots/" + bot.id + "/agent-runtime-bindings";
  const instances = await json<{ id: string; agent_type_id: string }[]>(
    await request.get(v1 + "agent-runtime/instances"),
  );
  const turn = instances.find(
    (item) => item.agent_type_id === "pao.turn_based",
  )!;
  const desktop = instances.find(
    (item) => item.agent_type_id === "dsh.desktop",
  )!;
  const controlled = await json<{ id: string; version: { id: string } }>(
    await request.post(directory, {
      headers: { "Idempotency-Key": crypto.randomUUID() },
      data: {
        runtime_instance_id: turn.id,
        native_configuration: { adapter_config_version: 1 },
        display_name: "A2 受控逐轮",
        purposes: ["chat", "task"],
        allow_organization: false,
        project_ids: ["atlas"],
        change_reason: "A2 Task 合成验收",
      },
    }),
  );
  const bindings = await json<{
    bindings: {
      id: string;
      runtime_instance_id: string;
      version: { id: string; purposes: string[] };
    }[];
  }>(await request.get(directory));
  const binding =
    mode === "turn"
      ? controlled
      : bindings.bindings.find(
          (item) =>
            item.runtime_instance_id === desktop.id &&
            item.version.purposes.includes("task"),
        )!;
  const chat = await json<Conv>(
    await request.post(v1 + "conversations", {
      headers: { "Idempotency-Key": crypto.randomUUID() },
      data: { bot_id: bot.id, title: "A2 任务引用", project_id: "atlas" },
    }),
  );
  await json(
    await request.post(
      v1 + "conversations/" + chat.id + "/reset-agent-context",
      {
        headers: { "Idempotency-Key": crypto.randomUUID() },
        data: { binding_id: controlled.id },
      },
    ),
  );

  await page.goto("/#/chat/" + chat.id);
  const marker = "PAO-TASK-4631";
  await page
    .getByRole("textbox", { name: "消息", exact: true })
    .fill("请交付只包含合成校验词 " + marker + " 的 Markdown 文本。");
  await page.getByRole("button", { name: "发送消息", exact: true }).click();
  const source = page
    .getByRole("log", { name: "会话消息" })
    .locator(".message.owner")
    .first();
  await source.getByRole("button", { name: "消息操作", exact: true }).click();
  await source.getByRole("button", { name: "引用为任务", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "引用为任务" });
  await dialog.getByLabel("运行绑定").selectOption(binding.id);
  if (mode === "turn")
    await page.screenshot({ path: reports + "a2-4-task-choice.png" });
  const created = page.waitForResponse(
    (response) =>
      response.url().endsWith("/create-task") &&
      response.request().method() === "POST",
  );
  await dialog.getByRole("button", { name: "创建任务", exact: true }).click();
  const response = await created;
  expect(response.status(), await response.text()).toBe(201);
  const task = (await response.json()) as Task;
  expect(task.binding_id).toBe(binding.id);
  await source.getByRole("link", { name: "查看关联任务" }).click();
  await expect(page).toHaveURL(new RegExp("tasks/" + task.id + "$"));
  const taskPath = v1 + "tasks/" + task.id;
  await expect
    .poll(async () => (await json<Task>(await request.get(taskPath))).status, {
      timeout: 90_000,
    })
    .toBe("completed");
  const detail = await json<Task>(await request.get(taskPath));
  const run = detail.runs?.[0];
  expect(run?.runtime_binding_version_id).toBe(binding.version.id);
  expect(run?.pao_session_id).toBeTruthy();
  expect(run?.pao_session_id).not.toBe(run?.id);
  expect(run?.agent_invocation_id).toBeTruthy();
  const session = await json<AgentSession>(
    await request.get(v1 + "agent-sessions/" + run?.pao_session_id),
  );
  expect(session.task_run_id).toBe(run?.id);
  if (mode === "desktop") {
    expect(session.native_session_id?.endsWith(session.id)).toBe(true);
    expect(session.permission_snapshot.permission).toBe("read-only");
  } else {
    expect(session.native_session_id).toBeNull();
  }
  const delivery = page.getByText("打开交付物 · agent-result.md", { exact: true });
  await delivery.click();
  const openedDelivery = page.locator("details[open]").filter({ has: delivery });
  await expect(openedDelivery).toContainText(
    mode === "desktop" ? marker : "受控逐轮回执",
  );
  await page
    .getByText("运行记录 · " + run?.runtime_source, { exact: true })
    .click();
  await expect(
    page.getByText(run?.pao_session_id ?? "", { exact: true }),
  ).toBeVisible();
  await page.screenshot({
    path: reports + "a2-4-task-" + mode + ".png",
    animations: "disabled",
  });
  const events = await json<EventData[]>(
    await request.get(taskPath + "/timeline"),
  );
  const started = events.find(
    (item) => item.event_type === "agent.invocation_started",
  )!;
  expect(started).toBeTruthy();
  expect(await resumeEvent(page, taskPath + "/stream", started.cursor)).toEqual(
    events.find((item) => item.cursor > started.cursor),
  );
  const complete = page.getByText("执行已完成", { exact: true });
  await expect(complete).toBeVisible();
  if (mode === "desktop") {
    await complete.scrollIntoViewIfNeeded();
    await page.screenshot({
      path: reports + "a2-5-events-task.png",
      animations: "disabled",
    });
  }
});

test("A3 原生高权限独立确认并显示当前版本", async ({ page, request }) => {
  test.skip(mode !== "desktop", "需要真机 DSH 权限目录");
  mkdirSync(reports, { recursive: true });
  const bot = (await json<LocalBot[]>(await request.get(v1 + "bots"))).find(
    (item) => item.slug === "personal-assistant",
  )!;
  const root = v1 + "bots/" + bot.id;
  const draft = await json<{ revision: number; profile: { organization_permissions: { file_access_policy: string } } }>(
    await request.get(root + "/profile/draft"),
  );
  draft.profile.organization_permissions.file_access_policy = "unrestricted";
  const changed = await json<{ revision: number }>(await request.put(root + "/profile/draft", {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    data: { expected_revision: draft.revision, profile: draft.profile },
  }));
  await json(await request.post(root + "/profile/publish", {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    data: { expected_revision: changed.revision, change_reason: "合成文件权限上限" },
  }));
  await page.goto("/#/bots/" + bot.id + "/studio?section=bindings");
  const versions = page.locator("summary").filter({ hasText: /^运行绑定与版本$/ });
  await versions.waitFor();
  if (!(await versions.evaluate((element) => (element.parentElement as HTMLDetailsElement).open)))
    await versions.click();
  await page.getByRole("button", { name: "追加版本", exact: true }).first().click();
  const permission = page.getByRole("combobox", { name: "原生文件权限", exact: true });
  await expect(permission).toHaveValue("read-only");
  await permission.selectOption("danger-full-access");
  await page.getByLabel("变更说明").fill("验证独立确认");
  const publish = page.getByRole("button", { name: "发布新版本", exact: true });
  await expect(publish).toBeDisabled();
  await page.getByRole("checkbox", { name: /^确认完全访问/ }).check();
  await expect(publish).toBeEnabled();
  await page.screenshot({
    path: reports + "a3-permission-confirmation.png",
    animations: "disabled",
  });
});
