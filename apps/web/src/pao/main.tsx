import { createRoot } from "react-dom/client";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowUp,
  ArrowDown,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleCheck,
  Ellipsis,
  History,
  Menu,
  MessageSquare,
  PanelLeftClose,
  Pencil,
  Plus,
  Search,
  Settings2,
  Sparkles,
  Trash2,
  X,
  Zap,
} from "lucide-react";
import "./theme.css";
import {
  api,
  type State,
  type Bot,
  type Conversation,
  type Profile,
} from "./api";
import { Studio, type StudioProps } from "./studio";
import { Modal, Notice, Spinner, useAction } from "./studio/ui";
import { ChatPane, type Jump, flushInputs } from "./Chat";
import { Avatar, Glyph, lead, timeLabel } from "./shared";

type Removal = {
  name: string;
  chats: number;
  threads: number;
  messages: number;
  drafts: number;
  native: number;
  busy: { id: string; state: string; agent: string }[];
  files: null | {
    attachments: number;
    exclusive: number;
    instructions: string[];
    workspaces: string[];
    retained: string[];
    shared: number;
  };
  digest: string;
};
type Hit = {
  id: string;
  conversation_id: string;
  root_id: string;
  snippet: string;
};

function App() {
  const [data, setData] = useState<State>();
  const [selected, setSelected] = useState("");
  const [mode, setMode] = useState<StudioProps["mode"]>();
  const [query, setQuery] = useState("");
  const [folded, setFolded] = useState<string[]>([]);
  const [drawer, setDrawer] = useState(false);
  const [info, setInfo] = useState(false);
  const desktopIntro = useRef<boolean | undefined>(undefined);
  const [notice, setNotice] = useState("");
  const [menu, setMenu] = useState<"more" | "recent">();
  const [recents, setRecents] = useState("");
  const [results, setResults] = useState<Hit[]>([]);
  const [context, setContext] = useState<{
    chat: Conversation;
    x: number;
    y: number;
  }>();
  const [rename, setRename] = useState<Conversation>();
  const [title, setTitle] = useState("");
  const [version, setVersion] = useState<Profile>();
  const [jump, setJump] = useState<Jump & { cid: string }>();
  const [deletion, setDeletion] = useState<{
    id: string;
    plan: Removal;
    final: boolean;
  }>();
  const [pulse, setPulse] = useState(0);
  const [linkLost, setLinkLost] = useState(false);
  const [initialError, setInitialError] = useState("");
  const first = useRef(true);
  const search = useRef<HTMLInputElement>(null);
  const recentSearch = useRef<HTMLInputElement>(null);
  const more = useRef<HTMLButtonElement>(null);
  const touch = useRef<number>(undefined);
  const serial = useRef(0);
  const afterEvent = useRef<number | undefined>(undefined);
  const { run, busy, error, setError } = useAction();
  const refresh = useCallback(async () => {
    const id = ++serial.current;
    const next = await api<State>("/state");
    if (id !== serial.current) return;
    if (first.current) {
      setSelected(next.settings.restore_last ? next.last : "");
      setInfo(window.innerWidth >= 1060 && next.settings.show_intro);
      first.current = false;
    }
    if (next.initialized) afterEvent.current ??= next.cursor;
    setData(next);
    setInitialError("");
  }, []);
  useEffect(() => {
    void refresh().catch((e) => setInitialError(e.message));
  }, [refresh]);
  const bot = data?.bots.find((b) => b.id === selected) ?? data?.bots[0];
  const chats = data?.conversations.filter((c) => c.bot_id === bot?.id) ?? [];
  const tabs = chats.filter((c) => c.visible);
  const active = tabs.find((c) => c.id === bot?.current) ?? tabs[0];
  useEffect(() => {
    if (!data?.initialized) return;
    let cancelled = false,
      lost = false,
      after = afterEvent.current ?? 0,
      timer = 0;
    async function tick() {
      try {
        const events = await api<{ seq: number; kind: string }[]>(
          "/events?after=" + after,
        );
        if (cancelled) return;
        if (lost) {
          await refresh();
          setPulse((v) => v + 1);
          setLinkLost(false);
          lost = false;
        }
        if (events.length) {
          after = events.at(-1)!.seq;
          afterEvent.current = after;
          setPulse((v) => v + 1);
          if (events.some((e) => !["delta", "tool", "usage"].includes(e.kind)))
            await refresh();
        }
      } catch {
        if (!cancelled) {
          lost = true;
          setLinkLost(true);
        }
      } finally {
        if (!cancelled)
          timer = window.setTimeout(tick, document.hidden ? 3000 : 680);
      }
    }
    void tick();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [data?.initialized, refresh]);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 4500);
    return () => clearTimeout(timer);
  }, [notice]);
  useEffect(() => {
    const dismiss = () => {
      setMenu(undefined);
      setContext(undefined);
    };
    function key(e: KeyboardEvent) {
      if (document.querySelector("dialog[open]")) return;
      if (e.key === "Escape") {
        if (menu === "recent") {
          setMenu("more");
          document.getElementById("recent-entry")?.focus();
        } else if (menu) {
          dismiss();
          more.current?.focus();
        } else {
          dismiss();
          setDrawer(false);
          if (window.innerWidth < 1060) setInfo(false);
        }
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setDrawer(true);
        requestAnimationFrame(() => search.current?.focus());
      }
    }
    function outside(e: PointerEvent) {
      if (!(e.target as Element).closest(".menu-zone")) dismiss();
    }
    window.addEventListener("keydown", key);
    window.addEventListener("pointerdown", outside);
    return () => {
      window.removeEventListener("keydown", key);
      window.removeEventListener("pointerdown", outside);
    };
  }, [menu]);
  useEffect(() => {
    if (!bot || !recents.trim()) {
      setResults([]);
      return;
    }
    const controller = new AbortController();
    void api<Hit[]>(
      "/search?bot_id=" + bot.id + "&q=" + encodeURIComponent(recents.trim()),
      undefined,
      controller.signal,
    )
      .then(setResults)
      .catch(() => {});
    return () => controller.abort();
  }, [recents, bot]);
  useEffect(() => {
    if (data?.settings.show_intro === undefined) return;
    const query = window.matchMedia("(min-width:1060px)");
    const update = () => {
      setInfo(
        query.matches && (desktopIntro.current ?? data.settings.show_intro),
      );
      setDrawer(false);
    };
    desktopIntro.current = undefined;
    update();
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, [data?.settings.show_intro]);
  if (!data)
    return (
      <main className="splash">
        {initialError ? (
          <>
            <AlertTriangle />
            {initialError}
            <button
              className="btn"
              onClick={() =>
                void refresh().catch((e) => setInitialError(e.message))
              }
            >
              重新连接
            </button>
          </>
        ) : (
          <Spinner />
        )}
      </main>
    );
  const profile = bot?.published ?? bot?.draft;
  const mobile = () => window.innerWidth < 1060;
  const openStudio = (m: StudioProps["mode"]) => {
    setMode(m);
    setDrawer(false);
    setMenu(undefined);
  };
  function view(action: string, id: string, root = "", bid = bot?.id) {
    return api("/view", {
      action,
      bot_id: bid,
      conversation_id: id,
      root_id: root,
    });
  }
  function choose(b: Bot, chatId?: string, focus?: Jump) {
    setDrawer(false);
    setMenu(undefined);
    setRecents("");
    setContext(undefined);
    if (mobile()) setInfo(false);
    void run(async () => {
      await flushInputs();
      const cid = chatId ?? b.current;
      await view("select", cid, "", b.id);
      if (focus) await view("thread", cid, focus.root, b.id);
      setSelected(b.id);
      setJump(focus ? { ...focus, cid } : undefined);
      await refresh();
    });
  }
  function newChat() {
    if (!bot) return;
    const key = crypto.randomUUID();
    void run(async () => {
      await flushInputs();
      await api("/conversations", { bot_id: bot.id, key });
      setJump(undefined);
      await refresh();
    });
  }
  function openThread(root: string) {
    if (!active) return;
    void run(async () => {
      await flushInputs();
      await view("thread", active.id, root);
      setJump(
        root ? undefined : { root: "", id: active.thread, cid: active.id },
      );
      await refresh();
    });
  }
  function remove(id = "") {
    setMenu(undefined);
    setContext(undefined);
    void run(async () => {
      await flushInputs();
      const plan = await api<Removal>("/removal", {
        bot_id: bot?.id,
        conversation_id: id,
      });
      setDeletion({ id, plan, final: false });
    });
  }
  function confirm() {
    if (!deletion) return;
    if (!deletion.final) {
      setDeletion({ ...deletion, final: true });
      return;
    }
    void run(async () => {
      const result = await api<{ issues: string[] }>("/removal", {
        bot_id: bot?.id,
        conversation_id: deletion.id,
        confirm: deletion.plan.digest,
      });
      setDeletion(undefined);
      setJump(undefined);
      setNotice(
        result.issues.length
          ? "记录已删除，文件待处理 · " + result.issues.join("，")
          : "已删除 PAO 记录，原生记录保留",
      );
      await refresh();
    });
  }
  function openContext(chat: Conversation, x: number, y: number) {
    setContext({
      chat,
      x: Math.max(8, Math.min(x, window.innerWidth - 185)),
      y: Math.min(y, window.innerHeight - 114),
    });
  }
  const plan = deletion?.plan;
  const filter = query.trim().toLocaleLowerCase();
  const available = data.agents.filter(
    (a) => a.available && !data.settings.disabled.includes(a.id),
  );
  return (
    <div className="workbench">
      {drawer && (
        <button
          className="shade left-shade"
          aria-label="收起 Bot 列表"
          onClick={() => setDrawer(false)}
        />
      )}
      <aside className={"library" + (drawer ? " open" : "")}>
        <div className="brand">
          <img src="/pao.svg" alt="" />
          <strong>PAO</strong>
          <span>个人 AI 组织</span>
          <button
            aria-label="收起侧栏"
            className="icon narrow"
            onClick={() => setDrawer(false)}
          >
            <PanelLeftClose />
          </button>
        </div>
        <div className="search">
          <Search />
          <input
            ref={search}
            placeholder="搜索 Bot"
            aria-label="搜索 Bot"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          {query ? (
            <button aria-label="清空搜索" onClick={() => setQuery("")}>
              <X size={14} />
            </button>
          ) : (
            <kbd>⌘ K</kbd>
          )}
        </div>
        <div className="section-title">
          我的 Bot <small>{data.bots.length}</small>
          <button
            className="icon"
            title="创建 Bot"
            aria-label="创建 Bot"
            onClick={() => openStudio("create")}
          >
            <Plus />
          </button>
        </div>
        <div className="bot-list">
          {[...data.settings.groups, { id: "", name: "未分组" }].map((g) => {
            const items = data.bots.filter(
              (b) => (b.published ?? b.draft).group === g.id,
            );
            const visible = items.filter((b) =>
              [b.name, b.slug, g.name, (b.published ?? b.draft).specialty].some(
                (s) => s.toLowerCase().includes(filter),
              ),
            );
            if (!visible.length) return null;
            const hidden = folded.includes(g.id) && !filter;
            return (
              <section key={g.id}>
                <button
                  className="group"
                  aria-expanded={!hidden}
                  onClick={() =>
                    setFolded(
                      hidden
                        ? folded.filter((x) => x !== g.id)
                        : [...folded, g.id],
                    )
                  }
                >
                  {hidden ? <ChevronRight /> : <ChevronDown />}
                  {g.name}
                </button>
                {!hidden &&
                  visible.map((b) => {
                    const i = items.indexOf(b);
                    return (
                      <div
                        className={"bot-item" + (b === bot ? " current" : "")}
                        key={b.id}
                      >
                        <button
                          aria-pressed={bot === b}
                          onClick={() => choose(b)}
                        >
                          <Avatar bot={b} />
                          <span>
                            <b>{b.name}</b>
                            <small>
                              {!b.enabled
                                ? "已停用"
                                : !b.version
                                  ? "尚未发布"
                                  : b.published?.specialty || "@" + b.slug}
                            </small>
                          </span>
                          {data.conversations.some(
                            (c) => c.bot_id === b.id && c.status,
                          ) && <i className="dot" />}
                        </button>
                        {items.length > 1 && (
                          <div className="sort">
                            {[i - 1, i + 1].map(
                              (j) =>
                                items[j] && (
                                  <button
                                    key={j}
                                    title={i > j ? "上移" : "下移"}
                                    aria-label={i > j ? "上移" : "下移"}
                                    onClick={() =>
                                      void run(async () => {
                                        await api("/bots/" + b.id + "/move", {
                                          other: items[j].id,
                                        });
                                        await refresh();
                                      })
                                    }
                                  >
                                    {i > j ? <ArrowUp /> : <ArrowDown />}
                                  </button>
                                ),
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })}
              </section>
            );
          })}
          {data.bots.length === 0 ? (
            <div className="list-hint">
              <span className="dashed-rail" />
              <span>创建后，Bot 会显示在这里</span>
            </div>
          ) : (
            filter && <p className="no-match">没有匹配的 Bot</p>
          )}
        </div>
        <div className="bottom">
          <button onClick={() => openStudio("settings")}>
            <Settings2 size={19} />
            设置
            <span className="grow" />
            <span
              title={available.map((a) => a.name).join("、")}
              className="health"
            >
              {available.length > 0 && <i className="dot" />}
              {available.length ? available.length + " 个连接" : "未连接"}
            </span>
          </button>
        </div>
      </aside>
      <main className="station">
        <header className="bar">
          <button
            className="icon narrow"
            aria-label="我的 Bot"
            onClick={() => setDrawer(true)}
          >
            <Menu />
          </button>
          {bot ? (
            <>
              <Avatar bot={bot} />
              <h1>{bot.name}</h1>
              {bot.version > 0 ? (
                <button
                  className="version"
                  title="查看会话版本"
                  onClick={() =>
                    void run(async () =>
                      setVersion(
                        await api<Profile>(
                          "/bots/" +
                            bot.id +
                            "/versions/" +
                            (active?.version ?? bot.version),
                        ),
                      ),
                    )
                  }
                >
                  {active ? "会话 " : ""}v{active?.version ?? bot.version}
                </button>
              ) : (
                <span className="tag">尚未发布</span>
              )}
              <span className="grow" />
              <button
                className="icon tip"
                data-tip="新建会话"
                aria-label="新建会话"
                disabled={!bot.version || !bot.enabled || busy}
                onClick={newChat}
              >
                <Plus />
              </button>
              <div className="menu-zone">
                <button
                  className="icon tip"
                  ref={more}
                  data-tip="更多"
                  aria-expanded={!!menu}
                  aria-label="更多"
                  onClick={() => {
                    setMenu(menu ? undefined : "more");
                    setRecents("");
                  }}
                >
                  <Ellipsis />
                </button>
                {menu && (
                  <div className="popup bot-menu">
                    <button onClick={() => openStudio("edit")}>
                      <Pencil />
                      编辑 Bot
                    </button>
                    <button onClick={() => remove()}>
                      <Trash2 />
                      删除 Bot
                    </button>
                    <button
                      id="recent-entry"
                      aria-expanded={menu === "recent"}
                      onMouseEnter={() => setMenu("recent")}
                      onClick={() => {
                        setMenu("recent");
                        requestAnimationFrame(() =>
                          recentSearch.current?.focus(),
                        );
                      }}
                    >
                      <History />
                      最近会话
                      <ChevronRight />
                    </button>
                    {menu === "recent" && (
                      <div className="popup recent">
                        <div className="search">
                          <Search />
                          <input
                            placeholder="搜索标题或消息"
                            aria-label="搜索标题或消息"
                            ref={recentSearch}
                            value={recents}
                            onChange={(e) => setRecents(e.target.value)}
                          />
                        </div>
                        {chats
                          .filter((c) =>
                            c.title
                              .toLowerCase()
                              .includes(recents.trim().toLowerCase()),
                          )
                          .map((c) => (
                            <button
                              key={c.id}
                              onClick={() => choose(bot, c.id)}
                            >
                              <span>
                                <b>{c.title}</b>
                                <small>{c.snippet || "暂无消息"}</small>
                              </span>
                              <small>
                                {c.status
                                  ? c.status === "unknown"
                                    ? "待核验"
                                    : "执行中"
                                  : active === c
                                    ? "当前"
                                    : c.visible
                                      ? "已打开"
                                      : "已关闭"}
                                <br />
                                {timeLabel(c.updated)}
                              </small>
                            </button>
                          ))}
                        {results.map((r) => (
                          <button
                            key={r.id}
                            onClick={() =>
                              choose(bot, r.conversation_id, {
                                root: r.root_id,
                                id: r.id,
                              })
                            }
                          >
                            <MessageSquare />
                            <span>
                              {r.root_id ? "讨论串 · " : ""}
                              {r.snippet}
                            </span>
                          </button>
                        ))}
                        {!chats.length && <small>还没有会话</small>}
                      </div>
                    )}
                  </div>
                )}
              </div>
              <span className="divider" />
              <button
                className="icon tip end"
                data-tip={info ? "收起" : "展开"}
                aria-label={info ? "收起" : "展开"}
                onClick={() => {
                  if (!mobile()) desktopIntro.current = !info;
                  setInfo(!info);
                }}
              >
                {info ? <ChevronRight /> : <ChevronLeft />}
              </button>
            </>
          ) : (
            <>
              <MessageSquare size={18} className="muted" />
              <h1>聊天工作站</h1>
            </>
          )}
        </header>
        {tabs.length > 0 && (
          <nav className="tabs" aria-label="会话标签">
            {tabs
              .slice()
              .sort((a, b) => a.tab_order - b.tab_order)
              .map((c) => (
                <div
                  key={c.id}
                  className={c === active ? "chosen" : ""}
                  onContextMenu={(e) => {
                    e.preventDefault();
                    openContext(c, e.clientX, e.clientY);
                  }}
                  onPointerDown={(e) => {
                    if (e.pointerType === "touch")
                      touch.current = window.setTimeout(
                        () => openContext(c, e.clientX, e.clientY),
                        550,
                      );
                  }}
                  onPointerUp={() => clearTimeout(touch.current)}
                  onPointerCancel={() => clearTimeout(touch.current)}
                >
                  <button
                    aria-current={active === c}
                    title={c.title}
                    onKeyDown={(e) => {
                      if (
                        e.key === "ContextMenu" ||
                        (e.key === "F10" && e.shiftKey)
                      ) {
                        e.preventDefault();
                        const box = e.currentTarget.getBoundingClientRect();
                        openContext(c, box.left, box.bottom);
                      }
                    }}
                    onClick={() => choose(bot!, c.id)}
                  >
                    {c.status && <i className="dot" />}
                    <span>{c.title}</span>
                  </button>
                  <button
                    aria-label={"关闭 " + c.title}
                    title="关闭标签"
                    onClick={() =>
                      void run(async () => {
                        await flushInputs();
                        await view("close", c.id);
                        setJump(undefined);
                        await refresh();
                      })
                    }
                  >
                    <X size={14} />
                  </button>
                </div>
              ))}
          </nav>
        )}
        {context && (
          <div
            className="popup fixed menu-zone"
            style={{ left: context.x, top: context.y }}
          >
            <button
              onClick={() => {
                setRename(context.chat);
                setTitle(context.chat.title);
                setContext(undefined);
              }}
            >
              <Pencil />
              重命名
            </button>
            <button className="danger" onClick={() => remove(context.chat.id)}>
              <Trash2 />
              永久删除
            </button>
          </div>
        )}
        {!bot ? (
          <div className="welcome">
            <Glyph />
            <h2>还没有 Bot</h2>
            <p>给你的第一位 AI 搭档取个名字，定义它的角色和工作方式。</p>
            <button
              className="btn primary"
              onClick={() => openStudio("create")}
            >
              <Plus size={18} />
              创建第一个 Bot
            </button>
          </div>
        ) : (
          <ChatPane
            key={[bot.id, active?.id, active?.thread].join("/")}
            {...{
              state: data,
              linkLost,
              bot,
              chat: active,
              root: active?.thread ?? "",
              refresh,
              openThread,
              pulse,
              jump: jump?.cid === active?.id ? jump : undefined,
              edit: () => openStudio("edit"),
              settings: () => openStudio("settings"),
              notify: setNotice,
            }}
          />
        )}
      </main>
      {bot && profile && info && (
        <>
          <button
            className="shade right-shade"
            aria-label="关闭简介"
            onClick={() => setInfo(false)}
          />
          <aside className="bio">
            <button
              aria-label="关闭简介"
              className="icon"
              onClick={() => setInfo(false)}
            >
              <X />
            </button>
            <div className="portrait">
              <Avatar bot={bot} />
            </div>
            <h2>{bot.name}</h2>
            <div className="bio-content">
              <h3>
                <Sparkles />
                角色开场
              </h3>
              <p>
                {bot.published
                  ? lead(profile)
                  : "发布后，这里会显示角色卡的开场。"}
              </p>
              <h3>
                <Zap />
                已绑定技能
              </h3>
              {Object.keys(bot.bindings).length ? (
                <div className="chips">
                  {Object.keys(bot.bindings).map((n) => (
                    <span key={n}>{n}</span>
                  ))}
                </div>
              ) : (
                <small>尚未绑定技能</small>
              )}
            </div>
            <footer>
              <button className="btn" onClick={() => openStudio("edit")}>
                <Pencil size={15} />
                编辑 Bot
              </button>
              <button
                className="btn danger"
                aria-label="删除 Bot"
                title="删除 Bot"
                onClick={() => remove()}
              >
                <Trash2 size={16} />
              </button>
            </footer>
          </aside>
        </>
      )}
      {mode && (
        <Studio
          mode={mode}
          state={data}
          bot={bot}
          conversation={active}
          refresh={refresh}
          notify={setNotice}
          onClose={(id) => {
            setMode(undefined);
            if (id) {
              setSelected(id);
              setQuery("");
              setInfo(!mobile() && data.settings.show_intro);
            }
          }}
          onLocate={(cid, runId) => {
            setMode(undefined);
            if (bot)
              void api<{ root_id: string; reply_id: string }>("/runs/" + runId)
                .then((r) =>
                  choose(bot, cid, { root: r.root_id, id: r.reply_id }),
                )
                .catch((e) => setNotice(e.message));
          }}
        />
      )}
      {rename && (
        <Modal
          title="重命名会话"
          onClose={() => setRename(undefined)}
          actions={
            <button
              className="st-primary"
              disabled={busy || !title.trim()}
              onClick={() =>
                void run(async () => {
                  await api("/view", {
                    action: "rename",
                    bot_id: bot?.id,
                    conversation_id: rename.id,
                    title,
                  });
                  await refresh();
                  setRename(undefined);
                })
              }
            >
              保存
            </button>
          }
        >
          <div className="st-body">
            <input
              data-initial-focus
              aria-label="会话标题"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
            <Notice>{error}</Notice>
          </div>
        </Modal>
      )}
      {version && bot && (
        <Modal title="会话固定版本" onClose={() => setVersion(undefined)}>
          <div className="st-body st-stack">
            {[
              version,
              ...(bot.published && active && active.version !== bot.version
                ? [bot.published]
                : []),
            ].map((p, i) => (
              <div className="facts" key={i}>
                <b>
                  {i ? "新会话" : "当前"} v
                  {i ? bot.version : (active?.version ?? bot.version)} ·{" "}
                  {p.name}
                </b>
                <p>{lead(p)}</p>
                <p>{p.norms?.lead}</p>
                <small>
                  {i
                    ? p.workspace || data.settings.workspace_root
                    : active?.workspace || p.workspace || "继承全局根目录"}
                </small>
                <details>
                  <summary>完整人设</summary>
                  <pre>
                    {JSON.stringify(
                      { cards: p.cards, norms: p.norms },
                      null,
                      2,
                    )}
                  </pre>
                </details>
              </div>
            ))}
          </div>
        </Modal>
      )}
      {deletion && plan && (
        <Modal
          title={deletion.final ? "确认永久删除" : "核对删除范围"}
          icon={AlertTriangle}
          onClose={() => setDeletion(undefined)}
          busy={busy}
          actions={
            <>
              <button onClick={() => setDeletion(undefined)}>取消</button>
              {!plan.busy.length && (
                <button
                  className="st-danger-fill"
                  disabled={busy}
                  onClick={confirm}
                >
                  {deletion.final ? "永久删除" : "继续确认"}
                </button>
              )}
            </>
          }
        >
          <div className="st-body st-stack">
            <b>{plan.name}</b>
            <p>
              {plan.chats} 个会话 · {plan.threads} 个讨论串 · {plan.messages}{" "}
              条消息 · {plan.drafts} 份未发草稿
            </p>
            {plan.files && (
              <>
                <p>
                  {plan.files.attachments} 个附件引用，清理{" "}
                  {plan.files.exclusive} 个独占文件，保留 {plan.files.shared}{" "}
                  个共享文件。
                </p>
                {plan.files.instructions?.map((p) => (
                  <small key={p}>清理受管角色指令 · {p}</small>
                ))}
                {plan.files.workspaces.map((p) => (
                  <small key={p}>受管工作区 · {p}</small>
                ))}
                {plan.files.retained.map((p) => (
                  <small key={p}>保留 · {p}</small>
                ))}
              </>
            )}
            <p>保留 {plan.native} 个原生会话及已有备份。</p>
            {plan.busy.map((r) => (
              <div className="facts" key={r.id}>
                {r.agent} · {r.state === "unknown" ? "待核验" : "执行中"}{" "}
                <button
                  className="btn"
                  onClick={() =>
                    void run(async () => {
                      await api(
                        "/runs/" +
                          r.id +
                          (r.state === "unknown" ? "/verify" : "/stop"),
                        {},
                      );
                      setDeletion(undefined);
                      setNotice("请等待结果确认后重新核对删除范围");
                    })
                  }
                >
                  {r.state === "unknown" ? "核验" : "停止"}
                </button>
              </div>
            ))}
            {deletion.final && (
              <Notice>
                将永久删除以上 PAO 记录及独占受管文件，此操作不可撤销。
              </Notice>
            )}
            <Notice>{error}</Notice>
          </div>
        </Modal>
      )}
      {(notice || error) && !deletion && !rename && (
        <button
          className="toast"
          role="status"
          onClick={() => {
            setError("");
            setNotice("");
          }}
        >
          {error ? <AlertTriangle size={17} /> : <CircleCheck size={17} />}
          {error || notice}
          <X size={14} />
        </button>
      )}
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
