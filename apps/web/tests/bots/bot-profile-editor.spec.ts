import { expect, test } from "@playwright/test";
import type { Version } from "../../src/bot-profile";
import type { Values } from "../../src/studio-fields";

const bot = {
  id: "profile-fixture",
  slug: "profile-fixture",
  display_name: "角色卡验收 Bot",
  lifecycle: "active",
};
const profilePath = `/bots/${bot.id}/profile`;
const original = {
  role_card: {
    identity: { slug: bot.slug, display_name: bot.display_name },
    active_card_id: "default",
    cards: [
      {
        id: "default",
        name: "发布核对",
        tags: ["验收"],
        lead: "负责检查发布记录。",
        sections: [
          {
            id: "responsibilities",
            title: "职责与非职责",
            text: "- 核对来源\n- 记录结论",
          },
        ],
      },
    ],
  },
  behavior_norms: {
    lead: "适用于项目复核。",
    sections: [
      { id: "quality_standards", title: "工作质量标准", text: "结论附出处" },
      { id: "work_methods", title: "工作方法指导", text: "列出现有资料" },
    ],
  },
  model: { model_profile_id: "dsh-default" },
  permissions: { project_allowlist: [] },
};

test("角色卡可以切换、生效并发布，自由分节与行为规范共用草稿", async ({
  page,
}) => {
  let draft = {
    profile: original,
    revision: 1,
    dirty: false,
    base_published_version_id: "profile-v1",
  };
  const versions: Version[] = [
    {
      id: "profile-v1",
      version_number: 1,
      status: "published",
      profile: original,
      change_reason: "原配置",
      created_at: "2026-11-29T00:00:00Z",
    },
  ];
  const saves: { expected_revision: number; profile: typeof original }[] = [];
  const polishRequests: unknown[] = [];
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname.slice(
      "/api/v1".length,
    );
    switch (path) {
      case `/bots/${bot.id}`:
        return route.fulfill({ json: bot });
      case `${profilePath}/draft`:
        if (route.request().method() === "PUT") {
          const body = route.request().postDataJSON();
          saves.push(body);
          draft = {
            ...draft,
            revision: draft.revision + 1,
            profile: body.profile,
            dirty: true,
          };
        }
        return route.fulfill({ json: draft });
      case `${profilePath}/versions`:
        return route.fulfill({ json: versions });
      case `/bots/${bot.id}/agent-runtime-bindings`:
        return route.fulfill({ json: { bindings: [{
          id: "polish-binding", enabled: true,
          version: {
            id: "polish-version", version_number: 1, display_name: "受控润色",
            native_configuration: {}, purposes: ["chat"], allow_organization: true, project_ids: [],
          },
        }] } });
      case `${profilePath}/polish`:
        polishRequests.push(route.request().postDataJSON());
        return route.fulfill({
          json: { id: "polish-result", status: "completed", result: "核对临时发布窗口，保留依据。" },
        });
      case `${profilePath}/publish`: {
        expect(route.request().postDataJSON().expected_revision).toBe(
          draft.revision,
        );
        const version = {
          ...versions[0],
          id: "profile-v2",
          version_number: 2,
          profile: draft.profile,
          change_reason: "更新角色卡与规范",
        };
        versions[0].status = "superseded";
        versions.unshift(version);
        draft = {
          ...draft,
          dirty: false,
          base_published_version_id: version.id,
        };
        return route.fulfill({ json: version });
      }
      default:
        return route.fulfill({ json: [] });
    }
  });

  const nav = page.getByRole("navigation", { name: "Bot 配置分区" });
  const editor = page.getByRole("region", { name: "角色卡", exact: true });
  const slug = editor.getByRole("textbox", { name: "稳定标识" });
  const norms = page.getByRole("region", { name: "行为规范", exact: true });
  const lead = editor.getByRole("textbox", { name: "开场", exact: true });
  const whole = page.getByRole("textbox", { name: "整段编辑" });
  const mode = page.getByRole("group", { name: "卡片编辑方式" });
  const save = page.getByRole("button", { name: "保存本分区", exact: true });
  await page.goto(`/#/bots/${bot.id}/studio?section=persona`);
  await expect(nav.getByRole("button")).toHaveText(["角色卡", "行为规范"]);
  await expect(lead).toHaveValue("负责检查发布记录。");
  await expect(slug).toHaveValue(bot.slug);
  await expect(slug).toBeDisabled();
  await slug.scrollIntoViewIfNeeded();
  const bounds = await slug.boundingBox();
  if (!bounds) throw new Error("稳定标识应可见");
  await page.mouse.dblclick(bounds.x + 24, bounds.y + bounds.height / 2);
  expect(await page.evaluate(() => window.getSelection()?.toString())).toBe("");
  await expect(slug).not.toBeFocused();
  await editor.getByRole("textbox", { name: "标签", exact: true }).focus();
  await page.keyboard.press("Tab");
  await expect(
    mode.getByRole("button", { name: "分节", exact: true }),
  ).toBeFocused();
  await expect(editor.getByRole("button", { name: /发布核对/ })).toContainText(
    "正在用",
  );
  await editor.getByRole("button", { name: "删除", exact: true }).click();
  await page.getByRole("dialog", { name: "删除草稿角色卡" }).getByRole("button", { name: "取消" }).click();
  await expect(lead).toHaveValue("负责检查发布记录。");

  await editor.getByRole("button", { name: "添加背景", exact: true }).click();
  const background = editor.getByRole("region", { name: "背景", exact: true });
  const backgroundText = background.getByRole("textbox", {
    name: "背景",
    exact: true,
  });
  await backgroundText.fill("核对临时发布窗口。");
  await background
    .getByRole("button", { name: "小节上移", exact: true })
    .click();
  const polish = background.getByRole("button", {
    name: "AI 润色",
    exact: true,
  });
  await page.getByRole("combobox", { name: "润色运行版本", exact: true }).selectOption("polish-version");
  await polish.click();
  await expect(
    background.getByText("核对临时发布窗口，保留依据。"),
  ).toBeVisible();
  await expect(backgroundText).toHaveValue("核对临时发布窗口。");
  await background
    .getByRole("button", { name: "保留原版", exact: true })
    .click();
  await polish.click();
  await background
    .getByRole("button", { name: "用润色版", exact: true })
    .click();
  await expect(backgroundText).toHaveValue("核对临时发布窗口，保留依据。");
  expect(saves).toHaveLength(1);
  expect(polishRequests).toHaveLength(2);
  expect(polishRequests[0]).toMatchObject({
    expected_revision: 2,
    binding_id: "polish-binding",
    binding_version_id: "polish-version",
    kind: "card",
    title: "背景",
    text: "核对临时发布窗口。",
  });

  const responsibilities = editor.getByRole("region", {
    name: "职责与非职责",
    exact: true,
  });
  await responsibilities.getByRole("button", { name: "删除小节", exact: true }).click();
  await page.getByRole("dialog", { name: "移除草稿小节" }).getByRole("button", { name: "取消" }).click();
  await expect(responsibilities).toBeVisible();
  await mode.getByRole("button", { name: "整段" }).click();
  const roleText = await whole.inputValue();
  expect(roleText.indexOf("【背景】")).toBeLessThan(
    roleText.indexOf("【职责与非职责】"),
  );
  await whole.fill(roleText + "\n\n【交接记录】\n按交接人记录状态。");
  await mode.getByRole("button", { name: "分节" }).click();
  await expect(
    editor.getByRole("textbox", { name: "交接记录", exact: true }),
  ).toHaveValue("按交接人记录状态。");
  await responsibilities.getByRole("button", { name: "删除小节", exact: true }).click();
  await page.getByRole("dialog", { name: "移除草稿小节" }).getByRole("button", { name: "确认移除小节" }).click();
  await expect(responsibilities).toHaveCount(0);
  await editor.getByRole("button", { name: "撤销移除", exact: true }).click();
  await expect(responsibilities).toBeVisible();
  await responsibilities.getByRole("button", { name: "删除小节", exact: true }).click();
  await page.getByRole("dialog", { name: "移除草稿小节" }).getByRole("button", { name: "确认移除小节" }).click();
  await expect(responsibilities).toHaveCount(0);
  await expect(
    editor.getByRole("button", { name: "添加职责与非职责", exact: true }),
  ).toBeVisible();
  await editor.getByRole("button", { name: "自己起名", exact: true }).click();
  const custom = editor.getByRole("region", {
    name: "未命名小节",
    exact: true,
  });
  await custom
    .getByRole("textbox", { name: "小节标题", exact: true })
    .fill("交付范围");
  await editor
    .getByRole("textbox", { name: "交付范围", exact: true })
    .fill("只核对当前批次。");

  await editor.getByRole("button", { name: "新增角色卡", exact: true }).click();
  await expect(slug).toHaveValue(bot.slug);
  await expect(slug).toBeDisabled();
  const cardName = editor.getByRole("textbox", { name: "名字", exact: true });
  await expect(cardName).toBeFocused();
  await cardName.fill("季度复盘");
  await lead.fill("汇总和核对季度交接事项。");
  await expect(editor.getByRole("button", { name: /发布核对/ })).toContainText(
    "正在用",
  );
  await editor.getByRole("button", { name: "设为当前", exact: true }).click();
  await expect(editor.getByRole("button", { name: /季度复盘/ })).toContainText(
    "正在用",
  );
  await editor.getByRole("button", { name: /发布核对/ }).click();
  await expect(lead).toHaveValue("负责检查发布记录。");
  await save.click();
  await expect(page.getByText("已保存本分区", { exact: true })).toBeVisible();
  const card = saves.at(-1)!.profile.role_card;
  expect(card.active_card_id).toBe(
    card.cards.find(({ name }) => name === "季度复盘")?.id,
  );
  expect(card.cards[0].sections.map(({ title }) => title)).toEqual([
    "背景",
    "交接记录",
    "交付范围",
  ]);
  expect(card.cards[0].sections[0].text).toBe("核对临时发布窗口，保留依据。");

  await nav.getByRole("button", { name: "行为规范", exact: true }).click();
  await expect(
    norms.getByRole("textbox", { name: "前言", exact: true }),
  ).toHaveValue("适用于项目复核。");
  const methods = norms.getByRole("region", {
    name: "工作方法指导",
    exact: true,
  });
  await methods.getByRole("button", { name: "删除小节", exact: true }).click();
  await page.getByRole("dialog", { name: "移除草稿小节" }).getByRole("button", { name: "确认移除小节" }).click();
  await expect(methods).toHaveCount(0);
  await mode.getByRole("button", { name: "整段" }).click();
  await whole.fill(
    (await whole.inputValue()) + "\n\n## 证据核对\n记录来源和时间窗口。",
  );
  await save.click();
  await expect(page.getByText("已保存本分区", { exact: true })).toBeVisible();
  expect(
    saves.at(-1)!.profile.behavior_norms.sections.map(({ title }) => title),
  ).toEqual(["工作质量标准", "证据核对"]);

  await page.reload();
  await expect(lead).toHaveValue("汇总和核对季度交接事项。");
  await page.setViewportSize({ width: 390, height: 844 });
  const summary = page.getByRole("button", { name: "收起摘要" });
  if (await summary.isVisible()) await summary.click();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    390,
  );
  await page.getByRole("button", { name: "发布", exact: true }).click();
  const publish = page.getByRole("dialog", { name: "发布 Bot Profile" });
  await publish.getByLabel("变更理由").fill("更新角色卡与规范");
  await publish.getByRole("button", { name: "确认发布" }).click();
  await expect(page.getByText("已发布 v2", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "权限与版本", exact: true }).click();
  await nav.getByRole("button", { name: "版本历史" }).click();
  await page
    .locator("article")
    .filter({ hasText: "原配置" })
    .getByRole("button", { name: "查看快照" })
    .click();
  await expect(lead).toHaveValue("负责检查发布记录。");
  await expect(lead).toBeDisabled();
  await expect(responsibilities).toBeVisible();
  await expect(editor.getByRole("button", { name: /季度复盘/ })).toHaveCount(0);
  await nav.getByRole("button", { name: "行为规范", exact: true }).click();
  await expect(
    methods.getByRole("textbox", { name: "工作方法指导", exact: true }),
  ).toHaveValue("列出现有资料");
});

test("新建 Bot 的向导提交可切换的角色卡草稿", async ({ page }) => {
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname.slice(
      "/api/v1".length,
    );
    switch (path) {
      case "/bots":
        return route.fulfill({
          json: route.request().method() === "POST" ? bot : [],
        });
      case `/bots/${bot.id}`:
        return route.fulfill({ json: { ...bot, lifecycle: "draft" } });
      case `${profilePath}/draft`:
        return route.fulfill({
          json: { profile: original, revision: 1, dirty: true },
        });
      default:
        return route.fulfill({ json: [] });
    }
  });
  await page.goto("/#/bots/new/studio");
  await page.getByLabel("显示名称").fill(bot.display_name);
  await page.getByText("高级选项", { exact: true }).click();
  await page.getByLabel("稳定标识").fill(bot.slug);
  await expect(page.getByLabel("简介", { exact: true })).toHaveCount(0);
  await page.getByLabel("开场与职责").fill("负责检查发布记录。");
  const request = page.waitForRequest(
    (req) => req.url().endsWith("/api/v1/bots") && req.method() === "POST",
  );
  await page.getByRole("button", { name: "保存草稿" }).click();
  expect((await request).postDataJSON()).toEqual({
    slug: bot.slug,
    change_reason: "创建 Bot 草稿",
    profile: {
      role_card: {
        identity: {
          display_name: bot.display_name,
        },
        active_card_id: "default",
        cards: [
          {
            id: "default",
            name: "默认角色卡",
            tags: [],
            lead: "负责检查发布记录。",
            sections: [],
          },
        ],
      },
    },
  });
  await expect(page.getByRole("region", { name: "配置进度", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "编辑角色", exact: true }).click();
  await expect(page.getByRole("region", { name: "角色卡", exact: true })).toBeVisible();
});

test("在页头编辑名字和头像，角色卡始终展示固定的 Bot 标识", async ({
  page,
}) => {
  const assetId = "avatar-" + "a".repeat(64);
  const png = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGOI7vkPAAMsAefO18POAAAAAElFTkSuQmCC",
    "base64",
  );
  let draft = {
    profile: original as Values,
    revision: 1,
    dirty: false,
    base_published_version_id: null as string | null,
  };
  const versions: Version[] = [];
  const saves: { expected_revision: number; profile: Values }[] = [];
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.slice("/api/v1".length);
    switch (path) {
      case `/bots/${bot.id}`:
        return route.fulfill({
          json: {
            ...bot,
            lifecycle: versions.length ? "active" : "draft",
            current_profile_version_id: draft.base_published_version_id,
          },
        });
      case `${profilePath}/draft`:
        if (request.method() === "PUT") {
          const body = request.postDataJSON();
          saves.push(body);
          draft = {
            ...draft,
            profile: body.profile,
            revision: draft.revision + 1,
            dirty: true,
          };
        }
        return route.fulfill({ json: draft });
      case `${profilePath}/avatar`:
        expect(request.method()).toBe("POST");
        expect(request.headers()["content-type"]).toMatch(
          /^multipart\/form-data;/,
        );
        expect(request.postDataBuffer()?.includes(png)).toBe(true);
        return route.fulfill({
          status: 201,
          json: { avatar_asset_id: assetId },
        });
      case `${profilePath}/avatar/${assetId}`:
        return route.fulfill({ contentType: "image/png", body: png });
      case `${profilePath}/versions`:
        return route.fulfill({ json: versions });
      case `${profilePath}/publish`: {
        expect(request.postDataJSON().expected_revision).toBe(draft.revision);
        const version = {
          id: "profile-v1",
          version_number: 1,
          status: "published",
          profile: draft.profile,
          change_reason: "确认身份资料",
          created_at: "2026-11-29T00:00:00Z",
        };
        versions.push(version);
        draft = {
          ...draft,
          base_published_version_id: version.id,
          dirty: false,
        };
        return route.fulfill({ json: version });
      }
      default:
        return route.fulfill({ json: [] });
    }
  });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/#/bots/${bot.id}/studio?section=role_card`);
  await expect(page.getByRole("button", { name: "编辑 Bot 资料" })).toHaveCount(
    0,
  );
  const name = page.getByRole("textbox", { name: "显示名称" });
  const rename = page.getByRole("button", { name: "修改名字" });
  await rename.click();
  await name.fill("   ");
  await name.press("Enter");
  await expect(page.getByText("名字不能为空", { exact: true })).toBeVisible();
  await name.press("Escape");
  await expect(
    page.getByRole("heading", { name: bot.display_name }),
  ).toBeVisible();
  await rename.click();
  await name.fill("更新后的 Bot 名称");
  await name.press("Enter");
  await expect(
    page.getByRole("heading", { name: "更新后的 Bot 名称" }),
  ).toBeVisible();

  const avatar = page.getByRole("button", { name: "更换头像" });
  await avatar.hover();
  await expect(avatar.locator(".studio-avatar-overlay")).toHaveCSS(
    "opacity",
    "1",
  );
  await page
    .locator("[data-profile-avatar-input]")
    .setInputFiles({ name: "avatar.png", mimeType: "image/png", buffer: png });
  await expect(avatar.locator("img")).toHaveAttribute(
    "src",
    `/api/v1${profilePath}/avatar/${assetId}`,
  );
  await expect(
    page.getByText("头像已应用到草稿", { exact: true }),
  ).toBeVisible();
  const slug = page.getByRole("textbox", { name: "稳定标识" });
  await expect(
    page.locator(".studio-role-meta .studio-field > label"),
  ).toHaveText(["名字", "标签", "稳定标识"]);
  await expect(slug).toHaveValue(bot.slug);
  await expect(slug).toBeDisabled();
  await page.getByRole("button", { name: "新增角色卡", exact: true }).click();
  await expect(
    page.getByRole("textbox", { name: "名字", exact: true }),
  ).toHaveValue("新角色卡");
  await expect(slug).toHaveValue(bot.slug);
  await expect(slug).toBeDisabled();
  await page.getByRole("button", { name: "删除", exact: true }).click();
  await page.getByRole("dialog", { name: "删除草稿角色卡" }).getByRole("button", { name: "确认删除角色卡" }).click();
  await page.getByRole("button", { name: "保存本分区" }).click();
  await expect(page.getByText("已保存本分区", { exact: true })).toBeVisible();
  expect(saves[0]).toMatchObject({
    expected_revision: 1,
    profile: {
      role_card: {
        ...original.role_card,
        identity: {
          slug: bot.slug,
          display_name: "更新后的 Bot 名称",
          avatar_asset_id: assetId,
        },
      },
    },
  });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    390,
  );

  await page.reload();
  await expect(
    page.getByRole("heading", { name: "更新后的 Bot 名称" }),
  ).toBeVisible();
  await expect(slug).toHaveValue(bot.slug);
  await expect(slug).toBeDisabled();
  await expect(avatar.locator("img")).toBeVisible();
  await page.getByRole("button", { name: "发布", exact: true }).click();
  await page.getByLabel("变更理由").fill("确认身份资料");
  await page.getByRole("button", { name: "确认发布" }).click();
  await expect(page.getByText("已发布 v1", { exact: true })).toBeVisible();
  await expect(slug).toHaveValue(bot.slug);
  await expect(slug).toBeDisabled();
  await expect(
    page.getByText("创建 Bot 时设置。", { exact: true }),
  ).toBeVisible();
});
