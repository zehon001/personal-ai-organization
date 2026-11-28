import { useState, useEffect } from "react";
export interface LocalBot {
  id: string;
  slug: string;
  display_name: string;
  description: string;
  lifecycle: string;
  current_profile_version_id: string;
}
export interface Conv {
  id: string;
  title: string;
  bot_id: string;
  project_id: string;
}
export interface Msg {
  id: string;
  sequence: number;
  sender_type: string;
  content: {
    text?: string;
    source?: string;
    generation_state?:
      "queued" | "generating" | "completed" | "failed" | "cancelled";
  };
  created_at: string;
}
export interface Task {
  id: string;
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
    throw new HttpError(
      r.status,
      typeof detail === "string"
        ? detail
        : "请求失败（HTTP " + r.status + "）。",
    );
  }
  return r.json() as Promise<T>;
}
export function useData<T>(path: string, refreshMs = 0) {
  const [tick, bump] = useState(0),
    [state, setState] = useState<{ path: string; data?: T; error?: Error }>({
      path: "",
    });
  useEffect(() => {
    let active = true;
    let timer: number | undefined;
    setState({ path });
    async function read() {
      if (!path) return;
      try {
        const data = await api<T>(path);
        if (active) setState({ path, data });
      } catch (reason) {
        if (active) setState({ path, error: reason as Error });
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
  }, [path, tick, refreshMs]);
  return {
    data: state.path === path ? state.data : undefined,
    error: state.path === path ? state.error : undefined,
    refresh: () => bump((n) => n + 1),
  };
}
