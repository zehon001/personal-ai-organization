import { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  FileText,
  Folder,
  FolderOpen,
  ChevronRight,
  Download,
} from "lucide-react";
import {
  api,
  HttpError,
  useData,
  workspaceScopeQuery,
  type Conv,
  type AgentSession,
} from "./core-client";
import { referenceToComposer } from "./chat-drafts";

type Entry = {
  name: string;
  directory: boolean;
  bytes: number;
  modified_at: number | null;
  mime: string | null;
};
type Meta = Entry & { sha256: string; text?: string; stage_id?: string };
type Receipt = {
  id: string;
  sha256: string;
  state: string;
  path: string;
  version: number;
};
type FileDraft = {
  editId?: string;
  folder: string;
  name: string;
  text: string;
  selected?: Meta;
  generation: number;
};
type FileOperation = {
  id: string;
  scope: FileScope;
  body?: Record<string, unknown>;
  file?: { name: string };
  stage?: Receipt;
  receipt?: Receipt;
  state: "pending" | "unknown" | "failed" | "complete";
  draftKey?: string;
  revision?: string;
};
import { draftBlob, readSaved, savedKeys, saveLocal } from "./draft-storage";
type Trash = { id: string; logical_path: string };
type Activity = {
  id: string;
  logical_path: string;
  operation: string;
  status: string;
  created_at: string;
};
export type FileScope = {
  project_id: string | null;
  generation: number;
  session_id?: string;
};
const writable = (p: string) =>
  ["shared/inbox", "shared/reference", "output", "tmp"].some(
    (a) => p === a || p.startsWith(a + "/"),
  );
export function WorkspaceFiles({
  base,
  scope,
  readOnly,
  initial = "",
}: {
  base: string;
  scope: FileScope;
  readOnly: boolean;
  initial?: string;
}) {
  const prefix = `pao-workspace-draft:${base}:${scope.project_id ?? "organization"}:${scope.session_id ?? "root"}:`;
  const legacyOperationKey = prefix + "operation";
  const operationKey = legacyOperationKey + ":" + scope.generation;
  const isOperationKey = (key: string) =>
    key === legacyOperationKey || key.startsWith(legacyOperationKey + ":");
  function currentOperation() {
    const saved =
      readSaved<FileOperation>(operationKey) ??
      readSaved<FileOperation>(legacyOperationKey);
    return saved?.scope.generation === scope.generation ? saved : undefined;
  }
  function historicalOperations() {
    const records = new Map<string, FileOperation>();
    for (const key of savedKeys(legacyOperationKey)) {
      const op = isOperationKey(key)
        ? readSaved<FileOperation>(key)
        : undefined;
      if (op && op.scope.generation !== scope.generation)
        records.set(op.id, op);
    }
    return [...records.values()];
  }
  const [folder, setFolder] = useState(initial);
  const [draftKey, setDraftKey] = useState("");
  const editRevision = useRef<string>(crypto.randomUUID());
  const [editGeneration, setEditGeneration] = useState(scope.generation);
  const [drafts, setDrafts] = useState(() =>
    savedKeys(prefix).filter((key) => !isOperationKey(key)),
  );
  const [conflict, setConflict] = useState("");
  const [storageProblem, setStorageProblem] = useState("");
  const [operation, setOperation] = useState(currentOperation);
  const [history, setHistory] = useState(historicalOperations);
  const operationFile = useRef<File | undefined>(undefined);
  const view = useRef(0);
  const alive = useRef(true);
  useEffect(
    () => () => {
      alive.current = false;
      view.current++;
    },
    [],
  );
  const [selected, setSelected] = useState<Meta>();
  const [name, setName] = useState("");
  const [text, setText] = useState("");
  const [editing, setEditing] = useState(false);
  const [destination, setDestination] = useState("");
  const [pending, setPending] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [choosingChat, setChoosingChat] = useState(false);
  const [target, setTarget] = useState("");
  const [error, setError] = useState("");
  const query =
    workspaceScopeQuery(scope.project_id) +
    (scope.session_id
      ? "&session_id=" + encodeURIComponent(scope.session_id)
      : "");
  const files = useData<Entry[]>(
    base + "/files?" + query + "&path=" + encodeURIComponent(folder),
  );
  const trash = useData<Trash[]>(base + "/trash?" + query);
  const conversations = useData<Conv[]>(choosingChat ? "conversations" : "");
  const sourceSession = useData<AgentSession>(
    choosingChat && scope.session_id
      ? "agent-sessions/" + scope.session_id
      : "",
  );
  const currentChat = /^#\/?chat\/([^?]+)/.exec(location.hash)?.[1];
  const currentThread = new URLSearchParams(
    location.hash.split("?")[1] ?? "",
  ).get("thread");
  const chatTargets = (conversations.data ?? [])
    .filter(
      (chat) =>
        chat.bot_id === base.split("/")[1] &&
        chat.project_id === scope.project_id &&
        chat.status === "open" &&
        (!scope.session_id ||
          (sourceSession.data &&
            (!sourceSession.data.conversation_id ||
              sourceSession.data.conversation_id === chat.id))),
    )
    .flatMap((chat) => {
      const thread = sourceSession.data?.scope_key?.startsWith("thread:")
        ? sourceSession.data.scope_key.slice(7)
        : undefined;
      if (thread)
        return [
          {
            value: chat.id + ":" + thread,
            label: chat.title + " · 所选 Session 的 Thread",
            chat: chat.id,
            thread,
          },
        ];
      return [
        {
          value: chat.id + ":main",
          label: chat.title + " · 主会话",
          chat: chat.id,
          thread: undefined as string | undefined,
        },
        ...(!scope.session_id && chat.id === currentChat && currentThread
          ? [
              {
                value: chat.id + ":" + currentThread,
                label: chat.title + " · 当前 Thread",
                chat: chat.id,
                thread: currentThread,
              },
            ]
          : []),
      ];
    });
  const canWrite = !readOnly && !!files.data && !files.error;
  const pathFor = (child: string) => (folder ? folder + "/" + child : child);
  useLayoutEffect(() => {
    if (!editing || !draftKey) return;
    const draft: FileDraft = {
      editId: editRevision.current,
      folder,
      name,
      text,
      selected,
      generation: editGeneration,
    };
    if (!saveLocal(draftKey, draft))
      setStorageProblem(
        "浏览器无法保存文件草稿，请保留本页。当前编辑内容仍可复制或提交。",
      );
  }, [draftKey, editing, folder, name, prefix, editGeneration, selected, text]);
  useEffect(() => {
    const update = () => {
      setDrafts(savedKeys(prefix).filter((key) => !isOperationKey(key)));
      setOperation(currentOperation());
      setHistory(historicalOperations());
    };
    window.addEventListener("pao-drafts-changed", update);
    return () => window.removeEventListener("pao-drafts-changed", update);
    // WorkspaceFiles is keyed by scope and generation.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [operationKey, prefix]);
  async function resume(key: string) {
    const draft = readSaved<FileDraft>(key);
    if (!draft) return;
    const token = ++view.current;
    editRevision.current = draft.editId ?? crypto.randomUUID();
    setFolder(draft.folder);
    setName(draft.name);
    setText(draft.text);
    setSelected(draft.selected);
    setDraftKey(key);
    setEditing(true);
    setEditGeneration(draft.generation);
    setConflict(
      draft.generation !== scope.generation
        ? "工作区代次已变化。旧草稿保留，请核对目标后明确采用当前版本。"
        : "",
    );
    if (draft.selected) {
      try {
        const current = await api<Meta>(
          base +
            "/files/content?" +
            query +
            "&path=" +
            encodeURIComponent(draft.folder + "/" + draft.name),
        );
        if (token === view.current && current.sha256 !== draft.selected.sha256)
          setConflict("服务端版本已变化；草稿仍基于原 SHA，未覆盖新文件。");
      } catch (reason) {
        if (token === view.current)
          setConflict("目标文件当前不可用：" + (reason as Error).message);
      }
    }
  }
  function begin(meta?: Meta) {
    view.current++;
    editRevision.current = crypto.randomUUID();
    const key =
      prefix +
      scope.generation +
      ":" +
      (meta ? pathFor(meta.name) : "@new/" + folder);
    if (readSaved<FileDraft>(key)) {
      void resume(key);
      return;
    }
    setEditGeneration(scope.generation);
    setDraftKey(key);
    setSelected(meta);
    setName(meta?.name ?? "");
    setText(meta?.text ?? "");
    setEditing(true);
    setConflict("");
  }
  function persistOperation(op: FileOperation, register = false) {
    const stored = currentOperation();
    if (register ? stored && stored.state !== "complete" : stored?.id !== op.id)
      throw new Error("原操作记录已变化，已保留当前操作，请重新核对。");
    if (!saveLocal(operationKey, op))
      throw new Error("无法保存操作身份，已停止提交，请保留本页后重试。");
    if (readSaved<FileOperation>(legacyOperationKey)?.id === op.id)
      saveLocal(legacyOperationKey, undefined);
    if (alive.current) setOperation({ ...op });
  }
  async function saveOperation(op: FileOperation, file?: File) {
    if (op.scope.generation !== scope.generation)
      throw new Error("历史代次仅支持只读核验，不会重放写入。");
    const token = view.current;
    const persist = () => persistOperation(op);
    op.state = "pending";
    persist();
    try {
      if (!op.stage && op.file) {
        const source =
          file ??
          operationFile.current ??
          (await draftBlob(operationKey + ":" + op.id)) ??
          (await draftBlob(legacyOperationKey + ":" + op.id));
        if (!source)
          throw new HttpError(
            409,
            "上传原文件无法恢复，请重新选择；原操作身份仍保留。",
          );
        const form = new FormData();
        form.append("file", source, op.file.name);
        if (op.scope.project_id !== null)
          form.append("project_id", op.scope.project_id);
        form.append("generation", String(op.scope.generation));
        const response = await fetch("/api/v1/" + base + "/upload", {
          method: "POST",
          headers: { "Idempotency-Key": op.id },
          body: form,
        });
        if (!response.ok)
          throw new HttpError(
            response.status,
            (await response.json()).detail ?? "上传被拒绝",
          );
        op.stage = (await response.json()) as Receipt;
        persist();
      } else if (!op.stage) {
        op.stage = await api<Receipt>(base + "/files", op.body, op.id);
        persist();
      }
      op.receipt = await api<Receipt>(
        base + "/files/" + op.stage!.id + "/commit",
        op.scope,
        op.id + ":commit",
      );
      op.state = "complete";
      persist();
      const unchanged =
        !op.draftKey || JSON.stringify(readSaved(op.draftKey)) === op.revision;
      if (op.draftKey && unchanged) saveLocal(op.draftKey, undefined);
      if (op.file) {
        void draftBlob(operationKey + ":" + op.id, null).catch(() => {});
        void draftBlob(legacyOperationKey + ":" + op.id, null).catch(() => {});
      }
      if (alive.current && token === view.current) {
        const targetFolder = op.receipt.path.split("/").slice(0, -1).join("/");
        const meta = await api<Meta>(
          base +
            (/\.(txt|md|csv|json|log)$/.test(op.receipt.path)
              ? "/files/content?"
              : "/files/stat?") +
            query +
            "&path=" +
            encodeURIComponent(op.receipt.path),
        ).catch(() => undefined);
        if (token !== view.current) return "文件已确认提交";
        const later = op.draftKey ? readSaved(op.draftKey) : undefined;
        if (unchanged && (!later || JSON.stringify(later) === op.revision)) {
          setFolder(targetFolder);
          setSelected(meta);
          setEditing(false);
          setConflict("");
        } else
          setConflict("原操作已提交；后续草稿保留，请重新读取当前版本后提交。");
      }
      const destination = op.receipt.path.startsWith("shared/inbox/") ? "已提交至收件箱" : "文件已提交";
      return `${destination}（当前位置版本 ${op.receipt.version}）`;
    } catch (reason) {
      op.state =
        reason instanceof HttpError && reason.status < 500
          ? "failed"
          : "unknown";
      persist();
      if (
        reason instanceof HttpError &&
        reason.status === 409 &&
        op.draftKey &&
        alive.current &&
        token === view.current
      )
        setConflict("原操作发生冲突，修改已保留：" + reason.message);
      throw new Error(
        (op.state === "unknown"
          ? "结果尚未确认，请核验原操作。"
          : "操作被明确拒绝，内容已保留。") + (reason as Error).message,
      );
    }
  }
  async function checkOperation(op: FileOperation) {
    const token = view.current;
    const query = new URLSearchParams({
      ...Object.fromEntries(
        new URLSearchParams(workspaceScopeQuery(op.scope.project_id)),
      ),
      generation: String(op.scope.generation),
      ...(op.scope.session_id ? { session_id: op.scope.session_id } : {}),
    });
    const receipt = await api<Receipt | null>(
      base + "/file-operations/" + op.id + "?" + query,
    );
    if (!receipt) return "尚未找到原操作回执，历史待核验记录继续保留。";
    const next: FileOperation = { ...op, stage: receipt };
    if (receipt.state === "committed") {
      next.state = "complete";
      next.receipt = receipt;
    } else if (["cancelled", "expired"].includes(receipt.state))
      next.state = "failed";
    const key = legacyOperationKey + ":" + op.scope.generation;
    const stored =
      readSaved<FileOperation>(key) ??
      readSaved<FileOperation>(legacyOperationKey);
    if (
      stored?.id !== op.id ||
      (stored.state === "complete" && next.state !== "complete")
    )
      return "已读取原回执，当前操作记录已更新，保留更新后的状态。";
    if (!saveLocal(key, next))
      throw new Error("无法持久保存核验回执，原操作记录仍保留。");
    if (readSaved<FileOperation>(legacyOperationKey)?.id === op.id)
      saveLocal(legacyOperationKey, undefined);
    if (next.state === "complete") {
      const unchanged =
        op.draftKey && JSON.stringify(readSaved(op.draftKey)) === op.revision;
      if (op.draftKey && unchanged) saveLocal(op.draftKey, undefined);
      if (
        alive.current &&
        token === view.current &&
        op.scope.generation === scope.generation &&
        op.draftKey === draftKey
      ) {
        if (unchanged) {
          setEditing(false);
          setSelected(undefined);
          setConflict("");
        } else
          setConflict("原操作已提交；后续草稿保留，请重新读取当前版本后提交。");
      }
      if (op.file) {
        void draftBlob(key + ":" + op.id, null).catch(() => {});
        void draftBlob(legacyOperationKey + ":" + op.id, null).catch(() => {});
      }
      return "原操作已确认提交（版本 " + receipt.version + "）；未重放旧写入。";
    }
    return next.state === "failed"
      ? "原暂存已结束，修改仍保留。"
      : "原暂存仍在，尚无提交回执；历史记录继续保留。";
  }
  function go(path: string) {
    view.current++;
    setDraftKey("");
    setConflict("");
    setChoosingChat(false);
    setFolder(path);
    setSelected(undefined);
    setEditing(false);
    setDestination("");
    setName("");
    setFeedback("");
    setError("");
  }
  async function run(action: () => Promise<string>, onSuccess?: () => void) {
    const token = view.current;
    setPending(true);
    setError("");
    try {
      const message = await action();
      if (!alive.current || token !== view.current) return;
      onSuccess?.();
      setFeedback(message);
      files.refresh();
      trash.refresh();
    } catch (e) {
      if (alive.current && token === view.current)
        setError((e as Error).message);
    } finally {
      if (alive.current) setPending(false);
    }
  }
  async function open(entry: Entry) {
    if (entry.directory) {
      go(pathFor(entry.name));
      return;
    }
    const token = ++view.current;
    await run(async () => {
      const content =
        entry.mime?.startsWith("text/") || entry.mime === "application/json";
      const meta = await api<Meta>(
        base +
          (content ? "/files/content?" : "/files/stat?") +
          query +
          "&path=" +
          encodeURIComponent(pathFor(entry.name)),
      );
      if (token !== view.current || !alive.current) return "";
      setSelected(meta);
      setDraftKey("");
      setEditing(false);
      setDestination("");
      return "";
    });
  }
  return (
    <div className="workspace-files">
      {storageProblem && <p role="alert">{storageProblem}</p>}
      {!!drafts.length && (
        <details open>
          <summary>未提交文件草稿 · {drafts.length}</summary>
          {drafts.map((key) => {
            const draft = readSaved<FileDraft>(key);
            return (
              draft && (
                <p key={key}>
                  <button disabled={pending} onClick={() => void resume(key)}>
                    {draft.folder}/{draft.name || "未命名"} · 第{" "}
                    {draft.generation} 代
                  </button>
                  <button
                    disabled={pending || operation?.state === "unknown"}
                    onClick={() => {
                      saveLocal(key, undefined);
                      if (draftKey === key) {
                        setEditing(false);
                        setDraftKey("");
                      }
                    }}
                  >
                    丢弃草稿
                  </button>
                </p>
              )
            );
          })}
        </details>
      )}
      {operation && operation.state !== "complete" && (
        <p role="status">
          {operation.state === "failed"
            ? "原文件操作被拒绝，内容已保留。"
            : "文件操作等待确认，原暂存身份已保留。"}
          {scope.generation !== operation.scope.generation && (
            <span>
              工作区代次已变化，原操作暂不能重放，请先核对迁移与操作记录。
            </span>
          )}
          <button
            disabled={
              pending || scope.generation !== operation.scope.generation
            }
            onClick={() => void run(() => saveOperation({ ...operation }))}
          >
            核验／重试原操作
          </button>
          <button
            disabled={pending}
            onClick={() => void run(() => checkOperation(operation))}
          >
            只读核验原操作
          </button>
          {operation.state === "failed" && (
            <button
              disabled={pending}
              onClick={() => {
                const stored = currentOperation();
                if (
                  pending ||
                  stored?.id !== operation.id ||
                  stored.state !== "failed"
                )
                  return;
                saveLocal(operationKey, undefined);
                if (
                  readSaved<FileOperation>(legacyOperationKey)?.id ===
                  operation.id
                )
                  saveLocal(legacyOperationKey, undefined);
                setOperation(undefined);
              }}
            >
              结束失败操作并继续编辑
            </button>
          )}
        </p>
      )}
      {history.length > 0 && (
        <details open>
          <summary>历史文件操作 · {history.length}</summary>
          {history.map((op) => (
            <p key={op.id}>
              第 {op.scope.generation} 代 ·{" "}
              {op.stage?.path ??
                op.file?.name ??
                String(op.body?.path ?? "原操作")}{" "}
              ·{" "}
              {op.state === "complete"
                ? `已确认版本 ${op.receipt?.version}`
                : "记录保留，独立核验"}
              <button
                disabled={pending}
                onClick={() => void run(() => checkOperation(op))}
              >
                只读核验历史操作
              </button>
            </p>
          ))}
          <p>历史操作不阻塞当前代次的新文件；不会跨代次重放旧写入。</p>
        </details>
      )}
      <nav aria-label="文件路径" className="workspace-crumbs">
        <button disabled={pending} onClick={() => go("")}>
          <FolderOpen size={14} aria-hidden="true" />
          工作区
        </button>
        {folder
          .split("/")
          .filter(Boolean)
          .map((n, i, all) => (
            <span key={i}>
              <ChevronRight size={14} />
              <button
                disabled={pending}
                onClick={() => go(all.slice(0, i + 1).join("/"))}
              >
                {n}
              </button>
            </span>
          ))}
      </nav>
      {files.error && (
        <p className="field-error" role="alert">
          {files.error.message}
        </p>
      )}
      {files.data && !files.error && (
        <div className="workspace-list">
          {files.data?.map((entry) => (
            <button
              className="workspace-entry"
              disabled={pending}
              key={entry.name}
              onClick={() => void open(entry)}
            >
              {entry.directory ? <Folder size={16} /> : <FileText size={16} />}
              <span>{entry.name}</span>
              <small>{entry.directory ? "目录" : entry.bytes + " B"}</small>
              {entry.modified_at && (
                <time>
                  {new Date(entry.modified_at * 1000).toLocaleDateString(
                    "zh-CN",
                  )}
                </time>
              )}
            </button>
          ))}
          {files.data?.length === 0 && <p>目录为空</p>}
        </div>
      )}
      {selected && files.data && !files.error && (
        <section aria-label="文件预览">
          <h4>{selected.name}</h4>
          <small>
            {selected.mime} · {selected.bytes} B
          </small>
          <code className="workspace-digest">SHA-256 {selected.sha256}</code>
          {selected.text !== undefined && <pre>{selected.text}</pre>}
          <div className="actions">
            {/\.(txt|md)$/.test(selected.name) &&
              selected.text !== undefined &&
              selected.bytes <= 65536 && (
                <button
                  type="button"
                  onClick={() => {
                    setChoosingChat(true);
                    setTarget("");
                  }}
                >
                  用于当前聊天
                </button>
              )}
            <a
              className="button"
              href={
                "/api/v1/" +
                base +
                "/download?" +
                query +
                "&path=" +
                encodeURIComponent(pathFor(selected.name))
              }
              download
            >
              <Download size={14} />
              下载
            </a>
            {canWrite && selected.stage_id && (
              <button
                disabled={pending}
                onClick={() =>
                  void run(async () => {
                    await api(base + "/artifacts", {
                      ...scope,
                      stage_id: selected.stage_id,
                      expected_sha256: selected.sha256,
                    });
                    return "已登记为产物";
                  })
                }
              >
                登记为产物
              </button>
            )}
            {canWrite && (writable(folder) || folder === "quarantine") && (
              <>
                <button
                  disabled={pending}
                  onClick={() =>
                    void run(async () => {
                      await api(base + "/trash", {
                        ...scope,
                        path: pathFor(selected.name),
                        expected_sha256: selected.sha256,
                      });
                      setSelected(undefined);
                      return "已移入回收站";
                    })
                  }
                >
                  移入回收站
                </button>
                {folder === "quarantine" && (
                  <button
                    disabled={pending}
                    onClick={() =>
                      void run(async () => {
                        await api(base + "/move", {
                          ...scope,
                          path: pathFor(selected.name),
                          destination: "shared/inbox/" + selected.name,
                          expected_sha256: selected.sha256,
                        });
                        go("shared/inbox");
                        return "已导入收件箱";
                      })
                    }
                  >
                    导入收件箱
                  </button>
                )}
                {writable(folder) && selected.text !== undefined && (
                  <button
                    disabled={pending}
                    onClick={() => {
                      begin(selected);
                    }}
                  >
                    编辑新版本
                  </button>
                )}
              </>
            )}
          </div>
          {choosingChat && (
            <div
              className="workspace-chat-target"
              role="group"
              aria-label="选择附件目标聊天"
            >
              <label>
                附件目标
                <select
                  aria-label="附件目标"
                  value={target}
                  onChange={(event) => setTarget(event.target.value)}
                >
                  <option value="">请选择会话或当前 Thread</option>
                  {chatTargets.map((chat) => (
                    <option key={chat.value} value={chat.value}>
                      {chat.label}
                    </option>
                  ))}
                </select>
              </label>
              {conversations.error && (
                <p role="alert">{conversations.error.message}</p>
              )}
              {!!conversations.data && !chatTargets.length && (
                <p>当前 Bot 与项目范围内没有可用的聊天。请先建立会话。</p>
              )}
              <button
                type="button"
                disabled={!chatTargets.some((chat) => chat.value === target)}
                onClick={() => {
                  const chat = chatTargets.find(
                    (chat) => chat.value === target,
                  );
                  if (!chat) return;
                  try {
                    referenceToComposer(chat.chat, chat.thread, {
                      id: `workspace:${base}:${scope.generation}:${scope.session_id ?? "root"}:${pathFor(selected.name)}:${selected.sha256}`,
                      ref: {
                        kind: "workspace",
                        bot_id: base.split("/")[1],
                        ...scope,
                        path: pathFor(selected.name),
                        sha256: selected.sha256,
                      },
                      name: selected.name,
                      bytes: selected.bytes,
                      source: "Workspace · " + pathFor(selected.name),
                      preview: selected.text,
                    });
                    setFeedback(
                      "已加入所选聊天的输入框，发送前会重新核验权限与此版本 SHA。",
                    );
                    setChoosingChat(false);
                  } catch (reason) {
                    setError((reason as Error).message);
                  }
                }}
              >
                加入输入框
              </button>
            </div>
          )}
          {canWrite && writable(folder) && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void run(
                  async () => {
                    await api(base + "/move", {
                      ...scope,
                      path: pathFor(selected.name),
                      destination,
                      expected_sha256: selected.sha256,
                    });
                    return "文件已移动";
                  },
                  () => go(destination.split("/").slice(0, -1).join("/")),
                );
              }}
            >
              <label>
                移动目标路径
                <input
                  value={destination}
                  onChange={(e) => setDestination(e.target.value)}
                  placeholder="shared/reference/文件名"
                  required
                />
              </label>
              <button disabled={pending || !destination}>移动文件</button>
            </form>
          )}
        </section>
      )}
      {canWrite && writable(folder) && (
        <>
          <button
            disabled={pending}
            onClick={() => {
              begin();
            }}
          >
            新建文本
          </button>
          {editing && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void run(async () => {
                  const draft = readSaved<FileDraft>(draftKey);
                  const op: FileOperation = {
                    id: crypto.randomUUID(),
                    scope: { ...scope },
                    state: "pending",
                    draftKey,
                    revision: JSON.stringify(draft),
                    body: {
                      ...scope,
                      operation: selected ? "replace_text" : "create_text",
                      expected_sha256: selected?.sha256,
                      path: pathFor(name),
                      text,
                    },
                  };
                  persistOperation(op, true);
                  return saveOperation(op);
                });
              }}
            >
              <label>
                文件名
                <input
                  value={name}
                  disabled={!!selected}
                  required
                  onChange={(e) => {
                    editRevision.current = crypto.randomUUID();
                    setName(e.target.value);
                  }}
                />
              </label>
              <label>
                文件正文
                <textarea
                  value={text}
                  onChange={(e) => {
                    editRevision.current = crypto.randomUUID();
                    setText(e.target.value);
                  }}
                  rows={5}
                />
              </label>
              {conflict && (
                <p role="alert">
                  {conflict}
                  <button
                    type="button"
                    disabled={pending}
                    onClick={() =>
                      void run(async () => {
                        const token = view.current;
                        const sourceKey = draftKey;
                        const current = await api<Meta>(
                          base +
                            "/files/content?" +
                            query +
                            "&path=" +
                            encodeURIComponent(pathFor(name)),
                        );
                        if (!alive.current || token !== view.current) return "";
                        const original = readSaved<FileDraft>(sourceKey);
                        if (!original)
                          throw new Error("原草稿已变化，请重新选择草稿。");
                        const nextKey =
                          prefix + scope.generation + ":" + pathFor(name);
                        const next: FileDraft = {
                          ...original,
                          selected: current,
                          generation: scope.generation,
                        };
                        const existing = readSaved<FileDraft>(nextKey);
                        if (
                          nextKey !== sourceKey &&
                          existing &&
                          (!original.editId ||
                            existing.editId !== original.editId)
                        )
                          throw new Error(
                            "当前代次已有同路径草稿，请先处理该草稿；原草稿仍保留。",
                          );
                        if (!saveLocal(nextKey, next))
                          throw new Error(
                            "新草稿无法持久保存，原草稿仍保留，请勿刷新。",
                          );
                        if (nextKey !== sourceKey)
                          saveLocal(sourceKey, undefined);
                        setSelected(current);
                        setConflict("");
                        setDraftKey(nextKey);
                        setEditGeneration(scope.generation);
                        return "已采用当前 SHA 作为基准，请核对修改后提交";
                      })
                    }
                  >
                    重新读取当前版本并保留修改
                  </button>
                </p>
              )}
              <button
                disabled={
                  pending ||
                  !!conflict ||
                  (!!operation && operation.state !== "complete")
                }
              >
                提交文件
              </button>
            </form>
          )}
        </>
      )}
      {canWrite && !scope.session_id && (
        <label className="workspace-upload">
          上传至隔离区
          <input
            type="file"
            disabled={
              pending || (!!operation && operation.state !== "complete")
            }
            onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (!f) return;
              void run(async () => {
                const op: FileOperation = {
                  id: crypto.randomUUID(),
                  scope: { ...scope },
                  file: { name: f.name },
                  state: "pending",
                };
                persistOperation(op, true);
                operationFile.current = f;
                await draftBlob(operationKey + ":" + op.id, f).catch(() =>
                  setStorageProblem(
                    "上传文件无法持久化，请勿刷新；原操作身份已保存。",
                  ),
                );
                return saveOperation(op, f);
              });
            }}
          />
        </label>
      )}
      {trash.data && !trash.error && (
        <details>
          <summary>回收站</summary>
          {trash.data?.length === 0 && <p>回收站为空</p>}
          {trash.data?.map((item) => (
            <p key={item.id}>
              {item.logical_path}{" "}
              <button
                disabled={readOnly || pending}
                onClick={() =>
                  void run(async () => {
                    await api(base + "/trash/" + item.id + "/restore", scope);
                    return "文件已恢复";
                  })
                }
              >
                恢复
              </button>
            </p>
          ))}
        </details>
      )}
      {feedback && <p role="status">{feedback}</p>}
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
export function WorkspaceActivity({
  base,
  project,
}: {
  base: string;
  project: string | null;
}) {
  const data = useData<Activity[]>(
    base + "/activity?" + workspaceScopeQuery(project),
  );
  const actions: Record<string, string> = {
    read_text: "读取文本",
    stat: "查看文件信息",
    download: "下载",
    upload: "上传",
    create_text: "新建文本",
    replace_text: "更新版本",
    cancel: "取消暂存",
    move: "移动",
    trash: "移入回收站",
    restore: "恢复文件",
    promote: "登记产物",
    artifact_read: "读取产物",
    share: "分享产物",
    "workspace.migration_planned": "生成迁移计划",
    "workspace.migration_applied": "应用迁移",
    "workspace.migration_rolled_back": "回滚迁移",
  };
  const statuses: Record<string, string> = {
    completed: "已完成",
    committed: "已提交",
    staged: "已暂存",
    refused: "已拒绝",
  };
  return (
    <section>
      <h3>操作记录</h3>
      {data.error && <p role="alert">{data.error.message}</p>}
      {!data.data?.length && <p>暂无文件操作</p>}
      {data.data?.map((row) => (
        <p key={row.id}>
          <time>{new Date(row.created_at).toLocaleString("zh-CN")}</time> ·{" "}
          {actions[row.operation] ?? row.operation}
          {row.logical_path && " · " + row.logical_path} ·{" "}
          {statuses[row.status] ?? row.status}
        </p>
      ))}
    </section>
  );
}
