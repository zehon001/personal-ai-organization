import { ArtifactCard, type WorkspaceArtifact } from "./WorkspaceArtifacts";
import {
  agentStatus,
  ChatAgentContext,
  ContextDivider,
  ThreadContextControls,
  useChatAgent,
  type LinkedTask,
} from "./AgentPanels";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type FormEvent,
  type MouseEvent as ReactMouseEvent,
  type ReactNode,
} from "react";
import {
  ArrowLeft,
  ArrowRight,
  Bot as BotIcon,
  Cable,
  ChevronRight,
  CirclePlus,
  Copy,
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
  organizationScopeName,
  useData,
  workspaceScopeQuery,
  type Conv,
  type DshSettings,
  type LocalBot,
  type Msg,
  type Task,
} from "./core-client";
import { Avatar, Info, Panel, Section, State, Tag } from "./ui";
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
import useMessageScroll from "./useMessageScroll";
import RichText from "./RichText";
import MessageAttachments from "./MessageAttachments";
import ChatComposer from "./ChatComposer";
import { referenceToComposer } from "./chat-drafts";
import BotStudioModal from "./BotStudioModal";
import "./local-chat.css";

function chatLink(id: string, options: Record<string, string> = {}) {
  const query = new URLSearchParams(options).toString();
  return "chat/" + id + (query ? "?" + query : "");
}

const agentNotices: Record<string, [string, string]> = {
  archived: [
    "Agent 会话已在 DSH 归档",
    "发送消息可建立新的 Agent 会话，聊天记录仍可查看。",
  ],
  missing: [
    "DSH 中找不到 Agent 会话",
    "发送消息可建立新的 Agent 会话，聊天记录仍可查看。",
  ],
  runtime_unavailable: ["DSH 暂不可用", "连接恢复后可继续聊天。"],
  provisioning: ["正在建立 Agent 会话", "你可以先编辑消息。"],
  unknown_outcome: ["Agent 执行结果待核验", "请先核对上一轮执行结果。"],
  needs_reset: ["Agent 会话需要重置", "重置后将建立新的 Agent 会话。"],
};

function AgentNotice({
  state,
  action,
}: {
  state: string | null | undefined;
  action?: ReactNode;
}) {
  const notice = state && agentNotices[state];
  if (!notice) return null;
  return (
    <div className="notice agent-recovery">
      <div role="status" aria-atomic="true">
        <strong>{notice[0]}</strong>
        <span>{notice[1]}</span>
      </div>
      {action}
    </div>
  );
}

export default function LocalChat({
  detail,
  query,
}: {
  detail: string;
  query: URLSearchParams;
}) {
  const conversations = useData<Conv[]>("conversations", 4000),
    reg = useData<LocalBot[]>("bots?include_archived=true");
  const [adding, setAdding] = useState(query.has("bot")),
    [botId, setBotId] = useState(query.get("bot") ?? ""),
    [project, setProject] = useState(""),
    [title, setTitle] = useState("");
  const dsh = useData<DshSettings>(adding ? "plugins/dsh-agent" : "");
  const [problem, setProblem] = useState(""),
    [saving, setSaving] = useState(false),
    [search, setSearch] = useState("");
  const [membersOpen, setMembersOpen] = useState(true);
  const [ctx, setCtx] = useState(() => window.innerWidth > 1100);
  const member = query.get("member");
  const members = reg.data?.filter((b) => b.lifecycle !== "archived") ?? [];
  const sortedConversations = [...(conversations.data ?? [])].sort(
    (a, b) =>
      Number(a.status === "archived") - Number(b.status === "archived") ||
      Date.parse(
        b.last_activity_at ?? b.updated_at ?? b.created_at ?? "1970-01-01",
      ) -
        Date.parse(
          a.last_activity_at ?? a.updated_at ?? a.created_at ?? "1970-01-01",
        ),
  );
  const memberConversation = sortedConversations.find(
    (c) => c.bot_id === member && c.is_default && c.status === "open",
  );
  const selected =
    conversations.data?.find((c) => c.id === detail) ??
    (!detail && member
      ? (memberConversation ??
        sortedConversations.find((c) => c.bot_id === member))
      : !detail
        ? sortedConversations.find((c) =>
            members.some((b) => b.id === c.bot_id),
          )
        : undefined);
  const bot = reg.data?.find((b) => b.id === (selected?.bot_id ?? member));
  const agent = useChatAgent(
    adding ? undefined : selected,
    conversations.refresh,
  );
  const awaitingProvision =
    selected?.agent_state === "provisioning" && agent.data === null;
  const refreshConversations = conversations.refresh;
  useEffect(() => {
    let timer: number | undefined;
    const update = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(refreshConversations, 100);
    };
    window.addEventListener("pao-chat-activity", update);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("pao-chat-activity", update);
    };
  }, [refreshConversations]);
  useEffect(() => {
    if (!awaitingProvision) return;
    const timer = window.setInterval(() => {
      if (!document.hidden) refreshConversations();
    }, 5000);
    return () => window.clearInterval(timer);
  }, [awaitingProvision, refreshConversations]);
  const threadOpen = Boolean(query.get("thread") && selected && bot);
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
  const selectedProject = projects.data?.find((p) => p.id === project);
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
  const matchingBots = members.filter((b) =>
    matches(b.display_name + " " + b.slug),
  );
  const matchingConversations = sortedConversations.filter(
    (c) =>
      members.some((b) => b.id === c.bot_id) &&
      matches(
        [c.title, c.project_id ?? organizationScopeName, c.latest_message].join(
          " ",
        ),
      ),
  );
  function refreshChat() {
    reg.refresh();
    conversations.refresh();
    pinned.refresh();
    agent.refresh();
  }
  function newConversation(id?: string) {
    setBotId(id ?? "");
    setProject("");
    setAdding(true);
    setProblem("");
  }
  async function create(e: FormEvent) {
    e.preventDefault();
    if (
      !formBot ||
      !formProfile.data ||
      (project && !selectedProject) ||
      !title.trim() ||
      saving
    )
      return;
    setSaving(true);
    setProblem("");
    const body = {
      title: title.trim(),
      bot_id: formBot.id,
      scope: project ? "project" : "organization",
      project_id: selectedProject?.id ?? null,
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
    <div className={"phase-chat-page" + (threadOpen ? " thread-page" : "")}>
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
                  setProject("");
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
              会话范围
              <select
                value={project}
                onChange={(e) => setProject(e.target.value)}
              >
                <option value="">{organizationScopeName}</option>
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
                    ? project
                      ? "在 DSH 项目工作区创建只读会话。"
                      : "在 Bot 独立工作区创建只读会话。"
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
                  (!!project && !selectedProject) ||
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
            (ctx && selected && bot && !threadOpen
              ? " phase-chat-context"
              : "") +
            (threadOpen ? " phase-chat-thread" : "")
          }
        >
          <aside className="chat-rail">
            <div className="chat-rail-toolbar">
              <label className="chat-search">
                <Search size={15} />
                <input
                  aria-label="搜索 Bot 或会话"
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value);
                    if (e.target.value.trim()) setMembersOpen(true);
                  }}
                  placeholder="搜索 Bot 或会话"
                />
              </label>
              <ChatCreateMenu
                newConversation={() => newConversation(bot?.id)}
              />
            </div>
            <div className="chat-rail-items">
              <details
                className="chat-members chat-rail-section"
                open={membersOpen}
              >
                <summary
                  className="list-title"
                  onClick={(event) => {
                    event.preventDefault();
                    setMembersOpen((open) => !open);
                  }}
                >
                  <ChevronRight size={15} />
                  Bot 成员
                  <small>{matchingBots.length}</small>
                </summary>
                <div className="chat-rail-group">
                  {matchingBots.map((b) => (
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
              </details>
              <details className="chat-recent chat-rail-section" open={!!term}>
                <summary className="list-title">
                  <ChevronRight size={15} />
                  最近会话
                  <small>{matchingConversations.length}</small>
                </summary>
                <div className="chat-rail-group">
                  {!matchingConversations.length && (
                    <small className="chat-rail-empty">
                      {term ? "未找到会话" : "暂无会话"}
                    </small>
                  )}
                  {matchingConversations.map((c) => (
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
                          {c.latest_message ||
                            c.project_id ||
                            organizationScopeName}
                        </small>
                      </span>
                    </a>
                  ))}
                </div>
              </details>
            </div>
          </aside>
          {selected && bot ? (
            <MessagesWorkspace
              key={selected.id}
              conv={selected}
              agent={agent}
              bot={bot}
              botName={botName}
              avatar={avatar ?? botDisplay(bot)}
              ctx={ctx}
              setCtx={setCtx}
              query={query}
              reg={reg.data}
              refresh={refreshChat}
              newConversation={() => newConversation(bot.id)}
              sent={() => conversations.refresh()}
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
                    refresh={refreshChat}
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
          {ctx && selected && bot && !threadOpen && (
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
                <Info label="会话范围">
                  {selected.project_id ?? organizationScopeName}
                </Info>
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
                agent={agent}
              />
            </aside>
          )}
        </div>
      )}
    </div>
  );
}

function ChatCreateMenu({ newConversation }: { newConversation: () => void }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("click", close);
    return () => document.removeEventListener("click", close);
  }, [open]);
  return (
    <div
      className="chat-more"
      ref={root}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          setOpen(false);
          root.current?.querySelector("button")?.focus();
        }
      }}
    >
      <button
        type="button"
        className="icon-button chat-create-trigger"
        aria-label="新建 Bot 或会话"
        title="新建 Bot 或会话"
        aria-expanded={open}
        aria-controls="chat-create-actions"
        onClick={() => setOpen(!open)}
      >
        <Plus size={19} />
      </button>
      {open && (
        <div
          id="chat-create-actions"
          className="chat-dropdown"
          aria-label="新建操作"
        >
          <a href={href("bots/new/studio?return=chat")}>
            <BotIcon size={16} />
            新建 Bot
          </a>
          <button
            type="button"
            onClick={() => {
              setOpen(false);
              newConversation();
            }}
          >
            <MessageSquare size={16} />
            新建会话
          </button>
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
  const [studio, setStudio] = useState<string | null>(null);
  const root = useRef<HTMLDivElement>(null);
  function edit(options: Record<string, string> = {}) {
    setOpen(false);
    setStudio(new URLSearchParams(options).toString());
  }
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
            <button type="button" onClick={() => edit()}>
              编辑 Bot
            </button>
          )}
          <button type="button" onClick={() => edit({ view: "published" })}>
            查看 Bot Profile
          </button>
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
          <button type="button" onClick={() => edit({ section: "history" })}>
            版本历史
          </button>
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
      {studio !== null && (
        <BotStudioModal
          id={bot.id}
          query={new URLSearchParams(studio)}
          onClose={(published) => {
            setStudio(null);
            if (published) refresh();
            root.current?.querySelector("button")?.focus();
          }}
        />
      )}
    </div>
  );
}

function MessageMenu({ id, children }: { id: string; children: ReactNode }) {
  return (
    <>
      <button
        type="button"
        className="icon-button message-menu-trigger"
        aria-label="消息操作"
        popoverTarget={id}
        onClick={(event) => {
          const menu = document.getElementById(id);
          const rect = event.currentTarget.getBoundingClientRect();
          menu?.style.setProperty(
            "--menu-left",
            Math.max(8, Math.min(rect.left, window.innerWidth - 218)) + "px",
          );
          menu?.style.setProperty(
            "--menu-top",
            rect.top < window.innerHeight / 2 ? rect.bottom + 4 + "px" : "auto",
          );
          menu?.style.setProperty(
            "--menu-bottom",
            rect.top < window.innerHeight / 2
              ? "auto"
              : window.innerHeight - rect.top + 4 + "px",
          );
        }}
      >
        <Ellipsis size={17} />
      </button>
      <div
        id={id}
        popover="auto"
        className="message-menu-options"
        aria-label="消息操作"
        onClick={(event) => {
          if ((event.target as Element).closest("a, button"))
            event.currentTarget.hidePopover();
        }}
      >
        {children}
      </div>
    </>
  );
}

function MessageQuote({
  conversationId,
  id,
  target,
  authorName,
  go,
}: {
  conversationId: string;
  id: string;
  target?: Msg;
  authorName: (message: Msg) => string;
  go: (message: Msg) => void;
}) {
  const source = useData<Msg>(
    target ? "" : "conversations/" + conversationId + "/messages/" + id,
  );
  const original = target ?? source.data;
  const preview =
    original?.content.text || original?.attachments?.[0]?.name || "图片消息";
  return (
    <button
      type="button"
      className="message-quote"
      aria-label={original ? preview : undefined}
      disabled={!original}
      onClick={() => original && go(original)}
    >
      <Reply size={14} />
      <span>
        {original ? (
          <>
            <strong>引用 · {authorName(original)}</strong>
            <span>{preview}</span>
          </>
        ) : source.error ? (
          "引用消息不可用"
        ) : (
          "正在读取引用消息…"
        )}
      </span>
    </button>
  );
}

function MessagesWorkspace({
  conv,
  agent,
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
  agent: ReturnType<typeof useChatAgent>;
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
  const replies = useMessages(conv.id, topicId);
  const topic = replies.topic;
  const boundaries = useData<import("./core-client").ContextBoundary[]>(
    `conversations/${conv.id}/context-boundaries`,
    4000,
  );
  const threadBoundaries = useData<import("./core-client").ContextBoundary[]>(
    topicId
      ? `conversations/${conv.id}/context-boundaries?thread_id=${topicId}`
      : "",
    4000,
  );
  const health = useData<{ connected: boolean }>(
    topicId && (conv.agent_state || conv.dsh_session_id || topic?.agent_session)
      ? "runtime/dsh/health"
      : "",
    8000,
  );
  const runtimeState = topic?.runtime_state;
  const threadState =
    runtimeState && agentNotices[runtimeState]
      ? runtimeState
      : health.data?.connected === false
        ? "runtime_unavailable"
        : runtimeState;
  const sessionLabel =
    runtimeState === "unknown_outcome" ||
    runtimeState === "needs_reset" ||
    runtimeState === "closed"
      ? agentStatus(runtimeState)
      : topic?.agent_session
        ? "Agent · " + agentStatus(topic.agent_session.status)
        : "Agent 未启动";
  const log = useRef<HTMLDivElement>(null);
  const replyLog = useRef<HTMLDivElement>(null);
  const threadPanel = useRef<HTMLElement>(null);
  const mainScroll = useRef({ top: 0, follow: true, loaded: false });
  const replyScroll = useRef({ id: "", follow: true, loaded: false });
  const previousTopic = useRef("");
  const opening = useRef<{ thread: string; top: number; pageTop: number }>(
    null,
  );
  const jump = useRef("");
  const lightbox = useRef<HTMLDialogElement>(null);
  const [image, setImage] = useState<{ src: string; label: string }>();
  const [problem, setProblem] = useState("");
  const [quote, setQuote] = useState<Msg>();
  const [threadQuotes, setThreadQuotes] = useState<
    Record<string, Msg | undefined>
  >({});
  const [retainedDrafts, setRetainedDrafts] = useState<string[]>([]);
  const retainDraft = useCallback((id: string, dirty: boolean) => {
    setRetainedDrafts((previous) =>
      dirty === previous.includes(id)
        ? previous
        : dirty
          ? [...previous, id]
          : previous.filter((draft) => draft !== id),
    );
  }, []);
  const [created, setCreated] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [highlight, setHighlight] = useState("");
  const archivedConversation = conv.status === "archived";
  const archive =
    archivedConversation || ["retired", "archived"].includes(bot.lifecycle);
  const fileBase = "bots/" + bot.id + "/workspace";
  const artifacts = useData<WorkspaceArtifact[]>(
    fileBase +
      "/artifacts?" +
      workspaceScopeQuery(conv.project_id) +
      "&conversation_id=" +
      conv.id,
    4000,
  );
  const linked = useData<LinkedTask[]>(
    conv.project_id ? "conversations/" + conv.id + "/linked-tasks" : "",
    4000,
  );
  const linkedIds = Object.fromEntries(
    (linked.data ?? []).map((t) => [t.source_message_id, t.id]),
  );
  const main = messages.data;
  const discussion = replies.data;
  const map = new Map(
    [...(main ?? []), ...(discussion ?? [])].map((m) => [m.id, m]),
  );
  if (topic) map.set(topic.root_message_id, topic.root);
  const mainReading = useMessageScroll(
    log,
    main,
    mainScroll,
    conv.id,
    !topicId,
    messages.loadEarlier,
    messages.hasEarlier,
  );
  const threadReading = useMessageScroll(
    replyLog,
    discussion,
    replyScroll,
    topicId,
    !!topicId,
    replies.loadEarlier,
    replies.hasEarlier,
  );
  const ensureMain = messages.ensure,
    ensureThread = replies.ensure;
  const mainReady = !!main,
    branchReady = !!discussion;
  const captureMain = mainReading.capture;
  useEffect(() => {
    if (!messageId || !mainReady || (topicId && !branchReady)) return;
    void (async () => {
      try {
        const target = await api<Msg>(
          `conversations/${conv.id}/messages/${messageId}`,
        );
        if (target.thread_id) {
          if (target.thread_id === topicId) await ensureThread(messageId);
          else
            location.hash = href(
              chatLink(conv.id, {
                thread: target.thread_id,
                message: messageId,
              }),
            );
        } else await ensureMain(messageId);
      } catch (reason) {
        setProblem((reason as Error).message);
      }
    })();
  }, [
    conv.id,
    ensureMain,
    ensureThread,
    messageId,
    topicId,
    mainReady,
    branchReady,
  ]);
  const mainCount = main?.length,
    threadCount = discussion?.length;
  useLayoutEffect(() => {
    const scroller = log.current;
    const open = previousTopic.current;
    previousTopic.current = topicId;
    if (!open && topicId && !opening.current && mainScroll.current.loaded)
      opening.current = {
        thread: topicId,
        top: mainScroll.current.top,
        pageTop: 0,
      };
    if (open && !topicId && opening.current && scroller) {
      const position = opening.current;
      opening.current = null;
      scroller.scrollTop = position.top;
      mainScroll.current.follow =
        scroller.scrollHeight - scroller.clientHeight - scroller.scrollTop < 70;
      captureMain();
      window.scrollTo(0, position.pageTop);
      document
        .getElementById("thread-open-" + position.thread)
        ?.focus({ preventScroll: true });
      return;
    }
    if (!scroller?.clientHeight || mainCount === undefined) return;
    if (!mainScroll.current.loaded || (mainScroll.current.follow && !topicId)) {
      scroller.scrollTop = scroller.scrollHeight;
      mainScroll.current.loaded = true;
    }
  }, [mainCount, topicId, captureMain]);
  useLayoutEffect(() => {
    if (replyScroll.current.id !== topicId)
      replyScroll.current = { id: topicId, follow: true, loaded: false };
    if (
      topicId &&
      threadCount !== undefined &&
      replyLog.current &&
      (!replyScroll.current.loaded || replyScroll.current.follow)
    ) {
      replyLog.current.scrollTop = replyLog.current.scrollHeight;
      replyScroll.current.loaded = true;
    }
  }, [threadCount, topicId]);
  useLayoutEffect(() => {
    if (!messageId) jump.current = "";
    if (!messageId || jump.current === messageId) return;
    const element = document.getElementById("message-" + messageId);
    if (element?.getClientRects().length) {
      jump.current = messageId;
      element.scrollIntoView({ block: "nearest" });
      element.focus({ preventScroll: true });
      setHighlight(messageId);
    }
  }, [messageId, mainCount, threadCount, topicId]);
  useLayoutEffect(() => {
    if (!topicId) return;
    const control = matchMedia("(max-width: 1100px)").matches
      ? ".thread-back"
      : ".thread-close";
    threadPanel.current
      ?.querySelector<HTMLAnchorElement>(control)
      ?.focus({ preventScroll: true });
  }, [topicId]);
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
  function authorName(m: Msg) {
    return m.sender_type === "owner"
      ? "我"
      : m.invocation?.bot_name ||
          (m.sender_id === bot.id
            ? botName
            : reg.find((b) => b.id === m.sender_id)?.display_name) ||
          "Bot";
  }
  function refreshMessages() {
    messages.refresh();
    replies.refresh();
    agent.refresh();
    boundaries.refresh();
    threadBoundaries.refresh();
  }
  function go(target: Msg) {
    const existing = document.getElementById("message-" + target.id);
    if (existing?.getClientRects().length) {
      existing.scrollIntoView({ block: "nearest" });
      existing.focus({ preventScroll: true });
      setHighlight(target.id);
      return;
    }
    const threadId =
      target.thread_id ||
      (topicId && !matchMedia("(max-width: 1100px)").matches ? topicId : "");
    location.hash = href(
      chatLink(conv.id, {
        message: target.id,
        ...(threadId ? { thread: threadId } : {}),
      }),
    );
  }
  function open(id: string) {
    const next = href(chatLink(conv.id, { thread: id }));
    if (next === location.hash || id === topicId) {
      threadPanel.current
        ?.querySelector<HTMLTextAreaElement>(
          ".thread-compose:not([hidden]) textarea",
        )
        ?.focus({ preventScroll: true });
      return;
    }
    if (!topicId)
      opening.current = {
        thread: id,
        top: log.current?.scrollTop ?? 0,
        pageTop: window.scrollY,
      };
    location.hash = next;
    if (!topicId)
      history.replaceState(
        { ...history.state, chatThreadEntry: id },
        "",
        location.href,
      );
  }
  function closeThread(event: ReactMouseEvent<HTMLAnchorElement>) {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey)
      return;
    if (history.state?.chatThreadEntry !== topicId) return;
    event.preventDefault();
    history.back();
  }
  function quoteMessage(message: Msg, inThread: boolean) {
    if (inThread)
      setThreadQuotes((previous) => ({ ...previous, [topicId]: message }));
    else setQuote(message);
    const root = inThread ? threadPanel.current : log.current?.parentElement;
    root
      ?.querySelector<HTMLTextAreaElement>(
        inThread ? ".thread-compose:not([hidden]) textarea" : "textarea",
      )
      ?.focus({ preventScroll: true });
  }
  function thread(msg: Msg) {
    const existing = msg.thread_id || msg.root_thread_id;
    if (existing) {
      open(existing);
      return;
    }
    void command(async () => {
      const from = location.hash;
      const record = await api<{ id: string }>(
        "messages/" + msg.id + "/threads",
        {},
      );
      if (location.hash === from) open(record.id);
      messages.refresh();
    });
  }
  function tile(m: Msg, lane: "main" | "root" | "thread" = "main") {
    const isThread = lane !== "main";
    const owner = m.sender_type === "owner";
    const author = reg.find((b) => b.id === m.sender_id) ?? bot;
    const summary = lane === "main" ? m.thread_summary : undefined;
    const taskId = created[m.id] ?? linkedIds[m.id];
    const state = m.content.generation_state;
    const invocation = m.invocation;
    const blocks =
      m.content_json ??
      (m.content.text ? [{ type: "text" as const, text: m.content.text }] : []);
    return (
      <article
        key={lane + m.id}
        id={(lane === "root" ? "thread-root-" : "message-") + m.id}
        tabIndex={-1}
        className={
          "message " +
          (owner ? "owner" : "bot") +
          (highlight === m.id && lane !== "root" ? " message-highlight" : "")
        }
      >
        {!owner && (
          <span className="chat-author-icon">
            <Avatar bot={author.id === bot.id ? avatar : botDisplay(author)} />
          </span>
        )}
        <div className="author">
          <span>{authorName(m)}</span>
          <time dateTime={m.created_at}>
            {m.delivery_status === "sent" &&
              (m.attachments?.length ? "已提交 · " : "已发送 · ")}
            {time(m.created_at)}
          </time>
        </div>
        {owner && m.reply_to_message_id && (
          <MessageQuote
            conversationId={conv.id}
            id={m.reply_to_message_id}
            target={map.get(m.reply_to_message_id)}
            authorName={authorName}
            go={go}
          />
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
        {!!m.attachments?.length && (
          <MessageAttachments
            attachments={m.attachments}
            onUse={
              archive
                ? undefined
                : (reference) =>
                    referenceToComposer(
                      conv.id,
                      m.thread_id ?? undefined,
                      reference,
                    )
            }
          />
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
                      refreshMessages();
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
                      refreshMessages();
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
          <MessageMenu id={"message-menu-" + lane + "-" + m.id}>
            {!archive && (
              <button type="button" onClick={() => quoteMessage(m, isThread)}>
                <Reply size={15} />
                引用回复
              </button>
            )}
            {(!archive || isThread || m.root_thread_id) && (
              <button
                type="button"
                disabled={busy}
                onClick={() => (isThread ? open(topicId) : thread(m))}
              >
                <MessageSquare size={15} />
                {isThread ? "在 Thread 中继续讨论" : "在 Thread 中讨论"}
              </button>
            )}
            {conv.project_id && !taskId && !archivedConversation && (
              <button
                type="button"
                disabled={
                  busy || !m.content.text || (!!state && state !== "completed")
                }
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
                <CirclePlus size={15} />
                引用为任务
              </button>
            )}
            <button
              type="button"
              disabled={busy || !blocks.length}
              onClick={() =>
                void command(() =>
                  navigator.clipboard.writeText(
                    blocks
                      .map((block) =>
                        block.type === "text"
                          ? block.text
                          : block.type === "mention"
                            ? "@" + block.display_name
                            : "[" + (block.alt_text || "图片") + "]",
                      )
                      .join("\n"),
                  ),
                )
              }
            >
              <Copy size={15} />
              复制消息
            </button>
            {!archive &&
              !owner &&
              m.content.runtime === "dsh" &&
              state === "completed" && (
                <button
                  type="button"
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
          </MessageMenu>
          {taskId && (
            <a className="more" href={href("tasks/" + taskId)}>
              查看关联任务 <ArrowRight size={14} />
            </a>
          )}
        </div>
        {summary && (
          <button
            id={"thread-open-" + summary.id}
            type="button"
            className="thread-summary"
            onClick={() => open(summary.id)}
            aria-expanded={topicId === summary.id}
          >
            <MessageSquare size={16} />
            <span className="thread-summary-body">
              <strong>
                {summary.reply_count
                  ? "讨论 · " + summary.reply_count + " 条回复"
                  : "开始讨论"}
              </strong>
              {summary.latest_reply && (
                <span className="thread-summary-preview">
                  <b>
                    {summary.latest_reply.sender_type === "owner"
                      ? "我"
                      : summary.latest_reply.sender_name}
                  </b>
                  <span>{summary.latest_reply.summary}</span>
                </span>
              )}
              <small>
                最近活动 ·{" "}
                <time dateTime={summary.last_activity_at}>
                  {time(summary.last_activity_at)}
                </time>
              </small>
            </span>
            <ArrowRight size={15} aria-label="打开讨论" />
          </button>
        )}
        {lane !== "root" &&
          artifacts.data
            ?.filter((item) => item.message_id === m.id)
            .map((item) => <ArtifactCard key={item.id} item={item} />)}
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
              {!archivedConversation && agent.state === "ready" && (
                <Tag tone="jade">Agent 就绪</Tag>
              )}
              {archivedConversation && <Tag>已归档</Tag>}
            </div>
            <small title={bot.description}>
              {conv.title} · {conv.project_id ?? organizationScopeName} ·{" "}
              {statusName(bot.lifecycle)}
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
        <div
          ref={log}
          className="messages"
          role="log"
          aria-label="会话消息"
          onScroll={(event) => {
            mainReading.onScroll();
            mainScroll.current.top = event.currentTarget.scrollTop;
          }}
        >
          <div className="message-flow">
            {messages.hasEarlier && (
              <button
                className="load-earlier"
                disabled={messages.loadingEarlier}
                onClick={() => void messages.loadEarlier()}
              >
                {messages.loadingEarlier ? "正在加载历史…" : "加载更早消息"}
              </button>
            )}
            {main ? (
              main.length ? (
                main.map((m, i) => (
                  <div className="message-chunk" key={m.id}>
                    {boundaries.data
                      ?.filter(
                        (b) =>
                          b.start_sequence > (main[i - 1]?.sequence ?? 0) &&
                          b.start_sequence <= m.sequence,
                      )
                      .map((b) => (
                        <ContextDivider key={b.id} boundary={b} />
                      ))}
                    {tile(m)}
                  </div>
                ))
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
            {boundaries.data
              ?.filter((b) => b.start_sequence > (main?.at(-1)?.sequence ?? 0))
              .map((b) => (
                <ContextDivider key={b.id} boundary={b} />
              ))}
          </div>
        </div>
        {mainReading.away && !topicId && (
          <button className="chat-jump-bottom" onClick={mainReading.bottom}>
            {mainReading.hasNew ? "有新回复 · 回到底部" : "回到底部"}
          </button>
        )}
        {(problem || agent.failure) && !topicId && (
          <p className="notice" role="alert">
            {problem || agent.failure}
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
          <>
            <AgentNotice
              state={agent.state}
              action={
                (agent.recoverable ||
                  agent.state === "needs_reset" ||
                  agent.state === "unknown_outcome") && (
                  <button
                    className="button"
                    type="button"
                    disabled={agent.busy || bot.lifecycle !== "active"}
                    onClick={() => {
                      if (agent.state === "unknown_outcome") refreshMessages();
                      else void agent.change(agent.state === "needs_reset");
                    }}
                  >
                    {agent.busy
                      ? "正在连接…"
                      : agent.state === "unknown_outcome"
                        ? "核对结果"
                        : agent.state === "needs_reset"
                          ? "重置 Agent 上下文"
                          : "重试连接"}
                  </button>
                )
              }
            />
            <ChatComposer
              conv={conv}
              bot={bot}
              quote={quote}
              clearQuote={() => setQuote(undefined)}
              connected={messages.connected}
              blocked={
                !messages.data ||
                agent.state === "unknown_outcome" ||
                agent.state === "needs_reset"
              }
              sent={(m) => {
                mainScroll.current.follow = true;
                messages.refresh();
                agent.refresh();
                sent(m);
              }}
            />
          </>
        )}
      </div>
      <section
        ref={threadPanel}
        className="chat-thread"
        aria-label="Thread"
        hidden={!topicId}
      >
        <header className="thread-header">
          <a
            className="icon-button thread-back"
            aria-label="返回主会话"
            href={href(chatLink(conv.id))}
            onClick={closeThread}
          >
            <ArrowLeft size={20} />
          </a>
          <div className="thread-heading">
            <h2>Thread</h2>
            {topic && (
              <small>
                {authorName(topic.root)} ·{" "}
                <time dateTime={topic.root.created_at}>
                  {time(topic.root.created_at)}
                </time>
              </small>
            )}
          </div>
          <a
            className="icon-button thread-close"
            aria-label="关闭 Thread"
            href={href(chatLink(conv.id))}
            onClick={closeThread}
          >
            <X size={20} />
          </a>
        </header>
        {topic ? (
          <>
            <div className="thread-root">
              <div className="thread-root-label">
                <strong>根消息</strong>
                <button
                  type="button"
                  className="text-action"
                  onClick={() => go(topic.root)}
                >
                  在主会话查看 <ArrowRight size={14} />
                </button>
              </div>
              {tile(topic.root, "root")}
            </div>
            <div className="thread-meta">
              <strong>{topic.summary.reply_count} 条回复</strong>
              <div role="status" className="thread-agent">
                {bot.lifecycle === "paused" && (
                  <Tag tone="amber">Bot 已暂停</Tag>
                )}
                {(!threadState || !agentNotices[threadState]) && (
                  <Tag>{sessionLabel}</Tag>
                )}
              </div>
            </div>
            <div
              className="messages"
              role="log"
              aria-label="Thread 回复"
              ref={replyLog}
              onScroll={threadReading.onScroll}
            >
              <div className="message-flow">
                {replies.hasEarlier && (
                  <button
                    className="load-earlier"
                    disabled={replies.loadingEarlier}
                    onClick={() => void replies.loadEarlier()}
                  >
                    {replies.loadingEarlier ? "正在加载历史…" : "加载更早消息"}
                  </button>
                )}
                {discussion?.length ? (
                  discussion.map((m, i) => (
                    <div className="message-chunk" key={m.id}>
                      {threadBoundaries.data
                        ?.filter(
                          (b) =>
                            b.start_sequence >
                              (discussion[i - 1]?.sequence ?? 0) &&
                            b.start_sequence <= m.sequence,
                        )
                        .map((b) => (
                          <ContextDivider key={b.id} boundary={b} />
                        ))}
                      {tile(m, "thread")}
                    </div>
                  ))
                ) : (
                  <State
                    kind="empty"
                    title="还没有 Thread 回复"
                    body="在下方发送消息，开始讨论。"
                  />
                )}
                {threadBoundaries.data
                  ?.filter(
                    (b) =>
                      b.start_sequence > (discussion?.at(-1)?.sequence ?? 0),
                  )
                  .map((b) => (
                    <ContextDivider key={b.id} boundary={b} />
                  ))}
              </div>
            </div>
            {threadReading.away && (
              <button
                className="chat-jump-bottom"
                onClick={threadReading.bottom}
              >
                {threadReading.hasNew ? "有新回复 · 回到底部" : "回到底部"}
              </button>
            )}
            {!archivedConversation && (
              <ThreadContextControls
                topic={topic}
                members={reg}
                changed={refreshMessages}
              />
            )}
            {(problem ||
              replies.error ||
              topic.agent_session?.failure_summary) && (
              <p className="notice thread-notice" role="alert">
                {problem ||
                  replies.error?.message ||
                  topic.agent_session?.failure_summary}
              </p>
            )}
            {archivedConversation && (
              <p className="notice">此会话已归档，讨论仅供查看。</p>
            )}
            {!archivedConversation && (
              <AgentNotice
                state={threadState}
                action={
                  threadState === "unknown_outcome" && (
                    <button
                      className="button"
                      type="button"
                      onClick={refreshMessages}
                    >
                      核对结果
                    </button>
                  )
                }
              />
            )}
          </>
        ) : topicId ? (
          <Pending error={replies.error} retry={replies.refresh} />
        ) : null}
        {/* A closed draft can still be uploading or waiting for its send receipt. */}
        {!archivedConversation &&
          [...new Set([...retainedDrafts, ...(topic ? [topic.id] : [])])].map(
            (id) => (
              <div
                key={id}
                className="thread-compose"
                hidden={id !== topic?.id || id !== topicId}
              >
                <ChatComposer
                  conv={conv}
                  bot={bot}
                  topic={id}
                  quote={threadQuotes[id]}
                  clearQuote={() =>
                    setThreadQuotes((previous) => ({
                      ...previous,
                      [id]: undefined,
                    }))
                  }
                  active={id === topicId}
                  retainDraft={retainDraft}
                  connected={replies.connected}
                  blocked={
                    id !== topicId ||
                    !topic ||
                    runtimeState === "unknown_outcome" ||
                    runtimeState === "needs_reset"
                  }
                  sent={() => {
                    replyScroll.current.follow = true;
                    refreshMessages();
                  }}
                />
              </div>
            ),
          )}
      </section>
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
