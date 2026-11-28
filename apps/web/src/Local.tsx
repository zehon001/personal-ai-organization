import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  CalendarClock,
  ChevronRight,
  CirclePlus,
  ListTodo,
  MessageCirclePlus,
  PanelRightClose,
  PanelRightOpen,
  Plus,
} from "lucide-react";
import RichText from "./RichText";
import MessageAttachments from "./MessageAttachments";
import { bots, href } from "./data";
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
  api,
  useData,
  HttpError,
  type LocalBot,
  type Conv,
  type Msg,
  type Task,
  type EventItem,
} from "./core-client";
import ProfilePanel from "./ProfilePanel";
function Pending({ error, retry }: { error?: Error; retry?: () => void }) {
  return (
    <State
      kind={
        error instanceof HttpError && [401, 403].includes(error.status)
          ? "denied"
          : error
            ? "error"
            : "loading"
      }
      body={error ? "本地服务暂时无法返回此内容。" + error.message : undefined}
      retry={error ? retry : undefined}
    />
  );
}
const statusNames: Record<string, string> = {
  configured: "已配置",
  active: "可用",
  draft: "草稿",
  paused: "已暂停",
  retired: "已退役",
  archived: "已归档",
  candidate: "候选",
  validated: "已验证",
  published: "已发布",
  deprecated: "已废弃",
  tested: "已测试",
  waiting_owner: "待决策",
  queued: "待调度",
  assigned: "已分派",
  running: "执行中",
  waiting_for_input: "等待输入",
  waiting_approval: "待审批",
  completed: "已完成",
  failed: "失败",
  blocked: "阻塞",
  cancelled: "已取消",
  unknown_outcome: "结果待核验",
  retrying: "重试中",
};
const statusName = (s: string) => statusNames[s] ?? s;
function botDisplay(b: LocalBot) {
  return {
    ...(bots.find((o) => o.slug === b.slug) ?? bots[0]),
    name: b.display_name,
  };
}
function time(value: string) {
  return value
    ? new Date(value).toLocaleString("zh-CN", {
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      })
    : "";
}
interface SummaryApproval {
  id: string;
  summary: string;
  status: string;
}
const holds = [
  "blocked",
  "waiting_for_input",
  "unknown_outcome",
  "waiting_approval",
  "failed",
];
function taskActivity(task: Task) {
  return ["running", "assigned", "queued", "retrying"].includes(task.status);
}

export function LocalOverview() {
  const reg = useData<LocalBot[]>("bots", 10000),
    jobs = useData<Task[]>("tasks", 5000);
  const decisions = useData<SummaryApproval[]>(
    "approvals?project_id=dolphin&status=pending",
    8000,
  );
  const summary = useData<{ pending: number }>(
    "approvals/summary?project_id=dolphin",
    8000,
  );
  const readCards = useData<
    { id: string; version_id: string; title: string; status: string }[]
  >("knowledge/experience-cards?project_id=dolphin", 12000);
  const pending = decisions.data?.filter((p) => p.status === "pending") ?? [];
  const running = jobs.data?.filter((t) => t.status === "running") ?? [],
    waiting = jobs.data?.filter((t) => holds.includes(t.status)) ?? [];
  const completed = (jobs.data ?? [])
    .filter((t) => t.status === "completed")
    .sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at));
  const ownerOf = (t: Task) =>
    reg.data?.find((b) => b.id === t.assignee_bot_id)?.display_name ??
    "未找到成员";
  function row(t: Task) {
    return (
      <a className="list-row" key={t.id} href={href("tasks/" + t.id)}>
        <ListTodo size={17} />
        <div className="grow">
          <strong>{t.title}</strong>
          <small>
            {ownerOf(t)} · {t.project_id}
          </small>
        </div>
        <Tag tone={holds.includes(t.status) ? "amber" : "jade"}>
          {statusName(t.status)}
        </Tag>
      </a>
    );
  }
  const metrics = [
    {
      label: "组织成员",
      value: reg.data?.length,
      to: "organization",
      note: "已登记成员",
    },
    {
      label: "执行中任务",
      value: jobs.data ? running.length : undefined,
      to: "tasks?status=running",
      note: "已进入运行状态",
    },
    {
      label: "待我决策",
      value: summary.data?.pending,
      to: "approvals",
      note: summary.error ? "暂时无法读取提案总数" : "Dolphin · 待决策提案",
    },
    {
      label: "已完成任务",
      value: jobs.data ? completed.length : undefined,
      to: "tasks?status=completed",
      note: "可查看运行记录与交付物",
    },
  ];
  return (
    <>
      <Heading title="组织总览" sub="本地工作区的成员协作、阻塞、决策与交付。">
        <Action primary to="chat" icon={MessageCirclePlus}>
          打开聊天
        </Action>
      </Heading>
      <div className="metrics">
        {metrics.map((m) => (
          <a className="metric" href={href(m.to)} key={m.label}>
            <div className="metric-top">
              {m.label}
              <ArrowRight size={15} />
            </div>
            <strong>{m.value ?? "—"}</strong>
            <small>{m.note}</small>
          </a>
        ))}
      </div>
      <div className="overview-mid">
        <Panel>
          <Section title="成员正在处理" to="organization" />
          {reg.data && jobs.data ? (
            reg.data.map((b) => {
              const work = jobs.data!.filter(
                (t) =>
                  t.assignee_bot_id === b.id &&
                  (taskActivity(t) || holds.includes(t.status)),
              );
              const first = work.find((t) => t.status === "running") ?? work[0];
              return (
                <a
                  className="list-row"
                  key={b.id}
                  href={href(
                    first ? "tasks/" + first.id : "organization/" + b.id,
                  )}
                >
                  <Avatar bot={botDisplay(b)} />
                  <div className="grow">
                    <strong>{b.display_name}</strong>
                    <small>
                      {first
                        ? first.title +
                          (work.length > 1
                            ? " · 共 " + work.length + " 项"
                            : "")
                        : "暂无在办任务"}
                    </small>
                  </div>
                  <Tag tone={first ? "blue" : "jade"}>
                    {first ? statusName(first.status) : statusName(b.lifecycle)}
                  </Tag>
                </a>
              );
            })
          ) : (
            <Pending
              error={reg.error ?? jobs.error}
              retry={() => {
                reg.refresh();
                jobs.refresh();
              }}
            />
          )}
        </Panel>
        <Panel>
          <Section title="需要你处理" to="approvals" />
          {decisions.data ? (
            pending.slice(0, 3).map((p) => (
              <a className="list-row" key={p.id} href={href("approvals")}>
                <div className="grow">
                  <strong>{p.summary}</strong>
                  <small>Dolphin · 变更审批</small>
                </div>
                <Tag tone="amber">待决策</Tag>
              </a>
            ))
          ) : (
            <Pending error={decisions.error} retry={decisions.refresh} />
          )}
          {waiting.slice(0, 4).map(row)}
          {jobs.data &&
            decisions.data &&
            !waiting.length &&
            !pending.length && (
              <State
                kind="empty"
                title="当前没有待处理事项"
                body="需要补充输入、核对结果或审批的工作会显示在这里。"
              />
            )}
        </Panel>
      </div>
      <div className="overview-bottom">
        <Panel>
          <Section title="最近交付" to="tasks?status=completed" />
          {jobs.data ? (
            completed.length ? (
              completed.slice(0, 4).map(row)
            ) : (
              <State kind="empty" title="尚无完成任务" />
            )
          ) : (
            <Pending error={jobs.error} retry={jobs.refresh} />
          )}
        </Panel>
        <Panel>
          <Section title="知识进展" to="knowledge" />
          {readCards.data ? (
            readCards.data.length ? (
              readCards.data.slice(0, 3).map((c) => (
                <a
                  className="list-row"
                  href={href("knowledge")}
                  key={c.version_id}
                >
                  <div className="grow">
                    <strong>{c.title}</strong>
                    <small>Dolphin · 经验卡片版本</small>
                  </div>
                  <Tag>{statusName(c.status)}</Tag>
                </a>
              ))
            ) : (
              <State
                kind="empty"
                title="暂无 Dolphin 经验版本"
                body="当前项目登记经验候选后会显示在此处。"
              />
            )
          ) : (
            <Pending error={readCards.error} retry={readCards.refresh} />
          )}
        </Panel>
      </div>
    </>
  );
}
export function LocalOrg({ detail }: { detail: string }) {
  const reg = useData<LocalBot[]>("bots"),
    record = reg.data?.find((b) => b.id === detail);
  return (
    <>
      <Heading
        title={record?.display_name ?? "组织成员"}
        sub={record?.description ?? "本地服务登记的成员与当前版本。"}
      />
      {!reg.data ? (
        <Panel>
          <Pending error={reg.error} retry={reg.refresh} />
        </Panel>
      ) : detail && !record ? (
        <State kind="empty" title="成员不存在" />
      ) : record ? (
        <ProfilePanel key={record.id} bot={record} refresh={reg.refresh} />
      ) : (
        <div className="org-grid">
          {reg.data.map((b) => (
            <a
              key={b.id}
              className="panel org-card"
              href={href("organization/" + b.id)}
            >
              <div>
                <Avatar bot={botDisplay(b)} />
                <Tag tone="jade">{statusName(b.lifecycle)}</Tag>
              </div>
              <h2>{b.display_name}</h2>
              <p>{b.description}</p>
              <footer>
                查看成员资料
                <ArrowRight size={15} />
              </footer>
            </a>
          ))}
        </div>
      )}
    </>
  );
}
export function LocalChat({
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
  const [problem, setProblem] = useState(""),
    [saving, setSaving] = useState(false);
  const [ctx, setCtx] = useState(() => window.innerWidth > 1100);
  const selected =
    conversations.data?.find((c) => c.id === detail) ??
    (!detail ? conversations.data?.[0] : undefined);
  const bot = reg.data?.find((b) => b.id === selected?.bot_id),
    formBot =
      reg.data?.find((b) => b.id === botId && b.lifecycle === "active") ??
      reg.data?.find(
        (b) => b.slug === "personal-assistant" && b.lifecycle === "active",
      ) ??
      reg.data?.find((b) => b.lifecycle === "active");
  const projects = useData<{ id: string; title: string }[]>(
    adding && formBot
      ? "projects?bot_id=" + encodeURIComponent(formBot.id)
      : "",
  );
  const scope =
    projects.data?.find((p) => p.id === project) ?? projects.data?.[0];
  const req = useRef<{ hash: string; key: string } | null>(null);
  async function create(e: FormEvent) {
    e.preventDefault();
    if (!formBot || !scope || !title.trim() || saving) return;
    setSaving(true);
    setProblem("");
    const body = {
        title: title.trim(),
        bot_id: formBot.id,
        project_id: scope.id,
      },
      hash = JSON.stringify(body);
    if (req.current?.hash !== hash)
      req.current = { hash, key: crypto.randomUUID() };
    try {
      const c = await api<Conv>("conversations", body, req.current.key);
      req.current = null;
      setAdding(false);
      setTitle("");
      conversations.refresh();
      location.hash = "/chat/" + c.id;
    } catch (err) {
      setProblem((err as Error).message);
    } finally {
      setSaving(false);
    }
  }
  return (
    <>
      <Heading title="聊天" sub="与本地成员对话，引用消息创建可追踪的任务。">
        <button
          className="button primary"
          onClick={() => {
            setAdding(!adding);
            setProblem("");
          }}
        >
          <Plus size={16} />
          新建会话
        </button>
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
        <Panel className="article">
          <Section title="新建会话" />
          <form className="stack-form" onSubmit={create}>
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
                disabled={saving || !formBot || !scope || !title.trim()}
              >
                创建会话
              </button>
            </div>
          </form>
        </Panel>
      ) : (
        <div
          className={"chat-layout " + (ctx && selected ? "with-context" : "")}
        >
          <aside className="conversation-list">
            <div className="list-title">
              我的会话 <span>{conversations.data.length}</span>
            </div>
            {conversations.data.map((c) => (
              <a
                key={c.id}
                className={"conv " + (c.id === selected?.id ? "selected" : "")}
                href={href("chat/" + c.id)}
              >
                <span>
                  <strong>{c.title}</strong>
                  <small>{c.project_id}</small>
                </span>
              </a>
            ))}
          </aside>
          {selected && bot ? (
            <LocalMessages
              key={selected.id}
              conv={selected}
              bot={bot}
              ctx={ctx}
              messageId={query.get("message") ?? ""}
              setCtx={setCtx}
            />
          ) : (
            <State
              kind="empty"
              title={detail ? "会话不存在" : "暂无会话"}
              body="新建会话后即可向成员发送消息。"
            />
          )}
          {ctx && selected && bot && (
            <aside className="context">
              <div className="list-title">会话上下文</div>
              <Avatar bot={botDisplay(bot)} />
              <h3>{bot.display_name}</h3>
              <p>{bot.description}</p>
              <dl>
                <Info label="项目">{selected.project_id}</Info>
                <Info label="数据来源">本地服务</Info>
                <Info label="会话标识">{selected.id}</Info>
              </dl>
            </aside>
          )}
        </div>
      )}
    </>
  );
}
function useMessages(conversationId: string) {
  const [data, setData] = useState<Msg[]>(),
    [error, setError] = useState<Error>(),
    [connected, setConnected] = useState(false);
  const sync = useRef<() => void>(() => {});
  useEffect(() => {
    let active = true,
      reading = false,
      again = false,
      sequence = 0;
    let stream: EventSource | undefined;
    const collection = new Map<number, Msg>();
    const changed = new Set<number>();
    const prefix = "conversations/" + conversationId;
    function markPending() {
      for (const [number, m] of collection) {
        if (
          m.content.generation_state === "queued" ||
          m.content.generation_state === "generating"
        )
          changed.add(number);
      }
    }
    async function read() {
      if (reading) {
        again = true;
        return;
      }
      reading = true;
      try {
        do {
          again = false;
          // In-place completions keep their sequence. Fetch the changed records alongside the append cursor.
          for (const number of Array.from(changed)) {
            changed.delete(number);
            const rows = await api<Msg[]>(
              prefix + "/messages?after=" + (number - 1) + "&limit=1",
            );
            if (!active) return;
            if (rows[0]?.sequence === number) collection.set(number, rows[0]);
          }
          const batch = await api<Msg[]>(
            prefix + "/messages?after=" + sequence + "&limit=500",
          );
          if (!active) return;
          for (const record of batch) {
            collection.set(record.sequence, record);
            sequence = record.sequence;
          }
          if (batch.length === 500) again = true;
        } while ((again || changed.size) && active);
        if (active) {
          setData(
            [...collection.values()].sort((a, b) => a.sequence - b.sequence),
          );
          setError(undefined);
        }
      } catch (reason) {
        if (active) {
          setError(reason as Error);
          setData(undefined);
        }
      } finally {
        reading = false;
      }
    }
    async function connect() {
      try {
        // Starting the subscription at this watermark covers commits while the first snapshot is loading.
        const latest = await api<EventItem[]>("events?limit=1");
        if (!active) return;
        stream = new EventSource(
          "/api/v1/" + prefix + "/stream?cursor=" + (latest[0]?.cursor ?? 0),
        );
        stream.onopen = () => {
          if (active) {
            setConnected(true);
            markPending();
            void read();
          }
        };
        stream.onerror = () => {
          if (active) {
            setConnected(false);
            void read();
          }
        };
        stream.addEventListener("message.created", read);
        stream.addEventListener("message.updated", (event) => {
          try {
            const number = JSON.parse(event.data).payload?.sequence;
            if (Number.isSafeInteger(number) && number > 0) changed.add(number);
            else markPending();
          } catch {
            markPending();
          }
          void read();
        });
        await read();
      } catch (reason) {
        if (active) setError(reason as Error);
      }
    }
    sync.current = () => {
      if (stream) {
        markPending();
        void read();
      } else void connect();
    };
    void connect();
    return () => {
      active = false;
      stream?.close();
    };
  }, [conversationId]);
  return { data, error, connected, refresh: () => sync.current() };
}
function LocalMessages({
  conv,
  bot,
  ctx,
  setCtx,
  messageId,
}: {
  conv: Conv;
  messageId: string;
  bot: LocalBot;
  ctx: boolean;
  setCtx: (v: boolean) => void;
}) {
  const path = "conversations/" + conv.id + "/messages",
    messages = useMessages(conv.id),
    log = useRef<HTMLDivElement>(null);
  const [input, setInput] = useState(""),
    [busy, setBusy] = useState(false),
    [problem, setProblem] = useState(""),
    [created, setCreated] = useState<Record<string, string>>({});
  const msgKey = useRef<{ text: string; key: string } | null>(null),
    taskKeys = useRef(new Map<string, string>());
  useEffect(() => {
    const target = messageId
      ? document.getElementById("message-" + messageId)
      : null;
    if (target) target.scrollIntoView({ block: "nearest" });
    else if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [messages.data, messageId]);
  async function send(e: FormEvent) {
    e.preventDefault();
    const text = input.trim();
    if (!text || busy) return;
    setBusy(true);
    setProblem("");
    if (msgKey.current?.text !== text)
      msgKey.current = { text, key: crypto.randomUUID() };
    try {
      await api(path, { text }, msgKey.current.key);
      msgKey.current = null;
      setInput("");
      messages.refresh();
    } catch (e) {
      setProblem((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function stop(m: Msg) {
    setBusy(true);
    setProblem("");
    try {
      await api("messages/" + m.id + "/stop", {}, "stop-" + m.id);
      messages.refresh();
    } catch (e) {
      setProblem((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function makeTask(m: Msg) {
    if (busy || created[m.id]) return;
    setBusy(true);
    setProblem("");
    const key = taskKeys.current.get(m.id) ?? "console-quote-" + m.id;
    taskKeys.current.set(m.id, key);
    try {
      const t = await api<Task>(
        "messages/" + m.id + "/create-task",
        { title: m.content.text?.slice(0, 80), objective: m.content.text },
        key,
      );
      setCreated((v) => ({ ...v, [m.id]: t.id }));
    } catch (e) {
      setProblem((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="chat-main">
      <div className="chat-top">
        <Avatar bot={botDisplay(bot)} />
        <div className="grow">
          <strong>{conv.title}</strong>
          <small>
            {bot.display_name} · {conv.project_id}
          </small>
        </div>
        <button
          className="icon-button"
          aria-label={ctx ? "收起上下文" : "展开上下文"}
          onClick={() => setCtx(!ctx)}
        >
          {ctx ? <PanelRightClose size={18} /> : <PanelRightOpen size={18} />}
        </button>
      </div>
      <div ref={log} className="messages" role="log">
        {messages.data ? (
          messages.data.length ? (
            messages.data.map((m) => (
              <div
                key={m.id}
                id={"message-" + m.id}
                className={
                  "message " + (m.sender_type === "owner" ? "owner" : "bot")
                }
              >
                <div className="author">
                  {m.sender_type === "owner" ? "我" : bot.display_name}
                  <time>{time(m.created_at)}</time>
                </div>
                {m.content.text && <RichText text={m.content.text} />}
                {m.content.source === "local_model" && (
                  <div className="model-state">
                    <Tag tone="violet">本地模型 · 候选回复</Tag>
                    <small>
                      {
                        {
                          queued: "等待生成",
                          generating: "生成中",
                          completed: "已完成",
                          failed: "生成失败",
                          cancelled: "已停止",
                        }[m.content.generation_state ?? "completed"]
                      }
                    </small>
                    {(m.content.generation_state === "queued" ||
                      m.content.generation_state === "generating") && (
                      <button
                        disabled={busy}
                        className="text-action"
                        onClick={() => stop(m)}
                      >
                        停止生成
                      </button>
                    )}
                  </div>
                )}
                {m.content.source === "DEMO" && (
                  <small>DEMO Runtime 回执</small>
                )}
                {m.sender_type === "owner" &&
                  m.content.text &&
                  (created[m.id] ? (
                    <a className="more" href={href("tasks/" + created[m.id])}>
                      查看关联任务 <ArrowRight size={14} />
                    </a>
                  ) : (
                    <button
                      disabled={busy}
                      className="text-action"
                      onClick={() => makeTask(m)}
                    >
                      <CirclePlus size={13} />
                      引用为任务
                    </button>
                  ))}
                {m.sender_type === "owner" && (
                  <MessageAttachments message={m.id} />
                )}
              </div>
            ))
          ) : (
            <State
              kind="empty"
              title="会话已建立"
              body="发送第一条消息开始交流。"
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
      <form className="composer" onSubmit={send}>
        <textarea
          value={input}
          aria-label="消息"
          placeholder="输入消息…"
          maxLength={8000}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (
              e.key === "Enter" &&
              !e.shiftKey &&
              !e.nativeEvent.isComposing
            ) {
              e.preventDefault();
              send(e);
            }
          }}
        />
        <div>
          <span>
            {messages.connected ? "已连接事件流" : "连接事件流中"} ·{" "}
            {conv.project_id}
          </span>
          <button
            aria-label="发送消息"
            className="send"
            disabled={busy || !input.trim() || !messages.data}
          >
            <ArrowUp size={17} />
          </button>
        </div>
      </form>
    </div>
  );
}
function TaskActions({ task, refresh }: { task: Task; refresh: () => void }) {
  const [reason, setReason] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const commands: [string, string][] = [];
  if (
    [
      "draft",
      "queued",
      "assigned",
      "running",
      "waiting_for_input",
      "waiting_approval",
      "blocked",
      "retrying",
    ].includes(task.status)
  )
    commands.push(["cancel", "取消任务"]);
  if (task.status === "failed" && task.retryable && task.attempt < 3)
    commands.push(["retry", "重试"]);
  const needsInput =
    task.status === "waiting_for_input" &&
    !!task.requirements?.input_question &&
    !task.requirements.input_answer;
  if (!commands.length && !needsInput) return null;
  async function run(action: string) {
    setBusy(true);
    setError("");
    try {
      await api(
        "tasks/" + task.id + "/" + action,
        action === "input" ? { text: reason } : { reason },
      );
      refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="stack-form">
      <label>
        {needsInput ? task.requirements?.input_question : "操作理由"}
        <input
          value={reason}
          maxLength={400}
          onChange={(e) => setReason(e.target.value)}
        />
      </label>
      <div className="actions">
        {needsInput && (
          <button
            className="button primary"
            disabled={busy || !reason.trim()}
            onClick={() => run("input")}
          >
            提交补充信息
          </button>
        )}
        {commands.map(([cmd, label]) => (
          <button
            key={cmd}
            disabled={busy || !reason.trim()}
            className="button"
            onClick={() => run(cmd)}
          >
            {label}
          </button>
        ))}
      </div>
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
export function LocalTasks({
  detail,
  query,
}: {
  detail: string;
  query: URLSearchParams;
}) {
  const jobs = useData<Task[]>(detail ? "" : "tasks", 4000),
    entry = useData<Task>(detail ? "tasks/" + detail : "", 2000),
    history = useData<EventItem[]>(
      detail ? "tasks/" + detail + "/timeline" : "",
      2000,
    );
  const list = jobs.data?.filter(
    (t) =>
      (!query.get("status") || t.status === query.get("status")) &&
      (!query.get("bot") || t.assignee_bot_id === query.get("bot")) &&
      (!query.get("project") || t.project_id === query.get("project")) &&
      (!query.get("risk") || t.risk_level === query.get("risk")),
  );
  const people = useData<LocalBot[]>("bots");
  const goals = useData<
    {
      id: string;
      title: string;
      objective: string;
      source_message_id: string | null;
      source_conversation_id: string | null;
      status: string;
      project_id: string;
    }[]
  >("requests");
  const t = entry.data,
    source = goals.data?.find((r) => r.id === t?.request_id);
  const ownerName = (id: string) =>
    people.data?.find((b) => b.id === id)?.display_name ?? id;
  const [kind, setKind] = useState("任务列表");
  function setFilter(name: string, value: string) {
    const next = new URLSearchParams(query);
    if (value) next.set(name, value);
    else next.delete(name);
    location.hash = "/tasks" + (next.size ? "?" + next : "");
  }

  return (
    <>
      {detail && (
        <a className="back" href={href("tasks")}>
          <ArrowLeft size={14} />
          任务列表
        </a>
      )}
      <Heading
        title={t?.title ?? "需求与任务"}
        sub={detail ? "查看持久化任务与实际事件。" : "本地工作区已登记的任务。"}
      />
      {detail ? (
        <Panel className="article">
          {t ? (
            <>
              <div className="article-meta">
                <Tag tone="jade">{statusName(t.status)}</Tag>
                {t.project_id}
              </div>
              <h2>任务目标</h2>
              <p>{t.objective}</p>
              <dl>
                <Info label="风险">{t.risk_level}</Info>
                {t.error_message && (
                  <Info label="最近状态说明">{t.error_message}</Info>
                )}
                <Info label="负责人">{ownerName(t.assignee_bot_id)}</Info>
                {t.requirements?.input_answer && (
                  <Info label="已补充的信息">
                    {t.requirements.input_answer}
                  </Info>
                )}
                <Info label="所属需求">{source?.title ?? t.request_id}</Info>
                {source?.source_conversation_id && (
                  <Info label="引用来源">
                    <a
                      href={href(
                        "chat/" +
                          source.source_conversation_id +
                          (source.source_message_id
                            ? "?message=" + source.source_message_id
                            : ""),
                      )}
                    >
                      查看来源消息
                    </a>
                  </Info>
                )}
                <Info label="前置依赖">
                  {t.dependency_ids?.join("、") || "无"}
                </Info>
                <Info label="产物">
                  {t.artifacts?.map((a) => a.name).join("、") || "暂无"}
                </Info>
              </dl>
              <h2>验收条件</h2>
              <ul>
                {t.acceptance_criteria.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
              {t.artifacts?.map((a) => (
                <details key={a.id}>
                  <summary>打开交付物 · {a.name}</summary>
                  <RichText text={a.content} />
                  <small className="digest">SHA-256 · {a.checksum}</small>
                </details>
              ))}
              {t.runs?.map((r) => (
                <details key={r.id}>
                  <summary>运行记录 · {r.runtime_adapter}</summary>
                  <p>
                    {statusName(r.status)} · Profile {r.profile_version_id}
                  </p>
                </details>
              ))}
              <TaskActions
                task={t}
                refresh={() => {
                  entry.refresh();
                  history.refresh();
                }}
              />
              <h2>事件时间线</h2>
              {history.data ? (
                <div className="timeline">
                  {history.data.map((e) => (
                    <div key={e.event_id}>
                      <small>{time(e.occurred_at)}</small>
                      <strong>{e.event_type}</strong>
                    </div>
                  ))}
                </div>
              ) : (
                <Pending error={history.error} retry={history.refresh} />
              )}
            </>
          ) : (
            <Pending error={entry.error} retry={entry.refresh} />
          )}
        </Panel>
      ) : (
        <Panel>
          <div className="tabs">
            {["任务列表", "需求列表"].map((k) => (
              <button
                className={k === kind ? "active" : ""}
                key={k}
                onClick={() => setKind(k)}
              >
                {k}
              </button>
            ))}
          </div>
          {kind === "任务列表" && (
            <div className="filters">
              <label>
                状态
                <select
                  aria-label="任务状态"
                  value={query.get("status") ?? ""}
                  onChange={(e) => setFilter("status", e.target.value)}
                >
                  <option value="">全部状态</option>
                  {[
                    "draft",
                    "queued",
                    "assigned",
                    "running",
                    "waiting_for_input",
                    "waiting_approval",
                    "blocked",
                    "retrying",
                    "unknown_outcome",
                    "completed",
                    "failed",
                    "cancelled",
                  ].map((k) => (
                    <option value={k} key={k}>
                      {statusName(k)}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                负责人
                <select
                  aria-label="任务负责人"
                  value={query.get("bot") ?? ""}
                  onChange={(e) => setFilter("bot", e.target.value)}
                >
                  <option value="">全部成员</option>
                  {people.data?.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.display_name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                项目
                <select
                  aria-label="任务项目"
                  value={query.get("project") ?? ""}
                  onChange={(e) => setFilter("project", e.target.value)}
                >
                  <option value="">全部项目</option>
                  {[...new Set(jobs.data?.map((t) => t.project_id))].map(
                    (v) => (
                      <option key={v}>{v}</option>
                    ),
                  )}
                </select>
              </label>
              <label>
                风险
                <select
                  aria-label="任务风险"
                  value={query.get("risk") ?? ""}
                  onChange={(e) => setFilter("risk", e.target.value)}
                >
                  <option value="">全部风险</option>
                  {["R0", "R1", "R2", "R3"].map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </select>
              </label>
              {query.size > 0 && <Action to="tasks">清除筛选</Action>}
            </div>
          )}
          {kind === "需求列表" ? (
            goals.data ? (
              goals.data.length ? (
                goals.data.map((r) => (
                  <details className="goal-row" key={r.id}>
                    <summary>
                      {r.title}
                      <Tag>{statusName(r.status)}</Tag>
                    </summary>
                    <p>{r.objective}</p>
                    <small>{r.project_id}</small>
                    {jobs.data
                      ?.filter((t) => t.request_id === r.id)
                      .map((t) => (
                        <a
                          className="list-row"
                          key={t.id}
                          href={href("tasks/" + t.id)}
                        >
                          <ListTodo size={16} />
                          {t.title} · {statusName(t.status)}
                        </a>
                      ))}
                  </details>
                ))
              ) : (
                <State kind="empty" />
              )
            ) : (
              <Pending error={goals.error} retry={goals.refresh} />
            )
          ) : list ? (
            list.length ? (
              list.map((t) => (
                <a key={t.id} href={href("tasks/" + t.id)} className="list-row">
                  <ListTodo size={19} />
                  <div className="grow">
                    <strong>{t.title}</strong>
                    <small>
                      {ownerName(t.assignee_bot_id)} · {t.project_id} ·{" "}
                      {t.risk_level}
                    </small>
                  </div>
                  <Tag>{statusName(t.status)}</Tag>
                  <ChevronRight size={15} />
                </a>
              ))
            ) : (
              <State kind="empty" />
            )
          ) : (
            <Pending error={jobs.error} retry={jobs.refresh} />
          )}
        </Panel>
      )}
    </>
  );
}
export function LocalActivity() {
  const list = useData<EventItem[]>("events");
  return (
    <>
      <Heading title="组织动态" sub="从本地事件记录查看组织活动。" />
      <Panel>
        <Section title="事件流" />
        {list.data ? (
          list.data.length ? (
            list.data.map((e) => (
              <div key={e.event_id} className="list-row">
                <CalendarClock size={18} />
                <div className="grow">
                  <strong>{e.event_type}</strong>
                  <small>
                    {e.aggregate_type} · {e.aggregate_id}
                  </small>
                </div>
                <small>{time(e.occurred_at)}</small>
              </div>
            ))
          ) : (
            <State kind="empty" />
          )
        ) : (
          <Pending error={list.error} retry={list.refresh} />
        )}
      </Panel>
    </>
  );
}
