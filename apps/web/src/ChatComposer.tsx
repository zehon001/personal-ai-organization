import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  ArrowUp,
  AtSign,
  FileText,
  ImagePlus,
  Paperclip,
  X,
} from "lucide-react";
import {
  api,
  useData,
  type Block,
  type Conv,
  type LocalBot,
  type Msg,
  type Recipient,
  type TextAttachmentInput,
} from "./core-client";

type Upload = {
  id: string;
  file: File;
  preview: string;
  progress: number;
  attachment?: string;
  error?: string;
};
type PendingFile = {
  id: string;
  file: File;
  input?: TextAttachmentInput;
  error?: string;
};
const imageMime = ["image/png", "image/jpeg", "image/webp"];
type SendReceipt = { request: string; uuid: string };
type Draft = { text: string; editId: string; receipt?: SendReceipt | null };

function readDraft(key: string): Draft | undefined {
  try {
    const saved = sessionStorage.getItem(key);
    return saved ? JSON.parse(saved) : undefined;
  } catch {
    return undefined;
  }
}

function storeDraft(key: string, draft: Draft) {
  try {
    if (draft.text || draft.receipt)
      sessionStorage.setItem(key, JSON.stringify(draft));
    else sessionStorage.removeItem(key);
  } catch {
    // The mounted editor remains usable when browser storage is unavailable.
  }
}

export default function ChatComposer({
  conv,
  bot,
  topic,
  quote,
  clearQuote,
  connected,
  blocked,
  active = true,
  retainDraft,
  sent,
}: {
  conv: Conv;
  bot: LocalBot;
  topic?: string;
  quote?: Msg;
  clearQuote: () => void;
  connected: boolean;
  blocked?: boolean;
  active?: boolean;
  retainDraft?: (threadId: string, dirty: boolean) => void;
  sent: (message: Msg) => void;
}) {
  const pickerQuery = new URLSearchParams({
    conversation_id: conv.id,
    ...(topic ? { thread_id: topic } : {}),
  });
  const available = useData<Recipient[]>(
    active ? "bots/mention-picker?" + pickerQuery : "",
    6000,
  );
  const draftKey = `pao-chat-draft:${conv.id}:${topic ?? "main"}`;
  const [restored] = useState(() => readDraft(draftKey));
  const [input, setInput] = useState(restored?.text ?? "");
  const edit = useRef({
    text: restored?.text ?? "",
    editId: restored?.editId ?? "",
  });
  const [mentions, setMentions] = useState<Recipient[]>([]);
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [documents, setDocuments] = useState<PendingFile[]>([]);
  const pendingFiles = useRef(new Map<string, PendingFile>());
  const [picker, setPicker] = useState<{
    query: string;
    from: number;
    end: number;
  }>();
  const [activeOption, setActiveOption] = useState(0);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [consent, setConsent] = useState(false);
  const [dragging, setDragging] = useState(false);
  const field = useRef<HTMLTextAreaElement>(null);
  const files = useRef<HTMLInputElement>(null);
  const documentFiles = useRef<HTMLInputElement>(null);
  const requests = useRef(new Map<string, XMLHttpRequest>());
  const urls = useRef(new Map<string, string>());
  const composing = useRef(false);
  const key = useRef<SendReceipt | null>(restored?.receipt ?? null);
  const sending = useRef(false);
  const options = (available.data ?? []).filter(
    (member) =>
      !mentions.some((m) => m.id === member.id) &&
      (member.display_name + " " + member.slug)
        .toLowerCase()
        .includes(picker?.query.toLowerCase() ?? ""),
  );
  const chosen = mentions.length
    ? mentions.map((m) => available.data?.find((id) => id.id === m.id) ?? m)
    : [available.data?.find((m) => m.id === bot.id)];
  const imageNotice = uploads.length > 0 && chosen.some((m) => !m?.vision);
  const archive = ["archived", "retired"].includes(bot.lifecycle);
  const [online, setOnline] = useState(navigator.onLine);
  useEffect(() => {
    const update = () => setOnline(navigator.onLine);
    window.addEventListener("online", update);
    window.addEventListener("offline", update);
    return () => {
      window.removeEventListener("online", update);
      window.removeEventListener("offline", update);
    };
  }, []);
  const canSend =
    online &&
    !blocked &&
    !archive &&
    !busy &&
    (input.trim() || uploads.length || documents.length) &&
    documents.every((item) => item.input) &&
    uploads.every((u) => u.attachment) &&
    (!imageNotice || consent) &&
    (bot.lifecycle === "active" || mentions.length > 0);
  const prefix = topic ? "thread-" + topic : "chat";
  const dirty = Boolean(
    input ||
    mentions.length ||
    uploads.length ||
    documents.length ||
    quote ||
    busy,
  );
  useEffect(() => {
    if (topic) retainDraft?.(topic, dirty);
  }, [dirty, retainDraft, topic]);

  useEffect(() => {
    const activeRequests = requests.current;
    const previews = urls.current;
    const localFiles = pendingFiles.current;
    return () => {
      activeRequests.forEach((xhr) => xhr.abort());
      previews.forEach((url) => URL.revokeObjectURL(url));
      activeRequests.clear();
      previews.clear();
      localFiles.clear();
    };
  }, []);

  function update(id: string, changes: Partial<Upload>) {
    setUploads((items) =>
      items.map((item) => (item.id === id ? { ...item, ...changes } : item)),
    );
  }

  function upload(item: Upload) {
    const form = new FormData();
    form.append("conversation_id", conv.id);
    form.append("file", item.file, item.file.name || "image");
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/v1/attachments/images");
    xhr.responseType = "json";
    xhr.timeout = 30000;
    xhr.setRequestHeader("Idempotency-Key", item.id);
    xhr.upload.onprogress = (event) =>
      update(item.id, {
        progress: event.lengthComputable
          ? Math.round((event.loaded / event.total) * 100)
          : 0,
      });
    xhr.onload = () => {
      requests.current.delete(item.id);
      if (xhr.status === 201)
        update(item.id, { attachment: xhr.response.id, progress: 100 });
      else
        update(item.id, {
          error:
            typeof xhr.response?.detail === "string"
              ? xhr.response.detail
              : (xhr.response?.detail?.[0]?.message ?? "上传失败，请重试"),
        });
    };
    xhr.onerror = xhr.ontimeout = () => {
      requests.current.delete(item.id);
      update(item.id, { error: "连接失败，请重试" });
    };
    requests.current.set(item.id, xhr);
    update(item.id, { progress: 0, error: undefined });
    xhr.send(form);
  }

  async function readDocument(item: PendingFile) {
    pendingFiles.current.set(item.id, {
      ...item,
      error: undefined,
      input: undefined,
    });
    setDocuments([...pendingFiles.current.values()]);
    try {
      const bytes = await item.file.arrayBuffer();
      let content: string;
      try {
        content = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
      } catch {
        throw new Error("附件需要使用 UTF-8 编码。");
      }
      if (
        !content ||
        Array.from(content).some(
          (char) => char.charCodeAt(0) < 32 && !"\n\t\r".includes(char),
        )
      )
        throw new Error("附件需要是无控制字符的非空 UTF-8 文本。");
      if (pendingFiles.current.has(item.id))
        pendingFiles.current.set(item.id, {
          ...item,
          error: undefined,
          input: {
            name: item.file.name,
            mime_type: item.file.name.endsWith(".md")
              ? "text/markdown"
              : "text/plain",
            content,
          },
        });
    } catch (reason) {
      if (pendingFiles.current.has(item.id))
        pendingFiles.current.set(item.id, {
          ...item,
          error: (reason as Error).message,
        });
    }
    setDocuments([...pendingFiles.current.values()]);
  }

  function addDocuments(selected: FileList | File[], report = true) {
    const errors: string[] = [];
    for (const file of Array.from(selected)) {
      if (
        !/^[^/\\]{1,120}\.(txt|md)$/.test(file.name) ||
        file.name.length > 120 ||
        Array.from(file.name).some(
          (char) => char.charCodeAt(0) < 32 || char.charCodeAt(0) === 127,
        ) ||
        !["", "text/plain", "text/markdown"].includes(file.type) ||
        file.size === 0 ||
        file.size > 65536
      ) {
        errors.push(
          file.name + "：只支持 1 字节至 64 KiB 的 UTF-8 .txt / .md 文件。",
        );
        continue;
      }
      if (urls.current.size + pendingFiles.current.size >= 10) {
        errors.push("每条消息最多 10 个文件（含图片）。");
        break;
      }
      const total = [...pendingFiles.current.values()].reduce(
        (size, item) => size + item.file.size,
        0,
      );
      if (total + file.size > 256 * 1024) {
        errors.push("每条消息的文本附件合计不能超过 256 KiB。");
        continue;
      }
      const item = { id: crypto.randomUUID(), file };
      pendingFiles.current.set(item.id, item);
      void readDocument(item);
    }
    setDocuments([...pendingFiles.current.values()]);
    const message = errors.join(" ");
    if (report) setProblem(message);
    return message;
  }

  function removeDocument(id: string) {
    pendingFiles.current.delete(id);
    setDocuments([...pendingFiles.current.values()]);
  }

  function addFiles(selected: FileList | File[]) {
    const incoming = Array.from(selected);
    const images = incoming.filter((file) => imageMime.includes(file.type));
    const imageError = images.length ? addImages(images, false) : "";
    const text = incoming.filter((file) => !imageMime.includes(file.type));
    const textError = text.length ? addDocuments(text, false) : "";
    setProblem([imageError, textError].filter(Boolean).join(" "));
  }

  function addImages(selected: FileList | File[], report = true) {
    const incoming = Array.from(selected);
    const valid = incoming.filter(
      (file) =>
        imageMime.includes(file.type) &&
        file.size > 0 &&
        file.size <= 10 * 1024 * 1024,
    );
    const added = valid
      .slice(0, Math.max(0, 10 - urls.current.size - pendingFiles.current.size))
      .map((file) => {
        const id = crypto.randomUUID(),
          preview = URL.createObjectURL(file);
        urls.current.set(id, preview);
        return { id, preview, file, progress: 0 };
      });
    const message =
      added.length !== incoming.length
        ? "每条最多 10 个文件（含图片）；PNG、JPEG 或 WebP 图片单张不超过 10 MiB。"
        : "";
    if (report) setProblem(message);
    setUploads((old) => [...old, ...added]);
    setConsent(false);
    added.forEach(upload);
    return message;
  }

  function remove(id: string) {
    requests.current.get(id)?.abort();
    requests.current.delete(id);
    const preview = urls.current.get(id);
    if (preview) URL.revokeObjectURL(preview);
    urls.current.delete(id);
    setUploads((old) => old.filter((u) => u.id !== id));
  }

  function updateDraft(text: string) {
    edit.current = { text, editId: crypto.randomUUID() };
    setInput(text);
    storeDraft(draftKey, { ...edit.current, receipt: key.current });
  }

  function inputChanged(text: string, cursor: number) {
    updateDraft(text);
    setProblem("");
    const match = /@([^@\s]*)$/.exec(text.slice(0, cursor));
    if (match && !busy && !blocked && mentions.length < 3) {
      setPicker({ query: match[1], from: match.index, end: cursor });
      setActiveOption(0);
    } else setPicker(undefined);
  }

  function choose(member: Recipient) {
    if (mentions.length === 3) return;
    setMentions((prior) => [...prior, member]);
    if (picker) {
      updateDraft(input.slice(0, picker.from) + input.slice(picker.end));
      requestAnimationFrame(() =>
        field.current?.setSelectionRange(picker.from, picker.from),
      );
    }
    setPicker(undefined);
    setConsent(false);
    field.current?.focus();
  }

  async function send(e: FormEvent) {
    e.preventDefault();
    if (!canSend || sending.current) return;
    sending.current = true;
    setBusy(true);
    setProblem("");
    const draft = edit.current;
    const blocks: Block[] = [
      ...(draft.text.trim()
        ? [{ type: "text" as const, text: draft.text.trim() }]
        : []),
      ...mentions.map((m) => ({
        type: "mention" as const,
        bot_id: m.id,
        display_name: m.display_name,
      })),
      ...uploads.map((u) => ({
        type: "image" as const,
        attachment_id: u.attachment!,
        alt_text: (u.file.name || "图片").slice(0, 250),
      })),
    ];
    const body = {
      content_json: blocks.length ? blocks : undefined,
      reply_to_message_id: quote?.id,
      thread_id: topic,
      allow_unread_images: consent,
      attachments: documents.map((item) => item.input!),
    };
    try {
      const digest = await crypto.subtle.digest(
        "SHA-256",
        new TextEncoder().encode(JSON.stringify(body)),
      );
      const request = Array.from(new Uint8Array(digest), (byte) =>
        byte.toString(16).padStart(2, "0"),
      ).join("");
      if (key.current?.request !== request)
        key.current = { request, uuid: crypto.randomUUID() };
      const receipt = key.current;
      storeDraft(draftKey, { ...draft, receipt });
      const message = await api<Msg>(
        "conversations/" + conv.id + "/messages",
        { ...body, client_message_id: receipt.uuid },
        receipt.uuid,
      );
      key.current = null;
      const stored = readDraft(draftKey);
      if (stored?.receipt?.uuid === receipt.uuid)
        storeDraft(draftKey, {
          ...stored,
          text: stored.editId === draft.editId ? "" : stored.text,
          receipt: null,
        });
      if (edit.current.editId === draft.editId) {
        edit.current = { text: "", editId: "" };
        setInput("");
      }
      setMentions([]);
      setPicker(undefined);
      setConsent(false);
      uploads.forEach((u) => remove(u.id));
      pendingFiles.current.clear();
      setDocuments([]);
      clearQuote();
      sent(message);
    } catch (reason) {
      setProblem((reason as Error).message);
    } finally {
      sending.current = false;
      setBusy(false);
    }
  }

  if (archive)
    return (
      <div className="chat-readonly">
        该 Bot 已{bot.lifecycle === "archived" ? "归档" : "退役"}
        。可以查看会话历史。
      </div>
    );
  return (
    <form
      className={"composer phase-composer" + (dragging ? " dragging" : "")}
      onSubmit={(e) => void send(e)}
      onDragOver={(e) => {
        if (e.dataTransfer.types.includes("Files")) {
          e.preventDefault();
          setDragging(true);
        }
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node))
          setDragging(false);
      }}
      onDrop={(e) => {
        if (e.dataTransfer.files.length) {
          e.preventDefault();
          setDragging(false);
          if (!busy && !blocked && active) addFiles(e.dataTransfer.files);
        }
      }}
    >
      {quote && (
        <div className="composer-quote">
          <span>
            引用 ·{" "}
            {quote.content.text || quote.attachments?.[0]?.name || "图片消息"}
          </span>
          <button
            type="button"
            className="icon-button"
            aria-label="取消引用"
            disabled={busy}
            onClick={clearQuote}
          >
            <X size={15} />
          </button>
        </div>
      )}
      {mentions.length > 0 && (
        <div className="mention-tags">
          {mentions.map((m) => (
            <button
              type="button"
              key={m.id}
              className="mention-chip"
              disabled={busy}
              onClick={() => {
                setMentions(mentions.filter((v) => v.id !== m.id));
                setConsent(false);
              }}
              aria-label={"移除提及 " + m.display_name}
            >
              @{m.display_name}
              <X size={13} />
            </button>
          ))}
        </div>
      )}
      {documents.length > 0 && (
        <div className="pending-attachments" aria-label="待发送附件">
          {documents.map((item) => (
            <div className="pending-attachment" key={item.id}>
              <FileText size={18} />
              <span className="pending-file-info">
                <strong title={item.file.name}>{item.file.name}</strong>
                <small>
                  {item.file.name.endsWith(".md") ? "Markdown" : "TXT"} ·{" "}
                  {item.file.size < 1024
                    ? item.file.size + " 字节"
                    : (item.file.size / 1024).toFixed(1) + " KiB"}{" "}
                  ·{" "}
                  {item.error
                    ? "读取失败"
                    : item.input
                      ? "待发送"
                      : "正在读取…"}
                </small>
                {item.error && (
                  <small role="alert">
                    {item.error}{" "}
                    <button
                      type="button"
                      className="text-action"
                      disabled={busy}
                      onClick={() => void readDocument(item)}
                    >
                      重试读取
                    </button>
                  </small>
                )}
              </span>
              <button
                type="button"
                className="icon-button"
                aria-label={"移除附件 " + item.file.name}
                disabled={busy}
                onClick={() => removeDocument(item.id)}
              >
                <X size={15} />
              </button>
            </div>
          ))}
        </div>
      )}
      {uploads.length > 0 && (
        <div className="upload-tray">
          {uploads.map((item) => (
            <div className="upload-item" key={item.id}>
              <div className="upload-preview">
                <img src={item.preview} alt={item.file.name} />
                <button
                  type="button"
                  className="icon-button"
                  disabled={busy}
                  onClick={() => remove(item.id)}
                  aria-label={"移除图片 " + item.file.name}
                >
                  <X size={15} />
                </button>
              </div>
              <small className="upload-file-name" title={item.file.name}>
                {item.file.name}
              </small>
              <small>
                {item.file.type.replace("image/", "").toUpperCase()} ·{" "}
                {(item.file.size / 1024).toFixed(1)} KiB
              </small>
              {item.error ? (
                <small role="alert">
                  {item.error}{" "}
                  <button
                    type="button"
                    className="text-action"
                    disabled={busy}
                    onClick={() => upload(item)}
                  >
                    重试上传
                  </button>
                </small>
              ) : item.attachment ? (
                <small>已上传</small>
              ) : (
                <progress
                  aria-label="上传进度"
                  value={item.progress}
                  max={100}
                />
              )}
            </div>
          ))}
        </div>
      )}
      {imageNotice && (
        <label className="image-consent">
          <input
            type="checkbox"
            checked={consent}
            onChange={(e) => setConsent(e.target.checked)}
          />
          当前接收者无法理解图片。仅保存图片，有文字时按文字回复。
        </label>
      )}
      {picker && (
        <div className="mention-picker">
          <div className="list-title">选择接收 Bot</div>
          <div
            role="listbox"
            id={prefix + "-mention-options"}
            aria-label="可提及的 Bot"
          >
            {options.length ? (
              options.map((m, i) => (
                <button
                  type="button"
                  role="option"
                  aria-selected={i === activeOption}
                  id={prefix + "-mention-" + i}
                  key={m.id}
                  onMouseDown={(event) => event.preventDefault()}
                  onClick={() => choose(m)}
                >
                  <AtSign size={14} />
                  <span>
                    {m.display_name}
                    <small>{m.slug}</small>
                  </span>
                </button>
              ))
            ) : (
              <p>
                {available.error?.message ??
                  (available.data ? "没有匹配的可用 Bot" : "正在读取授权成员…")}
              </p>
            )}
          </div>
        </div>
      )}
      <div className="compose-entry">
        <input
          type="file"
          hidden
          ref={documentFiles}
          accept=".txt,.md,text/plain,text/markdown"
          multiple
          aria-label={topic ? "选择 Thread 附件" : "选择聊天附件"}
          onChange={(e) => {
            if (e.target.files) addDocuments(e.target.files);
            e.target.value = "";
          }}
        />
        <button
          type="button"
          className="icon-button composer-attachment"
          aria-label="添加附件"
          title="添加 UTF-8 .txt / .md 附件，单个 64 KiB，合计 256 KiB"
          disabled={
            busy ||
            blocked ||
            !active ||
            uploads.length + documents.length >= 10
          }
          onClick={() => documentFiles.current?.click()}
        >
          <Paperclip size={20} />
        </button>
        <textarea
          ref={field}
          value={input}
          aria-label={topic ? "Thread 消息" : "消息"}
          placeholder="输入消息，输入 @ 选择 Bot…"
          maxLength={12000}
          disabled={!active}
          aria-controls={picker ? prefix + "-mention-options" : undefined}
          aria-activedescendant={
            picker && options[activeOption]
              ? prefix + "-mention-" + activeOption
              : undefined
          }
          onChange={(e) =>
            inputChanged(e.target.value, e.target.selectionStart)
          }
          onCompositionStart={() => {
            composing.current = true;
          }}
          onCompositionEnd={() => {
            composing.current = false;
          }}
          onPaste={(e) => {
            const data = e.clipboardData;
            if (!data) return;
            const files = data.files.length
              ? Array.from(data.files)
              : Array.from(data.items)
                  .filter((item) => item.kind === "file")
                  .map((item) => item.getAsFile())
                  .filter((file) => file !== null);
            const images = files.filter((file) =>
              file.type.startsWith("image/"),
            );
            if (images.length && !busy && !blocked) {
              e.preventDefault();
              addImages(images);
            }
          }}
          onKeyDown={(e) => {
            if (
              composing.current ||
              e.nativeEvent.isComposing ||
              e.keyCode === 229
            )
              return;
            if (
              picker &&
              ["Escape", "ArrowDown", "ArrowUp", "Enter"].includes(e.key)
            ) {
              if (e.key === "Enter" && e.shiftKey) return;
              e.preventDefault();
              if (e.key === "Escape") setPicker(undefined);
              else if (e.key === "Enter" && options[activeOption])
                choose(options[activeOption]);
              else if (options.length)
                setActiveOption(
                  (n) =>
                    (n + (e.key === "ArrowUp" ? options.length - 1 : 1)) %
                    options.length,
                );
              return;
            }
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              void send(e);
            }
          }}
        />
        <div className="composer-tools">
          <input
            type="file"
            hidden
            ref={files}
            accept={imageMime.join(",")}
            multiple
            aria-label={topic ? "选择 Thread 图片" : "选择聊天图片"}
            onChange={(e) => {
              if (e.target.files) addImages(e.target.files);
              e.target.value = "";
            }}
          />
          <button
            type="button"
            className="icon-button composer-image"
            aria-label="添加图片"
            disabled={
              busy ||
              blocked ||
              !active ||
              uploads.length + documents.length >= 10
            }
            onClick={() => files.current?.click()}
          >
            <ImagePlus size={20} />
          </button>
          <button
            type="button"
            className="icon-button composer-mention"
            aria-label="提及 Bot"
            disabled={busy || blocked || mentions.length >= 3}
            onClick={() => {
              const cursor = field.current?.selectionStart ?? input.length;
              setPicker(
                picker ? undefined : { query: "", from: cursor, end: cursor },
              );
              setActiveOption(0);
              field.current?.focus();
            }}
          >
            <AtSign size={19} />
          </button>
          <button
            aria-label={topic ? "发送 Thread 消息" : "发送消息"}
            className="send"
            disabled={!canSend}
          >
            <ArrowUp size={18} />
          </button>
        </div>
      </div>
      {problem && (
        <p className="field-error" role="alert">
          {problem}
        </p>
      )}
      <div className="composer-hint">
        <small>Enter 发送 · Shift+Enter 换行</small>
        <small>
          {busy
            ? "正在提交"
            : !online
              ? "离线 · 草稿已保留"
              : connected
                ? "已连接"
                : "正在重连事件流"}{" "}
          · 发给{" "}
          {mentions.length
            ? mentions.map((m) => m.display_name).join("、")
            : bot.display_name}
        </small>
      </div>
    </form>
  );
}
