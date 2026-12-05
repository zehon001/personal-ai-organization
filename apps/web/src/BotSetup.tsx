import { useCommand } from "./Capabilities";
import { href } from "./data";
import {
  dshPermissionNames,
  useData,
  type Conv,
  type ProjectChoice,
} from "./core-client";
import type { Membership } from "./OrganizationSetup";
import { ProjectScopeNotice, projectScope } from "./project-scope";
import { Action, Panel, State, Tag } from "./ui";

export type RuntimePreview = {
  binding_id: string | null;
  binding_version_id: string | null;
  binding_name: string | null;
  binding_version: number | null;
  runtime_instance_id: string | null;
  connection: string | null;
  agent_type: string | null;
  model: string | null;
  reasoning: string | null;
  permission: string | null;
  selected_by: "default" | "backup" | "explicit" | null;
  observed_at: string;
  error: { code: string; message: string } | null;
  default_error: { code: string; message: string } | null;
};

export function BotSetup({
  botId,
  defaultChat,
  published,
  editable,
  readyProjects,
  draftProjects,
  requestedProject,
  changeProject,
  openSection,
  publish,
  allow,
}: {
  botId: string;
  defaultChat: string | null;
  published: boolean;
  editable: boolean;
  readyProjects: string[] | null;
  draftProjects: string[];
  requestedProject: string | null;
  changeProject: (project: string | null) => void;
  openSection: (section: string) => void;
  publish: () => void;
  allow: (project: string) => void;
}) {
  const projects = useData<ProjectChoice[]>("projects");
  const scope = projectScope(projects, requestedProject);
  const project = scope.kind === "ready" ? scope.project : undefined;
  const allowed = !!project && readyProjects?.includes(project.id);
  const membersPath =
    project && allowed
      ? `projects/${encodeURIComponent(project.id)}/members`
      : "";
  const members = useData<Membership[]>(membersPath);
  const membership = members.data?.find(({ bot_id }) => bot_id === botId);
  const access = !!(
    membership?.effective &&
    !members.loading &&
    !members.error
  );
  const preview = useData<RuntimePreview>(
    published && (access || scope.kind === "unselected")
      ? `bots/${botId}/agent-runtime-preflight${project ? `?project_id=${encodeURIComponent(project.id)}` : ""}`
      : "",
  );
  const command = useCommand(members.refresh);
  const canStart =
    !!preview.data?.binding_id &&
    !preview.data.error &&
    !preview.loading &&
    !preview.error;

  async function grant() {
    if (
      !allowed ||
      !members.data ||
      members.loading ||
      members.error ||
      command.busy
    )
      return;
    await command.command(
      `${membersPath}/${botId}`,
      {
        enabled: true,
        expected_revision: membership?.revision ?? 0,
        reason: "在 Bot 配置进度中确认授予当前项目访问",
      },
      "PUT",
    );
  }

  async function startChat() {
    if (!canStart || command.busy || (requestedProject !== null && !access))
      return;
    if (!project && defaultChat) {
      location.hash = href("chat/" + defaultChat);
      return;
    }
    const chat = await command.command<Conv>("conversations", {
      bot_id: botId,
      scope: project ? "project" : "organization",
      project_id: project?.id ?? null,
      title: project ? project.title + "对话" : "新的组织对话",
    });
    if (chat) location.hash = href("chat/" + chat.id);
  }

  return (
    <div className="module-stack">
      <Panel>
        <h2>准备开始聊天</h2>
        <label>
          聊天项目
          <select
            value={project?.id ?? (scope.kind === "unselected" ? " " : "")}
            disabled={scope.kind === "loading" || scope.kind === "error"}
            onChange={(event) =>
              changeProject(
                event.target.value === " " ? null : event.target.value,
              )
            }
          >
            {scope.kind === "invalid" && (
              <option value="" disabled>
                请选择有效范围
              </option>
            )}
            <option value=" ">组织聊天</option>
            {projects.data?.map(({ id, title }) => (
              <option key={id} value={id}>
                {title}
              </option>
            ))}
          </select>
        </label>
        {scope.kind !== "unselected" && scope.kind !== "ready" && (
          <ProjectScopeNotice scope={scope} retry={projects.refresh} />
        )}
      </Panel>
      <Panel className="studio-setup-list">
        <div className="list-row">
          <div className="grow">
            <strong>角色与行为</strong>
            <small>
              {published ? "已发布，可在版本历史查看" : "角色草稿已保存"}
            </small>
          </div>
          <Tag tone={published ? "jade" : ""}>
            {published ? "已发布" : "待发布"}
          </Tag>
          <button
            className="button"
            type="button"
            onClick={() => openSection("role_card")}
          >
            编辑角色
          </button>
          {!published && editable && (
            <button className="button primary" type="button" onClick={publish}>
              发布角色
            </button>
          )}
        </div>
        {project && (
          <div className="list-row">
            <div className="grow">
              <strong>{project.title}的项目访问</strong>
              <small>
                {access
                  ? "项目授权已生效"
                  : allowed
                    ? "发布版已允许此项目，等待单独授予成员访问"
                    : draftProjects.includes(project.id)
                      ? "草稿已允许此项目，待发布"
                      : "在发布版中允许此项目后，再授予成员访问"}
              </small>
            </div>
            {allowed && !access && editable && (
              <button
                type="button"
                className="button primary"
                disabled={
                  !members.data ||
                  members.loading ||
                  !!members.error ||
                  command.busy
                }
                onClick={() => void grant()}
              >
                授予项目访问
              </button>
            )}
            {!allowed &&
              editable &&
              (draftProjects.includes(project.id) ? (
                published && (
                  <button type="button" className="button" onClick={publish}>
                    发布项目范围
                  </button>
                )
              ) : (
                <button
                  type="button"
                  className="button"
                  onClick={() => allow(project.id)}
                >
                  允许此项目
                </button>
              ))}
            {access && <Tag tone="jade">可访问</Tag>}
          </div>
        )}
        <div className="list-row">
          <div className="grow">
            <strong>Agent 连接</strong>
            <small>
              {canStart
                ? [
                    preview.data?.connection,
                    preview.data?.model,
                    preview.data?.reasoning,
                    preview.data?.permission &&
                      (dshPermissionNames[preview.data.permission] ??
                        preview.data.permission),
                  ]
                    .filter(Boolean)
                    .join(" · ")
                : preview.loading
                  ? "正在检查运行配置"
                  : (preview.data?.error?.message ??
                    "发布角色并核对聊天范围后可检查 Agent")}
            </small>
          </div>
          <Tag tone={canStart ? "jade" : ""}>
            {canStart ? "已就绪" : "待就绪"}
          </Tag>
          <button
            className="button"
            type="button"
            onClick={() => openSection("bindings")}
          >
            配置 Agent
          </button>
        </div>
        {members.error && (
          <State
            kind="error"
            title="无法确认项目授权"
            body={members.error.message}
            retry={members.refresh}
          />
        )}
        {preview.error && (
          <State
            kind="error"
            title="无法检查运行配置"
            body={preview.error.message}
            retry={preview.refresh}
          />
        )}
        {preview.data?.error && (
          <button type="button" className="button" onClick={preview.refresh}>
            重新检查 Agent
          </button>
        )}
        {command.error && <p role="alert">{command.error}</p>}
        <div className="actions">
          {editable && (
            <button
              type="button"
              className="button primary"
              disabled={!canStart || command.busy}
              onClick={() => void startChat()}
            >
              {project
                ? "开始项目聊天"
                : defaultChat
                  ? "打开组织聊天"
                  : "开始组织聊天"}
            </button>
          )}
          {project && (
            <Action to={`projects/${encodeURIComponent(project.id)}`}>
              返回项目
            </Action>
          )}
        </div>
      </Panel>
    </div>
  );
}
