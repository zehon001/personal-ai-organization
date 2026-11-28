import { useState } from "react";
import { Paperclip } from "lucide-react";
import { api, useData } from "./core-client";
import RichText from "./RichText";
interface Attachment {
  id: string;
  name: string;
  mime_type: string;
  byte_size: number;
}
export default function MessageAttachments({
  message,
  readOnly = false,
}: {
  message: string;
  readOnly?: boolean;
}) {
  const [open, setOpen] = useState(false),
    [selected, setSelected] = useState(""),
    [busy, setBusy] = useState(false),
    [problem, setProblem] = useState("");
  const route = "messages/" + message + "/attachments";
  const list = useData<Attachment[]>(open ? route : "", open ? 5000 : 0);
  const view = useData<Attachment & { content: string }>(
    selected ? "attachments/" + selected : "",
  );
  async function upload(file: File) {
    setProblem("");
    setBusy(true);
    try {
      if (
        !/\.(md|txt)$/.test(file.name) ||
        file.size > 65536 ||
        file.size === 0
      )
        throw new Error("请选择 1 字节至 64 KiB 的 .txt 或 .md 文件。");
      const bytes = await file.arrayBuffer();
      let content: string;
      try {
        content = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
      } catch {
        throw new Error("附件需要使用 UTF-8 编码。");
      }
      const body = {
        name: file.name,
        mime_type: file.name.endsWith(".md") ? "text/markdown" : "text/plain",
        content,
      };
      const digest = await crypto.subtle.digest(
        "SHA-256",
        new TextEncoder().encode(JSON.stringify([message, body])),
      );
      const key = Array.from(new Uint8Array(digest), (i) =>
        i.toString(16).padStart(2, "0"),
      ).join("");
      const doc = await api<Attachment>(route, body, key);
      setSelected(doc.id);
      list.refresh();
    } catch (e) {
      setProblem((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="attachments">
      <button
        className="text-action"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <Paperclip size={13} />
        消息附件
      </button>
      {open && (
        <div className="attachment-list">
          {!readOnly && (
            <label>
              添加文本附件 <small>UTF-8 · .txt / .md · 64 KiB</small>
              <input
                type="file"
                accept=".txt,.md"
                disabled={busy}
                aria-label="添加文本附件"
                onChange={(e) => {
                  const file = e.currentTarget.files?.[0];
                  e.currentTarget.value = "";
                  if (file) void upload(file);
                }}
              />
            </label>
          )}
          {problem && <span role="alert">{problem}</span>}
          {list.error ? (
            <span role="alert">{list.error.message}</span>
          ) : list.data ? (
            list.data.length ? (
              list.data.map((a) => (
                <button
                  className="text-action"
                  aria-expanded={a.id === selected}
                  key={a.id}
                  onClick={() => setSelected(selected === a.id ? "" : a.id)}
                >
                  {a.name} · {a.byte_size} 字节
                </button>
              ))
            ) : (
              <small>暂无附件</small>
            )
          ) : (
            <small>正在读取附件…</small>
          )}
          {selected &&
            (view.error ? (
              <span role="alert">{view.error.message}</span>
            ) : view.data ? (
              view.data.mime_type === "text/markdown" ? (
                <RichText text={view.data.content} />
              ) : (
                <pre>{view.data.content}</pre>
              )
            ) : (
              <small>正在读取内容…</small>
            ))}
        </div>
      )}
    </div>
  );
}
