import "./agent-panels.css";
import { useEffect, useState } from "react";
import { Clock3, RotateCcw } from "lucide-react";
import {
  api,
  organizationScopeName,
  useData,
  type AgentSession,
  type Conv,
  type Topic,
  type LocalBot,
  type ContextBoundary,
} from "./core-client";
import { readSaved, saveLocal } from "./draft-storage";
import { href } from "./data";
import { RuntimeBindingSelect } from "./RuntimeBindingPanel";
import { Info, State, Tag } from "./ui";
import { AgentConfigurationComparison, FixedAgentConfiguration } from "./AgentConfiguration";

const labels: Record<string, string> = {
  ready: "就绪",
  provisioning: "建立中",
  queued: "排队中",
  running: "执行中",
  completed: "已完成",
  failed: "失败",
  interrupted: "已停止",
  unknown_outcome: "结果待核验",
  needs_reset: "需要重置上下文",
  closed: "已关闭",
  degraded: "需要修复",
  archived: "已归档",
  missing: "原生会话缺失",
  suspended: "已暂停",
  runtime_unavailable: "运行实例暂不可用",
};
export function agentStatus(status: string) {
  return labels[status] ?? status;
}
type EventRow = {
  sequence: number;
  event_type: string;
  created_at: string;
  summary?: { tool_name?: string };
};
export type WorkBinding = {
  id: string;
  status: string;
  root_key: string;
  generation: number;
  migration_state: string;
  migration_id: string | null;
  configured_parent: string | null;
  absolute_path: string | null;
  used_bytes: number;
  quota_bytes: number;
  last_verified_at: string | null;
  failure_summary: string | null;
};
export type LinkedTask = {
  id: string;
  source_message_id: string;
  title: string;
  status: string;
  artifact_names: string[];
};
const stamp = (value: string) =>
  new Date(value).toLocaleString("zh-CN", {
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
export function SessionsPanel({
  botId,
  readOnly,
}: {
  botId: string;
  readOnly: boolean;
}) {
  const [pending, setPending] = useState("");
  const [failure, setFailure] = useState("");
  async function change(
    s: AgentSession,
    action: "resume" | "interrupt" | "close",
  ) {
    if (
      pending ||
      (action === "close" &&
        !window.confirm("关闭此 Agent 会话并保留执行历史？"))
    )
      return;
    setFailure("");
    setPending(s.id);
    try {
      const row = await api<AgentSession>(
        "agent-sessions/" + s.id + "/" + action,
        {},
      );
      if (row.failure_summary) setFailure(row.failure_summary);
      items.refresh();
    } catch (e) {
      setFailure((e as Error).message);
    } finally {
      setPending("");
    }
  }
  const [kind, setKind] = useState("");
  const items = useData<AgentSession[]>(
    "bots/" + botId + "/sessions" + (kind ? "?kind=" + kind : ""),
    2500,
  );
  return (
    <>
      <label className="bwc-filter">
        用途{" "}
        <select value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="">全部会话</option>
          <option value="chat">聊天</option>
          <option value="task">任务</option>
        </select>
      </label>
      {failure && <p role="alert">{failure}</p>}
      {items.error && (
        <State kind="error" body={items.error.message} retry={items.refresh} />
      )}
      {items.data?.length === 0 && (
        <State kind="empty" title="暂无 Agent 会话" />
      )}
      {items.data?.map((s) => (
        <details className="bwc-card" key={s.id}>
          <summary>
            {s.kind === "chat" ? "聊天" : "任务"} ·{" "}
            {s.project_id ?? organizationScopeName} · {agentStatus(s.status)}
          </summary>
          <FixedAgentConfiguration session={s} />
          <dl>
            <Info label="最近活动">{stamp(s.last_activity_at)}</Info>
            <Info label={s.native_session_id ? "原生会话" : "PAO 会话"}>
              <code>{s.native_session_id ?? s.id}</code>
            </Info>
            <Info label="恢复">
              {!s.native_session_id
                ? s.runtime_binding_version_id
                  ? "按 PAO 上下文续接"
                  : "等待会话"
                : s.resume_supported &&
                    ![
                      "closed",
                      "archived",
                      "missing",
                      "unknown_outcome",
                    ].includes(s.status)
                  ? "可核验接续"
                  : "须新建上下文"}
            </Info>
          </dl>
          {!readOnly &&
            !["closed", "archived", "missing"].includes(s.status) && (
              <div className="actions">
                {s.status === "running" ? (
                  s.interrupt_supported ? (
                    <button
                      className="text-action"
                      disabled={!!pending}
                      onClick={() => void change(s, "interrupt")}
                    >
                      停止执行
                    </button>
                  ) : (
                    <small>当前实例不支持中断</small>
                  )
                ) : (
                  <>
                    <button
                      className="text-action"
                      disabled={
                        !!pending ||
                        ["queued", "unknown_outcome"].includes(s.status)
                      }
                      onClick={() => void change(s, "close")}
                    >
                      关闭会话
                    </button>
                    {s.kind === "chat" &&
                      s.resume_supported &&
                      !["queued", "unknown_outcome", "needs_reset"].includes(
                        s.status,
                      ) && (
                        <button
                          className="text-action"
                          disabled={!!pending}
                          onClick={() => void change(s, "resume")}
                        >
                          恢复会话
                        </button>
                      )}
                  </>
                )}
              </div>
            )}
          {s.conversation_id && (
            <a className="text-action" href={href("chat/" + s.conversation_id)}>
              打开聊天
            </a>
          )}
        </details>
      ))}
    </>
  );
}

const eventNames: Record<string, string> = {
  "session.created": "建立会话",
  "invocation.queued": "等待 Worker",
  invocation_started: "Worker 开始执行",
  execution_accepted: "运行实例已接收",
  execution_started: "执行已开始",
  output_delta: "收到输出片段",
  tool_started: "工具开始",
  tool_completed: "工具完成",
  waiting_approval: "等待审批",
  "task.queued": "任务排队",
  "task.assigned": "任务已分派",
  "task.running": "任务执行中",
  "task.waiting_for_input": "等待补充信息",
  "task.waiting_approval": "等待审批",
  "task.completed": "任务已交付",
  "task.cancelled": "任务已取消",
  "task.failed": "任务失败",
  "task.unknown_outcome": "任务结果待核验",
  "artifact.created": "登记交付物",
  "evidence.created": "登记核验证据",
  execution_completed: "执行已完成",
  execution_failed: "执行失败",
  execution_interrupted: "执行已停止",
  execution_unknown: "结果待核验",
  "invocation.started": "Worker 开始执行",
  dispatching: "记录派发意图",
  accepted: "运行实例已接收",
  "turn.started": "开始生成",
  "invocation.completed": "已收到最终回复",
  "invocation.interrupted": "已停止生成",
  "invocation.failed": "执行失败",
  "invocation.unknown_outcome": "等待核验",
  "session.closed": "会话已关闭",
  "session.unavailable": "运行实例暂不可用",
  "session.archived": "原生会话已归档",
  "session.missing": "找不到原生会话",
};

export function executionEventName(kind: string) {
  return eventNames[kind.replace(/^agent\./, "")] ?? kind;
}

export function cacheUsage(tokens?: number) {
  return tokens === undefined ? "缓存统计未知" : `缓存输入 ${tokens} Token`;
}

export function useChatAgent(conv: Conv | undefined, onReset: () => void) {
  const path = conv ? "conversations/" + conv.id : "";
  const data = useData<AgentSession | null>(
    path ? path + "/agent-session" : "",
    conv?.status === "open" ? 5000 : 0,
  );
  const refresh = data.refresh;
  useEffect(() => {
    if (!conv?.id || conv.status !== "open") return;
    let timer: number | undefined;
    function update(event: Event) {
      if ((event as CustomEvent<string>).detail !== conv?.id) return;
      window.clearTimeout(timer);
      timer = window.setTimeout(refresh, 120);
    }
    window.addEventListener("pao-chat-activity", update);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("pao-chat-activity", update);
    };
  }, [conv?.id, conv?.status, refresh]);
  const [pending, setPending] = useState("");
  const [failure, setFailure] = useState({
    path: "",
    detail: "",
    reset: false,
  });
  const state = data.data?.status ?? conv?.agent_state;
  const recoverable = [
    "archived",
    "missing",
    "closed",
    "runtime_unavailable",
    "provisioning",
  ].includes(state ?? "");
  const busy = Boolean(path && pending === path);
  async function change(reset: boolean, bindingId?: string) {
    if (
      !path ||
      busy ||
      (reset && state === "unknown_outcome") ||
      (reset &&
        !window.confirm(
          bindingId
            ? "使用所选运行绑定建立新代次？已有聊天记录仍可查看。"
            : "按 Bot 当前发布版本新建 Agent 上下文？已有聊天记录仍可查看。",
        ))
    )
      return;
    setPending(path);
    setFailure({ path, detail: "", reset });
    try {
      const receipt = `pao-chat-reset:${path}:${data.data?.id ?? ""}:${bindingId ?? ""}`;
      const key = reset
        ? (readSaved<string>(receipt) ?? crypto.randomUUID())
        : undefined;
      if (key) saveLocal(receipt, key);
      const result = await api<AgentSession>(
        reset
          ? path + "/reset-agent-context"
          : data.data?.native_session_id
            ? "agent-sessions/" + data.data.id + "/resume"
            : path + "/agent-session",
        reset ? { session_id: data.data?.id, binding_id: bindingId } : {},
        key,
      );
      if (result.failure_summary)
        setFailure({ path, detail: result.failure_summary, reset });
      data.refresh();
      if (reset) onReset();
    } catch (e) {
      setFailure({ path, detail: (e as Error).message, reset });
      data.refresh();
    } finally {
      setPending((current) => (current === path ? "" : current));
    }
  }
  return {
    ...data,
    state,
    recoverable,
    busy,
    change,
    failure:
      failure.path === path && (failure.reset || recoverable)
        ? failure.detail
        : "",
  };
}

function ChatBindingChoice({
  botId,
  projectId,
  existing,
  disabled,
  apply,
}: {
  botId: string;
  projectId: string | null;
  existing: boolean;
  disabled: boolean;
  apply: (bindingId: string) => void;
}) {
  const [binding, setBinding] = useState("");
  return (
    <form
      className="chat-binding-choice"
      onSubmit={(event) => {
        event.preventDefault();
        if (binding && !disabled) apply(binding);
      }}
    >
      <RuntimeBindingSelect
        botId={botId}
        projectId={projectId}
        purpose="chat"
        value={binding}
        onChange={setBinding}
        disabled={disabled}
      />
      <button
        type="submit"
        className="text-action"
        disabled={disabled || !binding}
      >
        {existing ? "切换运行绑定" : "应用运行绑定"}
      </button>
    </form>
  );
}

export function ChatAgentContext({
  conv,
  agent,
}: {
  conv: Conv;
  agent: ReturnType<typeof useChatAgent>;
}) {
  const s = agent.data;
  const needsReset = Boolean(s);
  const busy =
    agent.busy ||
    ["running", "queued", "unknown_outcome"].includes(agent.state ?? "");
  const events = useData<EventRow[]>(
    s ? "agent-sessions/" + s.id + "/events?latest=true" : "",
    2000,
  );
  const activity = events.data?.filter((event) => event.event_type !== "output_delta").slice(-8);
  const work = useData<LinkedTask[]>(
    conv.project_id ? "conversations/" + conv.id + "/linked-tasks" : "",
    4500,
  );
  return (
    <section className="bwc-context" aria-label="Agent 执行详情">
      <header>
        <h3>Agent 会话</h3>
        <Tag>{agentStatus(agent.state ?? "尚未开始")}</Tag>
      </header>
      <AgentConfigurationComparison botId={conv.bot_id} projectId={conv.project_id} session={s} />
      {s && (
        <details>
          <summary>会话与工作区</summary>
          <dl>
            <Info label={s.native_session_id ? "原生会话" : "PAO 会话"}>
              <code title={s.native_session_id ?? s.id}>{s.native_session_id ?? s.id}</code>
            </Info>
            <Info label="固定引用">
              知识 {s.context_snapshot.knowledge_refs?.length ?? 0} · 技能{" "}
              {s.context_snapshot.skill_version_ids?.length ?? 0}
            </Info>
            {s.workspace_binding_id && (
              <Info label="工作区">
                <a href={href(`bots/${conv.bot_id}/studio?section=workspace${conv.project_id ? `&project=${encodeURIComponent(conv.project_id)}` : ""}`)}>
                  打开关联工作区
                </a>
              </Info>
            )}
          </dl>
        </details>
      )}
      {(agent.failure || agent.error || s?.failure_summary) && (
        <p role="alert">
          {agent.failure || agent.error?.message || s?.failure_summary}
        </p>
      )}
      {conv.status === "open" &&
        !agent.recoverable &&
        agent.state !== "needs_reset" && (
          <button
            className="text-action"
            disabled={busy}
            onClick={() => void agent.change(needsReset)}
          >
            <RotateCcw size={14} />
            {agent.busy
              ? "处理中…"
              : needsReset
                ? "重置 Agent 上下文"
                : "连接 Agent 会话"}
          </button>
        )}
      {conv.status === "open" && (
        <ChatBindingChoice
          key={s?.id ?? conv.id}
          botId={conv.bot_id}
          projectId={conv.project_id}
          existing={Boolean(s)}
          disabled={busy || (agent.data === undefined && !agent.error)}
          apply={(binding) => void agent.change(true, binding)}
        />
      )}
      {!!activity?.length && (
        <details>
          <summary>
            <Clock3 size={14} />
            执行记录
          </summary>
          <ol>
            {activity.map((e) => (
              <li key={e.sequence}>
                {executionEventName(e.event_type)}
                {e.summary?.tool_name && ` · ${e.summary.tool_name}`}
                <small>{stamp(e.created_at)}</small>
              </li>
            ))}
          </ol>
        </details>
      )}
      {work.data?.map((t) => (
        <a key={t.id} className="bwc-task-link" href={href("tasks/" + t.id)}>
          {t.title}
          <small>{t.artifact_names.join("、") || agentStatus(t.status)}</small>
        </a>
      ))}
    </section>
  );
}

export function ContextDivider({ boundary }: { boundary: ContextBoundary }) {
  const automatic = ["archived", "missing"].includes(boundary.reason);
  return (
    <div className="context-divider" role="group" aria-label="Agent 上下文分界">
      <span>
        {boundary.bot_name} ·{" "}
        {automatic
          ? "原生会话失效后已重建上下文"
          : boundary.reason === "binding_switch"
            ? "已切换运行绑定"
            : "已建立新的 Agent 上下文"}{" "}
        · 从此处接续
      </span>
      <details>
        <summary>Profile v{boundary.profile_version_number}</summary>
        <a
          href={href(
            `bots/${boundary.bot_id}/studio?section=history&view=published`,
          )}
        >
          查看版本记录
        </a>
        <small>{boundary.profile_version_id}</small>
      </details>
    </div>
  );
}

export function ThreadContextControls({
  topic,
  members,
  projectId,
  changed,
  readOnly = false,
}: {
  topic: Topic;
  members: LocalBot[];
  projectId: string | null;
  changed: () => void;
  readOnly?: boolean;
}) {
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [pending, setPending] = useState("");
  const [error, setError] = useState("");
  const sessions =
    topic.agent_sessions ?? (topic.agent_session ? [topic.agent_session] : []);
  async function reset(
    session: NonNullable<Topic["agent_session"]>,
    bindingId?: string,
  ) {
    if (
      pending ||
      !window.confirm(
        bindingId
          ? "为此 Thread 成员切换运行绑定并建立新代次？"
          : "为所选 Bot 的当前 Thread 建立新上下文，并采用该 Bot 当前发布的 Profile？分支历史和其他会话保留。",
      )
    )
      return;
    setPending(session.id);
    setError("");
    const receiptKey =
      "pao-thread-reset:" + session.id + (bindingId ? ":" + bindingId : "");
    const key = readSaved<string>(receiptKey) ?? crypto.randomUUID();
    saveLocal(receiptKey, key);
    try {
      await api(
        `threads/${topic.id}/reset-agent-context`,
        {
          bot_id: session.bot_id,
          session_id: session.id,
          binding_id: bindingId,
        },
        key,
      );
      changed();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setPending("");
    }
  }
  return (
    <div className="thread-context-controls">
      {sessions.map((session) => {
        const canReset =
          !readOnly && !pending &&
          !["running", "queued", "unknown_outcome"].includes(session.status) &&
          members.find((bot) => bot.id === session.bot_id)?.lifecycle ===
            "active";
        return (
          <div key={session.id}>
            <span>
              {members.find((bot) => bot.id === session.bot_id)?.display_name ??
                "分支 Bot"}{" "}
              · {agentStatus(session.status)}
            </span>
            <details onToggle={(event) => {
              const open = event.currentTarget.open;
              setExpanded((current) => ({ ...current, [session.bot_id]: open }));
            }}>
              <summary>分支运行与上下文</summary>
              {expanded[session.bot_id] && (
                <AgentConfigurationComparison botId={session.bot_id} projectId={projectId} session={session} />
              )}
              {session.failure_summary && <p role="alert">{session.failure_summary}</p>}
              {!readOnly && (
                <>
                  <button type="button" disabled={!canReset} onClick={() => void reset(session)}>
                    {pending === session.id ? "正在重置…" : "重置分支上下文"}
                  </button>
                  <ChatBindingChoice
                    key={session.id}
                    botId={session.bot_id}
                    projectId={projectId}
                    existing
                    disabled={!canReset}
                    apply={(binding) => void reset(session, binding)}
                  />
                </>
              )}
            </details>
          </div>
        );
      })}
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
