import { AgentRunConfiguration, runtimeSettings } from "./AgentConfiguration";
import { ArtifactCard, type WorkspaceArtifact } from "./WorkspaceArtifacts";
import {
  agentStatus,
  cacheUsage,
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
  type MouseEvent as ReactMouseEvent,
  type ReactNode,
} from "react";
import {
  ArrowLeft,
  ArrowRight,
  CirclePlus,
  Copy,
  Ellipsis,
  MessageSquare,
  PanelRightClose,
  PanelRightOpen,
  Reply,
  X,
} from "lucide-react";
import {
  api,
  organizationScopeName,
  useData,
  workspaceScopeQuery,
  type Conv,
  type LocalBot,
  type Msg,
  type Task,
} from "./core-client";
import { Avatar, State, Tag } from "./ui";
import { href } from "./data";
import { Pending, botDisplay, statusName, time } from "./local-display";
import useMessages from "./useMessages";
import useMessageScroll from "./useMessageScroll";
import RichText from "./RichText";
import MessageAttachments from "./MessageAttachments";
import ChatComposer from "./ChatComposer";
import { CapabilityChat, CapabilityReceipt } from "./Capabilities";
import { SkillChat, SkillReceipt } from "./Skills";
import { referenceToComposer } from "./chat-drafts";
import { BotMenu } from "./ChatMenus";
import { RuntimeBindingSelect } from "./RuntimeBindingPanel";

function chatLink(id: string, options: Record<string, string> = {}) {
  const query = new URLSearchParams(options).toString();
  return "chat/" + id + (query ? "?" + query : "");
}

const agentNotices: Record<string, [string, string]> = {
  archived: ["原生 Agent 会话已归档", "重置上下文后可继续聊天。"],
  missing: ["找不到原生 Agent 会话", "重置上下文后可继续聊天。"],
  runtime_unavailable: ["运行实例暂不可用", "连接恢复后可继续聊天。"],
  provisioning: ["正在建立 Agent 会话", "你可以先编辑消息。"],
  unknown_outcome: ["Agent 执行结果待核验", "请先核对上一轮执行结果。"],
  needs_reset: ["Agent 会话需要重置", "重置后将建立新的 Agent 会话。"],
  closed: ["Agent 会话已关闭", "重置上下文后可继续聊天。"],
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

export default function ChatTimeline({
  conv,
  agent,
  bot,
  botName,
  avatar,
  ctx,
  setCtx,
  listView,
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
  listView: boolean;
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
  const threadState = topic?.runtime_state;
  const sessionLabel =
    threadState === "unknown_outcome" ||
    threadState === "needs_reset" ||
    threadState === "closed"
      ? agentStatus(threadState)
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
  const taskDialog = useRef<HTMLDialogElement>(null);
  const [taskQuote, setTaskQuote] = useState<Msg>();
  const [taskBinding, setTaskBinding] = useState("");
  const [taskProblem, setTaskProblem] = useState("");
  const [creatingTask, setCreatingTask] = useState(false);
  const [busy, setBusy] = useState(false);
  const [threadSettings, setThreadSettings] = useState(false);
  const threadInspector = useRef<HTMLDialogElement>(null);
  useEffect(() => threadInspector.current?.close(), [topicId]);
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
  async function createQuotedTask() {
    if (!taskQuote?.content.text || creatingTask) return;
    setCreatingTask(true);
    setTaskProblem("");
    try {
      const task = await api<Task>(
        "messages/" + taskQuote.id + "/create-task",
        {
          title: taskQuote.content.text.slice(0, 80),
          objective: taskQuote.content.text,
          execution_mode: "agent_runtime",
          binding_id: taskBinding || undefined,
        },
        "console-quote-" + taskQuote.id,
      );
      setCreated((old) => ({ ...old, [taskQuote.id]: task.id }));
      taskDialog.current?.close();
    } catch (reason) {
      setTaskProblem((reason as Error).message);
    } finally {
      setCreatingTask(false);
    }
  }
  const mainReading = useMessageScroll(
    log,
    main,
    mainScroll,
    conv.id,
    !topicId && !listView,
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
  function stopMessage(messageId: string) {
    return command(async () => {
      await api(`messages/${messageId}/stop`, {}, `stop-${messageId}`);
      refreshMessages();
    });
  }
  function stopLatest(items?: Msg[]) {
    const message = items?.slice().reverse().find((item) =>
      ["queued", "generating"].includes(item.content.generation_state ?? "") &&
      (!item.invocation?.dispatched || item.invocation.interrupt_supported !== false)
    );
    return message && (
      <button type="button" className="text-action" disabled={busy}
        onClick={() => void stopMessage(message.id)}>
        停止最新回复
      </button>
    );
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
    const agentResponse = !!invocation?.agent_invocation_id || m.content.runtime === "agent";
    const cannotInterrupt =
      invocation?.dispatched && invocation.interrupt_supported === false;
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
        {m.content.skill_receipt_id && <SkillReceipt id={m.content.skill_receipt_id} source="chat" />}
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
            <Tag tone={agentResponse ? "violet" : "blue"}>
              {agentResponse
                ? "Agent"
                : m.content.runtime || (m.content.source === "local_model"
                  ? "Local Text"
                  : m.content.source === "DEMO"
                    ? "DEMO"
                    : invocation?.status === "failed"
                      ? "系统状态"
                      : "Deterministic Service")}
            </Tag>
            {invocation?.outcome_certainty === "unknown" && (
              <>
                <strong>结果待核验</strong>
                {invocation.agent_invocation_id && (
                  <button
                    type="button"
                    className="text-action"
                    disabled={busy}
                    onClick={() =>
                      void command(async () => {
                        await api(
                          "agent-invocations/" +
                            invocation.agent_invocation_id +
                            "/reconcile",
                          {},
                        );
                        refreshMessages();
                      })
                    }
                  >
                    核验原调用
                  </button>
                )}
              </>
            )}
            {(m.content.report_progress !== false ||
              state === "failed" ||
              invocation?.status === "failed") && (
              <small>
                {
                  {
                    queued: agentResponse ? "等待 Agent" : "等待生成",
                    running: agentResponse ? "Agent 执行中" : "生成中",
                    generating: agentResponse ? "Agent 正在生成" : "生成中",
                    completed: "已完成",
                    failed: "生成失败",
                    cancelled: "已停止",
                  }[invocation?.status ?? state ?? "completed"]
                }
              </small>
            )}
            {invocation?.failure_reason && invocation.status === "failed" && (
              <a href={runtimeSettings(invocation.bot_id, conv.project_id)} className="text-action">
                检查运行配置
              </a>
            )}
            {invocation?.agent_invocation_id && state === "completed" && (
              <small>{cacheUsage(invocation.usage?.cached_input_tokens)}</small>
            )}
            {invocation?.capability_invocation_id && <CapabilityReceipt id={invocation.capability_invocation_id} />}
            {!archivedConversation &&
              (state === "queued" || state === "generating") &&
              (cannotInterrupt ? (
                <small>当前实例不支持中断</small>
              ) : (
                <button
                  type="button"
                  disabled={busy}
                  className="text-action"
                  onClick={() => void stopMessage(m.id)}
                >
                  停止生成
                </button>
              ))}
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
        {invocation?.agent_session_id && lane !== "root" && (
          <AgentRunConfiguration
            sessionId={invocation.agent_session_id}
            projectId={conv.project_id}
            accepted={invocation.native_turn_accepted}
          />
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
                onClick={() => {
                  setTaskQuote(m);
                  setTaskBinding("");
                  setTaskProblem("");
                  taskDialog.current?.showModal();
                }}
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
              m.sender_id === bot.id &&
              invocation?.agent_invocation_id &&
              invocation.outcome_certainty === "confirmed" &&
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
        <div className="chat-top">
          <a className="icon-button chat-list-back" aria-label="返回会话列表"
            href={href(chatLink(conv.id, { view: "list" }))} onClick={mainReading.capture}>
            <ArrowLeft size={19} />
          </a>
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
            aria-expanded={ctx}
            title="运行与上下文"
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
        {artifacts.data
          ?.filter((item) => !item.message_id)
          .map((item) => (
            <ArtifactCard key={item.id} item={item} />
          ))}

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
          <div className="chat-reading-actions">
            <button className="chat-jump-bottom" onClick={mainReading.bottom}>
              {mainReading.hasNew ? "有新回复 · 回到底部" : "回到底部"}
            </button>
            {!archive && stopLatest(main)}
          </div>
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
              新建会话
            </button>
          </div>
        ) : (
          <>
            <AgentNotice
              state={agent.state}
              action={
                (agent.recoverable || agent.state === "needs_reset") && (
                  <button
                    className="button"
                    type="button"
                    disabled={agent.busy || bot.lifecycle !== "active"}
                    onClick={() =>
                      void agent.change(
                        [
                          "needs_reset",
                          "archived",
                          "missing",
                          "closed",
                        ].includes(agent.state ?? ""),
                      )
                    }
                  >
                    {agent.busy
                      ? "正在连接…"
                      : [
                            "needs_reset",
                            "archived",
                            "missing",
                            "closed",
                          ].includes(agent.state ?? "")
                        ? "重置 Agent 上下文"
                        : "检查会话"}
                  </button>
                )
              }
            />
            <div className="chat-actions-extra">
              <CapabilityChat conv={conv} sent={(m) => {
                mainScroll.current.follow = true;
                messages.refresh();
                sent(m);
              }} />
              <SkillChat conv={conv} sent={(m) => {
                mainScroll.current.follow = true;
                messages.refresh();
                agent.refresh();
                sent(m);
              }} />
            </div>
            <ChatComposer
              conv={conv}
              bot={bot}
              quote={quote}
              clearQuote={() => setQuote(undefined)}
              connected={messages.connected}
              blocked={
                !messages.data ? "正在读取会话历史。" :
                  ["unknown_outcome", "needs_reset", "missing", "archived", "closed"].includes(agent.state ?? "")
                    ? agentNotices[agent.state ?? ""]?.[1] : undefined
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
          {topic && (topic.agent_sessions?.length || topic.agent_session) ? (
            <button type="button" className="text-action" onClick={() => {
              setThreadSettings(true);
              threadInspector.current?.showModal();
            }}>
              分支运行
            </button>
          ) : null}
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
            {!archivedConversation && <AgentNotice state={threadState} />}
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
                {id === topicId && <div className="chat-actions-extra">
                  <CapabilityChat conv={conv} topic={id} sent={() => {
                    replyScroll.current.follow = true;
                    refreshMessages();
                  }} />
                  <SkillChat conv={conv} topic={id} sent={() => {
                    replyScroll.current.follow = true;
                    refreshMessages();
                  }} />
                </div>}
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
                    id !== topicId || !topic ? "正在读取 Thread 历史。" :
                      ["unknown_outcome", "needs_reset"].includes(threadState ?? "")
                        ? agentNotices[threadState ?? ""]?.[1] : undefined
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
      <dialog ref={threadInspector} className="thread-inspector" aria-label="分支运行与上下文"
        onClose={() => setThreadSettings(false)}>
        <header>
          <strong>分支运行与上下文</strong>
          <form method="dialog"><button className="icon-button" aria-label="关闭分支运行"><X size={18} /></button></form>
        </header>
        {topic && threadSettings && (
          <ThreadContextControls topic={topic} members={reg} projectId={conv.project_id}
            readOnly={archive} changed={refreshMessages} />
        )}
      </dialog>
      <dialog
        ref={taskDialog}
        className="task-quote-dialog"
        aria-label="引用为任务"
        onCancel={(event) => {
          if (creatingTask) event.preventDefault();
        }}
      >
        <form
          className="stack-form"
          onSubmit={(event) => {
            event.preventDefault();
            void createQuotedTask();
          }}
        >
          <h3>引用为任务</h3>
          <p>{taskQuote?.content.text?.slice(0, 160)}</p>
          <RuntimeBindingSelect
            botId={taskQuote ? bot.id : ""}
            projectId={conv.project_id}
            purpose="task"
            value={taskBinding}
            disabled={creatingTask}
            onChange={setTaskBinding}
          />
          {taskProblem && <p role="alert">{taskProblem}</p>}
          <div className="actions">
            <button
              type="button"
              className="button"
              disabled={creatingTask}
              onClick={() => taskDialog.current?.close()}
            >
              返回
            </button>
            <button
              type="submit"
              className="button primary"
              disabled={creatingTask}
            >
              {creatingTask ? "创建中…" : "创建任务"}
            </button>
          </div>
        </form>
      </dialog>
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
