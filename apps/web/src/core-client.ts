import { useCallback, useState, useEffect } from "react";
export interface LocalBot {
  id: string;
  slug: string;
  display_name: string;
  description: string;
  tags?: string[];
  avatar_asset_id?: string | null;
  lifecycle: string;
  current_profile_version_id: string | null;
  default_conversation_id: string | null;
}
export type ProjectChoice = { id: string; title: string };
export type BindingPreferences = {
  default_binding_id: string | null;
  backup_binding_id: string | null;
  revision: number;
};
export type RuntimePreferences = Record<"chat" | "task", BindingPreferences>;
export type CapabilityField = { title?: string; type?: string; format?: string; enum?: string[]; anyOf?: CapabilityField[] };
export type CapabilityManifest = {
  id: string;
  title: string;
  version: number;
  actions: string[];
  purposes: string[];
  risk: string;
  owner_action: boolean;
  requires_project: boolean;
  extension: string | null;
  ui_key: string | null;
  tool_id: string | null;
  source_events: string[];
  event_input: string | null;
  input_schema: { properties?: Record<string, CapabilityField>; required?: string[] };
};
export type ToolGrant = { id: string; tool_id: string; revoked_at: string | null };
export type CapabilityGrant = {
  id: string;
  project_id: string | null;
  bot_id: string;
  capability_id: string;
  version: number;
  actions: string[];
  revoked_at: string | null;
  tool_grants: ToolGrant[];
};
export type CapabilitySelection = { binding_id: string; action?: string; input: Record<string, unknown> };
export type CapabilityInvocation = {
  id: string;
  capability_id: string;
  project_id: string | null;
  version: number;
  status: string;
  result: { status: string; text: string; data: Record<string, unknown> } | null;
  evidence: { id: string; kind: string; source_ref: string; sha256: string | null }[];
};
export type ConversationScope = "organization" | "project";
export type AgentSessionStatus =
  | "ready"
  | "provisioning"
  | "queued"
  | "running"
  | "completed"
  | "failed"
  | "archived"
  | "missing"
  | "interrupted"
  | "runtime_unavailable"
  | "unknown_outcome"
  | "closed"
  | "needs_reset";
export interface Conv {
  id: string;
  title: string;
  status: string;
  bot_id: string;
  project_id: string | null;
  scope: ConversationScope;
  is_default: boolean;
  profile_version_id: string | null;
  agent_state?: AgentSessionStatus | null;
  latest_message?: string | null;
  last_activity_at?: string | null;
  created_at?: string;
  updated_at?: string;
}
export type RuntimePreview = {
  binding_id: string | null;
  binding_version_id: string | null;
  binding_name: string | null;
  binding_version: number | null;
  runtime_instance_id: string | null;
  connection: string | null;
  agent_type: string | null;
  provider?: string | null;
  model: string | null;
  reasoning: string | null;
  permission: string | null;
  selected_by: "default" | "backup" | "explicit" | null;
  observed_at: string;
  error: { code: string; message: string } | null;
  default_error: { code: string; message: string } | null;
};

export type SessionConfiguration = {
  runtime_instance_id?: string | null;
  connection?: string | null;
  agent_type?: string | null;
  runtime_binding_id?: string | null;
  runtime_binding_version_id?: string | null;
  binding_name?: string | null;
  binding_version?: number | null;
  runtime_adapter: string | null;
  profile_version?: number | null;
  provider?: string | null;
  model: string | null;
  reasoning?: string | null;
  native_configuration_confirmed?: boolean;
  native_turn_accepted_at?: string | null;
  permission_snapshot: { permission?: string };
};
export type ThreadAgentSession = SessionConfiguration & {
  id: string;
  bot_id: string;
  native_session_id: string | null;
  workspace_binding_id?: string | null;
  profile_version_id: string;
  status: AgentSessionStatus;
  failure_summary: string | null;
  generation: number;
};
export type AgentSession = ThreadAgentSession & {
  kind: string;
  scope_key?: string;
  conversation_id: string | null;
  task_run_id: string | null;
  project_id: string | null;
  last_activity_at: string;
  resume_supported: boolean;
  interrupt_supported?: boolean;
  context_snapshot: { skill_version_ids?: string[]; knowledge_refs?: string[] };
};

export const agentLifecycleEvents = [
  "agent.invocation_started",
  "agent.execution_accepted",
  "agent.execution_started",
  "agent.waiting_approval",
  "agent.execution_completed",
  "agent.execution_failed",
  "agent.execution_interrupted",
  "agent.execution_unknown",
];

export const organizationScopeName = "组织全局";
export const workspaceScopeQuery = (project: string | null) =>
  project === null
    ? "scope=organization"
    : "project_id=" + encodeURIComponent(project);
export const dshPermissionNames: Record<string, string> = {
  "read-only": "只读",
  "workspace-write": "工作区可写",
  "danger-full-access": "完全访问",
};

export type Block =
  | { type: "text"; text: string }
  | { type: "image"; attachment_id: string; alt_text: string }
  | { type: "mention"; bot_id: string; display_name: string };
export type Recipient = {
  id: string;
  display_name: string;
  slug: string;
  vision: boolean;
  model_available: boolean;
};
export interface ThreadSummary {
  id: string;
  reply_count: number;
  latest_reply?: {
    sender_type: string;
    sender_id: string;
    sender_name: string;
    summary: string;
    created_at: string;
  } | null;
  last_activity_at: string;
}
export interface MessageAttachment {
  id: string;
  message_id: string;
  name: string;
  mime_type: "text/plain" | "text/markdown";
  byte_size: number;
  checksum: string;
  scanned_at: string;
}
export type TextAttachmentInput = {
  name: string;
  mime_type: "text/plain" | "text/markdown";
  content: string;
};
export type AttachmentRef =
  | { kind: "history"; attachment_id: string; checksum: string }
  | {
      kind: "workspace";
      bot_id: string;
      project_id: string | null;
      generation: number;
      session_id?: string;
      path: string;
      sha256: string;
    };
export type ComposerReference = {
  id: string;
  ref: AttachmentRef;
  name: string;
  bytes: number;
  source: string;
  preview?: string;
};
export interface Msg {
  id: string;
  sequence: number;
  sender_type: string;
  sender_id: string;
  content_json?: Block[];
  attachments?: MessageAttachment[];
  reply_to_message_id?: string | null;
  thread_id?: string | null;
  root_thread_id?: string | null;
  thread_summary?: ThreadSummary | null;
  delivery_status?:
    "sent" | "queued" | "running" | "completed" | "failed" | "cancelled";
  invocation?: {
    id: string;
    bot_id: string;
    bot_name: string;
    status: string;
    failure_reason: string | null;
    agent_session_id?: string | null;
    native_turn_accepted?: boolean;
    agent_invocation_id?: string | null;
    capability_invocation_id?: string | null;
    outcome_certainty?: string | null;
    dispatched?: boolean;
    interrupt_supported?: boolean | null;
    usage?: { output_tokens?: number; cached_input_tokens?: number } | null;
    attempt: number;
  };
  content: {
    text?: string;
    skill_receipt_id?: string;
    source?: string;
    runtime?: string;
    model?: string;
    show_model_badge?: boolean;
    report_progress?: boolean;
    generation_state?:
      "queued" | "generating" | "completed" | "failed" | "cancelled";
  };
  created_at: string;
}
export type ContextBoundary = {
  id: string;
  start_sequence: number;
  bot_id: string;
  bot_name: string;
  profile_version_id: string;
  profile_version_number: number;
  reason: string;
  created_at: string;
};
export interface Topic {
  id: string;
  conversation_id: string;
  root_message_id: string;
  profile_version_id: string;
  root: Msg;
  messages: Msg[];
  summary: ThreadSummary;
  runtime_state: AgentSessionStatus | "available" | "not_started";
  agent_sessions?: ThreadAgentSession[];
  agent_session?: ThreadAgentSession | null;
}
export interface Task {
  id: string;
  binding_id?: string | null;
  execution_mode: "agent_runtime" | "capability" | "historical";
  capability_binding_id?: string | null;
  title: string;
  objective: string;
  assignee_bot_id: string;
  project_id: string;
  status: string;
  risk_level: string;
  request_id: string;
  acceptance_criteria: string[];
  retryable: boolean;
  updated_at: string;
  attempt: number;
  error_message: string | null;
  runs?: {
    id: string;
    runtime_adapter: string;
    runtime_source?: string | null;
    pao_session_id?: string | null;
    runtime_binding_version_id?: string | null;
    agent_invocation_id?: string | null;
    capability_invocation_id?: string | null;
    agent_invocation_status?: string | null;
    dispatched?: boolean;
    interrupt_supported?: boolean | null;
    cost_metadata?: { output_tokens?: number; cached_input_tokens?: number };
    status: string;
    profile_version_id: string;
  }[];
  artifacts?: { id: string; name: string; content: string; checksum: string }[];
  dependency_ids?: string[];
  requirements?: { input_question?: string; input_answer?: string } | null;
}
export interface EventItem {
  cursor: number;
  event_id: string;
  event_type: string;
  occurred_at: string;
  actor: unknown;
  aggregate_type: string;
  aggregate_id: string;
}
export class HttpError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly issues?: { path: string; message: string }[],
  ) {
    super(message);
  }
}
export async function api<T>(
  path: string,
  body?: unknown,
  key?: string,
  method = "POST",
): Promise<T> {
  const r = await fetch("/api/v1/" + path, {
    method: body ? method : "GET",
    headers: body
      ? {
          "Content-Type": "application/json",
          "Idempotency-Key": key ?? crypto.randomUUID(),
        }
      : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!r.ok) {
    const detail = (await r.json().catch(() => ({}))).detail;
    const issues = Array.isArray(detail)
      ? detail.map((i) => ({
          path:
            i.path ??
            (i.loc ?? [])
              .filter((p: string) => !["body", "profile"].includes(p))
              .join("."),
          message: i.message ?? i.msg ?? "字段验证失败",
        }))
      : undefined;
    throw new HttpError(
      r.status,
      typeof detail === "string"
        ? detail
        : issues?.length
          ? "请检查配置字段。"
          : "请求失败（HTTP " + r.status + "）。",
      issues,
    );
  }
  return r.json() as Promise<T>;
}
export function useData<T>(path: string, refreshMs = 0, revision = 0) {
  const [tick, bump] = useState(0),
    [state, setState] = useState<{ path: string; tick: number; revision: number; data?: T; error?: Error }>({
      path: "",
      tick: -1,
      revision: -1,
    });
  useEffect(() => {
    let active = true;
    let timer: number | undefined;
    setState((previous) => previous.path === path ? previous : { path, tick: -1, revision: -1 });
    async function read() {
      if (!path) return;
      try {
        const data = await api<T>(path);
        if (active) setState({ path, tick, revision, data });
      } catch (reason) {
        if (active)
          setState((previous) => ({
            path,
            tick,
            revision,
            error: reason as Error,
            data:
              reason instanceof TypeError && previous.path === path
                ? previous.data
                : undefined,
          }));
      } finally {
        if (active && refreshMs) timer = window.setTimeout(check, refreshMs);
      }
    }
    function check() {
      if (document.hidden) timer = window.setTimeout(check, refreshMs);
      else void read();
    }
    void read();
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [path, tick, refreshMs, revision]);
  const refresh = useCallback(() => bump((n) => n + 1), []);
  useEffect(() => {
    if (!path) return;
    const revalidate = () => {
      if (!document.hidden) refresh();
    };
    window.addEventListener("focus", revalidate);
    window.addEventListener("online", revalidate);
    document.addEventListener("visibilitychange", revalidate);
    return () => {
      window.removeEventListener("focus", revalidate);
      window.removeEventListener("online", revalidate);
      document.removeEventListener("visibilitychange", revalidate);
    };
  }, [path, refresh]);
  return {
    data: state.path === path ? state.data : undefined,
    error: state.path === path ? state.error : undefined,
    loading: !!path && (state.path !== path || state.tick !== tick || state.revision !== revision),
    refresh,
  };
}
