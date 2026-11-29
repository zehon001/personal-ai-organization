import { useState } from "react";
import { Download, Paperclip, CornerDownLeft } from "lucide-react";
import {
  api,
  useData,
  type MessageAttachment,
  type ComposerReference,
} from "./core-client";
import RichText from "./RichText";

export default function MessageAttachments({
  attachments,
  onUse,
}: {
  attachments: MessageAttachment[];
  onUse?: (reference: ComposerReference) => void;
}) {
  const [selected, setSelected] = useState("");
  const [problem, setProblem] = useState("");
  const [downloading, setDownloading] = useState("");
  const [feedback, setFeedback] = useState("");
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
          {onUse && (
            <button
              type="button"
              className="icon-button"
              aria-label={"引用附件到输入框 " + item.name}
              disabled={!!downloading}
              onClick={() => {
                setProblem("");
                void api<MessageAttachment & { content: string }>(
                  "attachments/" + item.id,
                )
                  .then((content) => {
                    onUse({
                      id: "history:" + item.id,
                      ref: {
                        kind: "history",
                        attachment_id: item.id,
                        checksum: item.checksum,
                      },
                      name: item.name,
                      bytes: item.byte_size,
                      source: "历史消息附件",
                      preview: content.content,
                    });
                    setFeedback("已加入所属会话的输入框，可预览或移除后发送。");
                  })
                  .catch((reason) => setProblem((reason as Error).message));
              }}
            >
              <CornerDownLeft size={15} />
            </button>
          )}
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
      {feedback && <small role="status">{feedback}</small>}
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
