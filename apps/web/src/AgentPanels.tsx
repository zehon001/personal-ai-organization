import "./agent-panels.css";
import { useState } from "react";
import { Clock3, RotateCcw } from "lucide-react";
import {
  api,
  dshPermissionNames,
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
import { Info, State, Tag } from "./ui";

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
  runtime_unavailable: "DSH 暂不可用",
};
export function agentStatus(status: string) {
  return labels[status] ?? status;
}
type Binding = {
  version_number: number;
  enabled: boolean;
  runtime_adapter: string;
  selection: { provider: string; model: string };
  permission_snapshot: AgentSession["permission_snapshot"];
  created_at: string;
};
type EventRow = { sequence: number; event_type: string; created_at: string };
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
const permissionLabel = (permission: string) =>
  dshPermissionNames[permission] ?? permission;

function SessionPermissions({ session }: { session: AgentSession }) {
  const saved = session.permission_snapshot.permission;
  const effective = session.effective_permission ?? saved;
  return (
    <>
      <Info label="当前 DSH 权限">{permissionLabel(effective)}</Info>
      {session.pending_permission && (
        <Info label="待同步权限">
          {permissionLabel(session.pending_permission)}
        </Info>
      )}
      {session.permission_sync_error && (
        <Info label="权限同步失败">{session.permission_sync_error}</Info>
      )}
      {saved !== effective && (
        <Info label="建立时权限">{permissionLabel(saved)}</Info>
      )}
    </>
  );
}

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
          <dl>
            <Info label="运行时">DSH Agent · {s.model_profile_id}</Info>
            <SessionPermissions session={s} />
            <Info label="最近活动">{stamp(s.last_activity_at)}</Info>
            <Info label="Profile">
              <code>{s.profile_version_id}</code>
            </Info>
            <Info label="原生会话">
              <code>{s.runtime_session_ref}</code>
            </Info>
            <Info label="恢复">
              {s.resume_supported &&
              !["closed", "archived", "missing", "unknown_outcome"].includes(
                s.status,
              )
                ? "可核验接续"
                : "须新建上下文"}
            </Info>
          </dl>
          {!readOnly &&
            !["closed", "archived", "missing"].includes(s.status) && (
              <div className="actions">
                {s.status === "running" ? (
                  <button
                    className="text-action"
                    disabled={!!pending}
                    onClick={() => void change(s, "interrupt")}
                  >
                    停止执行
                  </button>
                ) : (
                  <>
                    <button
                      className="text-action"
                      disabled={!!pending}
                      onClick={() => void change(s, "close")}
                    >
                      关闭会话
                    </button>
                    {s.kind === "chat" &&
                      ["failed", "interrupted"].includes(s.status) && (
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

export function BindingsPanel({ botId }: { botId: string }) {
  const rows = useData<Binding[]>("bots/" + botId + "/runtime-bindings", 4000);
  const health = useData<{ connected: boolean; message: string | null }>(
    "runtime/dsh/health",
    8000,
  );
  return (
    <>
      <p role="status">
        {health.data?.connected
          ? "桌面 DSH 已连接"
          : (health.data?.message ??
            health.error?.message ??
            "正在检查桌面 DSH")}
      </p>
      {rows.error && (
        <State kind="error" body={rows.error.message} retry={rows.refresh} />
      )}
      {rows.data?.length === 0 && (
        <State kind="empty" title="尚无已使用的模型绑定" />
      )}
      {rows.data?.map((r) => (
        <section className="bwc-card" key={r.version_number}>
          <header>
            <h3>DSH Agent · v{r.version_number}</h3>
            <Tag>{r.enabled ? "当前绑定" : "历史版本"}</Tag>
          </header>
          <dl>
            <Info label="模型">{r.selection.model}</Info>
            <Info label="提供方">{r.selection.provider}</Info>
            <Info label="原生默认权限">
              {permissionLabel(r.permission_snapshot.permission)}
            </Info>
            <Info label="建立时间">{stamp(r.created_at)}</Info>
          </dl>
        </section>
      ))}
    </>
  );
}

const eventNames: Record<string, string> = {
  "session.created": "建立会话",
  "invocation.queued": "等待 Worker",
  "invocation.started": "Worker 开始执行",
  dispatching: "派发原生请求",
  accepted: "DSH 已接收",
  "turn.started": "开始生成",
  "invocation.completed": "已收到最终回复",
  "invocation.interrupted": "已停止生成",
  "invocation.failed": "执行失败",
  "invocation.unknown_outcome": "等待核验",
  "session.closed": "会话已关闭",
  "session.unavailable": "DSH 暂不可用",
  "session.archived": "Agent 会话已在 DSH 归档",
  "session.missing": "DSH 中的 Agent 会话已缺失",
};

export function useChatAgent(conv: Conv | undefined, onReset: () => void) {
  const path = conv ? "conversations/" + conv.id : "";
  const data = useData<AgentSession | null>(
    path ? path + "/agent-session" : "",
    conv?.status === "open" && (conv.agent_state || conv.dsh_session_id)
      ? 5000
      : 0,
  );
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
    "runtime_unavailable",
    "provisioning",
  ].includes(state ?? "");
  const busy = Boolean(path && pending === path);
  async function change(reset: boolean) {
    if (
      !path ||
      busy ||
      (reset && state === "unknown_outcome") ||
      (reset &&
        !window.confirm(
          "按 Bot 当前发布版本新建 Agent 上下文？已有聊天记录仍可查看。",
        ))
    )
      return;
    setPending(path);
    setFailure({ path, detail: "", reset });
    try {
      const result = await api<AgentSession>(
        path + (reset ? "/reset-agent-context" : "/agent-session"),
        {},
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

export function ChatAgentContext({
  conv,
  agent,
}: {
  conv: Conv;
  agent: ReturnType<typeof useChatAgent>;
}) {
  const s = agent.data;
  const needsReset = Boolean(
    s || conv.dsh_session_id || conv.agent_state === null,
  );
  const events = useData<EventRow[]>(
    s ? "agent-sessions/" + s.id + "/events" : "",
    2000,
  );
  const work = useData<LinkedTask[]>(
    conv.project_id ? "conversations/" + conv.id + "/linked-tasks" : "",
    4500,
  );
  return (
    <section className="bwc-context" aria-label="Agent 执行详情">
      <header>
        <h3>Agent 会话</h3>
        <Tag>{agentStatus(agent.state ?? "历史会话")}</Tag>
      </header>
      {s && (
        <dl>
          <SessionPermissions session={s} />
          <Info label="模型">{s.model_profile_id}</Info>
          <Info label="原生 ID">
            <code title={s.runtime_session_ref}>
              {s.runtime_session_ref.slice(-12)}
            </code>
          </Info>
          <Info label="固定引用">
            知识 {s.context_snapshot.knowledge_refs?.length ?? 0} · 技能{" "}
            {s.context_snapshot.skill_version_ids?.length ?? 0}
          </Info>
        </dl>
      )}
      {(agent.error || s?.failure_summary) && (
        <p role="alert">{agent.error?.message || s?.failure_summary}</p>
      )}
      {conv.status === "open" &&
        !agent.recoverable &&
        agent.state !== "needs_reset" && (
          <button
            className="text-action"
            disabled={
              agent.busy ||
              agent.state === "running" ||
              agent.state === "unknown_outcome"
            }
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
      {events.data && events.data.length > 0 && (
        <details>
          <summary>
            <Clock3 size={14} />
            执行记录
          </summary>
          <ol>
            {events.data.slice(-8).map((e) => (
              <li key={e.sequence}>
                {eventNames[e.event_type] ?? e.event_type}{" "}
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
        {automatic ? "原生会话失效后已重建上下文" : "已建立新的 Agent 上下文"} ·
        从此处接续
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
  changed,
}: {
  topic: Topic;
  members: LocalBot[];
  changed: () => void;
}) {
  const [pending, setPending] = useState("");
  const [error, setError] = useState("");
  const sessions =
    topic.agent_sessions ?? (topic.agent_session ? [topic.agent_session] : []);
  async function reset(session: NonNullable<Topic["agent_session"]>) {
    if (
      pending ||
      !window.confirm(
        "为所选 Bot 的当前 Thread 建立新上下文，并采用该 Bot 当前发布的 Profile？分支历史和其他会话保留。",
      )
    )
      return;
    setPending(session.id);
    setError("");
    const receiptKey = "pao-thread-reset:" + session.id;
    const key = readSaved<string>(receiptKey) ?? crypto.randomUUID();
    saveLocal(receiptKey, key);
    try {
      await api(
        `threads/${topic.id}/reset-agent-context`,
        { bot_id: session.bot_id, session_id: session.id },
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
      {sessions.map((session) => (
        <div key={session.id}>
          <span>
            {members.find((bot) => bot.id === session.bot_id)?.display_name ??
              "分支 Bot"}{" "}
            · {agentStatus(session.status)}
          </span>
          <details>
            <summary>固定 Profile</summary>
            <code>{session.profile_version_id}</code>
            <code>{session.runtime_session_ref}</code>
            <p>重置将采用此 Bot 当前发布版本。</p>
          </details>
          <button
            type="button"
            disabled={
              !!pending ||
              ["running", "queued", "unknown_outcome", "provisioning"].includes(
                session.status,
              ) ||
              members.find((bot) => bot.id === session.bot_id)?.lifecycle !==
                "active"
            }
            onClick={() => void reset(session)}
          >
            {pending === session.id ? "正在重置…" : "重置分支上下文"}
          </button>
        </div>
      ))}
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
