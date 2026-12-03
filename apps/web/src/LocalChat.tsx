import { ChatAgentContext, useChatAgent } from "./AgentPanels";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Cable, ChevronRight, MessageSquare, Search, X } from "lucide-react";
import {
  api,
  DSH_DEFAULT_MODEL,
  DSH_DEFAULT_PERMISSION,
  dshPermissionNames,
  dshReady,
  organizationScopeName,
  useData,
  type Conv,
  type DshSettings,
  type LocalBot,
} from "./core-client";
import { Avatar, Info, Panel, Section, State } from "./ui";
import {
  asValues,
  profileActiveRole,
  profileModelSelection,
  profileAvatarSrc,
  profileIdentity,
  profileRoleDescription,
  profileRoleSections,
  profileRoleTags,
  type Version,
} from "./bot-profile";
import { href } from "./data";
import { Pending, botDisplay, statusName } from "./local-display";
import RichText from "./RichText";
import ChatTimeline from "./ChatTimeline";
import { BotMenu, ChatCreateMenu } from "./ChatMenus";
import "./local-chat.css";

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
  const { modelRef, permissionMode } = profileModelSelection(
    formProfile.data?.profile,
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
      location.hash = href("chat/" + c.id);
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
                      href={href("chat/" + c.id)}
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
            <ChatTimeline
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
