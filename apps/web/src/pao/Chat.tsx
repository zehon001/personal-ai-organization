import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import {
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  AtSign,
  ChevronDown,
  ChevronRight,
  CircleAlert,
  Copy,
  Download,
  FileText,
  FileUp,
  Image as ImageIcon,
  Layers,
  MessageSquareText,
  Paperclip,
  Pencil,
  Plus,
  RefreshCw,
  Reply,
  ScanEye,
  ShieldCheck,
  Check,
  Monitor,
  Settings2,
  SquareTerminal,
  Zap,
  Square,
  Undo2,
  X,
} from "lucide-react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  api,
  type Agent,
  type Attachment,
  type Bot,
  type Conversation,
  type Draft,
  type Message,
  type Preview,
  type RecordDetail,
  type Scope,
  type Selection,
  type State,
  type Timeline,
} from "./api";
import { agents, Delivery, grants, statuses } from "./Delivery";
import { ModelPicker, modelName } from "./ModelPicker";
import { effortLabel } from "./effort";
import { Avatar, timeLabel } from "./shared";
import { Modal, sizeLabel, Spinner, useAction } from "./studio/ui";

export type Jump = { root: string; id: string };
type Props = {
  linkLost: boolean;
  state: State;
  bot: Bot;
  chat?: Conversation;
  root: string;
  refresh: () => Promise<void>;
  openThread: (root: string) => void;
  pulse: number;
  jump?: Jump;
  edit: () => void;
  settings: () => void;
  notify: (message: string) => void;
};
type Pop = "tools" | "mention" | "model" | "agent" | "permission";
type Plan = {
  selection: Selection;
  excluded: string[];
  retry: string;
  revision: number;
  rebuild: boolean;
};
type Failed = { name: string; error: string; file: File };
const writers = new Map<string, () => Promise<void>>();
export async function flushInputs() {
  await Promise.all([...writers.values()].map((save) => save()));
}
const filePath = (bot: Bot, file: Attachment) =>
  "/api/bots/" + bot.id + "/attachments/" + file.id;
const diff = (a: Selection, b: Selection) =>
  a.agent !== b.agent ||
  a.identity !== b.identity ||
  a.effort !== b.effort ||
  a.model !== b.model ||
  a.permission !== b.permission;
function recommend(a: Agent): Selection {
  const model = a.models[0];
  return {
    agent: a.id,
    identity: a.identity,
    model: model?.id ?? "",
    effort: model?.efforts[0] ?? "",
    permission: a.permissions.includes("read") ? "read" : "",
  };
}

export function ChatPane(props: Props) {
  const { bot, chat, root, pulse } = props;
  const [page, setPage] = useState<Timeline>();
  const [error, setError] = useState("");
  const ref = useRef(0);
  const cid = chat?.id ?? "";
  const load = useCallback(async () => {
    const n = ++ref.current;
    const query = new URLSearchParams({
      bot_id: bot.id,
      conversation_id: cid,
      root_id: root,
    });
    const next = await api<Timeline>("/timeline?" + query);
    if (n === ref.current) {
      setPage(next);
      setError("");
    }
  }, [bot.id, cid, root]);
  useEffect(() => {
    void load().catch((e) => setError(e.message));
  }, [load, pulse]);
  if (!page)
    return (
      <div className="splash">
        {error ? (
          <button onClick={() => void load()}>{error} · 重试</button>
        ) : (
          <Spinner />
        )}
      </div>
    );
  return <Work {...props} page={page} reload={load} />;
}

function Work({
  state,
  linkLost,
  bot,
  chat,
  root,
  refresh,
  openThread,
  jump,
  edit,
  settings,
  notify,
  page,
  reload,
}: Props & { page: Timeline; reload: () => Promise<void> }) {
  const [draft, setDraft] = useState(page.draft);
  const [popup, setPopup] = useState<Pop>();
  const [delivery, setDelivery] = useState<Preview | RecordDetail>();
  const [file, setFile] = useState<Attachment>();
  const [earlier, setEarlier] = useState<Message[]>([]);
  const [more, setMore] = useState(page.more);
  const [later, setLater] = useState(false);
  const [latest, setLatest] = useState(false);
  const [uploading, setUploading] = useState(0);
  const [failures, setFailures] = useState<Failed[]>([]);
  const [online, setOnline] = useState(navigator.onLine);
  const [saveError, setSaveError] = useState("");
  const [drag, setDrag] = useState(false);
  const [now, setNow] = useState(Date.now());
  const [returnTo, setReturnTo] = useState("");
  const { run, error, busy, setError } = useAction();
  const query = useRef<Plan | undefined>(undefined);
  const proposalKey = useRef("");
  const box = useRef<HTMLTextAreaElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const flow = useRef<HTMLDivElement>(null);
  const dirty = useRef(false);
  const current = useRef(page.draft);
  const writing = useRef(Promise.resolve());
  const timer = useRef(0);
  const sticky = useRef(true);
  const menu = useRef<HTMLDivElement>(null);
  const scope: Scope = {
    bot_id: bot.id,
    conversation_id: chat?.id ?? "",
    root_id: root,
  };
  const url = new URLSearchParams({ ...scope }).toString();
  const localKey = "pao:" + state.installation + ":" + url;
  const available = state.agents.filter(
    (a) => a.available && !state.settings.disabled.includes(a.id),
  );
  const previous = page.recent;
  const known =
    previous &&
    available.find(
      (a) =>
        a.id === previous.agent &&
        a.identity === previous.identity &&
        a.permissions.includes("read") &&
        a.models.some(
          (m) =>
            m.id === previous.model &&
            (!m.efforts.length || m.efforts.includes(previous.effort)),
        ),
    );
  const suggested =
    known && previous
      ? { ...previous, permission: "read" }
      : available.length === 1 && available[0].permissions.includes("read")
        ? recommend(available[0])
        : null;
  const choice = draft.selection ?? page.active ?? suggested;
  const agent = available.find(
    (a) => a.id === choice?.agent && a.identity === choice?.identity,
  );
  const model = agent?.models.find((m) => m.id === choice?.model);
  const pending = !!page.active && !!choice && diff(choice, page.active);
  const executing = page.run;
  const unknown = executing?.state === "unknown";
  const incompatible =
    agent &&
    draft.files.find((f) => {
      const type = f.mime.startsWith("image/")
        ? "image"
        : f.mime.startsWith("text/") && /\.(txt|md)$/.test(f.name)
          ? "text"
          : "file";
      return (
        !agent.attachments.includes(type) ||
        (agent.id === "desktop" && (f.size > 65536 || f.name.length > 120))
      );
    });
  const disabled = linkLost
    ? "本机连接中断，正在尝试恢复"
    : incompatible
      ? "当前连接无法接收 " + incompatible.name + "，请移除附件或更换连接"
      : !bot.enabled
        ? "已停用"
        : !bot.published
          ? "保存人设并发布后即可发送"
          : !online
            ? "网络已断开"
            : !choice
              ? "请选择可用的 Agent"
              : !agent
                ? "原连接不可用，请检查或更换连接"
                : !model
                  ? "请重新选择模型"
                  : !agent.permissions.includes(choice.permission)
                    ? "请选择权限"
                    : failures.length
                      ? "移除或重试失败的附件"
                      : uploading
                        ? "正在准备附件"
                        : saveError;
  const ready =
    !disabled &&
    !busy &&
    !executing &&
    !!(draft.text.trim() || draft.files.length);
  const messages = later
    ? earlier
    : [
        ...earlier.filter((m) => !page.messages.some((x) => x.id === m.id)),
        ...page.messages,
      ];
  const quote = [page.root, ...messages].find((m) => m?.id === draft.quote);
  const sendFiles = useRef<AbortController[]>([]);
  const flush = useCallback(async () => {
    clearTimeout(timer.current);
    const save = async () => {
      if (!dirty.current) return;
      const item = current.current;
      try {
        const updated = await api<Draft>("/draft", {
          ...Object.fromEntries(new URLSearchParams(url)),
          ...item,
          files: item.files.map((f) => f.id),
        });
        dirty.current = current.current !== item;
        current.current = { ...current.current, revision: updated.revision };
        setSaveError("");
      } catch (e) {
        setSaveError(String(e));
        throw e;
      }
    };
    writing.current = writing.current.catch(() => {}).then(save);
    return writing.current;
  }, [url]);
  function change(patch: Partial<Draft>) {
    const next = { ...current.current, selection: choice, ...patch };
    current.current = next;
    dirty.current = true;
    setDraft(next);
    setError("");
    clearTimeout(timer.current);
    timer.current = window.setTimeout(() => void flush().catch(() => {}), 180);
  }
  useEffect(() => {
    writers.set(url, flush);
    const save = () => void flush().catch(() => {});
    const offline = () => setOnline(navigator.onLine);
    window.addEventListener("pagehide", save);
    window.addEventListener("online", offline);
    window.addEventListener("offline", offline);
    const uploads = sendFiles.current;
    return () => {
      writers.delete(url);
      save();
      uploads.forEach((c) => c.abort());
      window.removeEventListener("pagehide", save);
      window.removeEventListener("online", offline);
      window.removeEventListener("offline", offline);
    };
  }, [url, flush]);
  useEffect(() => {
    if (!executing) return;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [executing]);
  useLayoutEffect(() => {
    if (box.current) {
      box.current.style.height = "0px";
      box.current.style.height =
        Math.min(180, Math.max(58, box.current.scrollHeight)) + "px";
    }
  }, [draft.text]);
  useLayoutEffect(() => {
    const area = flow.current!;
    const saved = sessionStorage.getItem(localKey);
    if (saved !== null) {
      area.scrollTop = Number(saved);
      sticky.current = false;
    } else area.scrollTop = area.scrollHeight;
    box.current?.setSelectionRange(
      current.current.cursor,
      current.current.cursor,
    );
  }, [localKey]);
  useLayoutEffect(() => {
    if (!flow.current) return;
    if (sticky.current) flow.current.scrollTop = flow.current.scrollHeight;
    else setLatest(true);
  }, [page.messages]);
  const locate = useCallback(
    async (id: string) => {
      if (!id) return;
      const show = () => {
        const el =
          document.getElementById("message-" + id) ??
          flow.current?.querySelector<HTMLElement>(
            '[data-run="' + CSS.escape(id) + '"]',
          );
        if (!el) return false;
        el.scrollIntoView({ block: "center" });
        el.focus({ preventScroll: true });
        el.classList.add("highlight");
        window.setTimeout(() => el.classList.remove("highlight"), 1600);
        return true;
      };
      if (id === root) {
        flow.current?.parentElement
          ?.querySelector<HTMLElement>(".thread-head")
          ?.focus();
        return;
      }
      if (!show()) {
        const result = await api<Timeline>(
          "/timeline?" + url + "&anchor=" + encodeURIComponent(id),
        );
        setEarlier(result.messages);
        setLater(true);
        setMore(result.more);
        setLatest(true);
        requestAnimationFrame(show);
      }
    },
    [url, root],
  );
  useEffect(() => {
    if (jump && jump.root === root)
      void locate(jump.id).catch((e) => notify(e.message));
  }, [jump, root, locate, notify]);
  async function older() {
    const history = await api<Timeline>(
      "/timeline?" + url + "&before=" + messages[0].seq,
    );
    const area = flow.current!,
      h = area.scrollHeight;
    setEarlier([...history.messages, ...earlier]);
    setMore(history.more);
    requestAnimationFrame(() => (area.scrollTop += area.scrollHeight - h));
  }
  useLayoutEffect(() => {
    const popupNode = menu.current;
    if (!popupNode || !popup) return;
    const composer = popupNode.parentElement!;
    const target = popup === "mention" ? "tools" : popup;
    const button = composer.querySelector<HTMLButtonElement>(
      '[data-picker="' + target + '"]',
    );
    if (!button) {
      setPopup(undefined);
      return;
    }
    const position = () => {
      const base = composer.getBoundingClientRect();
      const anchor = button.getBoundingClientRect();
      // A multi-line draft can move the composer's top without moving its controls.
      const gap = 8;
      const x =
        popup === "model"
          ? anchor.right - popupNode.offsetWidth
          : anchor.left + (anchor.width - popupNode.offsetWidth) / 2;
      const left = x - base.left - composer.clientLeft;
      popupNode.style.left =
        Math.max(
          gap,
          Math.min(left, composer.clientWidth - popupNode.offsetWidth - gap),
        ) + "px";
      const bottom = base.top + composer.clientTop + composer.clientHeight;
      popupNode.style.bottom = bottom - anchor.top + gap + "px";
      popupNode.style.maxHeight =
        Math.max(0, Math.min(anchor.top - gap - 10, 360)) + "px";
    };
    position();
    if (button.matches(":focus-visible")) {
      popupNode
        .querySelector<HTMLElement>('button:enabled,input[type="range"]')
        ?.focus({ preventScroll: true });
    }
    const observer = new ResizeObserver(position);
    observer.observe(composer);
    observer.observe(button);
    observer.observe(popupNode);
    const dismiss = (event: Event) => {
      const path = event.composedPath();
      if (!path.includes(popupNode) && !path.includes(button))
        setPopup(undefined);
    };
    const escape = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setPopup(undefined);
      button.focus({ preventScroll: true });
    };
    document.addEventListener("pointerdown", dismiss, true);
    document.addEventListener("focusin", dismiss, true);
    window.addEventListener("resize", position);
    window.addEventListener("keydown", escape);
    return () => {
      observer.disconnect();
      document.removeEventListener("pointerdown", dismiss, true);
      document.removeEventListener("focusin", dismiss, true);
      window.removeEventListener("resize", position);
      window.removeEventListener("keydown", escape);
    };
  }, [popup]);
  function pop(p: Pop) {
    setPopup(
      popup === p || (p === "tools" && popup === "mention") ? undefined : p,
    );
  }
  function pick(a: Agent) {
    const old = page.active;
    change({
      selection:
        old && a.id === old.agent && a.identity === old.identity
          ? old
          : recommend(a),
    });
    setPopup(undefined);
  }
  async function upload(files: File[]) {
    for (const file of files) {
      const form = new FormData();
      form.append("file", file);
      const ctrl = new AbortController();
      sendFiles.current.push(ctrl);
      setUploading((x) => x + 1);
      try {
        const item = await api<Attachment>(
          "/bots/" +
            bot.id +
            "/attachments?conversation_id=" +
            scope.conversation_id,
          form,
          ctrl.signal,
        );
        change({ files: [...current.current.files, item] });
      } catch (e) {
        if (!ctrl.signal.aborted)
          setFailures((prev) => [
            ...prev,
            { name: file.name, error: String(e), file },
          ]);
      } finally {
        setUploading((x) => x - 1);
        const ix = sendFiles.current.indexOf(ctrl);
        if (ix >= 0) sendFiles.current.splice(ix, 1);
      }
    }
  }
  function selectFiles(image: boolean) {
    const input = picker.current!;
    input.accept = image ? "image/png,image/jpeg,image/webp,image/gif" : "";
    input.click();
    setPopup(undefined);
  }
  async function send(p: Preview, authorized: boolean) {
    const plan = query.current!;
    const data = {
      ...scope,
      ...plan,
      key: proposalKey.current,
      digest: p.digest,
      expires: p.expires,
      authorized,
    };
    type Receipt = { conversation_id: string };
    let result: Receipt;
    try {
      result = await api<Receipt>("/send", data);
    } catch (e) {
      // The local service may have committed before the browser lost its response.
      // Only query the original receipt, never send another prompt here.
      if (!(e instanceof TypeError)) throw e;
      const stored = await api<Receipt | null>("/send/status", data).catch(
        () => null,
      );
      if (!stored)
        throw new Error(
          "尚未核对本机接单结果。请恢复连接后刷新会话，核对原请求。",
        );
      result = stored;
    }
    if (current.current.revision === plan.revision && !dirty.current) {
      current.current = {
        ...current.current,
        text: "",
        quote: "",
        files: [],
        mentions: [],
        cursor: 0,
        selection: p.selection,
        revision: plan.revision + 1,
      };
      setDraft(current.current);
    }
    setDelivery(undefined);
    sticky.current = true;
    setEarlier([]);
    setLater(false);
    setLatest(false);
    if (chat?.id === result.conversation_id) await reload();
    requestAnimationFrame(() => box.current?.focus());
    await refresh();
  }
  async function preview(
    show: boolean,
    excluded: string[] = [],
    rebuild = false,
    retry = "",
  ) {
    if (!choice || disabled || (!ready && !retry && !delivery)) return;
    await flush();
    const plan = {
      selection: choice,
      revision: current.current.revision,
      excluded,
      rebuild,
      retry,
    };
    query.current = plan;
    proposalKey.current = crypto.randomUUID();
    const p = await api<Preview>("/preview", { ...scope, ...plan });
    if (
      show ||
      p.switching ||
      choice.permission !== "read" ||
      retry ||
      p.files.length
    )
      setDelivery(p);
    else await send(p, false);
  }
  function compose(e: KeyboardEvent) {
    if (
      e.key === "Enter" &&
      !e.shiftKey &&
      !e.nativeEvent.isComposing &&
      e.keyCode !== 229
    ) {
      e.preventDefault();
      if (ready) void run(() => preview(false));
    }
  }
  async function details(id: string) {
    setDelivery(await api<RecordDetail>("/runs/" + id));
  }
  function goLatest() {
    setEarlier([]);
    setMore(page.more);
    setLater(false);
    setLatest(false);
    sticky.current = true;
    setReturnTo("");
    requestAnimationFrame(() => {
      flow.current!.scrollTop = flow.current!.scrollHeight;
    });
  }
  function attach(f: Attachment) {
    if (!current.current.files.some((x) => x.id === f.id))
      change({ files: [...current.current.files, f] });
    setFile(undefined);
  }
  const total = page.usage?.total ?? 0;
  const percent = total ? Math.round((page.usage!.used * 100) / total) : 0;
  const usage = total
    ? "已用 " +
      percent +
      "%，剩余 " +
      (100 - percent) +
      "% · " +
      page.usage!.used +
      " / " +
      total +
      " tokens"
    : "上下文用量未知";
  return (
    <section
      className={"chat" + (drag ? " dragging" : "")}
      onDragOver={(e) => {
        e.preventDefault();
        setDrag(true);
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node)) setDrag(false);
      }}
      onDrop={(e) => {
        e.preventDefault();
        setDrag(false);
        void upload([...e.dataTransfer.files]);
      }}
    >
      {page.root && (
        <div tabIndex={-1} className="thread-head">
          <button
            className="icon"
            title="返回根消息"
            aria-label="返回根消息"
            onClick={() => openThread("")}
          >
            <ArrowLeft />
          </button>
          <b>讨论串</b>
          <span>{page.root.content || "附件消息"}</span>
          <button
            className="icon"
            aria-label="引用根消息"
            onClick={() => change({ quote: root })}
          >
            <Reply />
          </button>
        </div>
      )}
      <div
        className="flow"
        ref={flow}
        onScroll={(e) => {
          const el = e.currentTarget;
          sticky.current =
            el.scrollHeight - el.scrollTop - el.clientHeight < 60 && !later;
          if (sticky.current) {
            sessionStorage.removeItem(localKey);
            setLatest(false);
          } else sessionStorage.setItem(localKey, String(el.scrollTop));
        }}
      >
        {!messages.length ? (
          <div className="quiet">
            <span className="halo">
              <Avatar bot={bot} />
            </span>
            <h2>
              {!bot.enabled
                ? "Bot 已停用"
                : !bot.version
                  ? "为 " + bot.name + " 设定人设"
                  : root
                    ? "开始独立讨论"
                    : "开始新对话"}
            </h2>
            <p>
              {!bot.enabled
                ? "历史仍可查看。"
                : !bot.version
                  ? "填写角色卡开场和行为规范前言，校验后手动发布。"
                  : root
                    ? "仅带入根消息与本串历史。"
                    : "向 " + bot.name + " 发送消息，开启这次对话。"}
            </p>
            {(!bot.enabled || !bot.version) && (
              <button className="btn primary" onClick={edit}>
                <Pencil size={16} />
                编辑 Bot
              </button>
            )}
          </div>
        ) : (
          <div className="stream">
            {more && (
              <button className="earlier" onClick={() => void run(older)}>
                加载更早消息
              </button>
            )}
            {messages.map((m) => {
              const mine = m.role === "user";
              const other = [page.root, ...messages].find(
                (v) => v?.id === m.quote,
              );
              return (
                <div key={m.id}>
                  {m.switched && mine && (
                    <button
                      className="switch-line"
                      onClick={() => void run(() => details(m.run_id))}
                    >
                      已切换至 {agents[m.agent]} · 查看交接
                    </button>
                  )}
                  <article
                    data-run={m.run_id}
                    id={"message-" + m.id}
                    tabIndex={-1}
                    className={mine ? "mine" : "theirs"}
                  >
                    {!mine && (
                      <Avatar bot={bot} image={page.identity?.avatar} />
                    )}
                    <div className="bubble">
                      <header>
                        {!mine && (
                          <>
                            <b>{page.identity?.name ?? bot.name}</b>
                            <span
                              className="agent-mark"
                              title={statuses[m.state]}
                            >
                              {m.accepted ? <i className="dot" /> : null}
                              {agents[m.agent]}
                            </span>
                          </>
                        )}
                        <time>{timeLabel(m.created)}</time>
                      </header>
                      {m.quote && (
                        <button
                          className="quote"
                          onClick={() => {
                            setReturnTo(m.id);
                            void locate(m.quote).catch((e) =>
                              notify(e.message),
                            );
                          }}
                        >
                          <Reply size={14} />
                          {other?.content || "查看原消息"}
                        </button>
                      )}
                      {m.content &&
                        (mine ? (
                          <div className="user-text">{m.content}</div>
                        ) : (
                          <div className="markdown">
                            <Markdown
                              remarkPlugins={[remarkGfm]}
                              components={{
                                img: ({ alt }) => (
                                  <span>{alt || "外部图片"}</span>
                                ),
                                a: ({ href, children }) => (
                                  <a
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    href={href}
                                  >
                                    {children}
                                  </a>
                                ),
                              }}
                            >
                              {m.content}
                            </Markdown>
                          </div>
                        ))}
                      <div className="chips">
                        {m.files.map((f) => (
                          <button key={f.id} onClick={() => setFile(f)}>
                            {f.mime.startsWith("image/") ? (
                              <img alt="" src={filePath(bot, f)} />
                            ) : (
                              <FileText />
                            )}
                            {f.name}
                          </button>
                        ))}
                      </div>
                      {!mine && m.state !== "done" && (
                        <div role="status" className="activity">
                          {executing?.id === m.run_id && !unknown ? (
                            <Spinner />
                          ) : (
                            <CircleAlert size={15} />
                          )}
                          {m.state === "unknown"
                            ? m.accepted
                              ? "结果待核验"
                              : "送达待核验"
                            : statuses[m.state]}{" "}
                          {m.activity}
                          {executing?.id === m.run_id &&
                            " · " +
                              Math.max(
                                0,
                                Math.floor(now / 1000 - executing.started),
                              ) +
                              "s"}
                          {m.state === "undelivered" && (
                            <button
                              onClick={() =>
                                void run(() =>
                                  preview(true, [], false, m.run_id),
                                )
                              }
                            >
                              重试
                            </button>
                          )}
                          {["failed", "undelivered", "stopped"].includes(
                            m.state,
                          ) && (
                            <button
                              disabled={!!draft.text || !!draft.files.length}
                              onClick={() => {
                                const original = messages.find(
                                  (x) =>
                                    x.role === "user" && x.run_id === m.run_id,
                                );
                                if (original)
                                  change({
                                    text: original.content,
                                    files: original.files,
                                    quote: original.quote,
                                  });
                              }}
                            >
                              恢复到输入区
                            </button>
                          )}
                        </div>
                      )}
                      <footer>
                        {mine && (
                          <button
                            onClick={() => void run(() => details(m.run_id))}
                          >
                            <ScanEye />
                            发送详情
                          </button>
                        )}
                        {m.content && (
                          <>
                            <button
                              aria-label="复制"
                              title="复制"
                              onClick={() =>
                                void navigator.clipboard
                                  .writeText(m.content)
                                  .then(() => notify("已复制"))
                              }
                            >
                              <Copy />
                            </button>
                            <button
                              aria-label="回复"
                              title="回复"
                              onClick={() => {
                                change({ quote: m.id });
                                box.current?.focus();
                              }}
                            >
                              <Reply />
                            </button>
                          </>
                        )}
                        {!root && (mine || m.content) && (
                          <button onClick={() => openThread(m.id)}>
                            <MessageSquareText />
                            {m.replies
                              ? "查看 " + m.replies + " 条回复"
                              : "开启讨论串"}
                          </button>
                        )}
                      </footer>
                    </div>
                  </article>
                </div>
              );
            })}
          </div>
        )}
      </div>
      {(latest || returnTo) && (
        <button
          className="to-end btn"
          onClick={() => {
            if (returnTo) {
              void locate(returnTo);
              setReturnTo("");
            } else goLatest();
          }}
        >
          <ArrowDown size={14} />
          {returnTo ? "返回引用处" : "回到最新"}
        </button>
      )}
      <div className="compose-wrap">
        {(error || saveError) && !delivery && (
          <div role="alert" className="error-text">
            <CircleAlert size={16} />
            {error || saveError}
            <button
              onClick={() => {
                if (saveError) void flush().catch(() => {});
                else setError("");
              }}
            >
              {saveError ? "重新保存" : <X size={14} />}
            </button>
          </div>
        )}
        {Object.keys(bot.bindings).length > 0 && (
          <details className="load-hint">
            <summary>技能 · {Object.keys(bot.bindings).length} 项绑定</summary>
            {Object.keys(bot.bindings).map((n) => (
              <small key={n}>
                {n} ·{" "}
                {!state.skills.find((x) => x.name === n)?.enabled
                  ? "已停用"
                  : !agent
                    ? "连接不可用"
                    : agent.id === "desktop"
                      ? "当前桥接仅支持附件工具，未确认技能加载"
                      : agent.id === "codex"
                        ? "受控连接未启用原生技能发现"
                        : "发送时核验副本，尚无加载回执"}
              </small>
            ))}
          </details>
        )}
        {chat && chat.version !== bot.version && (
          <small>
            此会话固定 v{chat.version}，新会话使用 v{bot.version}。
          </small>
        )}
        {pending && (
          <div className="banner">
            当前 {agents[page.active!.agent]} · 下次使用 {agents[choice!.agent]}
            <button onClick={() => change({ selection: page.active })}>
              <Undo2 size={14} />
              取消预选
            </button>
          </div>
        )}
        {unknown && (
          <div className="banner">
            请核验原请求，避免重复执行。
            <button
              onClick={() =>
                void run(async () => {
                  await api("/runs/" + executing.id + "/verify", {});
                  await reload();
                })
              }
            >
              <RefreshCw size={14} />
              重新核验
            </button>
          </div>
        )}
        {disabled && disabled !== saveError && (
          <div className="reason">
            {disabled}
            {(!agent || !online) && (
              <button onClick={settings}>检查连接</button>
            )}
          </div>
        )}
        <div className="composer">
          {draft.quote && (
            <div className="banner">
              <Reply size={15} />
              <span>{quote?.content || "引用原消息"}</span>
              <button
                aria-label="取消引用"
                onClick={() => change({ quote: "" })}
              >
                <X size={15} />
              </button>
            </div>
          )}
          <div className="chips">
            {draft.mentions.map((id) => (
              <button
                key={id}
                onClick={() =>
                  change({ mentions: draft.mentions.filter((x) => x !== id) })
                }
              >
                @{state.bots.find((b) => b.id === id)?.name ?? "已失效"}
                <X />
              </button>
            ))}
            {draft.files.map((f, i) => (
              <span key={f.id}>
                <button onClick={() => setFile(f)}>
                  {f.mime.startsWith("image/") ? (
                    <img src={filePath(bot, f)} alt="" />
                  ) : (
                    <Paperclip />
                  )}
                  {f.name} · {sizeLabel(f.size)}
                </button>
                {i > 0 && (
                  <button
                    aria-label="前移附件"
                    onClick={() => {
                      const files = draft.files.slice();
                      files.splice(i, 1);
                      files.splice(i - 1, 0, f);
                      change({ files });
                    }}
                  >
                    <ArrowLeft />
                  </button>
                )}
                <button
                  aria-label="移除附件"
                  onClick={() =>
                    change({ files: draft.files.filter((x) => x !== f) })
                  }
                >
                  <X />
                </button>
              </span>
            ))}
            {uploading > 0 && (
              <button
                onClick={() => sendFiles.current.forEach((c) => c.abort())}
              >
                <Spinner />
                准备中 · 取消
              </button>
            )}
            {failures.map((f, i) => (
              <span key={i}>
                {f.name} · {f.error}
                <button
                  onClick={() => {
                    setFailures(failures.filter((x) => x !== f));
                    void upload([f.file]);
                  }}
                >
                  重试
                </button>
                <button
                  onClick={() => setFailures(failures.filter((x) => x !== f))}
                >
                  <X />
                </button>
              </span>
            ))}
          </div>
          <textarea
            ref={box}
            value={draft.text}
            disabled={busy && !delivery}
            readOnly={unknown}
            onKeyDown={compose}
            aria-label="消息"
            placeholder={root ? "继续讨论…" : "给 " + bot.name + " 发消息…"}
            onChange={(e) =>
              change({ text: e.target.value, cursor: e.target.selectionStart })
            }
            onPaste={(e) => {
              if (e.clipboardData.files.length) {
                e.preventDefault();
                void upload([...e.clipboardData.files]);
              }
            }}
          />
          <input
            type="file"
            ref={picker}
            multiple
            hidden
            onChange={(e) => {
              void upload([...e.target.files!]);
              e.target.value = "";
            }}
          />
          <div className="tools">
            <button
              className="icon"
              aria-label="添加内容"
              title="添加内容"
              data-picker="tools"
              aria-expanded={popup === "tools" || popup === "mention"}
              onClick={() => pop("tools")}
            >
              <Plus />
            </button>
            <button
              className="select-agent"
              data-picker="agent"
              aria-expanded={popup === "agent"}
              onClick={() => pop("agent")}
            >
              <Layers />
              {choice ? agents[choice.agent] : "选择 Agent"}
              <ChevronDown />
            </button>
            {agent && choice && (
              <button
                className="model"
                data-picker="model"
                aria-expanded={popup === "model"}
                title={choice.model}
                onClick={() => pop("model")}
              >
                <Zap fill="currentColor" aria-hidden="true" />
                <span>{modelName(choice.model)}</span>
                {choice.effort && <b>{effortLabel(choice.effort)}</b>}
              </button>
            )}
            <button
              aria-label="权限"
              title="权限"
              data-picker="permission"
              aria-expanded={popup === "permission"}
              onClick={() => pop("permission")}
            >
              <ShieldCheck />
              {grants[choice?.permission ?? ""] ?? "权限"}
            </button>
            <span className="grow" />
            <button
              title="发送预览"
              aria-label="发送预览"
              disabled={!ready}
              onClick={() => void run(() => preview(true))}
            >
              <ScanEye />
            </button>
            <button className="usage" aria-label={usage} data-usage={usage}>
              <svg width="20" height="20" viewBox="0 0 24 24">
                <circle
                  cx="12"
                  cy="12"
                  r="9"
                  stroke="currentColor"
                  strokeWidth="2"
                  opacity=".55"
                  fill="none"
                />
                {total > 0 ? (
                  <circle
                    cx="12"
                    cy="12"
                    r="9"
                    fill="none"
                    stroke="var(--accent)"
                    pathLength="100"
                    strokeDasharray={percent + " 100"}
                    strokeWidth="3"
                    transform="rotate(-90 12 12)"
                  />
                ) : (
                  <text
                    x="12"
                    y="16"
                    fontSize="12"
                    textAnchor="middle"
                    fill="currentColor"
                  >
                    ?
                  </text>
                )}
              </svg>
            </button>
            {executing ? (
              <button
                className="send"
                disabled={
                  !!executing.stop ||
                  unknown ||
                  !["running", "queued"].includes(executing.state)
                }
                aria-label="停止"
                title={executing.stop ? "正在停止" : "停止"}
                onClick={() =>
                  void run(async () => {
                    await api("/runs/" + executing.id + "/stop", {});
                    await reload();
                  })
                }
              >
                {executing.stop ? <Spinner /> : <Square fill="currentColor" />}
              </button>
            ) : (
              <button
                className="send"
                disabled={!ready}
                aria-label="发送"
                title="发送 · Enter"
                onClick={() => void run(() => preview(false))}
              >
                {busy ? <Spinner /> : <ArrowUp />}
              </button>
            )}
          </div>
          {popup && (
            <div ref={menu} className={"popup pick " + popup}>
              {popup === "tools" && (
                <>
                  <button onClick={() => selectFiles(false)}>
                    <FileUp />
                    添加文件
                  </button>
                  <button onClick={() => selectFiles(true)}>
                    <ImageIcon />
                    添加图片
                  </button>
                  <button onClick={() => pop("mention")}>
                    <AtSign />
                    提及 Bot
                    <ChevronRight />
                  </button>
                </>
              )}
              {popup === "mention" && (
                <>
                  <small>只提及，不会向该 Bot 发送</small>
                  {state.bots
                    .filter((b) => b.id !== bot.id)
                    .map((b) => (
                      <button
                        key={b.id}
                        onClick={() => {
                          change({
                            mentions: [...new Set([...draft.mentions, b.id])],
                          });
                          setPopup(undefined);
                        }}
                      >
                        <Avatar bot={b} />
                        {b.name}
                      </button>
                    ))}
                  {state.bots.length === 1 && <small>还没有其他 Bot</small>}
                </>
              )}
              {popup === "agent" && (
                <>
                  {state.agents.map((a) => (
                    <button
                      key={a.id}
                      disabled={!available.includes(a)}
                      aria-pressed={choice?.agent === a.id}
                      onClick={() => pick(a)}
                    >
                      {a.id === "desktop" ? (
                        <Monitor />
                      ) : a.id === "acp" ? (
                        <SquareTerminal />
                      ) : (
                        <Layers />
                      )}
                      <span>{a.name}</span>
                      {choice?.agent === a.id && <Check aria-hidden="true" />}
                    </button>
                  ))}
                  <button
                    className="manage-agents"
                    onClick={() => {
                      setPopup(undefined);
                      settings();
                    }}
                  >
                    <Settings2 />
                    管理连接
                  </button>
                </>
              )}
              {popup === "model" && choice && agent && (
                <ModelPicker
                  agent={agent}
                  choice={choice}
                  update={(selection) => change({ selection })}
                  close={() => setPopup(undefined)}
                />
              )}
              {popup === "permission" &&
                (!agent || !choice ? (
                  <small>请先选择可用连接</small>
                ) : (
                  agent.permissions.map((p) => (
                    <button
                      key={p}
                      aria-pressed={choice.permission === p}
                      onClick={() => {
                        change({ selection: { ...choice, permission: p } });
                        setPopup(undefined);
                      }}
                    >
                      <ShieldCheck />
                      {grants[p]}
                    </button>
                  ))
                ))}
            </div>
          )}
        </div>
      </div>
      {delivery && (
        <Delivery
          item={delivery}
          error={error}
          busy={busy}
          close={() => {
            setDelivery(undefined);
            setError("");
          }}
          attempt={(id) => void run(() => details(id))}
          confirm={(authorized) => void run(() => send(delivery, authorized))}
          update={(ids, rebuild) =>
            void run(() => preview(true, ids, rebuild, query.current?.retry))
          }
        />
      )}
      {file && (
        <Modal
          title={file.name}
          onClose={() => setFile(undefined)}
          actions={
            <>
              <a
                className="btn"
                href={filePath(bot, file) + "?download=true"}
                download={file.name}
              >
                <Download size={16} />
                下载
              </a>
              <button className="st-primary" onClick={() => attach(file)}>
                添加到输入区
              </button>
            </>
          }
        >
          <div className="st-body st-stack">
            <small>
              {file.mime} · {sizeLabel(file.size)}
            </small>
            {file.mime.startsWith("image/") ? (
              <img
                className="file-preview"
                src={filePath(bot, file)}
                alt={file.name}
              />
            ) : file.mime.startsWith("text/") ? (
              <TextPreview path={filePath(bot, file)} />
            ) : (
              <small>此类型仅可下载</small>
            )}
          </div>
        </Modal>
      )}
    </section>
  );
}

function TextPreview({ path }: { path: string }) {
  const [text, setText] = useState("读取中…");
  useEffect(() => {
    void fetch(path)
      .then(async (r) =>
        setText(r.ok ? (await r.text()).slice(0, 60000) : "原附件不可用"),
      )
      .catch(() => setText("读取失败"));
  }, [path]);
  return <pre>{text}</pre>;
}
