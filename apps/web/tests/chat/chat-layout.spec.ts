import { screenshotDirectory } from "../screenshot-output";
import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import type { Conv, LocalBot } from "../../src/core-client";
import type { Version } from "../../src/bot-profile";

const stabilityScreenshots = screenshotDirectory("chat-stability");

const screenshots = screenshotDirectory("chat-layout");
const bot: LocalBot = {
  id: "reading-bot",
  slug: "reading-bot",
  display_name: "读书助手",
  description: "整理读书笔记",
  lifecycle: "active",
  current_profile_version_id: "reading-v1",
  default_conversation_id: "reading-chat",
};
const conversation: Conv = {
  id: "reading-chat",
  title: "本周读书笔记",
  bot_id: bot.id,
  project_id: null,
  scope: "organization",
  is_default: true,
  profile_version_id: "reading-v1",
  status: "open",
};
const profile = {
  role_card: {
    identity: { slug: bot.slug, display_name: bot.display_name },
    active_card_id: "default",
    cards: [
      {
        id: "default",
        name: "读书笔记",
        tags: [],
        lead: bot.description,
        sections: [],
      },
    ],
  },
  permissions: { project_allowlist: [] },
};

async function fixture(page: Page) {
  const state = { registryReads: 0, conversationReads: 0, failPublish: false };
  let draft = {
    profile,
    revision: 1,
    dirty: false,
    base_published_version_id: "reading-v1",
  };
  const versions: Version[] = [
    {
      id: "reading-v1",
      profile,
      version_number: 1,
      status: "published",
      change_reason: "初始配置",
      created_at: "2026-11-29T00:00:00Z",
    },
  ];
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace("/api/v1/", "");
    if (path === "bots") {
      state.registryReads++;
      return route.fulfill({ json: [bot] });
    }
    if (path === "bots/" + bot.id) return route.fulfill({ json: bot });
    if (path === "bots/" + bot.id + "/profile/draft") {
      if (request.method() === "PUT")
        draft = {
          ...draft,
          profile: request.postDataJSON().profile,
          revision: draft.revision + 1,
          dirty: true,
        };
      return route.fulfill({ json: draft });
    }
    if (path === "bots/" + bot.id + "/profile/publish") {
      if (state.failPublish)
        return route.fulfill({ status: 503, json: { detail: "发布暂不可用" } });
      const version = {
        ...versions[0],
        id: "reading-v2",
        version_number: 2,
        profile: draft.profile,
      };
      versions.unshift(version);
      draft = { ...draft, dirty: false, base_published_version_id: version.id };
      return route.fulfill({ json: version });
    }
    if (path === "bots/" + bot.id + "/profile/versions")
      return route.fulfill({ json: versions });
    if (path === "bots/" + bot.id + "/profile")
      return route.fulfill({ json: versions.at(-1) });
    if (path === "bots/" + bot.id + "/agent-runtime-bindings")
      return route.fulfill({
        json: {
          editable: true,
          preferences: {
            chat: { default_binding_id: null, backup_binding_id: null, revision: 0 },
            task: { default_binding_id: null, backup_binding_id: null, revision: 0 },
          },
          projects: [],
          bindings: [],
        },
      });
    if (path === "conversations") {
      state.conversationReads++;
      return route.fulfill({ json: [conversation] });
    }
    if (path.endsWith("/messages"))
      return route.fulfill({
        json: [
          {
            id: "reading-note",
            sequence: 1,
            sender_type: "owner",
            sender_id: "owner",
            content: { text: "今天先整理第一章。" },
            created_at: "2026-11-29T00:00:00Z",
          },
        ],
      });
    if (path.endsWith("/agent-session")) return route.fulfill({ json: null });
    if (path.endsWith("/stream"))
      return route.fulfill({
        contentType: "text/event-stream",
        body: ": connected\n\n",
      });
    return route.fulfill({ json: [] });
  });
  return state;
}

async function edit(page: Page) {
  await page.getByRole("button", { name: "Bot 更多操作" }).click();
  await page.getByRole("button", { name: "编辑 Bot", exact: true }).click();
  const modal = page.getByRole("dialog", { name: "Bot 编辑", exact: true });
  await expect(
    modal.getByRole("textbox", { name: "开场", exact: true }),
  ).toBeVisible();
  return modal;
}

async function edgeWorkspace(page: Page) {
  await fixture(page);
  const state = {
    generation: 2,
    hold: false,
    reads: 0,
    commits: 0,
    loseCommit: false,
    writes: [] as Record<string, unknown>[],
  };
  const stages = new Map<
    string,
    {
      id: string;
      state: string;
      path: string;
      sha256: string;
      version?: number;
    }
  >();
  let finish = () => {};
  const ready = new Promise<void>((resolve) => {
    finish = resolve;
  });
  const base = "/api/v1/bots/reading-bot/workspace";
  await page.route("**/api/v1/bots/reading-bot/workspace**", async (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname.slice(base.length);
    if (!path)
      return route.fulfill({
        json: {
          directory: null,
          active_directory: "合成工作区",
          default_directory: "合成工作区",
          session_title: "",
          archive_after_run: false,
          reuse_session: true,
          busy: false,
          binding: {
            id: "workspace",
            generation: state.generation,
            migration_state: "current",
            status: "ready",
            used_bytes: 10,
            quota_bytes: 100000,
            absolute_path: "合成工作区",
            last_verified_at: null,
          },
          pending_migration_id: null,
        },
      });
    if (path === "/files" && route.request().method() === "GET")
      return route.fulfill({
        json: [
          {
            name: "notes.txt",
            directory: false,
            mime: "text/plain",
            bytes: 20,
          },
        ],
      });
    if (path === "/files/content") {
      state.reads++;
      if (state.hold) await ready;
      return route.fulfill({
        json: {
          name: url.searchParams.get("path")?.split("/").at(-1) ?? "notes.txt",
          text: "当前版本",
          sha256: "b".repeat(64),
          mime: "text/plain",
          bytes: 20,
        },
      });
    }
    if (path === "/files" && route.request().method() === "POST") {
      const body = route.request().postDataJSON();
      state.writes.push(body);
      const row = {
        id: "edge-stage-" + state.writes.length,
        state: "staged",
        path: body.path,
        sha256: "c".repeat(64),
      };
      stages.set(route.request().headers()["idempotency-key"], row);
      return route.fulfill({ json: row });
    }
    if (path.endsWith("/commit")) {
      const row = [...stages.values()].find((item) => path.includes(item.id))!;
      if (row.state !== "committed") {
        row.state = "committed";
        row.version = 1;
        state.commits++;
      }
      if (state.loseCommit) {
        state.loseCommit = false;
        return route.abort("connectionfailed");
      }
      return route.fulfill({ json: row });
    }
    if (path.startsWith("/file-operations/"))
      return route.fulfill({
        json: stages.get(path.split("/").at(-1)!) ?? null,
      });
    return route.fulfill({ json: [] });
  });
  await page.goto("/#/chat/reading-chat");
  return { state, finish };
}

async function edgeFiles(page: Page) {
  const modal = await edit(page);
  await modal.getByRole("button", { name: "能力", exact: true }).click();
  await modal.getByRole("button", { name: "运行与会话", exact: true }).click();
  await modal.getByRole("button", { name: "工作区", exact: true }).click();
  await modal.getByRole("button", { name: "文件", exact: true }).click();
  return modal;
}

async function failedWorkspaceOperation(page: Page) {
  await edgeWorkspace(page);
  const attempts: { body: Record<string, unknown>; key: string }[] = [];
  const stages = new Map<
    string,
    { id: string; state: string; path: string; sha256: string }
  >();
  let held: "stage" | "commit" | undefined;
  let finish = () => {};
  let delayed: Promise<void> | undefined;
  let commits = 0;
  await page.route(
    "**/api/v1/bots/reading-bot/workspace/files",
    async (route) => {
      if (route.request().method() !== "POST") return route.fallback();
      const body = route.request().postDataJSON();
      attempts.push({
        body,
        key: route.request().headers()["idempotency-key"],
      });
      if (attempts.length === 1)
        return route.fulfill({ status: 422, json: { detail: "合成首次拒绝" } });
      if (held === "stage") await delayed;
      const stage = {
        id: "local-stage-" + attempts.length,
        state: "staged",
        path: body.path,
        sha256: "c".repeat(64),
      };
      stages.set(stage.id, stage);
      return route.fulfill({ json: stage });
    },
  );
  await page.route(
    "**/api/v1/bots/reading-bot/workspace/files/*/commit",
    async (route) => {
      const id = new URL(route.request().url()).pathname.split("/").at(-2)!;
      commits++;
      if (held === "commit") await delayed;
      return route.fulfill({
        json: { ...stages.get(id)!, state: "committed", version: 1 },
      });
    },
  );
  await page.evaluate(() =>
    sessionStorage.setItem(
      "pao-workspace-draft:bots/reading-bot/workspace:organization:root:2:shared/inbox/notes.txt",
      JSON.stringify({
        editId: "local-edit",
        folder: "shared/inbox",
        name: "notes.txt",
        text: "原文件修改",
        generation: 2,
        selected: {
          name: "notes.txt",
          sha256: "b".repeat(64),
          text: "当前版本",
          mime: "text/plain",
          bytes: 20,
        },
      }),
    ),
  );
  const modal = await edgeFiles(page);
  await modal
    .getByRole("button", { name: /shared\/inbox\/notes.txt · 第 2 代/ })
    .click();
  await modal.getByRole("button", { name: "提交文件", exact: true }).click();
  await expect(
    modal.getByRole("button", { name: "结束失败操作并继续编辑", exact: true }),
  ).toBeEnabled();
  return {
    modal,
    attempts,
    commits: () => commits,
    hold: (kind: "stage" | "commit") => {
      held = kind;
      delayed = new Promise<void>((resolve) => {
        finish = resolve;
      });
    },
    finish: () => finish(),
  };
}

test("局部收尾：文件失败重试先进入 pending，阻止解除并保持连续保存", async ({
  page,
}) => {
  const state = await failedWorkspaceOperation(page);
  const key =
    "pao-workspace-draft:bots/reading-bot/workspace:organization:root:operation:2";
  const original = await page.evaluate(
    (key) => JSON.parse(sessionStorage.getItem(key)!),
    key,
  );
  expect(original.state).toBe("failed");
  state.hold("stage");
  await page.evaluate(() => {
    const buttons = [...document.querySelectorAll("button")];
    const retry = buttons.find(
      (button) => button.textContent === "核验／重试原操作",
    )!;
    const release = buttons.find(
      (button) => button.textContent === "结束失败操作并继续编辑",
    )!;
    retry.click();
    release.click();
  });
  await expect.poll(() => state.attempts.length).toBe(2);
  expect(
    await page.evaluate((key) => JSON.parse(sessionStorage.getItem(key)!), key),
  ).toEqual({ ...original, state: "pending" });
  await expect(
    state.modal.getByRole("button", {
      name: "结束失败操作并继续编辑",
      exact: true,
    }),
  ).toHaveCount(0);
  await expect(
    state.modal.getByRole("button", { name: "核验／重试原操作", exact: true }),
  ).toBeDisabled();
  expect(state.attempts[1]).toEqual(state.attempts[0]);
  mkdirSync(stabilityScreenshots, { recursive: true });
  await state.modal
    .getByRole("button", { name: "核验／重试原操作", exact: true })
    .scrollIntoViewIfNeeded();
  await page.screenshot({
    path: stabilityScreenshots + "local-operation-pending.png",
  });
  state.finish();
  await expect
    .poll(() =>
      page.evaluate(
        (key) => JSON.parse(sessionStorage.getItem(key)!).state,
        key,
      ),
    )
    .toBe("complete");
  expect(state.commits()).toBe(1);
  await expect(
    state.modal.getByRole("button", { name: "新建文本", exact: true }),
  ).toBeEnabled();
  await state.modal
    .getByRole("button", { name: "新建文本", exact: true })
    .click();
  await state.modal.getByLabel("文件名", { exact: true }).fill("next.txt");
  await state.modal
    .getByLabel("文件正文", { exact: true })
    .fill("下一次独立保存");
  await state.modal
    .getByRole("button", { name: "提交文件", exact: true })
    .click();
  await expect.poll(state.commits).toBe(2);
  await expect
    .poll(() =>
      page.evaluate(
        (key) => JSON.parse(sessionStorage.getItem(key)!).state,
        key,
      ),
    )
    .toBe("complete");
  expect(state.attempts).toHaveLength(3);
  expect(state.attempts[2].key).not.toBe(original.id);
  expect(state.attempts[2].body.path).toBe("shared/inbox/next.txt");
});

test("局部收尾：迟到文件回执不能覆盖另一项操作", async ({ page }) => {
  const state = await failedWorkspaceOperation(page);
  const key =
    "pao-workspace-draft:bots/reading-bot/workspace:organization:root:operation:2";
  state.hold("commit");
  await state.modal
    .getByRole("button", { name: "核验／重试原操作", exact: true })
    .click();
  await expect.poll(state.commits).toBe(1);
  const replacement = await page.evaluate(async (key) => {
    const source = "/src/draft-storage.ts";
    const { saveLocal } = await import(source);
    const next = {
      ...JSON.parse(sessionStorage.getItem(key)!),
      id: "other-operation",
      state: "pending",
      stage: undefined,
      body: { path: "shared/inbox/other.txt", text: "另一项操作" },
    };
    saveLocal(key, next);
    return JSON.parse(sessionStorage.getItem(key)!);
  }, key);
  state.finish();
  await expect(
    state.modal.getByRole("alert").filter({ hasText: "原操作记录已变化" }),
  ).toBeVisible();
  expect(
    await page.evaluate((key) => JSON.parse(sessionStorage.getItem(key)!), key),
  ).toEqual(replacement);
  expect(state.attempts).toHaveLength(2);
  expect(state.commits()).toBe(1);
});

for (const exit of ["概览", "关闭", "存储失败", "采用新代次"])
  test(`收尾：旧代次草稿重新读取期间${exit}仍保留完整草稿`, async ({
    page,
  }) => {
    const { state, finish } = await edgeWorkspace(page);
    const prefix =
      "pao-workspace-draft:bots/reading-bot/workspace:organization:root:";
    const key = prefix + "1:shared/inbox/notes.txt";
    const draft = {
      editId: "original-edit",
      folder: "shared/inbox",
      name: "notes.txt",
      text: "完整保留的修改",
      selected: {
        name: "notes.txt",
        sha256: "a".repeat(64),
        text: "来源版本",
        bytes: 20,
        mime: "text/plain",
        directory: false,
      },
      generation: 1,
    };
    await page.evaluate(
      ({ key, draft }) => sessionStorage.setItem(key, JSON.stringify(draft)),
      { key, draft },
    );
    let modal = await edgeFiles(page);
    await modal
      .getByRole("button", { name: /shared\/inbox\/notes.txt · 第 1 代/ })
      .click();
    await expect(modal.getByRole("alert")).toContainText("服务端版本已变化");
    state.hold = true;
    const reads = state.reads;
    await modal
      .getByRole("button", { name: "重新读取当前版本并保留修改", exact: true })
      .click();
    await expect.poll(() => state.reads).toBe(reads + 1);
    if (exit === "存储失败") {
      await page.evaluate((newKey) => {
        const original = Storage.prototype.setItem;
        Storage.prototype.setItem = function (key, value) {
          if (key === newKey)
            throw new DOMException(
              "injected quota failure",
              "QuotaExceededError",
            );
          original.call(this, key, value);
        };
      }, prefix + "2:shared/inbox/notes.txt");
    } else if (exit === "关闭") {
      page.once("dialog", (dialog) => dialog.accept());
      await modal
        .getByRole("button", { name: "关闭 Bot 编辑", exact: true })
        .click();
    } else if (exit === "概览")
      await modal.getByRole("button", { name: "概览", exact: true }).click();
    const response = page.waitForResponse((res) =>
      res.url().includes("/files/content"),
    );
    finish();
    await response;
    state.hold = false;
    if (exit === "采用新代次") {
      await expect
        .poll(() => page.evaluate((key) => sessionStorage.getItem(key), key))
        .toBeNull();
      expect(
        await page.evaluate(
          (key) => JSON.parse(sessionStorage.getItem(key)!),
          prefix + "2:shared/inbox/notes.txt",
        ),
      ).toMatchObject({
        ...draft,
        generation: 2,
        selected: {
          name: draft.selected.name,
          sha256: "b".repeat(64),
          text: "当前版本",
        },
      });
      await expect(modal.getByLabel("文件正文")).toHaveValue(draft.text);
      return;
    }
    if (exit === "存储失败")
      await expect(
        modal.getByRole("alert").filter({ hasText: "原草稿仍保留" }),
      ).toBeVisible();
    else if (exit === "关闭") modal = await edgeFiles(page);
    else await modal.getByRole("button", { name: "文件", exact: true }).click();
    await expect
      .poll(() =>
        page.evaluate((key) => JSON.parse(sessionStorage.getItem(key)!), key),
      )
      .toMatchObject(draft);
    await modal
      .getByRole("button", { name: /shared\/inbox\/notes.txt · 第 1 代/ })
      .click();
    await expect(modal.getByLabel("文件正文")).toHaveValue(draft.text);
  });

test("收尾：commit 回执丢失后换代可只读核验并继续保存", async ({ page }) => {
  const { state } = await edgeWorkspace(page);
  const prefix =
    "pao-workspace-draft:bots/reading-bot/workspace:organization:root:";
  const draft = {
    editId: "before-migration",
    folder: "shared/inbox",
    name: "notes.txt",
    text: "旧代次已提交内容",
    generation: 2,
    selected: {
      name: "notes.txt",
      text: "当前版本",
      sha256: "b".repeat(64),
      bytes: 20,
      mime: "text/plain",
      directory: false,
    },
  };
  await page.evaluate(
    ({ prefix, draft }) =>
      sessionStorage.setItem(
        prefix + "2:shared/inbox/notes.txt",
        JSON.stringify(draft),
      ),
    { prefix, draft },
  );
  let modal = await edgeFiles(page);
  await modal
    .getByRole("button", { name: /shared\/inbox\/notes.txt · 第 2 代/ })
    .click();
  state.loseCommit = true;
  await modal.getByRole("button", { name: "提交文件", exact: true }).click();
  await expect(modal.getByRole("alert")).toContainText("结果尚未确认");
  expect(state.commits).toBe(1);
  state.generation = 3;
  await page.evaluate(
    ({ prefix }) => {
      // Exercise the pre-review operation key as well as the new per-generation records.
      sessionStorage.setItem(
        prefix + "operation",
        sessionStorage.getItem(prefix + "operation:2")!,
      );
      sessionStorage.removeItem(prefix + "operation:2");
      sessionStorage.setItem(
        prefix + "3:shared/inbox/next.txt",
        JSON.stringify({
          editId: "next-edit",
          folder: "shared/inbox",
          name: "next.txt",
          text: "新代次继续工作",
          generation: 3,
        }),
      );
    },
    { prefix },
  );
  await page.reload();
  modal = await edgeFiles(page);
  await modal
    .getByRole("button", { name: /shared\/inbox\/next.txt · 第 3 代/ })
    .click();
  await expect(
    modal.getByRole("button", { name: "提交文件", exact: true }),
  ).toBeEnabled();
  await modal
    .getByRole("button", { name: "只读核验历史操作", exact: true })
    .click();
  await expect(modal.getByText(/第 2 代.*已确认版本 1/)).toBeVisible();
  expect(state.commits).toBe(1);
  expect(state.writes).toHaveLength(1);
  mkdirSync(stabilityScreenshots, { recursive: true });
  await modal
    .getByRole("button", { name: "提交文件", exact: true })
    .scrollIntoViewIfNeeded();
  await page.screenshot({
    path: stabilityScreenshots + "edge-history-receipt.png",
  });
  await modal.getByRole("button", { name: "提交文件", exact: true }).click();
  await expect.poll(() => state.commits).toBe(2);
  await expect(
    modal.getByRole("status").filter({ hasText: /已提交(?:至收件箱)?（当前位置版本/ }),
  ).toBeVisible();
  expect(state.commits).toBe(2);
  expect(state.writes.map((item) => item.generation)).toEqual([2, 3]);
  expect(state.writes.map((item) => item.path)).toEqual([
    "shared/inbox/notes.txt",
    "shared/inbox/next.txt",
  ]);
});

test("收尾：新建零回复 Thread 的根消息按 sequence 刷新", async ({ page }) => {
  await page.addInitScript(() => {
    class TestStream extends EventTarget {
      onopen: (() => void) | null = null;
      onerror: (() => void) | null = null;
      created = () =>
        this.dispatchEvent(
          new MessageEvent("thread.created", {
            data: JSON.stringify({
              payload: {
                thread_id: "empty-branch",
                root_message_id: "reading-note",
                sequence: 1,
              },
            }),
          }),
        );
      constructor() {
        super();
        window.addEventListener("edge-thread-created", this.created);
        queueMicrotask(() => this.onopen?.());
      }
      close() {
        window.removeEventListener("edge-thread-created", this.created);
      }
    }
    Object.defineProperty(window, "EventSource", { value: TestStream });
  });
  await fixture(page);
  let created = false;
  let exactReads = 0;
  const root = () => ({
    id: "reading-note",
    sequence: 1,
    sender_type: "owner",
    sender_id: "owner",
    content: { text: "第一次建立空讨论" },
    created_at: "2026-11-29T00:00:00Z",
    ...(created
      ? {
          root_thread_id: "empty-branch",
          thread_summary: {
            id: "empty-branch",
            reply_count: 0,
            last_activity_at: "2026-11-29T00:00:00Z",
          },
        }
      : {}),
  });
  await page.route(
    "**/api/v1/conversations/reading-chat/messages?*",
    (route) => {
      const params = new URL(route.request().url()).searchParams;
      if (params.get("limit") === "1") exactReads++;
      return route.fulfill({
        json: Number(params.get("after")) < 1 ? [root()] : [],
      });
    },
  );
  await page.route("**/api/v1/messages/reading-note/threads", async (route) => {
    created = true;
    await route.fulfill({ json: { id: "empty-branch" } });
    await page.evaluate(() =>
      window.dispatchEvent(new Event("edge-thread-created")),
    );
  });
  await page.route("**/api/v1/threads/empty-branch?*", (route) =>
    route.fulfill({
      json: {
        id: "empty-branch",
        conversation_id: "reading-chat",
        root_message_id: "reading-note",
        root: root(),
        profile_version_id: "reading-v1",
        messages: [],
        summary: {
          id: "empty-branch",
          reply_count: 0,
          last_activity_at: "2026-11-29T00:00:00Z",
        },
        runtime_state: "available",
        agent_sessions: [],
      },
    }),
  );
  await page.goto("/#/chat/reading-chat");
  const message = page.locator("#message-reading-note");
  await expect(message).not.toContainText("开始讨论");
  await message.getByRole("button", { name: "消息操作", exact: true }).click();
  await page
    .getByRole("button", { name: "在 Thread 中讨论", exact: true })
    .click();
  await expect(
    page.getByRole("textbox", { name: "Thread 消息", exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "关闭 Thread", exact: true }).click();
  await expect(
    message.getByRole("button", { name: /^开始讨论/ }),
  ).toBeVisible();
  expect(exactReads).toBeGreaterThan(0);
  expect(await page.locator("#message-reading-note").count()).toBe(1);
  mkdirSync(stabilityScreenshots, { recursive: true });
  await page.screenshot({
    path: stabilityScreenshots + "edge-empty-thread.png",
  });
  await message.getByRole("button", { name: /^开始讨论/ }).click();
  await expect(
    page.getByRole("textbox", { name: "Thread 消息", exact: true }),
  ).toBeVisible();
});

test("成员优先、最近会话默认折叠，搜索和加号菜单可用", async ({ page }) => {
  await fixture(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/#/chat/" + conversation.id);
  const recent = page.locator(".chat-recent");
  const session = recent.getByRole("link", { name: /本周读书笔记/ });
  await expect(page.locator(".phase-chat-page .page-title")).toHaveCount(0);
  await expect(session).not.toBeVisible();
  const members = page.locator(".chat-members");
  const memberLink = members.getByRole("link", { name: /读书助手/ });
  const memberToggle = members.locator("summary");
  await expect(memberLink).toBeVisible();
  const memberBounds = await members.boundingBox();
  const recentBounds = await recent.boundingBox();
  expect(recentBounds!.y).toBeGreaterThanOrEqual(
    memberBounds!.y + memberBounds!.height,
  );
  await memberToggle.click();
  await expect(memberLink).not.toBeVisible();
  await page.screenshot({
    path: screenshots + "members-collapsed-desktop.png",
  });
  await memberToggle.press("Enter");
  await expect(memberLink).toBeVisible();
  await memberToggle.press("Space");
  await expect(memberLink).not.toBeVisible();
  const search = page.getByRole("textbox", { name: "搜索 Bot 或会话" });
  await search.fill("读书助手");
  await expect(memberLink).toBeVisible();
  await search.fill("");
  await recent.locator("summary").click();
  await expect(session).toBeVisible();
  await recent.locator("summary").click();
  await search.fill("本周");
  await expect(session).toBeVisible();
  await search.fill("");
  await expect(session).not.toBeVisible();
  const create = page.getByRole("button", {
    name: "新建 Bot 或会话",
    exact: true,
  });
  await create.click();
  await expect(
    page.getByRole("link", { name: "新建 Bot", exact: true }),
  ).toHaveAttribute("href", "#/bots/new/studio?return=chat");
  await page.screenshot({ path: screenshots + "create-menu.png" });
  await create.press("Tab");
  await expect(
    page.getByRole("link", { name: "新建 Bot", exact: true }),
  ).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(create).toBeFocused();
  await expect(create).toHaveAttribute("aria-expanded", "false");
  await create.click();
  await search.click();
  await expect(create).toHaveAttribute("aria-expanded", "false");
  await create.click();
  await page.getByRole("button", { name: "新建会话", exact: true }).click();
  await expect(page.getByLabel("会话名称")).toBeVisible();
  await page.getByRole("button", { name: "返回", exact: true }).click();
  await expect(page.getByRole("log", { name: "会话消息" })).toContainText(
    "今天先整理第一章。",
  );
  await page.screenshot({ path: screenshots + "chat-desktop.png" });
  await page.getByRole("button", { name: "关闭上下文", exact: true }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("link", { name: "返回会话列表" }).click();
  await memberToggle.click();
  await expect(memberLink).not.toBeVisible();
  await expect(session).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.screenshot({
    path: screenshots + "members-collapsed-mobile.png",
    fullPage: true,
  });
  await memberToggle.click();
  await expect(memberLink).toBeVisible();
});

test("Bot 弹窗保留聊天，取消未保存关闭，发布后关闭才刷新", async ({ page }) => {
  const state = await fixture(page);
  await page.goto("/#/chat/" + conversation.id);
  const input = page.getByRole("textbox", { name: "消息", exact: true });
  await input.fill("这段输入在编辑后继续。");
  const reads = { bots: state.registryReads, chats: state.conversationReads };
  const modal = await edit(page);
  expect(await modal.evaluate((node) => node.matches(":modal"))).toBeTruthy();
  await expect(page).toHaveURL(/#\/chat\/reading-chat$/);
  expect((await modal.boundingBox())!.width).toBeGreaterThan(1200);
  await modal.getByRole("button", { name: "关闭 Bot 编辑" }).focus();
  await page.keyboard.press("Tab");
  expect(
    await modal.evaluate((node) => node.contains(document.activeElement)),
  ).toBeTruthy();
  const lead = modal.getByRole("textbox", { name: "开场", exact: true });
  await lead.fill("按章节整理读书笔记，列出要点。");
  page.once("dialog", (dialog) => dialog.dismiss());
  await modal.getByRole("button", { name: "关闭 Bot 编辑" }).click();
  await expect(modal).toBeVisible();
  await expect(lead).toHaveValue("按章节整理读书笔记，列出要点。");
  await modal.getByRole("button", { name: "发布", exact: true }).click();
  await page.getByLabel("变更理由").fill("更新笔记整理方式");
  await page.getByRole("button", { name: "确认发布" }).click();
  await expect(modal.locator(".studio-feedback")).toHaveText("已发布 v2");
  await expect(modal).toBeVisible();
  expect(state.registryReads).toBe(reads.bots);
  expect(state.conversationReads).toBe(reads.chats);
  await page.screenshot({ path: screenshots + "bot-editor-desktop.png" });
  await modal.getByRole("button", { name: "关闭 Bot 编辑" }).click();
  await expect(modal).not.toBeVisible();
  await expect.poll(() => state.registryReads).toBe(reads.bots + 1);
  await expect.poll(() => state.conversationReads).toBe(reads.chats + 1);
  await expect(input).toHaveValue("这段输入在编辑后继续。");
  await expect(page.getByRole("log", { name: "会话消息" })).toContainText(
    "今天先整理第一章。",
  );
  await expect(
    page.getByRole("button", { name: "Bot 更多操作" }),
  ).toBeFocused();
  await expect(page).toHaveURL(/#\/chat\/reading-chat$/);
});

test("窄屏编辑和查看均留在原页，发布失败保留草稿，Escape 可返回", async ({
  page,
}) => {
  const state = await fixture(page);
  state.failPublish = true;
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/#/chat/" + conversation.id);
  await expect(
    page.getByRole("textbox", { name: "消息", exact: true }),
  ).toBeEditable();
  await page.screenshot({
    path: screenshots + "chat-mobile.png",
    fullPage: true,
  });
  const modal = await edit(page);
  await modal
    .getByRole("textbox", { name: "开场", exact: true })
    .fill("保留发布失败的草稿。");
  await modal.getByRole("button", { name: "发布", exact: true }).click();
  await page.getByLabel("变更理由").fill("测试失败保留");
  await page.getByRole("button", { name: "确认发布" }).click();
  await expect(
    page
      .getByRole("dialog", { name: "发布 Bot Profile", exact: true })
      .getByRole("alert"),
  ).toHaveText("发布暂不可用");
  await page.keyboard.press("Escape");
  await expect(modal).toBeVisible();
  await expect(
    modal.getByRole("textbox", { name: "开场", exact: true }),
  ).toHaveValue("保留发布失败的草稿。");
  expect(
    await modal.evaluate((node) => node.scrollWidth <= node.clientWidth),
  ).toBeTruthy();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.screenshot({ path: screenshots + "bot-editor-mobile.png" });
  const reads = state.registryReads;
  await page.keyboard.press("Escape");
  await expect(modal).not.toBeVisible();
  expect(state.registryReads).toBe(reads);
  await page.goto("/#/organization/" + bot.id);
  await page.getByRole("button", { name: "编辑 Bot", exact: true }).click();
  await expect(modal).toBeVisible();
  await expect(page).toHaveURL(/#\/organization\/reading-bot$/);
  await expect(
    modal.getByRole("textbox", { name: "开场", exact: true }),
  ).toHaveValue("保留发布失败的草稿。");
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "版本历史", exact: true }).click();
  await expect(
    modal.getByRole("heading", { name: "版本历史", exact: true }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
});

test("真实本地 API：从加号新建 Bot，聊天中弹窗发布并保留输入", async ({
  page,
  request,
}) => {
  test.skip(
    process.env.PAO_E2E_LOCAL !== "1" && process.env.PAO_STABILITY_LOCAL !== "1",
    "使用隔离 PostgreSQL 和本地 API 验收",
  );
  test.setTimeout(60000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/#/chat");
  await page
    .getByRole("button", { name: "新建 Bot 或会话", exact: true })
    .click();
  await page.getByRole("link", { name: "新建 Bot", exact: true }).click();
  const name = "聊天布局验收 Bot";
  const slug = "chat-layout-" + Date.now().toString(36);
  await page.getByLabel("显示名称").fill(name);
  await page.getByLabel("开场与职责").fill("整理本地验收笔记。");
  await page.getByText("高级选项", { exact: true }).click();
  await page.getByLabel("稳定标识").fill(slug);
  await page.getByRole("button", { name: "保存草稿", exact: true }).click();
  await page.getByRole("button", { name: "发布角色", exact: true }).click();
  await page.getByLabel("变更理由").fill("建立界面验收成员");
  await page.getByRole("button", { name: "确认发布" }).click();
  await expect(page.getByText("已发布 v1", { exact: true })).toBeVisible();
  const registered = (await (await request.get("/api/v1/bots")).json() as LocalBot[])
    .find((item) => item.slug === slug)!;
  expect(registered.default_conversation_id).toBeTruthy();
  await page.goto("/#/chat/" + registered.default_conversation_id);
  const url = page.url();
  const input = page.getByRole("textbox", { name: "消息", exact: true });
  await input.fill("编辑完成后继续这段草稿。");
  const modal = await edit(page);
  await modal
    .getByRole("textbox", { name: "开场", exact: true })
    .fill("整理本地验收笔记，逐条记录结论。");
  await modal.getByRole("button", { name: "发布", exact: true }).click();
  await page.getByLabel("变更理由").fill("验证弹窗发布及关闭刷新");
  await page.getByRole("button", { name: "确认发布" }).click();
  await expect(modal.locator(".studio-feedback")).toHaveText("已发布 v2");
  await expect(page).toHaveURL(url);
  await page.screenshot({ path: screenshots + "live-bot-editor.png" });
  const refreshed = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return (
      response.ok() &&
      response.request().method() === "GET" &&
      url.pathname === "/api/v1/bots" &&
      url.searchParams.get("include_archived") === "true"
    );
  });
  await modal.getByRole("button", { name: "关闭 Bot 编辑" }).click();
  await refreshed;
  await expect(modal).not.toBeVisible();
  await expect(input).toHaveValue("编辑完成后继续这段草稿。");
  await expect(page).toHaveURL(url);
  const registry = (await (
    await request.get("/api/v1/bots")
  ).json()) as LocalBot[];
  const record = registry.find((item) => item.slug === slug)!;
  expect(record.display_name).toBe(name);
  const published = (await (
    await request.get("/api/v1/bots/" + record.id + "/profile")
  ).json()) as Version;
  expect(published.version_number).toBe(2);
  const chats = (await (
    await request.get("/api/v1/conversations")
  ).json()) as Conv[];
  const pinned = chats.find((chat) => chat.id === url.split("/").pop())!;
  expect(pinned.bot_id).toBe(record.id);
  expect(pinned.profile_version_id).not.toBe(published.id);
  const original = await request.get(
    "/api/v1/bots/" +
      record.id +
      "/profile?version_id=" +
      pinned.profile_version_id,
  );
  expect((await original.json()).version_number).toBe(1);
  await page.screenshot({ path: screenshots + "live-chat.png" });
});

test("稳定性：文件草稿跨标签及关闭恢复，丢失 commit 回执沿原 stage 核验", async ({
  page,
}) => {
  await fixture(page);
  let text = "服务端第一版",
    sha = "a".repeat(64),
    versions = 0;
  const stages: { body: unknown; key: string }[] = [];
  const commits: string[] = [];
  let holdPreview = false,
    releasePreview = () => {};
  const previewReady = new Promise<void>((resolve) => {
    releasePreview = resolve;
  });
  const workspacePath = "/api/v1/bots/reading-bot/workspace";
  await page.route("**/api/v1/bots/reading-bot/workspace**", async (route) => {
    const req = route.request(),
      url = new URL(req.url());
    const path = url.pathname.slice(workspacePath.length);
    if (!path)
      return route.fulfill({
        json: {
          directory: null,
          active_directory: "验收工作区",
          default_directory: "验收工作区",
          session_title: "",
          archive_after_run: false,
          reuse_session: true,
          busy: false,
          binding: {
            id: "workspace",
            generation: 2,
            migration_state: "current",
            status: "ready",
            used_bytes: 10,
            quota_bytes: 100000,
            absolute_path: "验收工作区",
            last_verified_at: null,
          },
          pending_migration_id: null,
        },
      });
    if (path === "/files" && req.method() === "GET")
      return route.fulfill({
        json:
          url.searchParams.get("path") === ""
            ? [{ name: "shared", directory: true }]
            : url.searchParams.get("path") === "shared"
              ? [{ name: "inbox", directory: true }]
              : [
                  {
                    name: "notes.txt",
                    directory: false,
                    mime: "text/plain",
                    bytes: 20,
                  },
                ],
      });
    if (path === "/files/content") {
      if (holdPreview) await previewReady;
      return route.fulfill({
        json: {
          name: "notes.txt",
          text,
          sha256: sha,
          mime: "text/plain",
          bytes: 20,
        },
      });
    }
    if (path === "/files" && req.method() === "POST") {
      stages.push({
        body: req.postDataJSON(),
        key: req.headers()["idempotency-key"],
      });
      if (stages.length === 1) return route.abort("connectionfailed");
      return route.fulfill({
        json: { id: "same-stage", state: "staged", sha256: "b".repeat(64) },
      });
    }
    if (path.endsWith("/commit")) {
      commits.push(req.headers()["idempotency-key"]);
      if (!versions) {
        versions++;
        text = (stages[0].body as { text: string }).text;
        sha = "b".repeat(64);
        return route.abort("connectionfailed");
      }
      return route.fulfill({
        json: {
          id: "same-stage",
          state: "committed",
          sha256: sha,
          path: "shared/inbox/notes.txt",
          version: versions,
        },
      });
    }
    return route.fulfill({ json: [] });
  });
  await page.goto("/#/chat/reading-chat");
  let modal = await edit(page);
  const files = async () => {
    await modal.getByRole("button", { name: "能力", exact: true }).click();
    await modal.getByRole("button", { name: "运行与会话", exact: true }).click();
  await modal.getByRole("button", { name: "工作区", exact: true }).click();
    await modal.getByRole("button", { name: "文件", exact: true }).click();
  };
  await files();
  await modal.getByRole("button", { name: /^shared/ }).click();
  await modal.getByRole("button", { name: /^inbox/ }).click();
  await modal.getByRole("button", { name: /^notes.txt/ }).click();
  await modal.getByRole("button", { name: "编辑新版本" }).click();
  await modal.getByLabel("文件正文").fill("保留这份修改");
  await modal.getByRole("button", { name: "概览", exact: true }).click();
  await modal.getByRole("button", { name: "文件", exact: true }).click();
  await modal
    .getByRole("button", { name: /shared\/inbox\/notes.txt · 第 2 代/ })
    .click();
  await expect(modal.getByLabel("文件正文")).toHaveValue("保留这份修改");
  page.once("dialog", (dialog) => dialog.accept());
  await modal.getByRole("button", { name: "关闭 Bot 编辑" }).click();
  sha = "c".repeat(64);
  text = "服务端已更新的版本";
  modal = await edit(page);
  await files();
  await modal
    .getByRole("button", { name: /shared\/inbox\/notes.txt · 第 2 代/ })
    .click();
  await expect(modal.getByRole("alert")).toContainText("服务端版本已变化");
  await expect(
    modal.getByRole("button", { name: "提交文件", exact: true }),
  ).toBeDisabled();
  await modal
    .getByRole("button", { name: "重新读取当前版本并保留修改", exact: true })
    .click();
  await expect(modal.getByLabel("文件正文")).toHaveValue("保留这份修改");
  await modal.getByRole("button", { name: "提交文件", exact: true }).click();
  await expect(modal.getByRole("alert")).toContainText("结果尚未确认");
  await modal
    .getByRole("button", { name: "核验／重试原操作", exact: true })
    .click();
  await expect.poll(() => commits.length).toBe(1);
  await expect(
    modal.getByRole("button", { name: "核验／重试原操作", exact: true }),
  ).toBeEnabled();
  holdPreview = true;
  await modal
    .getByRole("button", { name: "核验／重试原操作", exact: true })
    .click();
  await expect.poll(() => commits.length).toBe(2);
  await modal.getByLabel("文件正文").fill("预览回执前继续编辑的下一份修改");
  await modal.getByLabel("文件正文").fill("保留这份修改");
  releasePreview();
  holdPreview = false;
  await expect(
    modal.getByRole("status").filter({ hasText: /已提交(?:至收件箱)?（当前位置版本/ }),
  ).toBeVisible();
  expect(stages).toHaveLength(2);
  expect(stages[1]).toEqual(stages[0]);
  expect(commits).toHaveLength(2);
  expect(commits[1]).toBe(commits[0]);
  expect(versions).toBe(1);
  await expect(modal.getByLabel("文件正文")).toHaveValue("保留这份修改");
  await modal.getByRole("button", { name: "丢弃草稿", exact: true }).click();
  await modal.getByRole("button", { name: /^notes.txt/ }).click();
  await expect(modal.locator("pre")).toHaveText("保留这份修改");
  await modal
    .getByRole("button", { name: "用于当前聊天", exact: true })
    .click();
  await modal
    .getByLabel("附件目标", { exact: true })
    .selectOption("reading-chat:main");
  await modal.getByRole("button", { name: "加入输入框", exact: true }).click();
  await modal
    .getByRole("button", { name: "关闭 Bot 编辑", exact: true })
    .click();
  await expect(
    page.getByLabel("待发送引用附件", { exact: true }),
  ).toContainText("Workspace · shared/inbox/notes.txt");
});

test("稳定性：Thread 独立重置、草稿和持久 Profile 分界", async ({ page }) => {
  await fixture(page);
  let reset = false;
  const root = {
    id: "reading-note",
    sequence: 1,
    sender_type: "owner",
    sender_id: "owner",
    content: { text: "独立讨论的根消息" },
    created_at: "2026-11-29T00:00:00Z",
  };
  const session = () => ({
    id: reset ? "new-branch-session" : "old-branch-session",
    bot_id: bot.id,
    runtime_session_ref: "native-branch",
    profile_version_id: "reading-v1",
    status: reset ? "ready" : "needs_reset",
    failure_summary: null,
  });
  await page.route("**/api/v1/threads/**", async (route) => {
    if (route.request().method() === "POST") {
      expect(route.request().postDataJSON()).toEqual({
        bot_id: bot.id,
        session_id: "old-branch-session",
      });
      reset = true;
      return route.fulfill({ json: session() });
    }
    if (route.request().url().includes("/stream"))
      return route.fulfill({
        contentType: "text/event-stream",
        body: ": ready\n\n",
      });
    return route.fulfill({
      json: {
        id: "branch",
        conversation_id: conversation.id,
        root_message_id: root.id,
        root,
        profile_version_id: "reading-v1",
        messages: [],
        summary: {
          id: "branch",
          reply_count: 0,
          last_activity_at: root.created_at,
        },
        runtime_state: reset ? "available" : "needs_reset",
        agent_session: session(),
        agent_sessions: [session()],
      },
    });
  });
  await page.route("**/api/v1/conversations/*/context-boundaries*", (route) =>
    route.fulfill({
      json: reset
        ? [
            {
              id: "boundary",
              start_sequence: 2,
              bot_id: bot.id,
              bot_name: bot.display_name,
              profile_version_id: "reading-v1",
              profile_version_number: 1,
              reason: "closed",
              created_at: root.created_at,
            },
          ]
        : [],
    }),
  );
  await page.goto("/#/chat/reading-chat?thread=branch");
  const box = page.getByRole("textbox", { name: "Thread 消息", exact: true });
  await box.fill("重置也保留的分支草稿");
  await page.getByRole("button", { name: "分支运行", exact: true }).click();
  const settings = page.getByRole("dialog", { name: "分支运行与上下文" });
  await settings.getByText("分支运行与上下文", { exact: true }).last().click();
  page.once("dialog", (dialog) => dialog.accept());
  await settings
    .getByRole("button", { name: "重置分支上下文", exact: true })
    .click();
  await expect(page.locator(".chat-thread .context-divider")).toContainText(
    "Profile v1",
  );
  await settings.getByRole("button", { name: "关闭分支运行" }).click();
  await expect(box).toHaveValue("重置也保留的分支草稿");
  await page.reload();
  await expect(page.locator(".chat-thread .context-divider")).toContainText(
    "从此处接续",
  );
  await expect(box).toHaveValue("重置也保留的分支草稿");
  await page.screenshot({
    path: stabilityScreenshots + "thread-context.png",
  });
});

test("稳定性：最近一页、向上加载锚点、原位长文与图片高度变化", async ({
  page,
}) => {
  test.setTimeout(30000);
  await fixture(page);
  const rows: import("../../src/core-client").Msg[] = Array.from(
    { length: 120 },
    (_, index) => ({
      id: "history-" + (index + 1),
      sequence: index + 1,
      sender_type: index === 119 ? "bot" : "owner",
      sender_id: index === 119 ? bot.id : "owner",
      content: {
        text: "历史消息 " + (index + 1),
        ...(index === 119 ? { generation_state: "generating" } : {}),
      },
      created_at: "2026-11-29T00:00:00Z",
    }),
  );
  rows[109].content_json = [
    { type: "text", text: "等待加载的图片" },
    { type: "image", attachment_id: "late-image", alt_text: "延迟图片" },
  ];
  let releaseImage = () => {};
  const imageReady = new Promise<void>((resolve) => {
    releaseImage = resolve;
  });
  let imageStarted = false;
  await page.route("**/api/v1/attachments/images/late-image", async (route) => {
    imageStarted = true;
    await imageReady;
    await route.fulfill({
      contentType: "image/svg+xml",
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480"><rect width="640" height="480" fill="#24567a"/></svg>',
    });
  });
  const reads: URL[] = [];
  await page.route(
    "**/api/v1/conversations/reading-chat/messages**",
    async (route) => {
      const url = new URL(route.request().url());
      const exact = /\/messages\/(history-\d+)$/.exec(url.pathname)?.[1];
      if (exact)
        return route.fulfill({ json: rows.find((row) => row.id === exact) });
      reads.push(url);
      const after = Number(url.searchParams.get("after") ?? 0),
        before = Number(url.searchParams.get("before") ?? Infinity),
        limit = Number(url.searchParams.get("limit") ?? 500);
      const eligible = rows.filter(
        (row) => row.sequence > after && row.sequence < before,
      );
      return route.fulfill({
        json:
          url.searchParams.has("latest") || url.searchParams.has("before")
            ? eligible.slice(-limit)
            : eligible.slice(0, limit),
      });
    },
  );
  await page.goto("/#/chat/reading-chat");
  const log = page.getByRole("log", { name: "会话消息", exact: true });
  await expect(log.locator(".message")).toHaveCount(50);
  expect(reads[0].searchParams.get("latest")).toBe("true");
  const distance = () =>
    log.evaluate((box) => box.scrollHeight - box.clientHeight - box.scrollTop);
  await expect.poll(distance).toBeLessThan(5);
  rows[119].content.text =
    "原位长回复\n\n" + "逐行核对当前资料，不重复派发。\n\n".repeat(75);
  await expect(log.locator("#message-history-120")).toContainText(
    "原位长回复",
    { timeout: 8000 },
  );
  await expect.poll(distance).toBeLessThan(5);
  await log.evaluate((box) => {
    const target = box.querySelector("#message-history-114")!;
    box.scrollTop +=
      target.getBoundingClientRect().top - box.getBoundingClientRect().top;
  });
  const anchorTop = () =>
    log
      .locator("#message-history-114")
      .evaluate((item) => item.getBoundingClientRect().top);
  const beforeImage = await anchorTop();
  await log
    .locator('img[alt="延迟图片"]')
    .evaluate((image: HTMLImageElement) => {
      image.loading = "eager";
    });
  await expect.poll(() => imageStarted).toBeTruthy();
  releaseImage();
  await expect
    .poll(async () => Math.abs((await anchorTop()) - beforeImage))
    .toBeLessThan(4);
  rows[119].content.text += "\n\n后续原位更新\n\n".repeat(30);
  rows[119].content.generation_state = "completed";
  await expect(
    page.getByRole("button", { name: "有新回复 · 回到底部", exact: true }),
  ).toBeVisible({ timeout: 8000 });
  await expect
    .poll(async () => Math.abs((await anchorTop()) - beforeImage))
    .toBeLessThan(4);
  await page
    .getByRole("button", { name: "有新回复 · 回到底部", exact: true })
    .click();
  await expect.poll(distance).toBeLessThan(5);
  await log.evaluate((box) => {
    box.scrollTop = 0;
  });
  await expect(log.locator("#message-history-70")).toHaveCount(1);
  // Explicit quote location retrieves old pages; initial entry never fetched all history.
  await page.evaluate(() => {
    location.hash = "/chat/reading-chat?message=history-5";
  });
  await expect(log.locator("#message-history-5")).toBeVisible();
  await expect(log.locator("#message-history-5")).toHaveClass(
    /message-highlight/,
  );
  expect(await log.locator(".message").count()).toBe(120);
  await page.reload();
  await expect(log.locator("#message-history-5")).toBeVisible();
  await expect(log.locator("#message-history-5")).toHaveClass(
    /message-highlight/,
  );
});

test("稳定性：A、B、A 活动排序与服务端最终摘要", async ({ page }) => {
  await fixture(page);
  await page.route("**/api/v1/bots/mention-picker*", (route) =>
    route.fulfill({ json: [{ ...bot, vision: false, model_available: true }] }),
  );
  const chats: Conv[] = [
    {
      ...conversation,
      title: "会话 A",
      last_activity_at: "2026-11-29T01:00:00Z",
    },
    {
      ...conversation,
      id: "chat-b",
      title: "会话 B",
      is_default: false,
      last_activity_at: "2026-11-29T02:00:00Z",
    },
  ];
  let tick = 3;
  const messages: Record<string, import("../../src/core-client").Msg[]> = {};
  await page.route("**/api/v1/conversations", (route) =>
    route.fulfill({ json: chats }),
  );
  await page.route("**/api/v1/conversations/*/messages?*", (route) =>
    route.fulfill({
      json:
        messages[new URL(route.request().url()).pathname.split("/")[4]] ?? [],
    }),
  );
  await page.route("**/api/v1/conversations/*/messages", (route) => {
    const id = new URL(route.request().url()).pathname.split("/")[4],
      chat = chats.find((item) => item.id === id)!;
    const body = route.request().postDataJSON();
    const message: import("../../src/core-client").Msg = {
      id: "send-" + tick,
      sequence: (messages[id]?.length ?? 0) + 1,
      sender_type: "owner",
      sender_id: "owner",
      content: { text: body.content_json[0].text },
      created_at: `2026-11-29T0${tick++}:00:00Z`,
    };
    messages[id] = [...(messages[id] ?? []), message];
    chat.latest_message = message.content.text;
    chat.last_activity_at = message.created_at;
    return route.fulfill({ status: 201, json: message });
  });
  await page.goto("/#/chat/reading-chat");
  await page.locator(".chat-recent summary").click();
  const recent = page.locator(".chat-recent");
  for (const [id, label] of [
    ["reading-chat", "A1"],
    ["chat-b", "B1"],
    ["reading-chat", "A2"],
  ]) {
    await page.evaluate((chat) => {
      location.hash = "/chat/" + chat;
    }, id);
    await page.getByRole("textbox", { name: "消息", exact: true }).fill(label);
    await page.getByRole("button", { name: "发送消息", exact: true }).click();
    await expect(recent.getByRole("link").first()).toContainText(label);
  }
  chats[0].latest_message = "Bot 完成后的真实摘要";
  chats[0].last_activity_at = "2026-11-29T10:00:00Z";
  await expect(recent.getByRole("link").first()).toContainText(
    "Bot 完成后的真实摘要",
    { timeout: 6000 },
  );
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});

test("窄屏会话列表可返回，横屏和键盘缩短视口时发送仍可达", async ({ page }) => {
  await page.setViewportSize({ width: 667, height: 375 });
  await fixture(page);
  await page.route("**/api/v1/bots/mention-picker?**", (route) =>
    route.fulfill({ json: [{ ...bot, model_available: true, vision: false }] }),
  );
  await page.goto("/#/chat/" + conversation.id);
  const message = page.getByRole("textbox", { name: "消息", exact: true });
  const send = page.getByRole("button", { name: "发送消息", exact: true });
  const inViewport = async () => {
    await expect(message).toBeInViewport({ ratio: 0.95 });
    await expect(send).toBeInViewport({ ratio: 0.95 });
  };
  await message.fill("切换会话列表以后仍可见的草稿");
  await inViewport();
  await expect(send).toBeEnabled();
  await page.screenshot({ path: stabilityScreenshots + "landscape-composer.png" });
  await page.getByRole("link", { name: "返回会话列表" }).click();
  await expect(page.getByRole("complementary", { name: "会话列表" })).toBeVisible();
  await expect(message).toBeHidden();
  await page.getByRole("link", { name: /本周读书笔记/ }).click();
  await expect(message).toHaveValue("切换会话列表以后仍可见的草稿");
  await page.setViewportSize({ width: 375, height: 812 });
  await inViewport();
  await message.focus();
  await page.setViewportSize({ width: 375, height: 420 });
  await inViewport();
  await expect(page.locator(".composer-routing")).toContainText("发给 读书助手 · 主会话 · 组织全局");
  await page.screenshot({ path: stabilityScreenshots + "short-portrait-composer.png" });
});
