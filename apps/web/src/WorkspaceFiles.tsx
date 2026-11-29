import { useState } from "react";
import {
  FileText,
  Folder,
  FolderOpen,
  ChevronRight,
  Download,
} from "lucide-react";
import { api, useData, workspaceScopeQuery } from "./core-client";

type Entry = {
  name: string;
  directory: boolean;
  bytes: number;
  modified_at: number | null;
  mime: string | null;
};
type Meta = Entry & { sha256: string; text?: string; stage_id?: string };
type Receipt = { id: string; sha256: string };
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
  const [folder, setFolder] = useState(initial);
  const [selected, setSelected] = useState<Meta>();
  const [name, setName] = useState("");
  const [text, setText] = useState("");
  const [editing, setEditing] = useState(false);
  const [destination, setDestination] = useState("");
  const [pending, setPending] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");
  const query = workspaceScopeQuery(scope.project_id) +
    (scope.session_id ? "&session_id=" + encodeURIComponent(scope.session_id) : "");
  const files = useData<Entry[]>(
    base + "/files?" + query + "&path=" + encodeURIComponent(folder),
  );
  const trash = useData<Trash[]>(base + "/trash?" + query);
  const canWrite = !readOnly && !!files.data && !files.error;
  const pathFor = (child: string) => (folder ? folder + "/" + child : child);
  function go(path: string) {
    setFolder(path);
    setSelected(undefined);
    setEditing(false);
    setDestination("");
    setName("");
    setFeedback("");
    setError("");
  }
  async function run(action: () => Promise<string>) {
    setPending(true);
    setError("");
    try {
      setFeedback(await action());
      files.refresh();
      trash.refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setPending(false);
    }
  }
  async function open(entry: Entry) {
    if (entry.directory) {
      go(pathFor(entry.name));
      return;
    }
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
      setSelected(meta);
      setEditing(false);
      setDestination("");
      return "";
    });
  }
  return (
    <div className="workspace-files">
      <nav aria-label="文件路径" className="workspace-crumbs">
        <button onClick={() => go("")}>
          <FolderOpen size={14} aria-hidden="true" />
          工作区
        </button>
        {folder
          .split("/")
          .filter(Boolean)
          .map((n, i, all) => (
            <span key={i}>
              <ChevronRight size={14} />
              <button onClick={() => go(all.slice(0, i + 1).join("/"))}>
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
                    onClick={() => {
                      setEditing(true);
                      setName(selected.name);
                      setText(selected.text ?? "");
                    }}
                  >
                    编辑新版本
                  </button>
                )}
              </>
            )}
          </div>
          {canWrite && writable(folder) && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void run(async () => {
                  await api(base + "/move", {
                    ...scope,
                    path: pathFor(selected.name),
                    destination,
                    expected_sha256: selected.sha256,
                  });
                  go(destination.split("/").slice(0, -1).join("/"));
                  return "文件已移动";
                });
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
            onClick={() => {
              setSelected(undefined);
              setName("");
              setText("");
              setEditing(true);
            }}
          >
            新建文本
          </button>
          {editing && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void run(async () => {
                  const change = selected
                    ? {
                        operation: "replace_text",
                        expected_sha256: selected.sha256,
                      }
                    : { operation: "create_text" };
                  const stage = await api<Receipt>(base + "/files", {
                    ...scope,
                    ...change,
                    path: pathFor(name),
                    text,
                  });
                  await api(base + "/files/" + stage.id + "/commit", scope);
                  setEditing(false);
                  setSelected(undefined);
                  return "文件已提交";
                });
              }}
            >
              <label>
                文件名
                <input
                  value={name}
                  disabled={!!selected}
                  required
                  onChange={(e) => setName(e.target.value)}
                />
              </label>
              <label>
                文件正文
                <textarea
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  rows={5}
                />
              </label>
              <button disabled={pending}>提交文件</button>
            </form>
          )}
        </>
      )}
      {canWrite && !scope.session_id && (
        <label className="workspace-upload">
          上传至隔离区
          <input
            type="file"
            disabled={pending}
            onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (!f) return;
              void run(async () => {
                const form = new FormData();
                form.append("file", f);
                if (scope.project_id !== null)
                  form.append("project_id", scope.project_id);
                form.append("generation", String(scope.generation));
                const res = await fetch("/api/v1/" + base + "/upload", {
                  method: "POST",
                  headers: { "Idempotency-Key": crypto.randomUUID() },
                  body: form,
                });
                if (!res.ok) throw new Error("上传未通过内容或权限检查");
                const stage = (await res.json()) as Receipt;
                await api(base + "/files/" + stage.id + "/commit", scope);
                go("quarantine");
                return "文件已进入隔离区";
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
