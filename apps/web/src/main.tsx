import {
  lazy,
  Suspense,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowDownLeft,
  ChevronDown,
  ChevronRight,
  Command,
  FlaskConical,
  HardDrive,
  Menu,
  PanelLeft,
  Search,
  UserRound,
  X,
} from "lucide-react";
import { bots, cards, href, nav, tasks } from "./data";
import Overview from "./Overview";
import DemoChatHistory from "./DemoChatHistory";
import Knowledge from "./Knowledge";
import { DemoOrg, DemoOther, DemoTasks, ModeSettings } from "./DemoPages";
import { LocalActivity, LocalOrg, LocalOverview, LocalTasks } from "./Local";
import { Heading, Panel, State, states, type ViewState } from "./ui";
const Modules = lazy(() => import("./Modules"));
import "./style.css";
import "./workbench.css";
const LocalChat = lazy(() => import("./LocalChat"));
const BotStudio = lazy(() => import("./BotStudio"));
const Plugins = lazy(() => import("./Plugins"));
const ProjectsPage = lazy(() => import("./OrganizationSetup").then((module) => ({ default: module.ProjectsPage })));
const DemoPacks = lazy(() => import("./OrganizationSetup").then((module) => ({ default: module.DemoPacks })));
const RuntimeRegistry = lazy(() => import("./RuntimeRegistry"));
const NewBot = lazy(() =>
  import("./BotStudio").then((module) => ({ default: module.NewBot })),
);

type Mode = "demo" | "local";
function readRoute() {
  const direct = /^\/bots\/[^/]+\/studio$/.test(location.pathname)
    ? location.pathname.slice(1) + location.search
    : "";
  const [path, search] = (location.hash.replace(/^#\/?/, "") || direct).split(
    "?",
  );
  const [page, detail = "", subpage = ""] = (path || "overview").split("/");
  return { page, detail, subpage, query: new URLSearchParams(search) };
}
function App() {
  const [route, setRoute] = useState(readRoute);
  const [mode, changeMode] = useState<Mode>(() => {
    try {
      return localStorage.getItem("org-mode") === "demo" ? "demo" : "local";
    } catch {
      return "local";
    }
  });
  const [online, setOnline] = useState(navigator.onLine);
  const [menu, setMenu] = useState(false),
    [search, setSearch] = useState(false),
    [term, setTerm] = useState("");
  const dialog = useRef<HTMLDialogElement>(null),
    menuButton = useRef<HTMLButtonElement>(null),
    sidebar = useRef<HTMLElement>(null);
  const guard = useRef<(() => boolean) | null>(null);
  const lastLocation = useRef(location.href);
  const { page, detail, subpage, query } = route,
    studio = page === "bots" && subpage === "studio",
    runtimeRegistry = page === "plugins" && detail === "runtime-registry",
    current = nav.find((n) => n.id === page);
  const menuItems = nav.filter(
    (item) => mode === "local" || !["plugins", "projects"].includes(item.id),
  );
  useEffect(() => {
    const update = () => {
      if (guard.current && !guard.current()) {
        history.replaceState(null, "", lastLocation.current);
        return;
      }
      lastLocation.current = location.href;
      setRoute(readRoute());
      setSearch(false);
      setMenu(false);
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  useEffect(() => {
    document.title =
      (studio
        ? "Bot Studio"
        : runtimeRegistry
          ? "运行目录"
          : (current?.label ?? "页面不存在")) + " · 个人 AI 组织";
  }, [current, studio, runtimeRegistry]);
  useEffect(() => {
    const update = () => setOnline(navigator.onLine);
    window.addEventListener("online", update);
    window.addEventListener("offline", update);
    return () => {
      window.removeEventListener("online", update);
      window.removeEventListener("offline", update);
    };
  }, []);
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearch((x) => !x);
      }
      if (e.key === "Escape" && menu) {
        setMenu(false);
        menuButton.current?.focus();
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [menu]);
  useEffect(() => {
    if (menu)
      sidebar.current
        ?.querySelector<HTMLElement>('.nav-item[aria-current="page"]')
        ?.focus();
  }, [menu]);
  useEffect(() => {
    if (search) {
      setTerm("");
      dialog.current?.showModal();
    } else dialog.current?.close();
  }, [search]);
  function setMode(m: Mode) {
    changeMode(m);
    try {
      localStorage.setItem("org-mode", m);
    } catch {
      /* Private browsing may limit persistence. */
    }
  }
  const state = query.get("state");
  let content: ReactNode;
  if (state && Object.hasOwn(states, state))
    content = (
      <>
        <Heading title={current?.label ?? "工作区"} />
        <Panel>
          <State
            kind={state as ViewState}
            retry={
              state === "error"
                ? () => {
                    location.hash = "/" + page;
                  }
                : undefined
            }
          />
        </Panel>
      </>
    );
  else if (studio)
    content =
      mode === "local" ? (
        detail === "new" ? (
          <NewBot key={query.get("from") ?? "new"} query={query} />
        ) : (
          <BotStudio key={detail} id={detail} query={query} guard={guard} />
        )
      ) : (
        <>
          <Heading title="Bot Studio" />
          <Panel>
            <State kind="offline" title="请切换到本地服务" />
            <a className="button" href={href("settings")}>
              打开数据模式设置
            </a>
          </Panel>
        </>
      );
  else if (!current)
    content = (
      <>
        <Heading title="页面不存在" />
        <Panel>
          <a className="button" href={href("overview")}>
            返回组织总览
          </a>
        </Panel>
      </>
    );
  else if (page === "settings")
    content = <><ModeSettings mode={mode} setMode={setMode} />{mode === "local" && <DemoPacks />}</>;
  else if (mode === "local") {
    if (!online && page !== "chat")
      content = (
        <>
          <Heading title={current.label} />
          <State kind="offline" title="网络已离线" />
        </>
      );
    else if (page === "overview") content = <LocalOverview />;
    else if (page === "organization") content = <LocalOrg detail={detail} />;
    else if (page === "projects") content = <ProjectsPage />;
    else if (page === "chat")
      content = (
        <LocalChat
          key={query.get("bot") ?? "session"}
          detail={detail}
          query={query}
        />
      );
    else if (page === "tasks")
      content = <LocalTasks detail={detail} query={query} />;
    else if (page === "activity") content = <LocalActivity />;
    else if (page === "plugins")
      content = runtimeRegistry ? <RuntimeRegistry /> : <Plugins />;
    else content = <Modules page={page} detail={detail} query={query} />;
  } else if (page === "overview") content = <Overview />;
  else if (page === "organization")
    content = <DemoOrg detail={detail} key={page + detail} />;
  else if (page === "chat") content = <DemoChatHistory detail={detail} />;
  else if (page === "knowledge") content = <Knowledge detail={detail} />;
  else if (page === "tasks")
    content = <DemoTasks detail={detail} query={query} />;
  else content = <DemoOther key={page} page={page} />;
  const entries = [
    ...menuItems.map((n) => ({ to: n.id, name: n.label, type: "模块" })),
    ...(mode === "demo"
      ? [
          ...tasks.map((t) => ({
            to: "tasks/" + t.id,
            name: t.title,
            type: "演示任务",
          })),
          ...cards.map((c) => ({
            to: "knowledge/" + c.id,
            name: c.title,
            type: "演示知识",
          })),
          ...bots.map((b) => ({
            to: "organization/" + b.id,
            name: b.name,
            type: "演示成员",
          })),
        ]
      : []),
  ]
    .filter((e) => e.name.toLowerCase().includes(term.trim().toLowerCase()))
    .slice(0, 12);
  return (
    <div
      className={"app" + (studio && mode === "local" ? " studio-shell" : "")}
    >
      <a
        className="skip"
        href="#main"
        onClick={(e) => {
          e.preventDefault();
          document.getElementById("main")?.focus();
        }}
      >
        跳到工作区
      </a>
      {menu && (
        <button
          className="nav-scrim"
          aria-label="关闭导航"
          onClick={() => {
            setMenu(false);
            menuButton.current?.focus();
          }}
        />
      )}
      <aside className={"sidebar " + (menu ? "open" : "")} ref={sidebar}>
        <a className="brand" href={href("overview")}>
          <img src="/org.svg" alt="" />
          <div>
            <strong>个人 AI 组织</strong>
            <small>PERSONAL AI ORG</small>
          </div>
        </a>
        <nav aria-label="主导航">
          {["工作台", "组织资产", "管理"].map((g) => (
            <div key={g} className="nav-group">
              <span className="nav-label">{g}</span>
              {menuItems
                .filter((n) => n.group === g)
                .map((n) => (
                  <a
                    key={n.id}
                    href={href(n.id)}
                    onClick={() => setMenu(false)}
                    className={"nav-item " + (page === n.id ? "active" : "")}
                    aria-current={page === n.id ? "page" : undefined}
                  >
                    <n.icon size={18} />
                    <span>{n.label}</span>
                    {n.id === "approvals" && mode === "demo" && (
                      <i className="nav-count">1</i>
                    )}
                  </a>
                ))}
            </div>
          ))}
        </nav>
        <div className="owner">
          <span>
            <UserRound size={18} />
          </span>
          <div>
            <strong>工作区所有者</strong>
            <small>Owner</small>
          </div>
        </div>
      </aside>
      <main id="main" tabIndex={-1}>
        <header className="topbar">
          <button
            ref={menuButton}
            className="icon-button mobile-menu"
            onClick={() => setMenu(!menu)}
            aria-label="打开导航"
          >
            <Menu size={20} />
          </button>
          <div className="crumb">
            <PanelLeft size={16} />
            <span>个人工作区</span>
            <ChevronRight size={13} />
            <b>{current?.label ?? "详情"}</b>
          </div>
          <div className="top-actions">
            <button
              className="search-button"
              onClick={() => setSearch(true)}
              aria-label="搜索工作区"
            >
              <Search size={15} />
              <span>搜索工作区</span>
              <kbd>
                <Command size={10} /> K
              </kbd>
            </button>
            <a className={"mode-badge " + mode} href={href("settings")}>
              {mode === "demo" ? (
                <FlaskConical size={13} />
              ) : (
                <HardDrive size={13} />
              )}
              <span>{mode === "demo" ? "DEMO 演示" : "本地服务"}</span>
              <ChevronDown size={12} />
            </a>
          </div>
        </header>
        <div className={"content page-" + page}>
          <Suspense fallback={<State kind="loading" />}>{content}</Suspense>
        </div>
      </main>
      <dialog
        ref={dialog}
        className="search-dialog"
        onClose={() => setSearch(false)}
        onClick={(e) => {
          if (e.target === dialog.current) setSearch(false);
        }}
        aria-label="搜索工作区"
      >
        <div className="search-input">
          <Search size={20} />
          <input
            aria-label="搜索词"
            autoFocus
            placeholder="搜索页面或演示记录…"
            value={term}
            onChange={(e) => setTerm(e.target.value)}
          />
          <button
            className="icon-button"
            onClick={() => setSearch(false)}
            aria-label="关闭搜索"
          >
            <X size={17} />
          </button>
        </div>
        <div className="search-results">
          {entries.length ? (
            entries.map((e) => (
              <a key={e.to} href={href(e.to)} onClick={() => setSearch(false)}>
                <span>{e.name}</span>
                <small>{e.type}</small>
                <ArrowDownLeft size={14} />
              </a>
            ))
          ) : (
            <State kind="empty" title="没有匹配结果" />
          )}
        </div>
      </dialog>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
