import { useRef, useState, type ReactNode } from "react";
import { FolderOpen, RotateCcw } from "lucide-react";
import { api, useData } from "./core-client";
import { ManagedWorkspace, type WorkBinding } from "./AgentPanels";
import { State } from "./ui";

type WorkspaceSettings = {
  directory: string | null;
  session_title: string;
  archive_after_run: boolean;
  reuse_session: boolean;
};
type Workspace = WorkspaceSettings & {
  active_directory: string;
  default_directory: string;
  built_at: string | null;
  busy: boolean;
  binding: WorkBinding | null;
};
type Operation = "save" | "choose" | "build" | "reset";

function WorkspaceRow({
  id,
  label,
  hint,
  children,
}: {
  id: string;
  label: string;
  hint: string;
  children: ReactNode;
}) {
  return (
    <div className="studio-field">
      <div className="studio-field-label">
        <label htmlFor={id}>{label}</label>
        <small id={id + "-hint"}>{hint}</small>
      </div>
      <div className="studio-field-input">{children}</div>
    </div>
  );
}

export function WorkspacePanel({
  botId,
  description,
  readOnly,
}: {
  botId: string;
  description: string;
  readOnly: boolean;
}) {
  const path = "bots/" + botId + "/workspace";
  const workspace = useData<Workspace>(path, 2500);
  const dialog = useRef<HTMLDialogElement>(null);
  const [pending, setPending] = useState<Operation>();
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");
  const data = workspace.data;
  const disabled = readOnly || !data || data.busy || !!pending;

  async function perform(operation: Operation, work: () => Promise<string>) {
    if (disabled) return;
    setPending(operation);
    setFeedback("");
    setError("");
    try {
      setFeedback(await work());
      workspace.refresh();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setPending(undefined);
    }
  }

  function save(settings: Partial<WorkspaceSettings>, message: string) {
    return perform("save", async () => {
      await api(path, settings, undefined, "PATCH");
      return message;
    });
  }

  return (
    <div className="studio-workspace">
      {data && (
        <ManagedWorkspace
          botId={botId}
          binding={data.binding}
          refresh={workspace.refresh}
          readOnly={readOnly}
        />
      )}
      <section className="studio-workspace-card">
        <div className="studio-title">
          <div>
            <h2>Studio 工作文件</h2>
            <p>{description}</p>
          </div>
        </div>
        {!data ? (
          <State
            kind={workspace.error ? "error" : "loading"}
            body={workspace.error?.message}
            retry={workspace.refresh}
          />
        ) : (
          <>
            <div className="studio-fields">
              <WorkspaceRow
                id="workspace-directory"
                label="工作区目录"
                hint="通过系统目录选择窗口设置，Bot 会使用所选目录下的专用子目录"
              >
                <div className="studio-directory-row">
                  <code>
                    {data.directory?.split("/").filter(Boolean).at(-1) ??
                      "默认专用目录"}
                  </code>
                  <button
                    id="workspace-directory"
                    type="button"
                    className="button studio-workspace-small"
                    aria-label="选择目录"
                    aria-describedby="workspace-directory-hint"
                    disabled={disabled}
                    onClick={() =>
                      void perform("choose", async () => {
                        const { directory } = await api<{
                          directory: string | null;
                        }>(path + "/directory", {});
                        if (!directory) return "已取消选择目录";
                        await api(path, { directory }, undefined, "PATCH");
                        return "工作区目录已保存";
                      })
                    }
                  >
                    <FolderOpen aria-hidden="true" />
                    {pending === "choose" ? "选择中…" : "选择目录"}
                  </button>
                  {data.directory && (
                    <button
                      type="button"
                      className="button studio-workspace-small studio-workspace-ghost"
                      disabled={disabled}
                      onClick={() =>
                        void save({ directory: null }, "已恢复默认工作区")
                      }
                    >
                      清除
                    </button>
                  )}
                </div>
              </WorkspaceRow>
              <WorkspaceRow
                id="workspace-session-title"
                label="会话标题"
                hint="留空 = 自动生成「Bot 名称 · 对话标题」"
              >
                <input
                  id="workspace-session-title"
                  key={data.session_title}
                  defaultValue={data.session_title}
                  placeholder="例如 客服助手 · 日常对话"
                  aria-describedby="workspace-session-title-hint"
                  maxLength={120}
                  disabled={disabled}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") event.currentTarget.blur();
                  }}
                  onBlur={(event) => {
                    const session_title = event.currentTarget.value.trim();
                    if (session_title !== data.session_title)
                      void save({ session_title }, "会话标题已保存");
                  }}
                />
              </WorkspaceRow>
              <WorkspaceRow
                id="workspace-archive"
                label="执行完毕归档会话"
                hint="完成后归档 DSH 会话，保留 STATE.md 与记忆"
              >
                <button
                  id="workspace-archive"
                  className="studio-workspace-switch"
                  type="button"
                  role="switch"
                  aria-label="执行完毕归档会话"
                  aria-checked={data.archive_after_run}
                  aria-describedby="workspace-archive-hint"
                  disabled={disabled}
                  onClick={() =>
                    void save(
                      { archive_after_run: !data.archive_after_run },
                      "会话归档设置已保存",
                    )
                  }
                >
                  <span aria-hidden="true" />
                </button>
              </WorkspaceRow>
              <WorkspaceRow
                id="workspace-reuse"
                label="复用会话"
                hint="关闭后每次执行都会新建 DSH 会话"
              >
                <button
                  id="workspace-reuse"
                  className="studio-workspace-switch"
                  type="button"
                  role="switch"
                  aria-label="复用会话"
                  aria-checked={data.reuse_session}
                  aria-describedby="workspace-reuse-hint"
                  disabled={disabled}
                  onClick={() =>
                    void save(
                      { reuse_session: !data.reuse_session },
                      "会话复用设置已保存",
                    )
                  }
                >
                  <span aria-hidden="true" />
                </button>
              </WorkspaceRow>
            </div>
            <div className="studio-workspace-actions">
              <button
                type="button"
                className="button primary"
                disabled={disabled}
                onClick={() =>
                  void perform("build", async () => {
                    await api(path + "/build", {});
                    return "工作区已构建";
                  })
                }
              >
                <FolderOpen aria-hidden="true" />
                {pending === "build" ? "正在构建…" : "构建工作区"}
              </button>
              <button
                type="button"
                className="button studio-workspace-ghost"
                disabled={disabled}
                onClick={() => {
                  setError("");
                  dialog.current?.showModal();
                }}
              >
                <RotateCcw aria-hidden="true" />
                重置工作区
              </button>
              {data.busy && <small>执行中暂时无法修改工作区</small>}
            </div>
          </>
        )}
        {feedback && (
          <p className="studio-workspace-feedback" role="status">
            {feedback}
          </p>
        )}
        {error && !dialog.current?.open && (
          <p className="field-error" role="alert">
            {error}
          </p>
        )}
      </section>
      {data && (
        <section className="studio-workspace-card">
          <div className="studio-title">
            <h2>目录信息</h2>
          </div>
          <dl className="studio-workspace-details">
            <dt>当前生效</dt>
            <dd>
              <code>
                {data.directory ? "所选目录内的专用子目录" : "Studio 默认目录"}
              </code>
            </dd>
            <dt>默认工作区</dt>
            <dd>
              <code>{"Studio 默认目录"}</code>
            </dd>
            <dt>最近构建</dt>
            <dd>
              {data.built_at
                ? new Date(data.built_at).toLocaleString("zh-CN")
                : "尚未构建"}
            </dd>
            <dt>主要文件</dt>
            <dd>AGENTS.md · PERSON.md · TASK.md · STATE.md · memory/</dd>
          </dl>
          <p className="studio-workspace-hint">
            STATE.md 记录执行进度，重置会恢复为初始状态。
          </p>
        </section>
      )}
      <dialog
        className="studio-dialog studio-workspace-confirm"
        ref={dialog}
        aria-labelledby="workspace-reset-title"
        onCancel={(event) => {
          if (pending === "reset") event.preventDefault();
        }}
      >
        <h3 id="workspace-reset-title">重置工作区</h3>
        <p>
          这会清空工作区的进度和记忆，并重新生成
          AGENTS.md、PERSON.md、TASK.md、STATE.md 和 memory/。
        </p>
        {error && dialog.current?.open && (
          <p className="field-error" role="alert">
            {error}
          </p>
        )}
        <div className="actions">
          <button
            type="button"
            className="button"
            disabled={pending === "reset"}
            onClick={() => dialog.current?.close()}
          >
            取消
          </button>
          <button
            type="button"
            className="button studio-workspace-danger"
            disabled={disabled}
            onClick={() =>
              void perform("reset", async () => {
                await api(path + "/reset", {});
                dialog.current?.close();
                return "工作区已重置";
              })
            }
          >
            {pending === "reset" ? "正在重置…" : "重置工作区"}
          </button>
        </div>
      </dialog>
    </div>
  );
}
