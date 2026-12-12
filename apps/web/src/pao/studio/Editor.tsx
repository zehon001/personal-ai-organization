import { SelectField } from "../SelectField";
import { useState, type ComponentProps } from "react";
import {
  BadgeCheck,
  BookOpenText,
  Boxes,
  ChevronRight,
  FilePenLine,
  FolderOpen,
  IdCard,
  Pencil,
  Power,
  Rocket,
  Save,
  ShieldCheck,
  SlidersHorizontal,
} from "lucide-react";
import { api, type Bot, type Profile } from "../api";
import type { StudioProps } from "./index";
import { AvatarField, GroupField } from "./Identity";
import { Profiles } from "./Profiles";
import { BindingPanel } from "./Bindings";
import { Workspace } from "./Workspace";
import { type Kind, activeCard, differs, serialize, invalidTitle } from "./profile";
import { Decision, Modal, Notice, Spinner, joinPath, useAction, useStatus } from "./ui";

const tabs = [
  ["start", "开始使用", BookOpenText],
  ["profile", "人设", IdCard],
  ["system", "系统", FolderOpen],
  ["abilities", "能力", Boxes],
  ["advanced", "高级设置", SlidersHorizontal],
] as const;
type Tab = (typeof tabs)[number][0];
type Prompt = "close" | "saveCheck" | "publish" | "enable" | "conflict";
type Part = "all" | Kind;

function changes(
  previous: Profile | null,
  current: Profile,
  workspace: string,
  groups: { id: string; name: string }[],
) {
  const names: Record<string, string> = {
    "": "未分组",
    ...Object.fromEntries(groups.map((g) => [g.id, g.name])),
  };
  const id = (p: Profile) =>
    p.name + " · " + (p.specialty || "未设专业方向") + " · " + (names[p.group] ?? "已移除分组");
  const cards = (p: Profile) =>
    p.cards
      .map((c) =>
        [c.name + (p.active_card === c.id ? "（使用中）" : ""), c.tags.join(" · "), serialize("cards", c)]
          .filter(Boolean)
          .join("\n"),
      )
      .join("\n\n");
  const norms = (p: Profile) => (p.norms ? serialize("norms", p.norms) : "已移除");
  const path = (p: Profile) => p.workspace || "继承 · " + workspace;
  const fields: [string, (p: Profile) => string][] = [
    ["身份", id],
    ["角色卡", cards],
    ["行为规范", norms],
    ["工作区", path],
  ];
  return fields
    .map(([label, describe]) => {
      const before = previous ? describe(previous) : "尚未发布";
      const after = describe(current);
      const avatar = label === "身份" && (previous?.avatar ?? "") !== current.avatar;
      return { label, before, after, avatar };
    })
    .filter((c) => c.before !== c.after || c.avatar);
}

export function Editor(props: StudioProps & { bot: Bot }) {
  const { bot, state, refresh, notify, onClose, conversation } = props;
  const [base, setBase] = useState(bot);
  const [draft, setDraft] = useState(bot.draft);
  const [tab, setTab] = useState<Tab>("profile");
  const [kind, setKind] = useState<Kind>("cards");
  const [selected, setSelected] = useState(draft.active_card);
  const [whole, setWhole] = useState<ComponentProps<typeof Profiles>["whole"]>(null);
  const [publishedView, setPublishedView] = useState(!!bot.published);
  const [prompt, setPrompt] = useState<Prompt>();
  const [renaming, setRenaming] = useState(false);
  const { busy, run, error, setError } = useAction();
  const [message, report] = useStatus();
  const invalid = !!whole?.issue;
  const dirty = invalid || differs(draft, base.draft);
  const sectionDirty =
    invalid ||
    (kind === "cards"
      ? draft.active_card !== base.draft.active_card || differs(draft.cards, base.draft.cards)
      : differs(draft.norms, base.draft.norms));
  const newer = bot.revision > base.revision;
  const modified = differs(draft, bot.published);
  const validated = base.validated && (base.revision !== bot.revision || bot.validated);
  const publishReason = newer
    ? "请核对新版草稿"
    : !modified
      ? "与发布版本一致"
      : dirty
        ? "请保存草稿并校验"
        : !validated
          ? "请先校验当前草稿"
          : "";
  const current = publishedView ? bot.published : null;
  const startCard = activeCard(current ?? draft);
  const card = activeCard(draft);
  const workspace = joinPath(state.settings.workspace_root, bot.slug);

  function edit(patch: Partial<Profile>) {
    setDraft((p) => ({ ...p, ...patch }));
    setError("");
    report("");
  }
  function changePage(next: Tab, nextKind: Kind = kind, selection = selected) {
    if (invalid) {
      document.getElementById("st-whole")?.focus();
      return;
    }
    setError("");
    if (tab === "profile" && kind === "cards" && selected !== selection) {
      document.querySelector(".st-editor > .st-body")?.scrollTo({ top: 0 });
    }
    setTab(next);
    setKind(nextKind);
    setSelected(selection);
    setWhole(null);
  }
  function locateIssue(message: string) {
    let field = "";
    if (message.includes("分节标题")) {
      const entry = draft.cards.find((c) => c.sections.some((s) => invalidTitle(s.title)));
      const section = (entry ?? draft.norms)?.sections.find((s) => invalidTitle(s.title));
      changePage("profile", entry ? "cards" : "norms", entry?.id);
      field = "st-title-" + section?.id;
    } else if (message.includes("角色卡名字")) {
      changePage("profile", "cards", draft.cards.find((c) => !c.name.trim())?.id);
      field = "st-card-name";
    } else if (/规范|前言/.test(message)) {
      changePage("profile", "norms");
      field = "st-lead";
    } else if (/角色|开场/.test(message)) {
      changePage("profile", "cards", card?.id);
      field = "st-lead";
    } else if (/目录|路径|工作区/.test(message)) changePage("system");
    else if (message.includes("分组")) changePage("advanced");
    else if (message.includes("名称")) setRenaming(true);
    if (field) requestAnimationFrame(() => document.getElementById(field)?.focus());
  }
  function reset() {
    setBase(bot);
    setDraft(bot.draft);
    setWhole(null);
    setSelected(bot.draft.active_card);
    setPrompt(undefined);
    setError("");
  }
  function save(part: Part, after?: "check" | "exit") {
    if (newer) {
      setPrompt("conflict");
      return;
    }
    setPrompt(undefined);
    void run(async () => {
      try {
        let saved = base;
        if (dirty) {
          const profile =
            part === "all"
              ? draft
              : part === "norms"
                ? { ...base.draft, norms: draft.norms }
                : { ...base.draft, cards: draft.cards, active_card: draft.active_card };
          saved = await api<Bot>("/bots/" + bot.id + "/draft", {
            revision: base.revision,
            section: part,
            profile,
          });
          setBase(saved);
          setDraft(
            part === "all"
              ? saved.draft
              : part === "norms"
                ? { ...draft, norms: saved.draft.norms }
                : { ...draft, cards: saved.draft.cards, active_card: saved.draft.active_card },
          );
        }
        if (after === "check") {
          setBase(await api<Bot>("/bots/" + bot.id + "/validate", { revision: saved.revision }));
        }
        await refresh();
        if (after === "exit") onClose();
        else
          report(
            after === "check"
              ? "草稿 r" + saved.revision + " 校验通过"
              : part === "all"
                ? "草稿已保存"
                : "本分区已保存",
          );
      } catch (err) {
        await refresh().catch(() => {});
        locateIssue((err as Error).message);
        throw err;
      }
    });
  }
  function publish() {
    setPrompt(undefined);
    void run(async () => {
      try {
        const published = await api<Bot>("/bots/" + bot.id + "/publish", { revision: base.revision });
        setBase(published);
        setDraft(published.draft);
        setPublishedView(true);
        await refresh();
        notify("已发布 v" + published.version + "，新会话将使用此版本。");
        onClose();
      } catch (err) {
        await refresh().catch(() => {});
        locateIssue((err as Error).message);
        throw err;
      }
    });
  }
  function toggleEnabled() {
    setPrompt(undefined);
    void run(async () => {
      await api("/bots/" + bot.id + "/enable", { enabled: !bot.enabled });
      await refresh();
      report(bot.enabled ? "已停用 Bot" : "已启用 Bot");
    });
  }
  function close() {
    if (dirty) setPrompt("close");
    else onClose();
  }
  const status = dirty ? "草稿有修改" : validated ? "校验通过" : modified ? "草稿已保存" : "与发布版本一致";
  return (
    <Modal
      title="编辑 Bot"
      wide
      onClose={close}
      busy={busy}
      className="st-editor"
      heading={
        <div className="st-identity">
          <AvatarField avatar={draft.avatar} onChange={(avatar) => edit({ avatar })} />
          <div className="st-grow">
            {renaming ? (
              <input
                aria-label="显示名称"
                autoFocus
                maxLength={60}
                value={draft.name}
                placeholder="填写显示名称"
                onChange={(e) => edit({ name: e.target.value })}
                onBlur={() => setRenaming(false)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.nativeEvent.isComposing) e.currentTarget.blur();
                }}
              />
            ) : (
              <button
                className="st-name"
                aria-label="编辑 Bot 显示名称"
                title="编辑 Bot 显示名称"
                onClick={() => setRenaming(true)}
              >
                <span>{draft.name || "填写显示名称"}</span>
                <Pencil size={15} />
              </button>
            )}
            <div className="st-byline">
              <span>{bot.version ? "已发布 v" + bot.version : "尚未发布"}</span>
              <input
                aria-label="专业方向"
                placeholder="添加专业方向"
                value={draft.specialty}
                maxLength={120}
                onChange={(e) => edit({ specialty: e.target.value })}
              />
            </div>
          </div>
        </div>
      }
      actions={
        <>
          <div className="st-status" role="status">
            {busy ? <Spinner /> : !dirty && validated ? <BadgeCheck size={16} /> : <FilePenLine size={15} />}
            <span title={publishReason}>{message || "草稿 r" + base.revision + " · " + status}</span>
          </div>
          <button disabled={busy || !dirty || invalid} onClick={() => save("all")}>
            <Save size={15} />
            保存草稿
          </button>
          <button
            disabled={busy || invalid}
            onClick={() => (dirty ? setPrompt("saveCheck") : save("all", "check"))}
          >
            <ShieldCheck size={16} />
            校验
          </button>
          <span title={publishReason}>
            <button
              disabled={busy || !!publishReason}
              className="st-primary"
              onClick={() => setPrompt("publish")}
            >
              <Rocket size={15} />
              发布
            </button>
          </span>
        </>
      }
    >
      <nav className="st-tabs" aria-label="Bot 配置" inert={busy}>
        {tabs.map(([id, label, Icon]) => (
          <button key={id} aria-pressed={tab === id} onClick={() => changePage(id)}>
            <Icon size={16} />
            {label}
          </button>
        ))}
      </nav>
      {tab === "profile" && (
        <nav className="st-subtabs" aria-label="人设分区" inert={busy}>
          <button aria-pressed={kind === "cards"} onClick={() => changePage(tab, "cards")}>
            角色卡
          </button>
          <button aria-pressed={kind === "norms"} onClick={() => changePage(tab, "norms")}>
            行为规范
          </button>
          <small className="st-push">编辑草稿</small>
        </nav>
      )}
      <fieldset disabled={busy} key={tab + kind} className="st-body">
        {tab === "profile" && (
          <Profiles
            bot={bot}
            state={state}
            draft={draft}
            edit={edit}
            kind={kind}
            selected={selected}
            select={(id) => changePage(tab, kind, id)}
            dirty={sectionDirty}
            save={() => save(kind)}
            whole={whole}
            setWhole={setWhole}
          />
        )}
        {tab === "start" && (
          <div className="st-section st-stack">
            <h3>开始使用</h3>
            <SelectField
              label="版本"
              value={current ? "published" : "draft"}
              onChange={(v) => setPublishedView(v === "published")}
              options={[
                {
                  value: "published",
                  label: bot.version ? "当前发布版本 v" + bot.version : "尚未发布",
                  disabled: !bot.version,
                },
                { value: "draft", label: "草稿预览" },
              ]}
              hint={current ? "当前版本只读，切到草稿预览可以编辑。" : "发布后仅新会话使用此版本。"}
            />
            <label className="st-field">
              简介 / 开场
              <textarea
                rows={6}
                readOnly={!!current}
                disabled={!startCard}
                value={startCard?.lead ?? ""}
                placeholder="简单介绍你的 Bot。"
                onChange={(e) =>
                  edit({
                    cards: draft.cards.map((c) =>
                      c.id === draft.active_card ? { ...c, lead: e.target.value } : c,
                    ),
                  })
                }
              />
              <small>
                {startCard ? "与「" + startCard.name + "」的开场同步。" : "请先添加并选择使用中的角色卡。"}
              </small>
            </label>
            <div className="st-actions">
              <button onClick={() => changePage("profile", "cards", draft.active_card)}>
                编辑角色卡
                <ChevronRight size={14} />
              </button>
              <button onClick={() => changePage("profile", "norms")}>
                编辑行为规范
                <ChevronRight size={14} />
              </button>
            </div>
          </div>
        )}
        {tab === "system" && (
          <Workspace
            onLocate={dirty ? undefined : props.onLocate}
            bot={bot}
            state={state}
            draft={draft}
            edit={edit}
            conversation={conversation}
          />
        )}
        {tab === "abilities" && <BindingPanel {...props} notify={report} group={draft.group} />}
        {tab === "advanced" && (
          <div className="st-section st-stack">
            <h3>高级设置</h3>
            <GroupField state={state} value={draft.group} onChange={(group) => edit({ group })} />
            <p>分组随草稿发布，仅用于侧栏整理。</p>
            <div className="st-inset st-row st-wrap">
              <div className="st-grow">
                <h4>Bot {bot.enabled ? "使用中" : "已停用"}</h4>
                <p>启停操作单独保存，保留全部历史和配置。</p>
              </div>
              <button className={bot.enabled ? "st-danger" : "st-soft"} onClick={() => setPrompt("enable")}>
                <Power size={15} />
                {bot.enabled ? "停用 Bot" : "启用 Bot"}
              </button>
            </div>
          </div>
        )}
      </fieldset>
      {newer && (
        <div className="st-alert-line">
          <Notice>
            已存在新版草稿 r{bot.revision}。<button onClick={() => setPrompt("conflict")}>对照查看</button>
          </Notice>
        </div>
      )}
      {error && (
        <div className="st-alert-line">
          <Notice>{error}</Notice>
        </div>
      )}
      {prompt === "close" && (
        <Modal
          title="保留未保存的修改？"
          onClose={() => setPrompt(undefined)}
          actions={
            <>
              <button onClick={() => setPrompt(undefined)}>继续编辑</button>
              <button className="st-danger" onClick={() => onClose()}>
                放弃未保存内容
              </button>
              <button disabled={invalid} className="st-primary" onClick={() => save("all", "exit")}>
                保存草稿
              </button>
            </>
          }
        >
          <div className="st-body">
            <p>已保存的分区和独立保存的技能绑定都会保留。</p>
            <Notice>{whole?.issue}</Notice>
          </div>
        </Modal>
      )}
      {prompt === "saveCheck" && (
        <Decision
          title="保存并校验"
          onClose={() => setPrompt(undefined)}
          confirm="先保存草稿并校验"
          onAccept={() => save("all", "check")}
        >
          <p>将全部修改保存为新的草稿修订，再检查人设和工作区。此次操作不会发布。</p>
        </Decision>
      )}
      {prompt === "enable" && (
        <Decision
          title={bot.enabled ? "停用 Bot" : "启用 Bot"}
          confirm={bot.enabled ? "确认停用" : "确认启用"}
          onClose={() => setPrompt(undefined)}
          onAccept={toggleEnabled}
        >
          <p>
            {bot.enabled
              ? "停用后保留可读历史，禁止新发送。请先结束在途请求。"
              : "重新检查工作区和连接，不会自动继续上一次请求。"}
          </p>
        </Decision>
      )}
      {(prompt === "publish" || prompt === "conflict") && (
        <Decision
          title={prompt === "publish" ? "发布 v" + (bot.version + 1) : "核对草稿修改"}
          onClose={() => setPrompt(undefined)}
          confirm={prompt === "publish" ? "确认发布" : "重新加载已保存草稿"}
          onAccept={prompt === "publish" ? publish : reset}
          extra={
            prompt === "conflict" && (
              <button
                onClick={() =>
                  void navigator.clipboard.writeText(JSON.stringify(draft, null, 2)).then(
                    () => {
                      setPrompt(undefined);
                      report("已复制本地草稿");
                    },
                    () => {
                      setPrompt(undefined);
                      setError("复制失败，请检查剪贴板权限");
                    },
                  )
                }
              >
                复制本地修改
              </button>
            )
          }
        >
          <p>
            {prompt === "publish"
              ? "草稿 r" +
                base.revision +
                " 将用于新会话。已建会话保留原版本和工作区。不会移动文件或变更技能绑定。"
              : "已保存草稿 r" + bot.revision + " 已变化。重新加载会丢弃本地修改，请先复制需要保留的内容。"}
          </p>
          {changes(
            prompt === "publish" ? bot.published : bot.draft,
            draft,
            workspace,
            state.settings.groups,
          ).map((c) => (
            <details key={c.label} className="st-inset">
              <summary>
                {c.label} {c.avatar && "· 头像变更"}
              </summary>
              <small>{prompt === "publish" ? "当前版本" : "已保存"}</small>
              <pre>{c.before || "—"}</pre>
              <small>{prompt === "publish" ? "即将发布" : "本地草稿"}</small>
              <pre>{c.after || "—"}</pre>
            </details>
          ))}
        </Decision>
      )}
    </Modal>
  );
}
