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
import { Feedback, Heading, Panel, State, states, type ViewState } from "./ui";
import { readSaved, saveLocal } from "./draft-storage";
import { ConfirmationProvider } from "./Confirmation";
import { ServiceStatus, useServiceStatus } from "./ServiceStatus";
const Modules = lazy(() => import("./Modules"));
const CapabilityCenter = lazy(() => import("./CapabilityCenter"));
import "./style.css";
import "./design-system.css";
import "./workbench.css";
const LocalChat = lazy(() => import("./LocalChat"));
const BotStudio = lazy(() => import("./BotStudio"));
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
  const service = useServiceStatus(mode === "local" && online);
  const [menu, setMenu] = useState(false),
    [search, setSearch] = useState(false),
    [term, setTerm] = useState("");
  const dialog = useRef<HTMLDialogElement>(null),
    menuButton = useRef<HTMLButtonElement>(null),
    sidebar = useRef<HTMLElement>(null);
  const guard = useRef<(() => boolean) | null>(null);
  const lastLocation = useRef(location.href);
  const localReturn = useRef(readSaved<string>("pao-local-return"));
  const { page, detail, subpage, query } = route,
    studio = page === "bots" && subpage === "studio",
    current = nav.find((n) => n.id === page);
  const menuItems = nav.filter(
    (item) => mode === "local" || !["runtime", "projects", "skills", "capabilities"].includes(item.id),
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
      if (sidebar.current?.contains(document.activeElement))
        requestAnimationFrame(() => document.getElementById("main")?.focus());
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  useEffect(() => {
    document.title =
      (studio
        ? "Bot Studio"
        : (current?.label ?? "页面不存在")) + " · 个人 AI 组织";
  }, [current, studio]);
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
      if (!menu && (e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearch((x) => !x);
      }
      if (e.key === "Escape" && menu) {
        setMenu(false);
        requestAnimationFrame(() => menuButton.current?.focus());
      }
      if (e.key === "Tab" && menu) {
        const links = sidebar.current?.querySelectorAll<HTMLElement>("a[href], button:not([disabled])");
        if (!links?.length) return;
        const first = links[0], last = links[links.length - 1];
        if (e.shiftKey ? document.activeElement === first : document.activeElement === last) {
          e.preventDefault();
          (e.shiftKey ? last : first).focus();
        }
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [menu]);
  useEffect(() => {
    if (menu)
      (sidebar.current?.querySelector<HTMLElement>('.nav-item[aria-current="page"]') ??
        sidebar.current?.querySelector<HTMLElement>("a[href]"))?.focus();
  }, [menu]);
  useEffect(() => {
    const desktop = matchMedia("(min-width: 761px)");
    const closeDrawer = () => { if (desktop.matches) setMenu(false); };
    desktop.addEventListener("change", closeDrawer);
    return () => desktop.removeEventListener("change", closeDrawer);
  }, []);
  useEffect(() => {
    if (search) {
      setTerm("");
      dialog.current?.showModal();
    } else dialog.current?.close();
  }, [search]);
  useEffect(() => {
    if (mode === "local" && page !== "settings" && location.hash.startsWith("#/")) {
      localReturn.current = location.hash;
      saveLocal("pao-local-return", location.hash);
    }
  }, [mode, page, detail, subpage, query]);
  function setMode(m: Mode) {
    if (m === mode) return;
    changeMode(m);
    try {
      localStorage.setItem("org-mode", m);
    } catch {
      /* Private browsing may limit persistence. */
    }
    const back = localReturn.current;
    location.hash = m === "demo" ? href("overview") : back?.startsWith("#/") ? back : href("settings");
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
          <NewBot key={JSON.stringify([query.get("from"), query.getAll("project")])} query={query} />
        ) : (
          <BotStudio key={detail} id={detail} query={query} guard={guard} />
        )
      ) : (
        <>
          <Heading title="Bot Studio" />
          <Panel>
            <State kind="offline" title="Bot Studio 使用本地数据"
              actions={<button type="button" className="button" onClick={() => setMode("local")}>返回本地工作区</button>} />
          </Panel>
        </>
      );
  else if (!current)
    content = (
      <>
        <Heading title="页面不存在" />
        <Panel>
          <State kind="missing" title="找不到这个页面"
            actions={<a className="button" href={href("overview")}>返回组织总览</a>} />
        </Panel>
      </>
    );
  else if (page === "settings")
    content = <><ModeSettings mode={mode} setMode={setMode} />{mode === "local" && <><ServiceStatus health={service} /><DemoPacks /></>}</>;
  else if (mode === "local") {
    if (page === "overview") content = <LocalOverview />;
    else if (page === "organization") content = <LocalOrg detail={detail} />;
    else if (page === "projects") content = <ProjectsPage detail={detail} />;
    else if (page === "chat")
      content = (
        <LocalChat
          key={JSON.stringify([query.get("bot"), query.getAll("project")])}
          detail={detail}
          query={query}
        />
      );
    else if (page === "tasks")
      content = <LocalTasks detail={detail} query={query} />;
    else if (page === "activity") content = <LocalActivity />;
    else if (page === "runtime") content = <RuntimeRegistry returnTo={query.get("return")} />;
    else if (page === "capabilities") content = <CapabilityCenter query={query} />;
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
        inert={menu}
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
          tabIndex={-1}
          onClick={() => {
            setMenu(false);
            requestAnimationFrame(() => menuButton.current?.focus());
          }}
        />
      )}
      <aside id="workspace-navigation" className={"sidebar " + (menu ? "open" : "")} ref={sidebar}
        role={menu ? "dialog" : undefined} aria-label={menu ? "工作区导航" : undefined} aria-modal={menu || undefined}>
        {menu && <button type="button" className="icon-button nav-close" aria-label="收起导航"
          onClick={() => {
            setMenu(false);
            requestAnimationFrame(() => menuButton.current?.focus());
          }}><X size={19} /></button>}
        <a className="brand" href={href("overview")}>
          <img src="/org.svg" alt="" />
          <div>
            <strong>个人 AI 组织</strong>
            <small>PERSONAL AI ORG</small>
          </div>
        </a>
        <nav aria-label="主导航">
          {[...new Set(menuItems.map((item) => item.group))].map((g) => (
            <div key={g} className="nav-group">
              <span className="nav-label">{g}</span>
              {menuItems
                .filter((n) => n.group === g)
                .map((n) => (
                  <a
                    key={n.id}
                    href={href(n.id)}
                    onClick={() => {
                      if (menu && page === n.id) {
                        setMenu(false);
                        requestAnimationFrame(() => menuButton.current?.focus());
                      }
                    }}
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
      <main id="main" tabIndex={-1} inert={menu}>
        <header className="topbar">
          <button
            ref={menuButton}
            className="icon-button mobile-menu"
            onClick={() => setMenu(!menu)}
            aria-label="打开导航"
            aria-expanded={menu}
            aria-controls="workspace-navigation"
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
              aria-label="跳转到页面"
            >
              <Search size={15} />
              <span>跳转到页面</span>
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
              <span>{mode === "demo" ? "DEMO 演示" : !online || service.error ? "本地服务离线" : "本地服务"}</span>
              <ChevronDown size={12} />
            </a>
          </div>
        </header>
        {mode === "demo" && <div className="workspace-banner">
          <Feedback>静态演示使用示例组织。
            <button type="button" className="text-action" onClick={() => setMode("local")}>返回本地工作区</button>
          </Feedback>
        </div>}
        {mode === "local" && !online && page !== "chat" && <div className="workspace-banner">
          <Feedback kind="warning">网络已离线，当前页面和草稿仍可查看。联网后会重新读取。</Feedback>
        </div>}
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
        aria-label="跳转到页面"
      >
        <div className="search-input">
          <Search size={20} />
          <input
            aria-label="搜索词"
            autoFocus
            placeholder={mode === "demo" ? "搜索页面或演示记录…" : "输入页面名称…"}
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
            <State kind="empty" title="没有匹配的页面" body="可按导航中的页面名称搜索。"
              actions={<button type="button" className="button" onClick={() => {
                setTerm("");
                dialog.current?.querySelector("input")?.focus();
              }}>清空搜索</button>} />
          )}
        </div>
      </dialog>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(
  <ConfirmationProvider><App /></ConfirmationProvider>,
);
