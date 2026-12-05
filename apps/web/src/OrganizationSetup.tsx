import { useState, type FormEvent } from "react";
import { useCommand } from "./Capabilities";
import { useData, type LocalBot, type ProjectChoice } from "./core-client";
import { href } from "./data";
import { Action, Heading, Panel, State, Tag } from "./ui";
import { ProjectScopeNotice, projectScope } from "./project-scope";
import { readSaved } from "./draft-storage";
import "./modules.css";

export type Membership = {
  bot_id: string;
  revision: number;
  enabled: boolean;
  effective: boolean;
  valid_until: string | null;
};

function ProjectMembers({
  project,
  bots,
}: {
  project: ProjectChoice;
  bots: LocalBot[];
}) {
  const memberships = useData<Membership[]>(`projects/${project.id}/members`);
  const [selected, setSelected] = useState("");
  const state = useCommand(memberships.refresh);
  const availableBots = bots.filter((bot) => !["archived", "retired"].includes(bot.lifecycle));
  const returnTo = `projects/${encodeURIComponent(project.id)}`;
  const context = new URLSearchParams({ project: project.id, return: returnTo });
  const setup = readSaved<{ botId: string }>(`pao-project-setup:${project.id}`);
  const continuing = availableBots.find((bot) => bot.id === setup?.botId);
  async function update(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected) return;
    const form = new FormData(event.currentTarget);
    const expiry = String(form.get("until") ?? "");
    await state.command(
      `projects/${project.id}/members/${selected}`,
      {
        enabled: true,
        expected_revision:
          memberships.data?.find((row) => row.bot_id === selected)?.revision ??
          0,
        valid_until: expiry ? new Date(expiry).toISOString() : undefined,
        reason: form.get("reason"),
      },
      "PUT",
    );
  }
  return (
    <Panel>
      <h2>项目成员授权</h2>
      <div className="actions">
        <Action to={`bots/new/studio?${context}`}>创建成员</Action>
        {continuing && <Action to={`bots/${continuing.id}/studio?section=setup&${context}`}>继续设置 {continuing.display_name}</Action>}
      </div>
      {memberships.data?.map((row) => {
        const bot = bots.find((member) => member.id === row.bot_id);
        return (
          <div className="list-row" key={row.bot_id}>
            <div className="grow">
              <strong>{bot?.display_name ?? row.bot_id}</strong>
              <small>
                {row.valid_until && row.enabled
                  ? "有效至 " + new Date(row.valid_until).toLocaleString()
                  : ""}
              </small>
            </div>
            <Tag tone={row.effective ? "jade" : undefined}>
              {row.effective
                ? "可访问"
                : row.enabled
                  ? "等待 Profile 允许此项目"
                  : "已结束"}
            </Tag>
            {bot && (
              <a
                className="button"
                href={href(`bots/${bot.id}/studio?section=permissions&${context}`)}
              >
                项目权限上限
              </a>
            )}
            {row.enabled && (
              <button
                type="button"
                className="button"
                disabled={state.busy}
                onClick={() =>
                  void state.command(
                    `projects/${project.id}/members/${row.bot_id}`,
                    {
                      enabled: false,
                      expected_revision: row.revision,
                      reason: "撤销项目成员授权",
                    },
                    "PUT",
                  )
                }
              >
                撤销项目授权
              </button>
            )}
          </div>
        );
      })}
      {availableBots.length > 0 && (
        <form className="module-form" onSubmit={(event) => void update(event)}>
          <label>
            选择成员
            <select
              value={selected}
              onChange={(event) => setSelected(event.target.value)}
              required
            >
              <option value="">请选择成员</option>
              {availableBots.map((bot) => (
                  <option key={bot.id} value={bot.id}>
                    {bot.display_name}
                  </option>
                ))}
            </select>
          </label>
          <label>
            有效至
            <input name="until" type="datetime-local" />
          </label>
          <label>
            授权理由
            <input name="reason" required maxLength={200} />
          </label>
          <button
            className="button primary"
            disabled={state.busy || !selected || !memberships.data}
          >
            授予项目访问
          </button>
        </form>
      )}
      {(state.error || memberships.error) && (
        <p role="alert">{state.error || memberships.error?.message}</p>
      )}
    </Panel>
  );
}

export function ProjectsPage({ detail }: { detail: string }) {
  const projects = useData<ProjectChoice[]>("projects");
  const bots = useData<LocalBot[]>("bots?include_archived=true");
  const scope = projectScope(projects, detail || null);
  const project = scope.kind === "ready" ? scope.project : undefined;
  const state = useCommand(projects.refresh);
  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const saved = await state.command<ProjectChoice>("projects", {
      title: new FormData(form).get("title"),
    });
    if (saved) {
      form.reset();
      location.hash = href(`projects/${encodeURIComponent(saved.id)}`);
    }
  }
  return (
    <div className="module-stack">
      <Heading
        title={project?.title ?? "项目"}
        sub="创建项目并管理成员访问。发布 Profile 可设置成员的权限上限。"
      />
      <Panel>
        <h2>创建项目</h2>
        <form className="module-form" onSubmit={(event) => void create(event)}>
          <label>
            项目名称
            <input name="title" required maxLength={200} />
          </label>
          <button className="button primary" disabled={state.busy}>
            创建项目
          </button>
        </form>
        {(state.error || projects.error) && (
          <p role="alert">{state.error || projects.error?.message}</p>
        )}
      </Panel>
      {!!projects.data?.length && (
          <div className="module-filters">
            <label>
              项目
              <select
                value={project?.id ?? ""}
                disabled={scope.kind === "loading" || scope.kind === "error"}
                onChange={(event) => { location.hash = href(`projects/${encodeURIComponent(event.target.value)}`); }}
              >
                <option value="" disabled>请选择项目</option>
                {projects.data?.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.title}
                  </option>
                ))}
              </select>
            </label>
          </div>
      )}
      {project ? (
          <ProjectMembers
            key={project.id}
            project={project}
            bots={bots.data ?? []}
          />
      ) : (
        <ProjectScopeNotice scope={scope} retry={projects.refresh} hasProjects={!!projects.data?.length} />
      )}
    </div>
  );
}

type Pack = {
  id: string;
  title: string;
  versions: number[];
  installation: {
    version: number;
    revision: number;
    state: "active" | "disabled" | "uninstalled";
  } | null;
};
type Item = {
  key: string;
  title: string;
  kind: string;
  status: string;
  resource_id: string | null;
};
const packStates = {
  active: "已安装",
  disabled: "已停用",
  uninstalled: "已卸载",
};
const packKinds: Record<string, string> = {
  bot: "成员",
  project: "项目",
  document: "文档",
};

function PackCard({ pack, refresh }: { pack: Pack; refresh: () => void }) {
  const installed = pack.installation;
  const [version, setVersion] = useState(
    installed?.version ?? pack.versions[0],
  );
  const [reason, setReason] = useState("");
  const [preview, setPreview] = useState<Item[]>();
  const state = useCommand();
  const hasConflict = preview?.some((item) => item.status === "conflict");
  const live = installed && installed.state !== "uninstalled";
  async function inspect() {
    const result = await state.command<{ items: Item[] }>(
      `demo-packs/${pack.id}/preview`,
      { version },
    );
    setPreview(result?.items);
  }
  async function change(action: string) {
    const result = await state.command(`demo-packs/${pack.id}/${action}`, {
      expected_revision: installed?.revision ?? 0,
      version: ["install", "upgrade"].includes(action) ? version : undefined,
      reason,
    });
    if (result) {
      setPreview(undefined);
      setReason("");
      refresh();
    }
  }
  return (
    <Panel>
      <div className="section-head">
        <h3>{pack.title}</h3>
        <Tag>
          {installed
            ? `${packStates[installed.state]} · v${installed.version}`
            : "尚未安装"}
        </Tag>
      </div>
      <p>
        安装合成示例项目、成员和文档。项目授权、运行实例和可选集成可单独配置。
      </p>
      <div className="module-filters">
        <label>
          演示包版本
          <select
            value={version}
            onChange={(event) => {
              setVersion(Number(event.target.value));
              setPreview(undefined);
            }}
          >
            {(installed?.state === "uninstalled"
              ? [installed.version]
              : pack.versions
            ).map((v) => (
              <option key={v} value={v}>
                v{v}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className="button"
          disabled={state.busy}
          onClick={() => void inspect()}
        >
          预览演示包
        </button>
      </div>
      {preview?.map((item) => (
        <div key={item.key} className="list-row">
          <div className="grow">
            <strong>{item.title}</strong>
            <small>{packKinds[item.kind]}</small>
          </div>
          <Tag tone={item.status === "conflict" ? "amber" : undefined}>
            {item.status === "conflict"
              ? "冲突"
              : item.status === "existing"
                ? "已登记"
                : "将创建"}
          </Tag>
        </div>
      ))}
      {(preview || live) && (
        <div className="module-form">
          <label>
            操作理由
            <input
              value={reason}
              maxLength={200}
              onChange={(event) => setReason(event.target.value)}
            />
          </label>
          <div className="module-actions">
            {!live && preview && (
              <button
                type="button"
                className="button primary"
                disabled={hasConflict || state.busy || !reason.trim()}
                onClick={() => void change("install")}
              >
                安装演示包
              </button>
            )}
            {live && version > installed.version && preview && (
              <button
                type="button"
                className="button primary"
                disabled={hasConflict || state.busy || !reason.trim()}
                onClick={() => void change("upgrade")}
              >
                升级演示包
              </button>
            )}
            {live && (
              <button
                type="button"
                className="button"
                disabled={state.busy || !reason.trim()}
                onClick={() =>
                  void change(
                    installed.state === "active" ? "disable" : "resume",
                  )
                }
              >
                {installed.state === "active" ? "停用演示包" : "恢复演示包"}
              </button>
            )}
            {live && (
              <button
                type="button"
                className="button"
                disabled={state.busy || !reason.trim()}
                onClick={() => void change("uninstall")}
              >
                卸载演示包
              </button>
            )}
          </div>
        </div>
      )}
      {state.error && <p role="alert">{state.error}</p>}
    </Panel>
  );
}

export function DemoPacks() {
  const parts = useData<Pack[]>("demo-packs");
  return (
    <section className="module-stack">
      <Heading title="可选演示包" />
      {parts.error ? (
        <State kind="error" body={parts.error.message} retry={parts.refresh} />
      ) : (
        parts.data?.map((pack) => (
          <PackCard key={pack.id} pack={pack} refresh={parts.refresh} />
        ))
      )}
    </section>
  );
}
