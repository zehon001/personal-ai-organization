import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
} from "react";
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
  organizationScopeName,
  HttpError,
  useData,
  type Block,
  type Conv,
  type LocalBot,
  type Msg,
  type Recipient,
  type TextAttachmentInput,
  type ComposerReference,
} from "./core-client";
import { draftBlob, readSaved, saveLocal } from "./draft-storage";
import { chatDraftKey } from "./chat-drafts";

type Upload = {
  id: string;
  file: File;
  preview: string;
  progress: number;
  attachment?: string;
  error?: string;
  missing?: boolean;
  used?: boolean;
  size?: number;
};
type PendingFile = {
  size?: number;
  id: string;
  file: File;
  input?: TextAttachmentInput;
  error?: string;
};
const imageMime = ["image/png", "image/jpeg", "image/webp"];
type SavedImage = Omit<Upload, "file" | "preview"> & {
  name: string;
  mime: string;
  size: number;
};
type Draft = {
  editId?: string;
  receipt?: { uuid: string };
  text: string;
  mentions: Recipient[];
  quote?: Msg;
  images: SavedImage[];
  documents: {
    id: string;
    name: string;
    size: number;
    input?: TextAttachmentInput;
    error?: string;
  }[];
  references?: ComposerReference[];
  consent: boolean;
};
function revision(draft: Draft) {
  if (draft.editId) return draft.editId;
  return JSON.stringify({
    text: draft.text,
    mentions: (draft.mentions ?? []).map((item) => [
      item.id,
      item.display_name,
    ]),
    quote: draft.quote?.id,
    consent: draft.consent,
    images: (draft.images ?? []).map((item) => [
      item.id,
      item.attachment,
      item.name,
    ]),
    documents: (draft.documents ?? []).map((item) => [item.id, item.input]),
    references: (draft.references ?? []).map((item) => [item.id, item.ref]),
  });
}

type Submission = {
  uuid: string;
  body: unknown;
  revision: string;
  status: "unknown" | "rejected";
};
type Confirmation = {
  key: string;
  receipt: Pick<Submission, "uuid" | "revision"> & { images: string[] };
  message: Msg;
};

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
  blocked?: string;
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
  const draftKey = chatDraftKey(conv.id, topic);
  const [restored] = useState(() => readSaved<Draft>(draftKey));
  const [input, setInput] = useState(restored?.text ?? "");
  const draftRevision = useRef(restored?.editId ?? crypto.randomUUID());
  function touchDraft() {
    draftRevision.current = crypto.randomUUID();
  }
  const [quoted, setQuoted] = useState(restored?.quote ?? quote);
  const quoteId = useRef(quoted?.id);
  const [mentions, setMentions] = useState<Recipient[]>(
    restored?.mentions ?? [],
  );
  const [uploads, setUploads] = useState<Upload[]>(() =>
    (restored?.images ?? []).map((item) => ({
      ...item,
      file: new File([], item.name, { type: item.mime }),
      preview: "",
      missing: true,
    })),
  );
  const [documents, setDocuments] = useState<PendingFile[]>(() =>
    (restored?.documents ?? []).map((item) => ({
      ...item,
      file: new File([item.input?.content ?? ""], item.name, {
        type: item.input?.mime_type,
      }),
    })),
  );
  const [references, setReferences] = useState<ComposerReference[]>(
    restored?.references ?? [],
  );
  const [referenceProblem, setReferenceProblem] = useState("");
  const [checkingReferences, setCheckingReferences] = useState(
    !!restored?.references?.length,
  );
  const pendingFiles = useRef(new Map<string, PendingFile>());
  const removedAttachments = useRef(new Set<string>());
  const [picker, setPicker] = useState<{
    query: string;
    from: number;
    end: number;
  }>();
  const [activeOption, setActiveOption] = useState(0);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [consent, setConsent] = useState(restored?.consent ?? false);
  const [quoteInvalid, setQuoteInvalid] = useState(false);
  const [storageProblem, setStorageProblem] = useState("");
  const [restoring, setRestoring] = useState(true);
  const [submission, setSubmission] = useState(() =>
    readSaved<Submission>(draftKey + ":submitted"),
  );
  const [legacy, setLegacy] = useState(
    () =>
      readSaved<{ uuid: string; confirmed?: boolean }>(draftKey + ":legacy") ??
      (restored?.receipt ? { uuid: restored.receipt.uuid } : undefined),
  );
  useLayoutEffect(() => {
    if (legacy) saveLocal(draftKey + ":legacy", legacy);
  }, [draftKey, legacy]);
  const submissionRef = useRef(submission);
  const currentRevision = useRef("");
  const confirmation = useRef<(ack: Confirmation) => void>(() => {});
  const mounted = useRef(true);
  const [dragging, setDragging] = useState(false);
  const field = useRef<HTMLTextAreaElement>(null);
  const files = useRef<HTMLInputElement>(null);
  const documentFiles = useRef<HTMLInputElement>(null);
  const requests = useRef(new Map<string, XMLHttpRequest>());
  const urls = useRef(new Map<string, string>());
  const composing = useRef(false);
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
  const invalidRecipients = (mentions.length ? mentions : [bot]).filter(
    (member) => available.data && !available.data.some((m) => m.id === member.id),
  );
  const recipientNames = (mentions.length ? mentions : [bot]).map((member) => member.display_name).join("、");
  const attachmentCount = uploads.length + documents.length + references.length;
  const routeProblem = blocked ?? (
    available.error ? "暂时无法核对接收者。"
    : invalidRecipients.length ? `当前范围无法发送给 ${invalidRecipients.map((member) => member.display_name).join("、")}。`
    : !available.data ? "正在核对接收者…"
    : ""
  );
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
    !restoring &&
    !quoteInvalid &&
    !checkingReferences &&
    !referenceProblem &&
    !submission &&
    !legacy &&
    !!available.data &&
    !available.error &&
    !invalidRecipients.length &&
    (input.trim() || uploads.length || documents.length || references.length) &&
    documents.every((item) => item.input) &&
    uploads.every((u) => u.attachment && !u.error && !u.missing) &&
    (!imageNotice || consent) &&
    (bot.lifecycle === "active" || mentions.length > 0);
  const prefix = topic ? "thread-" + topic : "chat";
  const dirty = Boolean(
    input ||
    mentions.length ||
    uploads.length ||
    documents.length ||
    references.length ||
    quoted ||
    submission ||
    legacy ||
    busy,
  );
  useEffect(() => {
    if (topic) retainDraft?.(topic, dirty);
  }, [dirty, retainDraft, topic]);

  useEffect(() => {
    if (quote) {
      draftRevision.current = crypto.randomUUID();
      quoteId.current = quote.id;
      setQuoted(quote);
      setQuoteInvalid(false);
    }
  }, [quote]);
  const snapshot = useMemo<Draft>(
    () => ({
      editId: draftRevision.current,
      text: input,
      mentions,
      quote: quoted,
      consent,
      references,
      images: uploads.map((item) => ({
        id: item.id,
        progress: item.progress,
        attachment: item.attachment,
        error: item.error,
        missing: item.missing,
        used: item.used,
        name: item.file.name,
        mime: item.file.type,
        size: item.file.size || item.size || 0,
      })),
      documents: documents.map(({ file, ...item }) => ({
        ...item,
        name: file.name,
        size: file.size || item.size || 0,
      })),
    }),
    [input, mentions, quoted, consent, uploads, documents, references],
  );
  // Revision excludes transport progress; the submitted body is stored separately and never rebuilt on retry.
  currentRevision.current = revision(snapshot);
  useLayoutEffect(() => {
    if (!saveLocal(draftKey, dirty ? snapshot : undefined))
      setStorageProblem(
        "浏览器无法保存完整草稿；当前内容仍在本页，请勿刷新。附件不会被静默移除。",
      );
  }, [draftKey, dirty, snapshot]);

  useEffect(() => {
    const receive = (event: Event) => {
      const detail = (
        event as CustomEvent<{ key: string; reference: ComposerReference }>
      ).detail;
      if (detail.key === draftKey) {
        draftRevision.current =
          readSaved<Draft>(draftKey)?.editId ?? crypto.randomUUID();
        setReferences((items) =>
          items.some((item) => item.id === detail.reference.id)
            ? items
            : [...items, detail.reference],
        );
      }
    };
    window.addEventListener("pao-compose-reference", receive);
    return () => window.removeEventListener("pao-compose-reference", receive);
  }, [draftKey]);
  useEffect(() => {
    let active = true;
    setReferenceProblem("");
    if (!references.length) {
      setCheckingReferences(false);
      return;
    }
    setCheckingReferences(true);
    void api<TextAttachmentInput[]>(
      `conversations/${conv.id}/attachment-references/check`,
      {
        references: references.map((item) => item.ref),
        bot_ids: mentions.map((item) => item.id),
        thread_id: topic,
      },
    )
      .then(() => {
        if (active) setCheckingReferences(false);
      })
      .catch((reason) => {
        if (active) {
          setReferenceProblem(
            "引用附件当前不可用：" + (reason as Error).message,
          );
          setCheckingReferences(false);
        }
      });
    return () => {
      active = false;
    };
  }, [references, mentions, conv.id, topic, available.data]);

  useEffect(() => {
    let active = true;
    pendingFiles.current = new Map(documents.map((item) => [item.id, item]));
    void (async () => {
      const images = await Promise.all(
        (restored?.images ?? []).map(async (item) => {
          const blob = await draftBlob(draftKey + ":" + item.id).catch(
            () => undefined,
          );
          const file = new File(blob ? [blob] : [], item.name, {
            type: item.mime,
          });
          const preview = blob
            ? URL.createObjectURL(blob)
            : item.attachment
              ? `/api/v1/attachments/images/${item.attachment}?conversation_id=${conv.id}`
              : "";
          if (preview) urls.current.set(item.id, preview);
          let error: string | undefined;
          let used = item.used;
          if (item.attachment) {
            try {
              await api(
                "attachments/images/" +
                  item.attachment +
                  "/availability?conversation_id=" +
                  conv.id,
              );
            } catch (reason) {
              error = (reason as Error).message;
              used = reason instanceof HttpError && reason.status === 409;
            }
          }
          return {
            ...item,
            file,
            preview,
            used,
            missing: !blob && !item.attachment,
            error:
              error ??
              (!blob && !item.attachment
                ? "本地图片无法恢复，请重新选择或明确移除。"
                : undefined),
          };
        }),
      );
      if (!active) {
        images.forEach((item) => {
          if (item.preview.startsWith("blob:"))
            URL.revokeObjectURL(item.preview);
        });
        return;
      }
      const recovered = new Map(images.map((item) => [item.id, item]));
      for (const item of images)
        if (removedAttachments.current.has(item.id)) {
          if (item.preview.startsWith("blob:"))
            URL.revokeObjectURL(item.preview);
          urls.current.delete(item.id);
        }
      setUploads((items) =>
        items.map((item) => recovered.get(item.id) ?? item),
      );
      for (const item of documents)
        if (!item.input) {
          const blob = await draftBlob(draftKey + ":" + item.id).catch(
            () => undefined,
          );
          if (!active) return;
          if (
            removedAttachments.current.has(item.id) ||
            !pendingFiles.current.has(item.id)
          )
            continue;
          if (blob)
            await readDocument({
              ...item,
              file: new File([blob], item.file.name, { type: item.file.type }),
            });
          else {
            pendingFiles.current.set(item.id, {
              ...item,
              error: "原附件无法恢复，请重新选择或明确移除。",
            });
            setDocuments([...pendingFiles.current.values()]);
          }
        }
      for (const item of images)
        if (
          !item.attachment &&
          !item.missing &&
          !removedAttachments.current.has(item.id)
        )
          upload(item);
      if (restored?.quote && quoteId.current === restored.quote.id) {
        try {
          await api(
            "conversations/" + conv.id + "/messages/" + restored.quote.id,
          );
        } catch {
          if (active && quoteId.current === restored.quote.id) {
            setQuoteInvalid(true);
            setProblem("引用消息当前不可用；请检查权限或明确取消引用后发送。");
          }
        }
      }
      if (active) setRestoring(false);
    })();
    return () => {
      active = false;
      mounted.current = false;
    };
    // The composer is keyed by Conversation and Thread.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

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
    if (
      !mounted.current ||
      removedAttachments.current.has(item.id) ||
      !pendingFiles.current.has(item.id)
    )
      return;
    pendingFiles.current.set(item.id, {
      ...item,
      error: undefined,
      input: undefined,
    });
    if (mounted.current) setDocuments([...pendingFiles.current.values()]);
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
    if (mounted.current) setDocuments([...pendingFiles.current.values()]);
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
      if (
        urls.current.size + pendingFiles.current.size + references.length >=
        10
      ) {
        errors.push("每条消息最多 10 个文件（含图片）。");
        break;
      }
      const total =
        references.reduce((n, item) => n + item.bytes, 0) +
        [...pendingFiles.current.values()].reduce(
          (size, item) => size + item.file.size,
          0,
        );
      if (total + file.size > 256 * 1024) {
        errors.push("每条消息的文本附件合计不能超过 256 KiB。");
        continue;
      }
      const item = { id: crypto.randomUUID(), file };
      touchDraft();
      pendingFiles.current.set(item.id, item);
      void draftBlob(draftKey + ":" + item.id, file).catch(() =>
        setStorageProblem("文本附件草稿无法存入浏览器，请保留本页。"),
      );
      void readDocument(item);
    }
    setDocuments([...pendingFiles.current.values()]);
    const message = errors.join(" ");
    if (report) setProblem(message);
    return message;
  }

  function removeDocument(id: string) {
    touchDraft();
    removedAttachments.current.add(id);
    void draftBlob(draftKey + ":" + id, null).catch(() => {});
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
      .slice(
        0,
        Math.max(
          0,
          10 -
            urls.current.size -
            pendingFiles.current.size -
            references.length,
        ),
      )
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
    if (added.length) touchDraft();
    setUploads((old) => [...old, ...added]);
    added.forEach(
      (item) =>
        void draftBlob(draftKey + ":" + item.id, item.file).catch(() =>
          setStorageProblem(
            "图片草稿无法写入浏览器存储，刷新后可能缺失。请保留本页或先完成发送。",
          ),
        ),
    );
    setConsent(false);
    added.forEach(upload);
    return message;
  }

  function remove(id: string) {
    touchDraft();
    removedAttachments.current.add(id);
    void draftBlob(draftKey + ":" + id, null).catch(() => {});
    requests.current.get(id)?.abort();
    requests.current.delete(id);
    const preview = urls.current.get(id);
    if (preview) URL.revokeObjectURL(preview);
    urls.current.delete(id);
    setUploads((old) => old.filter((u) => u.id !== id));
  }

  function updateDraft(text: string) {
    touchDraft();
    setInput(text);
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
    touchDraft();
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
    const blocks: Block[] = [
      ...(input.trim() ? [{ type: "text" as const, text: input.trim() }] : []),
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
      reply_to_message_id: quoted?.id,
      thread_id: topic,
      allow_unread_images: consent,
      attachments: documents.map((item) => item.input!),
      ...(references.length
        ? { attachment_refs: references.map((item) => item.ref) }
        : {}),
    };
    const uuid = crypto.randomUUID();
    const receipt: Submission = {
      uuid,
      body: { ...body, client_message_id: uuid },
      revision: currentRevision.current,
      status: "unknown",
    };
    submissionRef.current = receipt;
    setSubmission(receipt);
    if (!saveLocal(draftKey + ":submitted", receipt))
      setStorageProblem(
        "浏览器无法保存待确认请求，请保留本页以免丢失原请求身份。",
      );
    await submit(receipt);
  }

  confirmation.current = ({ receipt, message }) => {
    if (restoring) return;
    if (submissionRef.current?.uuid !== receipt.uuid) return;
    submissionRef.current = undefined;
    if (!mounted.current) return;
    setSubmission(undefined);
    setBusy(false);
    if (currentRevision.current === receipt.revision) {
      setInput("");
      setMentions([]);
      setPicker(undefined);
      setConsent(false);
      uploads.forEach((u) => remove(u.id));
      pendingFiles.current.clear();
      setDocuments([]);
      setReferences([]);
      quoteId.current = undefined;
      setQuoted(undefined);
      clearQuote();
    } else {
      const images = receipt.images;
      setUploads((items) =>
        items.map((item) =>
          images.includes(item.attachment ?? "")
            ? {
                ...item,
                used: true,
                error: "图片已随原消息发送。再次用于新消息前请明确重传。",
              }
            : item,
        ),
      );
    }
    sent(message);
  };
  useEffect(() => {
    const receive = (event: Event) => {
      const ack = (event as CustomEvent<Confirmation>).detail;
      if (ack.key === draftKey) confirmation.current(ack);
    };
    window.addEventListener("pao-chat-confirmed", receive);
    const ack = readSaved<Confirmation>(draftKey + ":confirmed");
    if (ack) confirmation.current(ack);
    return () => window.removeEventListener("pao-chat-confirmed", receive);
  }, [draftKey, restoring]);

  async function submit(receipt: Submission) {
    if (sending.current || submissionRef.current?.uuid !== receipt.uuid) return;
    sending.current = true;
    // A retry may be accepted even if its response is lost; retire the old rejection first.
    receipt = { ...receipt, status: "unknown" };
    submissionRef.current = receipt;
    setSubmission(receipt);
    if (!saveLocal(draftKey + ":submitted", receipt))
      setStorageProblem(
        "浏览器无法保存待确认请求，请保留本页以免丢失原请求身份。",
      );
    setBusy(true);
    setProblem("");
    try {
      const message = await api<Msg>(
        "conversations/" + conv.id + "/messages",
        receipt.body,
        receipt.uuid,
      );
      if (readSaved<Submission>(draftKey + ":submitted")?.uuid !== receipt.uuid)
        return;
      const ack: Confirmation = {
        key: draftKey,
        receipt: {
          uuid: receipt.uuid,
          revision: receipt.revision,
          images:
            (receipt.body as { content_json?: Block[] }).content_json
              ?.filter((block) => block.type === "image")
              .map((block) => block.attachment_id) ?? [],
        },
        message,
      };
      saveLocal(draftKey + ":confirmed", ack);
      if (readSaved<Submission>(draftKey + ":submitted")?.uuid === receipt.uuid)
        saveLocal(draftKey + ":submitted", undefined);
      const stored = readSaved<Draft>(draftKey);
      if (stored && revision(stored) === receipt.revision) {
        for (const item of [
          ...(stored.images ?? []),
          ...(stored.documents ?? []),
        ])
          void draftBlob(draftKey + ":" + item.id, null).catch(() => {});
        saveLocal(draftKey, undefined);
      }
      window.dispatchEvent(
        new CustomEvent("pao-chat-confirmed", { detail: ack }),
      );
    } catch (reason) {
      if (
        readSaved<Confirmation>(draftKey + ":confirmed")?.receipt.uuid ===
          receipt.uuid ||
        readSaved<Submission>(draftKey + ":submitted")?.uuid !== receipt.uuid
      )
        return;
      const rejected = reason instanceof HttpError && reason.status < 500;
      const next: Submission = {
        ...receipt,
        status: rejected ? "rejected" : "unknown",
      };
      submissionRef.current = next;
      saveLocal(draftKey + ":submitted", next);
      if (mounted.current) {
        setSubmission(next);
        setProblem(
          (rejected
            ? "请求被明确拒绝："
            : "发送结果尚未确认，将沿原请求身份核验：") +
            (reason as Error).message,
        );
      }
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
          if (!restoring && !busy && !blocked && active)
            addFiles(e.dataTransfer.files);
        }
      }}
    >
      <div className="composer-draft">
      {legacy && (
        <div className="composer-quote" role="status">
          <span>
            旧版待确认请求只保存了文字与请求
            ID，提及及附件未保留，不能安全重发。
            {legacy.confirmed
              ? "原消息已确认入库，请核对后重新选择接收者与附件。"
              : "请先核验原请求。"}
          </span>
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              setBusy(true);
              void api<Msg[]>(
                `conversations/${conv.id}/messages?client_message_id=${encodeURIComponent(legacy.uuid)}`,
              )
                .then((rows) => {
                  if (
                    rows.some(
                      (message) => (message.thread_id ?? undefined) === topic,
                    )
                  ) {
                    setLegacy({ ...legacy, confirmed: true });
                    sent(rows[0]);
                  } else
                    setProblem(
                      "尚未找到原请求的已提交消息；原 ID 继续保留，请稍后核验。",
                    );
                })
                .catch((reason) => setProblem((reason as Error).message))
                .finally(() => setBusy(false));
            }}
          >
            核验旧版请求
          </button>
          {legacy.confirmed && (
            <button
              type="button"
              onClick={() => {
                saveLocal(draftKey + ":legacy", undefined);
                touchDraft();
                setLegacy(undefined);
              }}
            >
              保留文字并重新编辑
            </button>
          )}
        </div>
      )}
      {submission && (
        <div className="composer-quote" role="status">
          <span>
            {submission.status === "unknown"
              ? "有一条完整消息等待确认。编辑不会改变原请求。"
              : "原请求被拒绝，完整草稿已保留。"}
          </span>
          <button
            type="button"
            disabled={busy || !online}
            onClick={() => void submit(submission)}
          >
            核验／重试原消息
          </button>
          {submission.status === "rejected" && (
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                if (
                  sending.current ||
                  submissionRef.current?.status !== "rejected" ||
                  submissionRef.current.uuid !== submission.uuid
                )
                  return;
                saveLocal(draftKey + ":submitted", undefined);
                submissionRef.current = undefined;
                setSubmission(undefined);
              }}
            >
              继续修改草稿
            </button>
          )}
        </div>
      )}
      {storageProblem && <p role="alert">{storageProblem}</p>}
      {referenceProblem && (
        <p role="alert">{referenceProblem}。请重新选择或明确移除该引用。</p>
      )}
      {references.length > 0 && (
        <div className="pending-attachments" aria-label="待发送引用附件">
          {references.map((item) => (
            <div key={item.id} className="pending-attachment">
              <FileText size={18} />
              <span className="pending-file-info">
                <strong>{item.name}</strong>
                <small>
                  {item.source} · {item.bytes} 字节 ·{" "}
                  {checkingReferences ? "核验中…" : "待发送"}
                </small>
                {item.preview && (
                  <details>
                    <summary>预览</summary>
                    <pre>{item.preview}</pre>
                  </details>
                )}
              </span>
              <button
                type="button"
                className="icon-button"
                aria-label={"移除引用附件 " + item.name}
                onClick={() => {
                  touchDraft();
                  setReferences((items) =>
                    items.filter((ref) => ref.id !== item.id),
                  );
                }}
              >
                <X size={15} />
              </button>
            </div>
          ))}
        </div>
      )}
      {!!mentions.length && !!invalidRecipients.length && (
        <p role="alert">
          原接收 Bot 已不可用：
          {invalidRecipients.map((m) => m.display_name).join("、")}
          。请明确移除或重新选择，不会改发默认 Bot。
        </p>
      )}
      {quoted && (
        <div className="composer-quote">
          <span>
            引用 ·{" "}
            {quoted.content.text || quoted.attachments?.[0]?.name || "图片消息"}
          </span>
          <button
            type="button"
            className="icon-button"
            aria-label="取消引用"
            disabled={busy}
            onClick={() => {
              touchDraft();
              quoteId.current = undefined;
              setQuoted(undefined);
              setQuoteInvalid(false);
              clearQuote();
            }}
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
                touchDraft();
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
                  {(item.file.size || item.size || 0) < 1024
                    ? (item.file.size || item.size || 0) + " 字节"
                    : ((item.file.size || item.size || 0) / 1024).toFixed(1) +
                      " KiB"}{" "}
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
                {item.preview ? (
                  <img src={item.preview} alt={item.file.name} />
                ) : (
                  <span>{item.missing ? "图片缺失" : "已上传图片"}</span>
                )}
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
                {((item.file.size || item.size || 0) / 1024).toFixed(1)} KiB
              </small>
              {item.error ? (
                <small role="alert">
                  {item.error}{" "}
                  <button
                    type="button"
                    className="text-action"
                    disabled={busy}
                    onClick={() => {
                      if (!item.file.size) {
                        setProblem("本地图片已缺失，请重新选择或明确移除。");
                        return;
                      }
                      if (!item.used) {
                        upload(item);
                        return;
                      }
                      touchDraft();
                      removedAttachments.current.add(item.id);
                      const next = {
                        ...item,
                        id: crypto.randomUUID(),
                        used: false,
                        attachment: undefined,
                        error: undefined,
                      };
                      const preview = urls.current.get(item.id);
                      urls.current.delete(item.id);
                      if (preview) urls.current.set(next.id, preview);
                      setUploads((items) =>
                        items.map((old) => (old.id === item.id ? next : old)),
                      );
                      void draftBlob(draftKey + ":" + next.id, item.file).catch(
                        () =>
                          setStorageProblem("图片草稿未持久保存，请保留本页。"),
                      );
                      upload(next);
                    }}
                  >
                    {item.used ? "再次用于新消息" : "重试上传"}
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
      </div>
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
      <div className="composer-routing">
        <span><strong>发给 {recipientNames}</strong> · {topic ? "Thread" : "主会话"} · {conv.project_id ?? organizationScopeName}</span>
        {routeProblem ? (
          <small role="status">
            {routeProblem}
            {available.error && <button type="button" className="text-action" onClick={available.refresh}>重新核对</button>}
          </small>
        ) : (
          <small>
            {attachmentCount ? `${attachmentCount} 个附件 · ` : ""}
            {chosen.some((member) => !member?.model_available)
              ? "文本可附加，部分接收者的 Agent 暂不可用"
              : imageNotice || chosen.some((member) => !member?.vision)
                ? "支持文本附件，图片仅保存"
                : "支持图片和文本附件"}
          </small>
        )}
      </div>
      {imageNotice && (
        <label className="image-consent">
          <input
            type="checkbox"
            checked={consent}
            onChange={(e) => {
              touchDraft();
              setConsent(e.target.checked);
            }}
          />
          当前接收者无法理解图片。仅保存图片，有文字时按文字回复。
        </label>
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
            restoring ||
            busy ||
            !!blocked ||
            !active ||
            uploads.length + documents.length + references.length >= 10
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
            if (images.length && !restoring && !busy && !blocked) {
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
              restoring ||
              busy ||
              !!blocked ||
              !active ||
              uploads.length + documents.length + references.length >= 10
            }
            onClick={() => files.current?.click()}
          >
            <ImagePlus size={20} />
          </button>
          <button
            type="button"
            className="icon-button composer-mention"
            aria-label="提及 Bot"
            disabled={busy || !!blocked || mentions.length >= 3}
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
          {restoring
            ? "正在恢复附件草稿…"
            : busy
              ? "正在提交"
              : !online
                ? "离线 · 草稿已保留"
                : connected
                  ? "已连接"
                  : "正在重连事件流"}
        </small>
      </div>
    </form>
  );
}
