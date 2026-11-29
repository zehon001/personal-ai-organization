import { useEffect, useRef, useState, type ReactNode } from "react";
import { ArrowRight, FolderLock, FolderOpen, RotateCcw } from "lucide-react";
import {
  api,
  organizationScopeName,
  useData,
  workspaceScopeQuery,
  type AgentSession,
} from "./core-client";
import { agentStatus, type WorkBinding } from "./AgentPanels";
import { ArtifactCard, type WorkspaceArtifact } from "./WorkspaceArtifacts";
import { WorkspaceFiles, WorkspaceActivity } from "./WorkspaceFiles";
import { WorkspaceMigration, type MigrationPlan } from "./WorkspaceMigration";
import { StudioSelect, type StudioOption } from "./StudioSelect";
import { State, Tag } from "./ui";
import { href } from "./data";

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
  pending_migration_id: string | null;
};
type Operation = "save" | "choose" | "build" | "reset" | "plan" | "apply";
const sessionTime = new Intl.DateTimeFormat("zh-CN", {
  month: "numeric",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

function showMigration(section: HTMLElement | null) {
  section?.focus({ preventScroll: true });
  section?.scrollIntoView({ block: "start" });
}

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
  readOnly,
}: {
  botId: string;
  description: string;
  readOnly: boolean;
}) {
  const path = "bots/" + botId + "/workspace";
  const workspace = useData<Workspace>(path, 2500);
  const dialog = useRef<HTMLDialogElement>(null);
  const migrationSection = useRef<HTMLElement>(null);
  const planToReveal = useRef<string | null>(null);
  const [pending, setPending] = useState<Operation>();
  const [lastOperation, setLastOperation] = useState<Operation>();
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");
  const data = workspace.data;
  const capabilities = useData<{
    agent_file_tools: string;
    allowed_tools: string[];
  }>("runtime/dsh/capabilities");
  const projects = useData<{ id: string; title: string }[]>(
    "projects?bot_id=" + botId,
  );
  const sessions = useData<AgentSession[]>("bots/" + botId + "/sessions");
  const [chosen, setChosen] = useState<string>();
  const [session, setSession] = useState("");
  const [tab, setTab] = useState("概览");
  const scopeReady = !!(projects.data || projects.error);
  const projectOptions: StudioOption[] = scopeReady
    ? [
        ["", organizationScopeName],
        ...(projects.data ?? []).map((p): StudioOption => [p.id, p.title]),
      ]
    : [];
  const project =
    chosen === ""
      ? null
      : (projects.data?.find((p) => p.id === chosen)?.id ??
        projects.data?.[0]?.id ??
        null);
  const sessionOptions: StudioOption[] = (sessions.data ?? [])
    .filter((s) => s.project_id === project)
    .map((s) => [
      s.id,
      `${s.kind === "chat" ? "聊天" : "任务"} · ${sessionTime.format(new Date(s.last_activity_at))}`,
      `${agentStatus(s.status)} · ${s.id}`,
    ]);
  const selectedSession =
    sessionOptions.find(([id]) => id === session)?.[0] ?? "";
  const binding = data?.binding;
  const needsMigration = binding?.migration_state === "required";
  const draftId = data?.pending_migration_id;
  const receipt = useData<MigrationPlan>(
    draftId && tab === "概览" ? path + "/migrations/" + draftId : "",
  );
  const plan =
    receipt.data?.state === "planned" &&
    receipt.data.binding_id === binding?.id &&
    receipt.data.base_generation === binding?.generation
      ? receipt.data
      : undefined;
  const migrationAction = lastOperation === "plan" || lastOperation === "apply";
  useEffect(() => {
    if (
      migrationSection.current &&
      ((draftId && draftId === planToReveal.current) ||
        (migrationAction && error))
    ) {
      showMigration(migrationSection.current);
      planToReveal.current = null;
    }
  }, [draftId, tab, migrationAction, error]);
  const workspaceReady = binding?.status === "ready" && !needsMigration;
  const scopedTab = tab !== "概览" && tab !== "权限";
  const fileTab = tab === "文件" || tab === "会话文件";
  const artifacts = useData<WorkspaceArtifact[]>(
    tab === "产物" && scopeReady && workspaceReady
      ? path + "/artifacts?" + workspaceScopeQuery(project)
      : "",
  );
  const history = useData<
    {
      id: string;
      task_id: string;
      run_id: string;
      name: string;
      sha256: string;
      verified: boolean;
    }[]
  >(
    tab === "产物" && project && workspaceReady
      ? path + "/artifacts/history?" + workspaceScopeQuery(project)
      : "",
  );
  const disabled = readOnly || !data || data.busy || !!pending;
  const migrationBlocked = readOnly
    ? "当前视图为只读"
    : data?.busy
      ? "Bot 执行中，请稍后迁移"
      : binding && ["suspended", "archived"].includes(binding.status)
        ? "工作区已停用"
        : "";
  const migrationLabel = draftId
    ? "查看迁移计划"
    : pending === "plan"
      ? "正在生成…"
      : "生成迁移计划";

  async function perform(operation: Operation, work: () => Promise<string>) {
    if (disabled) return;
    setPending(operation);
    setLastOperation(operation);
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

  async function createPlan(directory: string | null) {
    const created = await api<MigrationPlan>(path + "/migrations/plan", {
      directory,
    });
    planToReveal.current = created.id;
    return "";
  }

  function generatePlan(
    directory = plan ? plan.target_parent : (data?.directory ?? null),
  ) {
    return perform("plan", () => createPlan(directory));
  }

  function openMigration() {
    if (draftId) {
      if (tab === "概览") showMigration(migrationSection.current);
      else planToReveal.current = draftId;
    } else {
      void generatePlan();
    }
    setTab("概览");
  }

  return (
    <div className="studio-workspace">
      <section className="studio-workspace-card" aria-label="组织工作区">
        <header className="studio-title">
          <h2>Bot 工作区</h2>
          {binding && (
            <Tag tone={needsMigration ? "amber" : workspaceReady ? "jade" : ""}>
              {needsMigration ? "待迁移" : agentStatus(binding.status)}
            </Tag>
          )}
        </header>
        <nav
          className="workbench-segment workspace-tabs"
          aria-label="工作区视图"
        >
          {["概览", "文件", "会话文件", "产物", "活动", "权限"].map((t) => (
            <button
              type="button"
              key={t}
              aria-pressed={tab === t}
              onClick={() => setTab(t)}
            >
              {t}
            </button>
          ))}
        </nav>
        {scopedTab && (
          <div className="studio-fields workspace-scope-fields">
            <WorkspaceRow
              id="workspace-project"
              label="工作区范围"
              hint="限定可查看的文件、会话和产物范围"
            >
              <StudioSelect
                id="workspace-project"
                label="工作区范围"
                value={project ?? ""}
                options={projectOptions}
                placeholder={projects.error ? "项目读取失败" : "正在读取项目…"}
                onChange={(next) => {
                  setChosen(next);
                  setSession("");
                }}
              />
            </WorkspaceRow>
            {tab === "会话文件" && (
              <WorkspaceRow
                id="workspace-file-session"
                label="选择会话"
                hint="按最近活动时间排列"
              >
                <StudioSelect
                  key={project ?? ""}
                  id="workspace-file-session"
                  label="选择会话"
                  value={selectedSession}
                  options={
                    sessionOptions.length
                      ? [["", "请选择会话"], ...sessionOptions]
                      : []
                  }
                  placeholder={
                    sessions.error
                      ? "会话读取失败"
                      : sessions.data
                        ? "当前范围暂无会话"
                        : "正在读取会话…"
                  }
                  onChange={setSession}
                />
              </WorkspaceRow>
            )}
          </div>
        )}
        {scopedTab && projects.error && (
          <State
            kind="error"
            title="项目读取失败"
            body={projects.error.message}
            retry={projects.refresh}
          />
        )}
        {tab === "会话文件" && sessions.error && (
          <State
            kind="error"
            title="会话读取失败"
            body={sessions.error.message}
            retry={sessions.refresh}
          />
        )}
        {scopedTab && !binding && (
          <State
            kind={workspace.error ? "error" : "loading"}
            body={workspace.error?.message}
            retry={workspace.error ? workspace.refresh : undefined}
          />
        )}
        {binding &&
          tab === "概览" &&
          (needsMigration ||
            draftId ||
            (migrationAction && (pending === "plan" || error))) && (
            <WorkspaceMigration
              sectionRef={migrationSection}
              base={path}
              required={needsMigration}
              plan={plan}
              loading={!!draftId && !receipt.data && !receipt.error}
              pending={pending}
              blocked={migrationBlocked}
              error={migrationAction && error ? error : receipt.error?.message}
              onRetry={receipt.error ? receipt.refresh : undefined}
              onGenerate={() => void generatePlan()}
              onApply={() => {
                if (plan)
                  void perform("apply", async () => {
                    await api(path + "/migrations/" + plan.id + "/apply", {});
                    return "迁移已完成，工作区已切换到新目录。";
                  });
              }}
            />
          )}
        {migrationAction && feedback && (
          <p className="studio-workspace-feedback" role="status">
            {feedback}
          </p>
        )}
        {scopedTab && binding && !workspaceReady && (
          <div className="workspace-notice">
            <FolderLock size={18} aria-hidden="true" />
            <div>
              <strong>
                {needsMigration
                  ? "旧工作区待迁移"
                  : agentStatus(binding.status)}
              </strong>
              <p>
                {needsMigration
                  ? migrationBlocked ||
                    (draftId
                      ? "已生成这个 Bot 的迁移计划，可在概览核对文件清单。"
                      : "生成计划后可在概览核对这个 Bot 的文件，应用后即可使用工作区。")
                  : binding.failure_summary || "可在概览中查看工作区状态。"}
              </p>
            </div>
            <button
              type="button"
              className="button studio-workspace-small"
              disabled={
                needsMigration && !draftId && (disabled || !!migrationBlocked)
              }
              onClick={needsMigration ? openMigration : () => setTab("概览")}
            >
              {needsMigration ? migrationLabel : "查看概览"}
              <ArrowRight size={13} aria-hidden="true" />
            </button>
          </div>
        )}
        {tab === "权限" && (
          <dl className="studio-workspace-details">
            <dt>Owner 文件管理</dt>
            <dd>
              按组织或项目范围访问收件箱、参考目录和隔离区，会话文件需单独选择。
            </dd>
            <dt>PAO 工作区工具</dt>
            <dd>
              {capabilities.data?.agent_file_tools === "unsupported"
                ? "未支持（unsupported）"
                : "正在核验"}
            </dd>
            <dt>原生预设</dt>
            <dd>
              {capabilities.data
                ? `pao-chat · ${capabilities.data.allowed_tools.length} 个已授权工具`
                : "正在核验"}
            </dd>
            <dt>原生文件权限</dt>
            <dd>在「Agent 会话」查看当前权限。Task 使用独立的权限快照。</dd>
          </dl>
        )}
        {tab === "概览" && binding && (
          <dl className="studio-workspace-details">
            <dt>父目录</dt>
            <dd>
              {binding.configured_parent ??
                data?.active_directory.split("/").slice(0, -1).join("/")}
            </dd>
            <dt>生效根目录</dt>
            <dd>{data?.active_directory}</dd>
            <dt>Binding</dt>
            <dd>
              {binding.id} · 第 {binding.generation} 代
            </dd>
            <dt>已用 / 配额</dt>
            <dd>
              {binding.used_bytes} B / {binding.quota_bytes / 1048576} MiB
            </dd>
            <dt>最近核验</dt>
            <dd>
              {binding.last_verified_at
                ? new Date(binding.last_verified_at).toLocaleString("zh-CN")
                : "尚未核验"}
            </dd>
          </dl>
        )}
        {tab === "概览" && (
          <div className="actions">
            {["verify", "repair", "archive"].map((action, i) => (
              <button
                className="button"
                disabled={disabled}
                key={action}
                onClick={() =>
                  void perform("build", async () => {
                    if (
                      action === "archive" &&
                      !window.confirm("归档此工作区并保留文件？")
                    )
                      return "";
                    await api(path + "/" + action, {});
                    return ["已核验", "已修复", "已归档"][i];
                  })
                }
              >
                {["核验工作区", "修复目录", "归档工作区"][i]}
              </button>
            ))}
          </div>
        )}
        {fileTab &&
          scopeReady &&
          workspaceReady &&
          binding &&
          (tab === "文件" || selectedSession) && (
            <WorkspaceFiles
              key={[project, binding.generation, tab, selectedSession].join(
                "/",
              )}
              base={path}
              initial={tab === "会话文件" ? "output" : ""}
              scope={{
                project_id: project,
                generation: binding.generation,
                session_id: tab === "会话文件" ? selectedSession : undefined,
              }}
              readOnly={readOnly}
            />
          )}
        {tab === "产物" && workspaceReady && (
          <>
            {artifacts.error && <p role="alert">{artifacts.error.message}</p>}
            {history.error && <p role="alert">{history.error.message}</p>}
            {artifacts.data?.length === 0 &&
              (project === null || history.data?.length === 0) && (
                <p>当前范围暂无已提交产物</p>
              )}
            {artifacts.data?.map((item) => (
              <ArtifactCard
                key={item.id}
                item={item}
                scope={
                  binding && !readOnly
                    ? { project_id: project, generation: binding.generation }
                    : undefined
                }
                refresh={artifacts.refresh}
              />
            ))}
            {!!history.data?.length && (
              <details>
                <summary>历史任务产物（{history.data.length}）</summary>
                {history.data.map((item) => (
                  <article key={item.id}>
                    <a href={href("tasks/" + item.task_id)}>{item.name}</a>
                    <p>
                      Task Run {item.run_id} ·{" "}
                      {item.verified ? "原始内容已核验" : "原始内容校验失败"}
                    </p>
                    <code className="workspace-digest">
                      SHA-256 {item.sha256}
                    </code>
                  </article>
                ))}
              </details>
            )}
          </>
        )}
        {tab === "活动" && scopeReady && workspaceReady && (
          <WorkspaceActivity base={path} project={project} />
        )}
      </section>
      {tab === "概览" && (
        <>
          {" "}
          <section className="studio-workspace-card">
            <div className="studio-title">
              <div>
                <h3>工作区偏好</h3>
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
                            return createPlan(directory);
                          })
                        }
                      >
                        <FolderOpen aria-hidden="true" />
                        {pending === "choose" ? "选择中…" : "选择目录"}
                      </button>
                      {(!needsMigration ||
                        data.directory ||
                        plan?.target_parent) && (
                        <button
                          className="button studio-workspace-small"
                          disabled={disabled}
                          onClick={() => void generatePlan(null)}
                        >
                          预览迁移到默认目录
                        </button>
                      )}
                      {binding?.migration_id && (
                        <button
                          className="button studio-workspace-small"
                          disabled={disabled}
                          onClick={() =>
                            void perform("choose", async () => {
                              if (
                                !window.confirm(
                                  "恢复上一个绑定并保留两份数据？",
                                )
                              )
                                return "";
                              await api(
                                path +
                                  "/migrations/" +
                                  binding.migration_id +
                                  "/rollback",
                                {},
                              );
                              return "已恢复原绑定";
                            })
                          }
                        >
                          回滚迁移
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
                  {needsMigration ? (
                    <button
                      type="button"
                      className="button primary"
                      disabled={!draftId && (disabled || !!migrationBlocked)}
                      onClick={openMigration}
                    >
                      <FolderOpen aria-hidden="true" />
                      {migrationLabel}
                    </button>
                  ) : (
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
                  )}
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
                    重置工作区偏好
                  </button>
                  {data.busy && <small>执行中暂时无法修改工作区</small>}
                </div>
              </>
            )}
            {feedback && !migrationAction && (
              <p className="studio-workspace-feedback" role="status">
                {feedback}
              </p>
            )}
            {error && !migrationAction && !dialog.current?.open && (
              <p className="field-error" role="alert">
                {error}
              </p>
            )}
          </section>
        </>
      )}
      <dialog
        className="studio-dialog studio-workspace-confirm"
        ref={dialog}
        aria-labelledby="workspace-reset-title"
        onCancel={(event) => {
          if (pending === "reset") event.preventDefault();
        }}
      >
        <h3 id="workspace-reset-title">重置工作区偏好</h3>
        <p>
          恢复会话偏好默认值并提升偏好代次，保留文件和既有
          Session。主聊天按新偏好在下一轮建立上下文；Thread
          的上下文请在分支内单独重置。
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
                return "工作区偏好已重置，文件与既有 Session 保留";
              })
            }
          >
            {pending === "reset" ? "正在重置…" : "重置工作区偏好"}
          </button>
        </div>
      </dialog>
    </div>
  );
}
