import "./agent-panels.css";
import { useState } from "react";
import { Clock3, FileText, Folder, RotateCcw } from "lucide-react";
import { api, useData, type Conv } from "./core-client";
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
  closed: "已关闭",
  degraded: "需要修复",
  archived: "已归档",
  suspended: "已暂停",
  runtime_unavailable: "DSH 暂不可用",
};
export function agentStatus(status: string) {
  return labels[status] ?? status;
}
type Session = {
  id: string;
  kind: string;
  conversation_id: string | null;
  task_run_id: string | null;
  runtime_session_ref: string;
  project_id: string;
  status: string;
  last_activity_at: string;
  profile_version_id: string;
  model_profile_id: string;
  resume_supported: boolean;
  failure_summary: string | null;
  context_snapshot: { skill_version_ids?: string[]; knowledge_refs?: string[] };
};
type Binding = {
  version_number: number;
  enabled: boolean;
  runtime_adapter: string;
  selection: { provider: string; model: string };
  created_at: string;
};
type EventRow = { sequence: number; event_type: string; created_at: string };
export type WorkBinding = {
  id: string;
  status: string;
  root_key: string;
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

export function ManagedWorkspace({
  botId,
  binding,
  refresh,
  readOnly,
}: {
  botId: string;
  binding: WorkBinding | null;
  refresh: () => void;
  readOnly: boolean;
}) {
  const path = "bots/" + botId + "/workspace";
  const [folder, setFolder] = useState("");
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState("");
  const files = useData<{ name: string; directory: boolean; bytes: number }[]>(
    binding?.status === "ready"
      ? path + "/files?path=" + encodeURIComponent(folder)
      : "",
  );
  async function change(action: string) {
    if (
      busy ||
      (action === "archive" &&
        !window.confirm("归档后将停止接收新会话，工作文件和历史会保留。"))
    )
      return;
    setBusy(true);
    setFeedback("");
    try {
      const r = await api<WorkBinding>(path + "/" + action, {});
      setFeedback(r.failure_summary ?? agentStatus(r.status));
      refresh();
      files.refresh();
    } catch (e) {
      setFeedback((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section aria-label="组织工作区" className="bwc-card">
      <header>
        <h3>
          <Folder size={18} aria-hidden="true" />
          组织工作区
        </h3>
        <Tag>{agentStatus(binding?.status ?? "provisioning")}</Tag>
      </header>
      <dl>
        <Info label="逻辑目录">
          <code>{binding?.root_key ?? "等待分配"}</code>
        </Info>
        {binding && (
          <>
            <Info label="容量">
              {(binding.used_bytes / 1024).toFixed(1)} KiB /{" "}
              {binding.quota_bytes / 1048576} MiB
            </Info>
            <Info label="最近检查">
              {binding.last_verified_at
                ? stamp(binding.last_verified_at)
                : "尚未检查"}
            </Info>
          </>
        )}
      </dl>
      {binding?.failure_summary && (
        <p role="alert">{binding.failure_summary}</p>
      )}
      {binding?.status === "ready" && (
        <details>
          <summary>浏览工作区文件</summary>
          <div className="bwc-files">
            {folder && (
              <button
                className="text-action"
                onClick={() =>
                  setFolder(folder.split("/").slice(0, -1).join("/"))
                }
              >
                返回上级
              </button>
            )}
            <small>/{folder}</small>
            {files.error && <p role="alert">{files.error.message}</p>}
            {files.data?.map((f) =>
              f.directory ? (
                <button
                  className="text-action"
                  key={f.name}
                  onClick={() =>
                    setFolder(folder ? folder + "/" + f.name : f.name)
                  }
                >
                  <Folder size={15} />
                  {f.name}
                </button>
              ) : (
                <span key={f.name}>
                  <FileText size={15} />
                  {f.name} · {f.bytes} B
                </span>
              ),
            )}
            {files.data?.length === 0 && <small>目录为空</small>}
          </div>
        </details>
      )}
      {!readOnly && binding?.status !== "archived" && (
        <div className="actions">
          <button
            className="button"
            disabled={busy}
            onClick={() =>
              void change(
                binding?.status === "degraded" ? "repair" : "provision",
              )
            }
          >
            {binding?.status === "ready"
              ? "检查工作区"
              : binding?.status === "degraded"
                ? "修复工作区"
                : "建立工作区"}
          </button>
          {binding?.status === "ready" && (
            <button
              className="text-action"
              disabled={busy}
              onClick={() => void change("archive")}
            >
              归档工作区
            </button>
          )}
        </div>
      )}
      {feedback && <p role="status">{feedback}</p>}
    </section>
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
  async function change(s: Session, action: "resume" | "interrupt" | "close") {
    if (
      pending ||
      (action === "close" &&
        !window.confirm("关闭此 Agent 会话并保留执行历史？"))
    )
      return;
    setFailure("");
    setPending(s.id);
    try {
      const row = await api<Session>(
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
  const items = useData<Session[]>(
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
            {s.kind === "chat" ? "聊天" : "任务"} · {s.project_id} ·{" "}
            {agentStatus(s.status)}
          </summary>
          <dl>
            <Info label="运行时">DSH Agent · {s.model_profile_id}</Info>
            <Info label="最近活动">{stamp(s.last_activity_at)}</Info>
            <Info label="Profile">
              <code>{s.profile_version_id}</code>
            </Info>
            <Info label="原生会话">
              <code>{s.runtime_session_ref}</code>
            </Info>
            <Info label="恢复">
              {s.resume_supported &&
              !["closed", "unknown_outcome"].includes(s.status)
                ? "可核验接续"
                : "须新建上下文"}
            </Info>
          </dl>
          {!readOnly && s.status !== "closed" && (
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
            <Info label="权限">只读 · 无工具</Info>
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
};
export function ChatAgentContext({
  conv,
  onChange,
}: {
  conv: Conv;
  onChange: () => void;
}) {
  const path = "conversations/" + conv.id;
  const data = useData<Session | null>(path + "/agent-session", 2000);
  const s = data.data;
  const needsReset = Boolean(
    s || conv.dsh_session_id || conv.agent_state === null,
  );
  const events = useData<EventRow[]>(
    s ? "agent-sessions/" + s.id + "/events" : "",
    2000,
  );
  const work = useData<LinkedTask[]>(path + "/linked-tasks", 4500);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  async function change(reset: boolean) {
    if (
      busy ||
      (reset &&
        !window.confirm(
          "按 Bot 当前发布版本新建 Agent 上下文？已有聊天记录仍可查看。",
        ))
    )
      return;
    setBusy(true);
    setError("");
    try {
      await api(path + (reset ? "/reset-agent-context" : "/agent-session"), {});
      data.refresh();
      onChange();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="bwc-context" aria-label="Agent 执行详情">
      <header>
        <h3>Agent 会话</h3>
        <Tag>{agentStatus(s?.status ?? conv.agent_state ?? "历史会话")}</Tag>
      </header>
      {s && (
        <dl>
          <Info label="模型">{s.model_profile_id}</Info>
          <Info label="执行目录">
            <code>sessions/chat/{conv.id.slice(0, 8)}…</code>
          </Info>
          <Info label="原生 ID">
            <code title={s.runtime_session_ref}>
              {s.runtime_session_ref.slice(-12)}
            </code>
          </Info>
          <Info label="工具权限">只读 · 工具已禁用</Info>
          <Info label="固定引用">
            知识 {s.context_snapshot.knowledge_refs?.length ?? 0} · 技能{" "}
            {s.context_snapshot.skill_version_ids?.length ?? 0}
          </Info>
        </dl>
      )}
      {(error || data.error || s?.failure_summary) && (
        <p role="alert">{error || data.error?.message || s?.failure_summary}</p>
      )}
      {conv.status === "open" && (
        <button
          className="text-action"
          disabled={busy || s?.status === "running"}
          onClick={() => void change(needsReset)}
        >
          <RotateCcw size={14} />
          {busy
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
