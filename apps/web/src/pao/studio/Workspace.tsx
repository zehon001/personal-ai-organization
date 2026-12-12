import { SelectField } from "../SelectField";
import { useEffect, useState } from "react";
import {
  ArrowUp,
  Download,
  ExternalLink,
  FileText,
  Folder,
  FolderOpen,
  RefreshCw,
  ScanLine,
} from "lucide-react";
import { api, type Bot, type Profile } from "../api";
import type { StudioProps } from "./index";
import { Modal, Notice, Spinner, joinPath, sizeLabel, useAction } from "./ui";

type Entry = {
  path: string;
  size: number;
  dir: boolean;
  modified: string;
  error: string;
  id?: string;
  version?: number;
  run_id?: string;
  conversation_id?: string;
};
type Info = {
  path: string;
  managed: boolean;
  free: number;
  busy: boolean;
  files: Entry[];
  artifacts: Entry[];
};
type Preview = { name: string; body: Blob; image?: string; text?: string };
type View = "概览" | "文件" | "产物";

export function Workspace({
  bot,
  state,
  draft,
  edit,
  conversation,
  onLocate,
}: Pick<StudioProps, "state" | "conversation" | "onLocate"> & {
  bot: Bot;
  draft: Profile;
  edit: (patch: Partial<Profile>) => void;
}) {
  const [view, setView] = useState<View>("概览");
  const [info, setInfo] = useState<Info>();
  const [subdir, setSubdir] = useState("");
  const [loadError, setLoadError] = useState("");
  const [revision, setRevision] = useState(0);
  const [custom, setCustom] = useState(!!draft.workspace);
  const [checked, setChecked] = useState<{ target: string; result: string }>();
  const [preview, setPreview] = useState<Preview>();
  const { busy, run, error, setError } = useAction();
  const target = draft.workspace.trim() || joinPath(state.settings.workspace_root, bot.slug);
  const base = "/bots/" + bot.id;
  const dir = view === "文件" ? subdir : "";

  useEffect(() => {
    const controller = new AbortController();
    setInfo(undefined);
    setLoadError("");
    api<Info>(base + "/workspace?path=" + encodeURIComponent(dir), undefined, controller.signal)
      .then((response) => {
        if (!controller.signal.aborted) setInfo(response);
      })
      .catch((err) => {
        if (!controller.signal.aborted) setLoadError(err.message);
      });
    return () => controller.abort();
  }, [base, revision, dir, state.settings.workspace_root]);

  useEffect(() => {
    return () => {
      if (preview?.image) URL.revokeObjectURL(preview.image);
    };
  }, [preview]);

  function check() {
    void run(async () => {
      setChecked(undefined);
      const result = await api<{ path: string; exists: boolean }>(base + "/workspace/check", {
        workspace: draft.workspace.trim(),
      });
      setChecked({
        target,
        result: (result.exists ? "目录可用" : "可创建受管目录") + " · " + new Date().toLocaleTimeString(),
      });
    });
  }
  function open(entry: Entry) {
    if (entry.dir) {
      setSubdir(entry.path);
      return;
    }
    void run(async () => {
      const params = new URLSearchParams({ path: entry.path });
      if (entry.id) params.set("artifact_id", entry.id);
      const response = await fetch("/api" + base + "/file?" + params, { headers: { "X-PAO": "2" } });
      if (!response.ok) throw new Error((await response.json()).detail || "读取文件失败");
      const body = await response.blob();
      const item: Preview = { name: entry.path.split("/").pop()!, body };
      if (/^image\/(png|jpeg|gif|webp)$/.test(body.type)) item.image = URL.createObjectURL(body);
      if (body.type.startsWith("text/plain")) item.text = await body.slice(0, 512 * 1024).text();
      setPreview(item);
    });
  }
  function download() {
    if (!preview) return;
    const link = document.createElement("a");
    const url = URL.createObjectURL(preview.body);
    link.download = preview.name;
    link.href = url;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  const entries = view === "文件" ? info?.files : info?.artifacts;
  return (
    <div className="st-stack">
      <div className="st-row st-wrap">
        <h3>Bot 工作区</h3>
        <div className="st-switch">
          {(["概览", "文件", "产物"] as const).map((v) => (
            <button
              key={v}
              aria-pressed={view === v}
              onClick={() => {
                setView(v);
                setError("");
              }}
            >
              {v}
            </button>
          ))}
        </div>
        <button
          className="st-icon st-push"
          aria-label="刷新工作区"
          title="刷新工作区"
          onClick={() => setRevision((n) => n + 1)}
        >
          <RefreshCw size={15} />
        </button>
      </div>
      <Notice>{loadError || error}</Notice>
      {view === "概览" ? (
        <>
          <div className="st-inset">
            <dl className="st-data">
              <dt>Bot 资料</dt>
              <dd>
                <code>{joinPath(state.settings.data_root, "bots", bot.slug)}</code>
              </dd>
              <dt>当前工作区</dt>
              <dd>
                <code>{info?.path || "待核验"}</code>
              </dd>
              {conversation && (
                <>
                  <dt>会话工作区</dt>
                  <dd>
                    <code>{conversation.workspace}</code>
                  </dd>
                  <dt>会话目录</dt>
                  <dd>
                    <code>conversations/{conversation.directory}/</code>
                  </dd>
                </>
              )}
              {info && (
                <>
                  <dt>技能目录</dt>
                  <dd>{info.managed ? ".agents/skills/ · 受管副本" : "自定义目录 · 不自动写入"}</dd>
                  <dt>可用空间</dt>
                  <dd>
                    {sizeLabel(info.free)} · {info.busy ? "使用中" : "空闲"}
                  </dd>
                </>
              )}
            </dl>
          </div>
          <div className="st-inset st-stack">
            <div>
              <h4>工作区偏好</h4>
              <p>保存并发布后，新会话使用下方位置，已有会话继续使用原目录。</p>
            </div>
            <SelectField
              label="目录来源"
              value={custom ? "custom" : "inherit"}
              onChange={(v) => {
                setCustom(v === "custom");
                if (v === "inherit") edit({ workspace: "" });
                setChecked(undefined);
                setError("");
              }}
              options={[
                { value: "inherit", label: "继承全局根目录" },
                { value: "custom", label: "使用自定义目录" },
              ]}
            />
            {custom && (
              <label className="st-field">
                自定义目录
                <input
                  placeholder="已授权的本机绝对路径"
                  value={draft.workspace}
                  onChange={(e) => {
                    edit({ workspace: e.target.value });
                    setChecked(undefined);
                    setError("");
                  }}
                />
                <small>留空时仍继承全局根目录。外部文件由你管理，删除 Bot 时保留。</small>
              </label>
            )}
            <div className="st-path">
              <FolderOpen size={16} />
              目录预览<code>{target}</code>
            </div>
            <div className="st-actions st-wrap">
              <button disabled={busy || (custom && !draft.workspace.trim())} onClick={check}>
                {busy ? <Spinner /> : <ScanLine size={15} />}核验预览目录
              </button>
              {checked?.target === target && <Notice ok>{checked.result}</Notice>}
            </div>
          </div>
        </>
      ) : (
        <>
          {view === "文件" && (
            <div className="st-row">
              <button
                className="st-icon"
                title="上一级目录"
                disabled={!subdir}
                onClick={() => setSubdir(subdir.split("/").slice(0, -1).join("/"))}
              >
                <ArrowUp size={15} />
              </button>
              <code>{joinPath(info?.path ?? "", subdir)}</code>
            </div>
          )}
          {entries?.length === 0 && (
            <div className="st-empty">
              <FolderOpen size={26} />
              <p>{view === "文件" ? "此目录没有可显示的文件" : "尚未登记产物"}</p>
            </div>
          )}
          {!info && !loadError && <Spinner />}
          <div className="st-stack st-compact">
            {entries?.map((entry) => (
              <div key={entry.id ?? entry.path} className="st-file">
                <button disabled={busy || !!entry.error} onClick={() => open(entry)} className="st-quiet">
                  {entry.dir ? <Folder size={18} /> : <FileText size={18} />}
                  <span className="st-grow">
                    <b>{entry.id ? entry.path : entry.path.split("/").pop()}</b>
                    <small>
                      {!entry.dir && sizeLabel(entry.size) + " · "}
                      {new Date(entry.modified).toLocaleString()}
                    </small>
                    {entry.id && (
                      <small>
                        v{entry.version} ·{" "}
                        {state.conversations.find((c) => c.id === entry.conversation_id)?.title} · 执行{" "}
                        {entry.run_id?.slice(0, 10)}
                      </small>
                    )}
                  </span>
                </button>
                {entry.error && <Notice>{entry.error}</Notice>}
                {onLocate && entry.run_id && entry.conversation_id && (
                  <button onClick={() => onLocate(entry.conversation_id!, entry.run_id!)}>
                    来源
                    <ExternalLink size={14} />
                  </button>
                )}
              </div>
            ))}
          </div>
        </>
      )}
      {preview && (
        <Modal
          title={preview.name}
          icon={FileText}
          onClose={() => setPreview(undefined)}
          actions={
            <button onClick={download}>
              <Download size={15} />
              下载
            </button>
          }
        >
          <div className="st-body">
            {preview.image ? (
              <img className="st-preview" alt={preview.name} src={preview.image} />
            ) : preview.text !== undefined ? (
              <>
                <pre>{preview.text || "空文件"}</pre>
                {preview.body.size > 512 * 1024 && <small>仅预览前 512 KB。</small>}
              </>
            ) : (
              <p>此文件不支持在线预览，可下载后查看。</p>
            )}
          </div>
        </Modal>
      )}
    </div>
  );
}
