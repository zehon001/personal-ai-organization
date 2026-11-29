import { useState } from "react";
import { Download, Paperclip } from "lucide-react";
import { api, useData, type MessageAttachment } from "./core-client";
import RichText from "./RichText";

export default function MessageAttachments({
  attachments,
}: {
  attachments: MessageAttachment[];
}) {
  const [selected, setSelected] = useState("");
  const [problem, setProblem] = useState("");
  const [downloading, setDownloading] = useState("");
  const view = useData<MessageAttachment & { content: string }>(
    selected ? "attachments/" + selected : "",
  );

  async function download(item: MessageAttachment) {
    setDownloading(item.id);
    setProblem("");
    try {
      const data = await api<MessageAttachment & { content: string }>(
        "attachments/" + item.id,
      );
      const url = URL.createObjectURL(
        new Blob([data.content], { type: data.mime_type + ";charset=utf-8" }),
      );
      const link = document.createElement("a");
      link.href = url;
      link.download = data.name;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 0);
    } catch (reason) {
      setProblem((reason as Error).message);
    } finally {
      setDownloading("");
    }
  }

  return (
    <div className="message-attachments" aria-label="已发送的附件">
      {attachments.map((item) => (
        <div className="message-attachment" key={item.id}>
          <button
            type="button"
            className="text-action attachment-name"
            aria-expanded={selected === item.id}
            onClick={() => setSelected(selected === item.id ? "" : item.id)}
          >
            <Paperclip size={14} />
            <span>{item.name}</span>
            <small>
              {item.mime_type === "text/markdown" ? "Markdown" : "TXT"} ·{" "}
              {item.byte_size} 字节
            </small>
          </button>
          <button
            type="button"
            className="icon-button"
            aria-label={"下载附件 " + item.name}
            disabled={Boolean(downloading)}
            onClick={() => void download(item)}
          >
            <Download size={15} />
          </button>
        </div>
      ))}
      {problem && <span role="alert">{problem}</span>}
      {selected && (
        <div className="attachment-list">
          {view.error ? (
            <span role="alert">{view.error.message}</span>
          ) : view.data ? (
            view.data.mime_type === "text/markdown" ? (
              <RichText text={view.data.content} />
            ) : (
              <pre>{view.data.content}</pre>
            )
          ) : (
            <small>正在读取内容…</small>
          )}
        </div>
      )}
    </div>
  );
}
