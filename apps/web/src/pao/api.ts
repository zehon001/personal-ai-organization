export type Section = { id: string; title: string; text: string };
export type Norms = { lead: string; sections: Section[] };
export type Card = Norms & { id: string; name: string; tags: string[] };
export type Profile = {
  name: string;
  avatar: string;
  specialty: string;
  group: string;
  workspace: string;
  active_card: string;
  cards: Card[];
  norms: Norms | null;
};
export type Binding = Record<string, string>;
export type Bot = {
  id: string;
  slug: string;
  name: string;
  draft: Profile;
  published: Profile | null;
  revision: number;
  validated: boolean;
  version: number;
  enabled: boolean;
  bindings: Binding;
  order: number;
  current: string;
};
export type Settings = {
  data_root: string;
  workspace_root: string;
  owner: string;
  default_agent: string;
  default_identity?: string;
  default_model: string;
  default_effort: string;
  default_permission: string;
  groups: { id: string; name: string }[];
  disabled: string[];
  revision: number;
  restore_last: boolean;
  show_intro: boolean;
};
export type Agent = {
  id: string;
  name: string;
  identity: string;
  available: boolean;
  detail: string;
  models: { id: string; efforts: string[] }[];
  permissions: string[];
  attachments: string[];
  resume: boolean;
  stop: boolean;
};
export type Skill = {
  name: string;
  description: string;
  source: "local_import" | "agent_install";
  sha256: string;
  imported_at: string;
  enabled: boolean;
  valid: boolean;
  error: string;
  bindings: string[];
};
export type Conversation = {
  id: string;
  bot_id: string;
  title: string;
  version: number;
  workspace: string;
  visible: boolean;
  updated: number;
  thread: string;
  tab_order: number;
  status: string;
  snippet: string;
  directory: string;
};
export type State = {
  initialized: boolean;
  settings: Settings;
  bots: Bot[];
  agents: Agent[];
  skills: Skill[];
  conversations: Conversation[];
  last: string;
  installation: string;
  cursor: number;
};
export type Selection = {
  agent: string;
  identity: string;
  model: string;
  effort: string;
  permission: string;
};
export type Attachment = {
  id: string;
  name: string;
  size: number;
  mime: string;
  sha256: string;
};
export type Scope = {
  bot_id: string;
  conversation_id: string;
  root_id: string;
};
export type Draft = {
  text: string;
  quote: string;
  files: Attachment[];
  selection: Selection | null;
  revision: number;
  cursor: number;
  mentions: string[];
};
export type Message = {
  id: string;
  role: "user" | "assistant";
  content: string;
  seq: number;
  created: number;
  quote: string;
  files: Attachment[];
  replies: number;
  run_id: string;
  state: string;
  activity: string;
  switched: boolean;
  accepted: boolean;
  agent: string;
};
export type Run = {
  id: string;
  state: string;
  activity: string;
  started: number;
  accepted: boolean;
  stop: boolean;
  agent: string;
};
export type Timeline = {
  identity: { name: string; avatar: string } | null;
  messages: Message[];
  draft: Draft;
  active: Selection | null;
  recent: Selection | null;
  usage: { used: number; total: number } | null;
  run: Run | null;
  cursor: number;
  more: boolean;
  root: Message | null;
};
export type Preview = {
  selection: Selection;
  version: number;
  workspace: string;
  prompt: string;
  instructions?: {
    channel: "AGENTS.md" | "developerInstructions";
    cwd: string;
    text: string;
    sha256: string;
  };
  sources: { label: string; text: string }[];
  history: { id: string; label: string; text: string }[];
  excluded: string[];
  omitted: number;
  files: Attachment[];
  skills: { name: string; status: string }[];
  switching: boolean;
  resume: boolean;
  digest: string;
  expires: number;
  previous: Selection | null;
};
export type RecordDetail = Preview & {
  attempts: string[];
  state: string;
  activity: string;
  accepted: boolean;
  written: boolean;
  attempt: number;
  native: string;
  turn: string;
  started: number;
  events: { kind: string; text: string }[];
};
export async function api<T>(
  path: string,
  data?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const form = data instanceof FormData;
  const response = await fetch("/api" + path, {
    method: data === undefined ? "GET" : "POST",
    signal,
    keepalive: path === "/draft" && JSON.stringify(data).length < 16000,
    headers: {
      "X-PAO": "2",
      ...(form || data === undefined
        ? {}
        : { "Content-Type": "application/json" }),
    },
    body: form ? data : JSON.stringify(data),
  });
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = body?.detail;
    throw new Error(
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((x) => x.msg).join("，")
          : "服务暂时不可用，请检查本地连接",
    );
  }
  return body as T;
}
