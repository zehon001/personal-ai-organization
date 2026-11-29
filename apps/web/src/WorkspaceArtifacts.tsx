import { useState } from "react";
import { Download, FileText } from "lucide-react";
import { api, workspaceScopeQuery } from "./core-client";
import type { FileScope } from "./WorkspaceFiles";

export type WorkspaceArtifact = {
  id: string;
  name: string;
  mime_type: string;
  bot_name: string;
  bot_id: string;
  project_id: string | null;
  session_id: string | null;
  task_run_id: string | null;
  message_id: string | null;
  operation_id: string;
  sha256: string;
  byte_count: number;
  version: number;
  actor: string;
  reason: string;
  visibility: string;
  validation_status: string;
};
export function ArtifactCard({
  item,
  scope,
  refresh,
}: {
  item: WorkspaceArtifact;
  scope?: FileScope;
  refresh?: () => void;
}) {
  const [text, setText] = useState<string>();
  const [error, setError] = useState("");
  const base = "bots/" + item.bot_id + "/workspace/artifacts/" + item.id;
  const query = "?" + workspaceScopeQuery(item.project_id);
  return (
    <section className="bwc-card workspace-files" aria-label="已提交文件">
      <header>
        <h4>
          <FileText size={16} /> {item.name}
        </h4>
        <span>
          v{item.version} ·{" "}
          {item.validation_status === "verified_local" ? "已核验" : "待核验"}
        </span>
      </header>
      <small>
        {item.mime_type} · {item.byte_count} B · {item.bot_name} ·{" "}
        {item.visibility === "project" ? "项目可见" : "Bot 私有"}
      </small>
      <span>
        {item.task_run_id
          ? "任务 " + item.task_run_id
          : item.session_id
            ? "会话 " + item.session_id
            : "Bot 工作区"}
      </span>
      <code className="workspace-digest">SHA-256 {item.sha256}</code>
      <small>
        {item.reason} · 提交回执 {item.operation_id}
      </small>
      <div className="actions">
        <button
          type="button"
          onClick={async () => {
            setError("");
            if (text !== undefined) {
              setText(undefined);
              return;
            }
            try {
              setText(
                (await api<{ text: string }>(base + "/preview" + query)).text,
              );
            } catch (e) {
              setError((e as Error).message);
            }
          }}
        >
          {text === undefined ? "预览文件" : "收起预览"}
        </button>
        <a
          className="button"
          download
          href={"/api/v1/" + base + "/download" + query}
        >
          <Download size={14} />
          下载产物
        </a>
        {scope && item.project_id !== null && item.visibility === "bot_private" && (
          <button
            type="button"
            onClick={async () => {
              try {
                await api(base + "/share", scope);
                refresh?.();
              } catch (e) {
                setError((e as Error).message);
              }
            }}
          >
            共享到当前项目
          </button>
        )}
      </div>
      {text !== undefined && <pre>{text}</pre>}
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
