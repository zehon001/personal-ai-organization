import { ArtifactCard, type WorkspaceArtifact } from "./WorkspaceArtifacts";
import { ChatAgentContext, type LinkedTask } from "./AgentPanels";
import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Bot as BotIcon,
  Cable,
  CirclePlus,
  Ellipsis,
  MessageSquare,
  PanelRightClose,
  PanelRightOpen,
  Plus,
  Reply,
  Search,
  X,
} from "lucide-react";
import {
  api,
  DSH_DEFAULT_MODEL,
  DSH_DEFAULT_PERMISSION,
  dshPermissionNames,
  dshReady,
  useData,
  type Conv,
  type DshSettings,
  type LocalBot,
  type Msg,
  type Task,
  type Topic,
} from "./core-client";
import {
  Action,
  Avatar,
  Heading,
  Info,
  Panel,
  Section,
  State,
  Tag,
} from "./ui";
import {
  asValues,
  profileActiveRole,
  profileAvatarSrc,
  profileIdentity,
  profileRoleDescription,
  profileRoleSections,
  profileRoleTags,
  type Version,
} from "./bot-profile";
import { href } from "./data";
import { Pending, botDisplay, statusName, time } from "./Local";
import useMessages from "./useMessages";
import RichText from "./RichText";
import MessageAttachments from "./MessageAttachments";
import ChatComposer from "./ChatComposer";
import "./local-chat.css";

function chatLink(id: string, options: Record<string, string> = {}) {
  const query = new URLSearchParams(options).toString();
  return "chat/" + id + (query ? "?" + query : "");
}

export default function LocalChat({
  detail,
  query,
}: {
  detail: string;
  query: URLSearchParams;
}) {
  const conversations = useData<Conv[]>("conversations"),
    reg = useData<LocalBot[]>("bots");
  const [adding, setAdding] = useState(query.has("bot")),
    [botId, setBotId] = useState(query.get("bot") ?? ""),
    [project, setProject] = useState("dolphin"),
    [title, setTitle] = useState("");
  const dsh = useData<DshSettings>(adding ? "plugins/dsh-agent" : "");
  const [problem, setProblem] = useState(""),
    [saving, setSaving] = useState(false),
    [search, setSearch] = useState("");
  const [ctx, setCtx] = useState(() => window.innerWidth > 1100);
  const [preview, setPreview] = useState<Record<string, string>>({});
  const member = query.get("member");
  const sortedConversations = [...(conversations.data ?? [])].sort(
    (a, b) =>
      Number(a.status === "archived") - Number(b.status === "archived") ||
      Number(!!preview[b.id]) - Number(!!preview[a.id]),
  );
  const selected =
    conversations.data?.find((c) => c.id === detail) ??
    (!detail && member
      ? sortedConversations.find((c) => c.bot_id === member)
      : !detail
        ? sortedConversations[0]
        : undefined);
  const bot = reg.data?.find((b) => b.id === (selected?.bot_id ?? member));
  const formBot =
    reg.data?.find((b) => b.id === botId && b.lifecycle === "active") ??
    reg.data?.find(
      (b) => b.slug === "personal-assistant" && b.lifecycle === "active",
    ) ??
    reg.data?.find((b) => b.lifecycle === "active");
  const formProfile = useData<Version>(
    adding && formBot?.current_profile_version_id
      ? "bots/" + formBot.id + "/profile"
      : "",
  );
  const modelRef = String(
    asValues(formProfile.data?.profile.model).model_profile_id ??
      DSH_DEFAULT_MODEL,
  );
  const permissionMode = String(
    asValues(formProfile.data?.profile.model).dsh_permission ??
      DSH_DEFAULT_PERMISSION,
  );
  const selectedModel = dsh.data?.models.find(
    (model) => model.profile_id === modelRef,
  );
  const nativeReady = dshReady(dsh.data, modelRef);
  const projects = useData<{ id: string; title: string }[]>(
    adding && formBot ? "projects?bot_id=" + formBot.id : "",
  );
  const scope =
    projects.data?.find((p) => p.id === project) ?? projects.data?.[0];
  const req = useRef<{ hash: string; key: string } | null>(null);
  const pinned = useData<Version>(
    selected?.profile_version_id && bot
      ? "bots/" + bot.id + "/profile?version_id=" + selected.profile_version_id
      : "",
  );
  const part = pinned.data?.profile;
  const role = profileRoleSections(part).find(
    ({ id, title }) => id === "responsibilities" || title === "职责与非职责",
  );
  const tags = profileRoleTags(part);
  const identity = profileIdentity(part);
  const botName = String(
    asValues(part?.appearance).display_label ||
      identity.display_name ||
      bot?.display_name ||
      "",
  );
  const avatar = bot && {
    ...botDisplay(bot),
    avatarSrc: profileAvatarSrc(
      bot.id,
      part ? identity.avatar_asset_id : bot.avatar_asset_id,
    ),
    color: String(
      asValues(part?.appearance).accent_color || botDisplay(bot).color,
    ),
  };
  const term = search.trim().toLocaleLowerCase();
  const matches = (value: string) => value.toLocaleLowerCase().includes(term);
  function newConversation(id?: string) {
    setBotId(id ?? "");
    setAdding(true);
    setProblem("");
  }
  async function create(e: FormEvent) {
    e.preventDefault();
    if (!formBot || !formProfile.data || !scope || !title.trim() || saving)
      return;
    setSaving(true);
    setProblem("");
    const body = {
      title: title.trim(),
      bot_id: formBot.id,
      project_id: scope.id,
      runtime: "dsh",
    };
    const hash = JSON.stringify(body);
    if (req.current?.hash !== hash)
      req.current = { hash, key: crypto.randomUUID() };
    try {
      const c = await api<Conv>("conversations", body, req.current.key);
      req.current = null;
      setAdding(false);
      setTitle("");
      conversations.refresh();
      location.hash = href(chatLink(c.id));
    } catch (err) {
      setProblem((err as Error).message);
    } finally {
      setSaving(false);
    }
  }
  return (
    <div className="phase-chat-page">
      <Heading title="聊天" sub="在所选项目中与 Bot 交流。">
        <div className="actions">
          <Action to={"bots/new/studio?return=chat"} icon={BotIcon}>
            新建 Bot
          </Action>
          <button
            className="button primary"
            onClick={() =>
              adding ? setAdding(false) : newConversation(bot?.id)
            }
          >
            <Plus size={16} />
            新建会话
          </button>
        </div>
      </Heading>
      {!reg.data || !conversations.data ? (
        <Panel>
          <Pending
            error={reg.error ?? conversations.error}
            retry={() => {
              reg.refresh();
              conversations.refresh();
            }}
          />
        </Panel>
      ) : adding ? (
        <Panel className="article chat-create">
          <Section title="新建会话" />
          <form className="stack-form" onSubmit={(e) => void create(e)}>
            <label>
              成员
              <select
                value={formBot?.id ?? ""}
                onChange={(e) => {
                  setBotId(e.target.value);
                  setProject("dolphin");
                }}
              >
                {reg.data
                  .filter((b) => b.lifecycle === "active")
                  .map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.display_name}
                    </option>
                  ))}
              </select>
            </label>
            <label>
              项目
              <select
                aria-label="会话项目"
                value={scope?.id ?? ""}
                disabled={!projects.data?.length}
                onChange={(e) => setProject(e.target.value)}
              >
                {!scope && (
                  <option value="">
                    {projects.error
                      ? "无法读取授权项目"
                      : projects.data
                        ? "无可用授权项目"
                        : "正在读取授权项目…"}
                  </option>
                )}
                {projects.data?.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.title}
                  </option>
                ))}
              </select>
            </label>
            <label>
              会话运行时
              <input
                value={
                  "DSHAgent · " +
                  (modelRef === DSH_DEFAULT_MODEL
                    ? "跟随 DSH 默认"
                    : (selectedModel?.label ?? "已保存模型"))
                }
                readOnly
              />
            </label>
            <p className="chat-create-hint" role="status">
              {nativeReady && formProfile.data
                ? !dsh.data?.permissions.includes(permissionMode)
                  ? `当前 DSH 暂不支持已发布的权限 ${permissionMode}。`
                  : permissionMode === DSH_DEFAULT_PERMISSION
                    ? "在 DSH 项目工作区创建只读会话。"
                    : `在独立的 DSH 会话工作区建立会话，权限为${dshPermissionNames[permissionMode] ?? permissionMode}。`
                : dsh.data?.message ||
                  dsh.error?.message ||
                  (dsh.data
                    ? "Bot 的 DSH 模型暂不可用。"
                    : "正在读取 DSHAgent 状态…")}
              {!nativeReady && (dsh.data || dsh.error) && (
                <>
                  <button
                    className="text-action"
                    type="button"
                    onClick={dsh.refresh}
                  >
                    重新连接
                  </button>
                  <a className="text-action" href={href("plugins")}>
                    插件配置
                  </a>
                </>
              )}
            </p>
            <label>
              会话名称
              <input
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                maxLength={120}
                required
              />
            </label>
            {projects.error && (
              <Pending error={projects.error} retry={projects.refresh} />
            )}
            {formProfile.error && (
              <Pending error={formProfile.error} retry={formProfile.refresh} />
            )}
            {problem && <p role="alert">{problem}</p>}
            <div className="actions">
              <button
                type="button"
                className="button"
                onClick={() => setAdding(false)}
              >
                返回
              </button>
              <button
                className="button primary"
                disabled={
                  saving ||
                  !formBot ||
                  !formProfile.data ||
                  !scope ||
                  !title.trim()
                }
              >
                创建会话
              </button>
            </div>
          </form>
        </Panel>
      ) : (
        <div
          className={
            "phase-chat" +
            (ctx && selected && bot && !query.has("thread")
              ? " phase-chat-context"
              : "") +
            (query.has("thread") ? " phase-chat-thread" : "")
          }
        >
          <aside className="chat-rail">
            <label className="chat-search">
              <Search size={15} />
              <input
                aria-label="搜索 Bot 或会话"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="搜索 Bot 或会话"
              />
            </label>
            <div className="chat-rail-items">
              <div className="chat-rail-group">
                <div className="list-title">最近会话</div>
                {!conversations.data.length && (
                  <small className="chat-rail-empty">暂无会话</small>
                )}
                {sortedConversations
                  .filter((c) =>
                    matches(
                      [
                        c.title,
                        c.project_id,
                        preview[c.id] ?? c.latest_message,
                      ].join(" "),
                    ),
                  )
                  .map((c) => (
                    <a
                      key={c.id}
                      className={
                        "chat-rail-item" +
                        (c.id === selected?.id ? " selected" : "")
                      }
                      aria-current={c.id === selected?.id ? "page" : undefined}
                      href={href(chatLink(c.id))}
                    >
                      {c.dsh_session_id ? (
                        <Cable size={16} />
                      ) : (
                        <MessageSquare size={16} />
                      )}
                      <span>
                        <strong>{c.title}</strong>
                        <small>
                          {c.status === "archived" && "已归档 · "}
                          {preview[c.id] || c.latest_message || c.project_id}
                        </small>
                      </span>
                    </a>
                  ))}
              </div>
              <div className="chat-rail-group">
                <div className="list-title">Bot 成员</div>
                {reg.data
                  .filter((b) => matches(b.display_name + " " + b.slug))
                  .map((b) => (
                    <a
                      key={b.id}
                      className={
                        "chat-rail-item" + (member === b.id ? " selected" : "")
                      }
                      href={href("chat?member=" + b.id)}
                    >
                      <Avatar bot={botDisplay(b)} />
                      <span>
                        <strong>{b.display_name}</strong>
                        <small>{statusName(b.lifecycle)}</small>
                      </span>
                    </a>
                  ))}
              </div>
            </div>
          </aside>
          {selected && bot ? (
            <MessagesWorkspace
              key={selected.id}
              conv={selected}
              bot={bot}
              botName={botName}
              avatar={avatar ?? botDisplay(bot)}
              ctx={ctx}
              setCtx={setCtx}
              query={query}
              reg={reg.data}
              refresh={reg.refresh}
              newConversation={() => newConversation(bot.id)}
              sent={(message) =>
                setPreview((previous) => ({
                  ...previous,
                  [selected.id]: message.content.text || "图片消息",
                }))
              }
            />
          ) : (
            <section className="chat-no-session">
              {bot && (
                <div className="chat-top">
                  <Avatar bot={botDisplay(bot)} />
                  <div className="grow">
                    <strong>{bot.display_name}</strong>
                    <small>{bot.description}</small>
                  </div>
                  <BotMenu
                    bot={bot}
                    back={"chat?member=" + bot.id}
                    refresh={reg.refresh}
                    newConversation={() => newConversation(bot.id)}
                  />
                </div>
              )}
              <State
                kind="empty"
                title={detail ? "会话不存在" : "暂无会话"}
                body="新建会话后即可向成员发送消息。"
              />
            </section>
          )}
          {ctx && selected && bot && !query.has("thread") && (
            <aside className="phase-context" aria-label="会话上下文">
              <div className="list-title">
                会话上下文{" "}
                <button
                  type="button"
                  className="icon-button"
                  aria-label="关闭上下文"
                  onClick={() => setCtx(false)}
                >
                  <X size={17} />
                </button>
              </div>
              <Avatar bot={avatar ?? botDisplay(bot)} />
              <h3>{botName}</h3>
              <RichText text={profileRoleDescription(part, bot.description)} />
              <dl>
                <Info label="项目">{selected.project_id}</Info>
                <Info label="Profile 版本">
                  {pinned.data ? "v" + pinned.data.version_number : "—"}
                </Info>
                {!!tags.length && <Info label="标签">{tags.join("、")}</Info>}
                <Info label="职责">
                  <RichText
                    text={String(
                      role?.text || profileActiveRole(part).lead || "—",
                    )}
                  />
                </Info>
              </dl>
              <ChatAgentContext
                key={selected.id}
                conv={selected}
                onChange={conversations.refresh}
              />
            </aside>
          )}
        </div>
      )}
    </div>
  );
}

function BotMenu({
  bot,
  back,
  refresh,
  newConversation,
}: {
  bot: LocalBot;
  back: string;
  refresh: () => void;
  newConversation: () => void;
}) {
  const [open, setOpen] = useState(false),
    [problem, setProblem] = useState("");
  const root = useRef<HTMLDivElement>(null);
  const base = "bots/" + bot.id + "/studio?";
  const link = (extra: Record<string, string>) =>
    href(base + new URLSearchParams({ return: back, ...extra }));
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("click", close);
    return () => document.removeEventListener("click", close);
  }, [open]);
  async function change(life: string, action: string) {
    if (!window.confirm(action + "「" + bot.display_name + "」？")) return;
    setProblem("");
    try {
      await api("bots/" + bot.id + "/lifecycle", {
        lifecycle: life,
        reason: "Owner " + action,
      });
      setOpen(false);
      refresh();
    } catch (err) {
      setProblem((err as Error).message);
    }
  }
  return (
    <div
      className="chat-more"
      ref={root}
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          setOpen(false);
          root.current?.querySelector("button")?.focus();
        }
      }}
    >
      <button
        type="button"
        className="icon-button"
        aria-label="Bot 更多操作"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <Ellipsis size={21} />
      </button>
      {open && (
        <div className="chat-dropdown" aria-label="Bot 操作">
          {!["retired", "archived"].includes(bot.lifecycle) && (
            <a href={link({})}>编辑 Bot</a>
          )}
          <a href={link({ view: "published" })}>查看 Bot Profile</a>
          {bot.lifecycle === "active" && (
            <button
              type="button"
              onClick={() => {
                setOpen(false);
                newConversation();
              }}
            >
              新建会话
            </button>
          )}
          <a
            href={href(
              "bots/new/studio?" +
                new URLSearchParams({ from: bot.id, return: back }),
            )}
          >
            复制 Bot
          </a>
          {["active", "paused"].includes(bot.lifecycle) && (
            <button
              type="button"
              onClick={() =>
                void change(
                  bot.lifecycle === "paused" ? "active" : "paused",
                  bot.lifecycle === "paused" ? "恢复 Bot" : "暂停 Bot",
                )
              }
            >
              {bot.lifecycle === "paused" ? "恢复 Bot" : "暂停 Bot"}
            </button>
          )}
          <a href={link({ section: "history" })}>版本历史</a>
          {bot.lifecycle !== "archived" && (
            <button
              className="danger-menu"
              type="button"
              onClick={() => void change("archived", "归档 Bot")}
            >
              归档 Bot
            </button>
          )}
          {problem && (
            <p role="alert" className="field-error">
              {problem}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

function MessagesWorkspace({
  conv,
  bot,
  botName,
  avatar,
  ctx,
  setCtx,
  query,
  reg,
  refresh,
  newConversation,
  sent,
}: {
  conv: Conv;
  bot: LocalBot;
  botName: string;
  avatar: ReturnType<typeof botDisplay>;
  ctx: boolean;
  setCtx: (value: boolean) => void;
  query: URLSearchParams;
  reg: LocalBot[];
  refresh: () => void;
  newConversation: () => void;
  sent: (msg: Msg) => void;
}) {
  const messages = useMessages(conv.id);
  const topicId = query.get("thread") ?? "";
  const messageId = query.get("message") ?? "";
  const topic = useData<Topic>(topicId ? "threads/" + topicId : "");
  const log = useRef<HTMLDivElement>(null),
    replyLog = useRef<HTMLDivElement>(null);
  const lightbox = useRef<HTMLDialogElement>(null);
  const [image, setImage] = useState<{ src: string; label: string }>();
  const [problem, setProblem] = useState("");
  const [quote, setQuote] = useState<Msg>();
  const [threadQuote, setThreadQuote] = useState<Msg>();
  const [created, setCreated] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [highlight, setHighlight] = useState("");
  const archivedConversation = conv.status === "archived";
  const archive =
    archivedConversation || ["retired", "archived"].includes(bot.lifecycle);
  const fileBase = "bots/" + bot.id + "/workspace";
  const artifacts = useData<WorkspaceArtifact[]>(
    fileBase +
      "/artifacts?project_id=" +
      encodeURIComponent(conv.project_id) +
      "&conversation_id=" +
      conv.id,
    4000,
  );
  const linked = useData<LinkedTask[]>(
    "conversations/" + conv.id + "/linked-tasks",
    4000,
  );
  const linkedIds = Object.fromEntries(
    (linked.data ?? []).map((t) => [t.source_message_id, t.id]),
  );
  const map = new Map((messages.data ?? []).map((m) => [m.id, m]));
  const main = messages.data?.filter((m) => !m.thread_id);
  const discussion = messages.data?.filter((m) => m.thread_id === topicId);
  const mainCount = main?.length,
    threadCount = discussion?.length;
  useEffect(() => {
    if (messageId) {
      const element = document.getElementById("message-" + messageId);
      element?.scrollIntoView({ block: "nearest" });
    } else {
      if (log.current) log.current.scrollTop = log.current.scrollHeight;
      if (replyLog.current)
        replyLog.current.scrollTop = replyLog.current.scrollHeight;
    }
  }, [mainCount, threadCount, topicId, messageId]);
  useEffect(() => {
    if (!highlight) return;
    const id = window.setTimeout(() => setHighlight(""), 2200);
    return () => window.clearTimeout(id);
  }, [highlight]);
  async function command(work: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setProblem("");
    try {
      await work();
    } catch (e) {
      setProblem((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function go(target: Msg) {
    setHighlight(target.id);
    const same = (target.thread_id ?? "") === topicId;
    if (same || (!target.thread_id && topicId && window.innerWidth > 1100)) {
      document
        .getElementById("message-" + target.id)
        ?.scrollIntoView({ block: "nearest" });
    } else {
      location.hash = href(
        chatLink(conv.id, {
          message: target.id,
          ...(target.thread_id ? { thread: target.thread_id } : {}),
        }),
      );
    }
  }
  function thread(msg: Msg) {
    if (msg.root_thread_id || msg.thread_id) {
      location.hash = href(
        chatLink(conv.id, {
          thread: msg.root_thread_id || msg.thread_id || "",
        }),
      );
      return;
    }
    void command(async () => {
      const record = await api<{ id: string }>(
        "messages/" + msg.id + "/threads",
        {},
      );
      location.hash = href(chatLink(conv.id, { thread: record.id }));
    });
  }
  function tile(m: Msg, isThread = false) {
    const owner = m.sender_type === "owner";
    const author = reg.find((b) => b.id === m.sender_id) ?? bot;
    const ref = m.reply_to_message_id
      ? map.get(m.reply_to_message_id)
      : undefined;
    const state = m.content.generation_state;
    const invocation = m.invocation;
    const blocks =
      m.content_json ??
      (m.content.text ? [{ type: "text" as const, text: m.content.text }] : []);
    return (
      <article
        key={m.id}
        id={"message-" + m.id}
        className={
          "message " +
          (owner ? "owner" : "bot") +
          (highlight === m.id || messageId === m.id ? " message-highlight" : "")
        }
      >
        {!owner && (
          <span className="chat-author-icon">
            <Avatar bot={author.id === bot.id ? avatar : botDisplay(author)} />
          </span>
        )}
        <div className="author">
          <span>
            {owner ? "我" : invocation?.bot_name || author.display_name}
          </span>
          <time>
            {m.delivery_status === "sent" && "已发送 · "}
            {time(m.created_at)}
          </time>
        </div>
        {owner && ref && (
          <button
            type="button"
            className="message-quote"
            onClick={() => go(ref)}
          >
            <Reply size={14} />
            <span>{ref.content.text || "图片消息"}</span>
          </button>
        )}
        {blocks.map((block, index) =>
          block.type === "text" ? (
            <RichText key={index} text={block.text} />
          ) : block.type === "mention" ? (
            <div key={block.bot_id} className="mention-chip">
              @{block.display_name}
            </div>
          ) : (
            <button
              key={block.attachment_id}
              type="button"
              className="message-image"
              aria-label={"放大图片 " + (block.alt_text || "图片")}
              onClick={() => {
                setImage({
                  src: "/api/v1/attachments/images/" + block.attachment_id,
                  label: block.alt_text || "图片",
                });
                lightbox.current?.showModal();
              }}
            >
              <img
                loading="lazy"
                src={"/api/v1/attachments/images/" + block.attachment_id}
                alt={block.alt_text || "图片消息"}
              />
            </button>
          ),
        )}
        {(invocation || state) && (
          <div className="model-state">
            <Tag tone={m.content.runtime === "dsh" ? "violet" : "blue"}>
              {m.content.runtime === "dsh"
                ? "DSH Agent"
                : m.content.source === "local_model"
                  ? "Local Text"
                  : m.content.source === "DEMO"
                    ? "DEMO"
                    : invocation?.status === "failed"
                      ? "系统状态"
                      : "Deterministic Service"}
            </Tag>
            {invocation?.outcome_certainty === "unknown" && (
              <strong>结果待核验</strong>
            )}
            {(m.content.report_progress !== false ||
              state === "failed" ||
              invocation?.status === "failed") && (
              <small>
                {
                  {
                    queued: "等待生成",
                    running: "生成中",
                    generating: "生成中",
                    completed: "已完成",
                    failed: "生成失败",
                    cancelled: "已停止",
                  }[invocation?.status ?? state ?? "completed"]
                }
              </small>
            )}
            {!archivedConversation &&
              (state === "queued" || state === "generating") && (
                <button
                  type="button"
                  disabled={busy}
                  className="text-action"
                  onClick={() =>
                    void command(async () => {
                      await api(
                        "messages/" + m.id + "/stop",
                        {},
                        "stop-" + m.id,
                      );
                      messages.refresh();
                    })
                  }
                >
                  停止生成
                </button>
              )}
            {invocation &&
              ["failed", "cancelled"].includes(invocation.status) &&
              invocation.outcome_certainty !== "unknown" &&
              !archive && (
                <button
                  type="button"
                  className="text-action"
                  disabled={busy}
                  onClick={() =>
                    void command(async () => {
                      await api(
                        "conversations/" +
                          conv.id +
                          "/invocations/" +
                          invocation.id +
                          "/retry",
                        {},
                      );
                      messages.refresh();
                    })
                  }
                >
                  重试回复
                </button>
              )}
          </div>
        )}
        {m.content.source === "DEMO" && <small>DEMO Runtime 回执</small>}
        <div className="message-actions">
          {!archive && (
            <button
              type="button"
              className="text-action"
              onClick={() => {
                if (isThread) setThreadQuote(m);
                else setQuote(m);
              }}
            >
              <Reply size={14} />
              引用回复
            </button>
          )}
          {!isThread && (!archive || m.root_thread_id) && (
            <button
              type="button"
              className="text-action"
              disabled={busy}
              onClick={() => thread(m)}
            >
              <MessageSquare size={14} />
              {m.root_thread_id ? "打开 Thread" : "发起 Thread"}
            </button>
          )}
          {owner &&
            m.content.text &&
            ((created[m.id] ?? linkedIds[m.id]) ? (
              <a
                className="more"
                href={href("tasks/" + (created[m.id] ?? linkedIds[m.id]))}
              >
                查看关联任务 <ArrowRight size={14} />
              </a>
            ) : (
              !archivedConversation && (
                <button
                  type="button"
                  className="text-action"
                  disabled={busy}
                  onClick={() =>
                    void command(async () => {
                      const task = await api<Task>(
                        "messages/" + m.id + "/create-task",
                        {
                          title: m.content.text?.slice(0, 80),
                          objective: m.content.text,
                          execution_mode: "dsh_agent",
                        },
                        "console-quote-" + m.id,
                      );
                      setCreated((old) => ({ ...old, [m.id]: task.id }));
                    })
                  }
                >
                  <CirclePlus size={13} />
                  引用为任务
                </button>
              )
            ))}
          {!archive &&
            !owner &&
            m.content.runtime === "dsh" &&
            state === "completed" && (
              <button
                type="button"
                className="text-action"
                disabled={busy}
                onClick={() =>
                  void command(async () => {
                    const ws = await api<{ binding: { generation: number } }>(
                      fileBase,
                    );
                    await api(
                      fileBase +
                        "/conversations/" +
                        conv.id +
                        "/messages/" +
                        m.id +
                        "/artifact",
                      {
                        project_id: conv.project_id,
                        generation: ws.binding.generation,
                      },
                    );
                    artifacts.refresh();
                  })
                }
              >
                保存回复为文件
              </button>
            )}
          {owner && (
            <MessageAttachments
              message={m.id}
              readOnly={archivedConversation}
            />
          )}
        </div>
        {artifacts.data
          ?.filter((item) => item.message_id === m.id)
          .map((item) => (
            <ArtifactCard key={item.id} item={item} />
          ))}
      </article>
    );
  }
  return (
    <div className={"messages-workspace" + (topicId ? " has-thread" : "")}>
      <div className="chat-main">
        {artifacts.data
          ?.filter((item) => !item.message_id)
          .map((item) => (
            <ArtifactCard key={item.id} item={item} />
          ))}
        <div className="chat-top">
          <Avatar bot={avatar} size="large" />
          <div className="grow">
            <div className="chat-bot-heading">
              <strong>{botName}</strong>
              {conv.agent_state === "runtime_unavailable" && (
                <Tag tone="amber">DSH 暂不可用</Tag>
              )}
              {archivedConversation && <Tag>已归档</Tag>}
            </div>
            <small title={bot.description}>
              {conv.title} · {conv.project_id} · {statusName(bot.lifecycle)}
              {bot.description && " · " + bot.description}
            </small>
          </div>
          <button
            type="button"
            className="icon-button"
            aria-label={ctx ? "收起上下文" : "展开上下文"}
            onClick={() => {
              if (topicId) location.hash = href(chatLink(conv.id));
              setCtx(!ctx);
            }}
          >
            {ctx ? <PanelRightClose size={18} /> : <PanelRightOpen size={18} />}
          </button>
          <BotMenu
            bot={bot}
            back={chatLink(conv.id)}
            refresh={refresh}
            newConversation={newConversation}
          />
        </div>
        <div ref={log} className="messages" role="log" aria-label="会话消息">
          {main ? (
            main.length ? (
              main.map((m) => tile(m))
            ) : (
              <State
                kind="empty"
                title="会话已建立"
                body={
                  archivedConversation
                    ? "此会话没有消息。"
                    : "发送第一条消息开始交流。"
                }
              />
            )
          ) : (
            <Pending error={messages.error} retry={messages.refresh} />
          )}
        </div>
        {problem && (
          <p className="notice" role="alert">
            {problem}
          </p>
        )}
        {archivedConversation ? (
          <div className="notice chat-archive-note">
            <span>此会话已归档，消息仅供查看。</span>
            <button type="button" className="button" onClick={newConversation}>
              新建 DSH 会话
            </button>
          </div>
        ) : (
          <ChatComposer
            conv={conv}
            bot={bot}
            quote={quote}
            clearQuote={() => setQuote(undefined)}
            connected={messages.connected}
            blocked={!messages.data}
            sent={(m) => {
              messages.refresh();
              sent(m);
            }}
          />
        )}
      </div>
      {topicId && (
        <section className="chat-thread" aria-label="Thread">
          <header className="chat-top">
            <MessageSquare size={17} />
            <div className="grow">
              <strong>Thread</strong>
              <small>{conv.title}</small>
            </div>
            <a
              className="icon-button"
              aria-label="关闭 Thread"
              href={href(chatLink(conv.id))}
            >
              <ArrowLeft size={19} />
            </a>
          </header>
          {topic.data?.conversation_id === conv.id ? (
            <>
              <div className="thread-root">
                <small>根消息</small>
                <button
                  type="button"
                  className="message-quote"
                  onClick={() => go(topic.data!.root)}
                >
                  <Reply size={14} />
                  <span>{topic.data.root.content.text || "图片消息"}</span>
                </button>
                {(topic.data.root.content_json ?? [])
                  .filter((block) => block.type === "image")
                  .map((block) => (
                    <button
                      key={block.attachment_id}
                      type="button"
                      className="message-image"
                      aria-label={"放大图片 " + block.alt_text}
                      onClick={() => {
                        setImage({
                          src:
                            "/api/v1/attachments/images/" + block.attachment_id,
                          label: block.alt_text,
                        });
                        lightbox.current?.showModal();
                      }}
                    >
                      <img
                        src={
                          "/api/v1/attachments/images/" + block.attachment_id
                        }
                        alt={block.alt_text}
                      />
                    </button>
                  ))}
              </div>
              <div
                className="messages"
                role="log"
                aria-label="Thread 回复"
                ref={replyLog}
              >
                {discussion?.length ? (
                  discussion.map((m) => tile(m, true))
                ) : (
                  <State kind="empty" title="还没有 Thread 回复" />
                )}
              </div>
              {problem && (
                <p className="notice" role="alert">
                  {problem}
                </p>
              )}
              {!archivedConversation && (
                <ChatComposer
                  key={topicId}
                  conv={conv}
                  bot={bot}
                  topic={topicId}
                  quote={threadQuote}
                  clearQuote={() => setThreadQuote(undefined)}
                  connected={messages.connected}
                  blocked={!messages.data}
                  sent={() => messages.refresh()}
                />
              )}
            </>
          ) : (
            <Pending
              error={
                topic.error ??
                (topic.data ? new Error("Thread 不属于此会话") : undefined)
              }
              retry={topic.refresh}
            />
          )}
        </section>
      )}
      <dialog
        ref={lightbox}
        className="chat-lightbox"
        aria-label="图片预览"
        onClose={() => setImage(undefined)}
      >
        <button
          type="button"
          className="icon-button"
          aria-label="关闭图片预览"
          onClick={() => lightbox.current?.close()}
        >
          <X size={21} />
        </button>
        {image && <img src={image.src} alt={image.label} />}
      </dialog>
    </div>
  );
}
