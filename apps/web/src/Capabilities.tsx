import { useRef, useState, type FormEvent } from "react";
import {
  api,
  useData,
  type CapabilityGrant,
  type CapabilityInvocation,
  type CapabilityManifest,
  type Conv,
  type Msg,
  type ProjectChoice,
} from "./core-client";
import { Panel, State, Tag } from "./ui";
import { ProjectScopeNotice, projectScope } from "./project-scope";
import "./modules.css";

export function useCommand(onSuccess?: () => void) {
  const keys = useRef(new Map<string, string>());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function command<T>(path: string, body: unknown, method = "POST") {
    const signature = JSON.stringify([path, body, method]);
    const key = keys.current.get(signature) ?? crypto.randomUUID();
    keys.current.set(signature, key);
    setBusy(true);
    setError("");
    try {
      const result = await api<T>(path, body, key, method);
      keys.current.delete(signature);
      onSuccess?.();
      return result;
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : String(problem));
      return undefined;
    } finally {
      setBusy(false);
    }
  }
  return { command, busy, error, setError };
}

export function useCapabilityChoices(
  botId: string,
  projectId: string | null,
  purpose: string,
  revision = 0,
) {
  const catalog = useData<CapabilityManifest[]>("capabilities", 0, revision);
  const grants = useData<CapabilityGrant[]>(
    botId ? `bots/${botId}/capability-bindings` : "",
    0,
    revision,
  );
  const choices = (grants.data ?? []).flatMap((grant) => {
    if (grant.revoked_at || grant.project_id !== projectId) return [];
    const spec = catalog.data?.find(
      (item) =>
        item.id === grant.capability_id && item.version === grant.version,
    );
    return spec?.purposes.includes(purpose) ? [{ grant, spec }] : [];
  });
  return { catalog, grants, choices };
}

export function capabilityInput(
  form: FormData,
  spec: CapabilityManifest,
  ignored?: string | null,
) {
  const values: Record<string, unknown> = {};
  for (const [name, field] of Object.entries(
    spec.input_schema.properties ?? {},
  )) {
    if (name === ignored) continue;
    const value = String(form.get("input." + name) ?? "").trim();
    if (!value) continue;
    const type =
      field.type ?? field.anyOf?.find((item) => item.type !== "null")?.type;
    if (type === "integer" || type === "number") {
      values[name] = Number(value);
    } else if (type === "string") {
      values[name] = value;
    } else {
      try {
        values[name] = JSON.parse(value);
      } catch {
        throw new Error(`${field.title ?? name} 需要有效的 JSON 输入`);
      }
    }
  }
  return values;
}

export function CapabilityFields({
  spec,
  ignored,
}: {
  spec: CapabilityManifest;
  ignored?: string | null;
}) {
  return Object.entries(spec.input_schema.properties ?? {}).map(
    ([name, field]) => {
      if (name === ignored) return null;
      const type =
        field.type ?? field.anyOf?.find((item) => item.type !== "null")?.type;
      const choices =
        field.enum ?? field.anyOf?.find((item) => item.enum)?.enum;
      const props = {
        name: "input." + name,
        required: spec.input_schema.required?.includes(name) ?? false,
      };
      return (
        <label key={name}>
          {field.title ?? name}
          {choices || type === "boolean" ? (
            <select {...props} defaultValue="">
              <option value="">请选择</option>
              {(choices ?? ["true", "false"]).map((value) => (
                <option key={value}>{value}</option>
              ))}
            </select>
          ) : type === "integer" || type === "number" ? (
            <input
              {...props}
              type="number"
              step={type === "number" ? "any" : "1"}
            />
          ) : (
            <textarea {...props} rows={2} />
          )}
        </label>
      );
    },
  );
}

export function CapabilityReceipt({ id }: { id: string }) {
  const [open, setOpen] = useState(false);
  const receipt = useData<CapabilityInvocation>(
    open ? "capability-invocations/" + id : "",
  );
  const catalog = useData<CapabilityManifest[]>(open ? "capabilities" : "");
  const uiKey = catalog.data?.find(
    (entry) =>
      entry.id === receipt.data?.capability_id &&
      entry.version === receipt.data?.version,
  )?.ui_key;
  return (
    <details
      onToggle={(e) => setOpen(e.currentTarget.open)}
      className="capability-receipt"
    >
      <summary>能力调用与证据</summary>
      {receipt.error ? (
        <p role="alert">{receipt.error.message}</p>
      ) : receipt.data ? (
        <>
          <p>
            {receipt.data.capability_id} v{receipt.data.version} ·{" "}
            {receipt.data.result?.status ?? receipt.data.status}
          </p>
          {uiKey && receipt.data.project_id && (
            <a
              href={
                "#/knowledge?" +
                new URLSearchParams({
                  tab: uiKey,
                  project: receipt.data.project_id,
                })
              }
            >
              打开能力页面
            </a>
          )}
          {receipt.data.evidence.map((e) => (
            <p key={e.id}>
              <code>
                {e.kind} · {e.source_ref}
              </code>
              {e.sha256 && <small> · {e.sha256}</small>}
            </p>
          ))}
        </>
      ) : (
        <State kind="loading" />
      )}
    </details>
  );
}

type SkillVersion = {
  version_id: string;
  asset_id: string;
  title: string;
  version_number: number;
  stage: string;
  kind: string;
};
type Adoption = {
  id: string;
  bot_id: string;
  asset_id: string;
  version_id: string;
  ended_at: string | null;
};

export function BotCapabilities({
  botId,
  readOnly,
  initialProject,
}: {
  botId: string;
  readOnly: boolean;
  initialProject: string | null;
}) {
  const [revision, bump] = useState(0);
  const projects = useData<ProjectChoice[]>("projects?bot_id=" + botId);
  const [projectId, setProject] = useState(initialProject);
  const scope = projectScope(projects, projectId ?? projects.data?.[0]?.id ?? null);
  const project = scope.kind === "ready" ? scope.project.id : null;
  const canUseScope = scope.kind === "ready" || scope.kind === "unselected";
  const { grants, catalog } = useCapabilityChoices(
    canUseScope ? botId : "",
    project,
    "owner",
    revision,
  );
  const [capabilityId, setCapability] = useState("");
  const available = (catalog.data ?? []).filter(
    (spec) => project !== null || !spec.requires_project,
  );
  const selected = available.find(
    (spec) => `${spec.id}:${spec.version}` === capabilityId,
  );
  const adoptions = useData<Adoption[]>(
    project ? "assets/adoptions?project_id=" + encodeURIComponent(project) : "",
    0,
    revision,
  );
  const versions = useData<SkillVersion[]>(
    project ? "assets/versions?project_id=" + encodeURIComponent(project) : "",
    0,
    revision,
  );
  const skills = (versions.data ?? []).filter(
    (v) => v.kind === "skill" && ["published", "released"].includes(v.stage),
  );
  const adopted = (adoptions.data ?? []).filter(
    (row) => row.bot_id === botId && !row.ended_at,
  );
  const state = useCommand(() => bump((n) => n + 1));
  const base = `bots/${botId}/capability-bindings`;
  async function grant(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!canUseScope || !selected) return;
    const reasons = new FormData(e.currentTarget);
    await state.command(base, {
      capability_id: selected.id,
      version: selected.version,
      project_id: project,
      actions: selected.actions,
      reason: reasons.get("reason"),
    });
  }
  async function adopt(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const skill = skills.find(
      (value) => value.version_id === form.get("skill"),
    );
    if (!canUseScope || !skill) return;
    const result = await state.command<{ id: string }>(
      `assets/versions/${skill.version_id}/adoptions`,
      {
        bot_id: botId,
        reason: form.get("reason"),
        expected_adoption_id: adopted.find((x) => x.asset_id === skill.asset_id)
          ?.id,
      },
    );
    if (result)
      await state.command(`assets/adoption-requests/${result.id}/decide`, {
        decision: "approve",
        reason: form.get("reason"),
      });
  }
  return (
    <div className="module-stack">
      <label>
        授权项目
        <select
          value={project ?? ""}
          disabled={scope.kind === "loading" || scope.kind === "error"}
          onChange={(e) => {
            setProject(e.target.value);
            setCapability("");
          }}
        >
          {projects.data?.map((p) => (
            <option key={p.id} value={p.id}>
              {p.title}
            </option>
          ))}
          {!project && <option value="" disabled={!!projects.data?.length}>{projects.data?.length ? "请选择项目" : "组织范围"}</option>}
        </select>
      </label>
      {!canUseScope ? <ProjectScopeNotice scope={scope} retry={projects.refresh} /> : <>
      {state.error && <p role="alert">{state.error}</p>}
      {grants.error && (
        <State
          kind="error"
          body={grants.error.message}
          retry={grants.refresh}
        />
      )}
      <Panel>
        <h2>能力与工具授权</h2>
        {grants.data
          ?.filter((row) => row.project_id === project)
          .map((row) => {
            const spec = catalog.data?.find(
              (item) =>
                item.id === row.capability_id && item.version === row.version,
            );
            const tool = row.tool_grants.find((value) => !value.revoked_at);
            return (
              <div className="list-row" key={row.id}>
                <div className="grow">
                  <strong>{spec?.title ?? row.capability_id}</strong>
                  <small>
                    v{row.version} · {row.actions.join("、")}
                  </small>
                </div>
                {row.revoked_at ? (
                  <Tag>已撤权</Tag>
                ) : (
                  <>
                    {spec?.tool_id && (
                      <button
                        type="button"
                        className="button"
                        disabled={readOnly || state.busy}
                        onClick={() =>
                          void state.command(
                            `${base}/${row.id}/tools${tool ? "/" + tool.id + "/revoke" : ""}`,
                            tool
                              ? { reason: "成员授权管理" }
                              : {
                                  tool_id: spec.tool_id,
                                  reason: "成员授权管理",
                                },
                          )
                        }
                      >
                        {tool ? "撤销工具" : "授予工具"}{" "}
                      </button>
                    )}
                    <button
                      type="button"
                      className="button"
                      disabled={readOnly || state.busy}
                      onClick={() =>
                        void state.command(`${base}/${row.id}/revoke`, {
                          reason: "成员授权管理",
                        })
                      }
                    >
                      撤销能力
                    </button>
                  </>
                )}
              </div>
            );
          })}
        {!readOnly && (
          <form className="module-form" onSubmit={(e) => void grant(e)}>
            <label>
              能力版本
              <select
                value={capabilityId}
                onChange={(e) => setCapability(e.target.value)}
                required
              >
                <option value="">请选择</option>
                {available.map((spec) => (
                  <option
                    key={`${spec.id}:${spec.version}`}
                    value={`${spec.id}:${spec.version}`}
                  >
                    {spec.title} · v{spec.version}
                  </option>
                ))}
              </select>
            </label>
            <label>
              授予理由
              <input name="reason" required maxLength={200} />
            </label>
            <button
              className="button primary"
              disabled={state.busy || !selected}
            >
              授予能力
            </button>
          </form>
        )}
      </Panel>
      {project && (
        <Panel>
          <h2>Skill 采用</h2>
          {adopted.map((row) => (
            <div key={row.id} className="list-row">
              <strong className="grow">
                {skills.find((s) => s.version_id === row.version_id)?.title ??
                  row.version_id}
              </strong>
              <button
                type="button"
                className="button"
                disabled={readOnly || state.busy}
                onClick={() =>
                  void state.command(`assets/adoptions/${row.id}/revoke`, {
                    reason: "成员采用管理",
                  })
                }
              >
                撤销采用
              </button>
            </div>
          ))}
          {!readOnly && (
            <form className="module-form" onSubmit={(e) => void adopt(e)}>
              <label>
                Skill 版本
                <select name="skill" required defaultValue="">
                  <option value="">请选择已发布版本</option>
                  {skills
                    .filter(
                      (s) =>
                        !adopted.some((row) => row.version_id === s.version_id),
                    )
                    .map((s) => (
                      <option key={s.version_id} value={s.version_id}>
                        {s.title} · v{s.version_number}
                      </option>
                    ))}
                </select>
              </label>
              <label>
                采用理由
                <input name="reason" required maxLength={200} />
              </label>
              <button className="button primary" disabled={state.busy}>
                确认采用
              </button>
            </form>
          )}
        </Panel>
      )}
      </>}
    </div>
  );
}

export function CapabilityChat({
  conv,
  topic,
  sent,
}: {
  conv: Conv;
  topic?: string;
  sent: (msg: Msg) => void;
}) {
  const { choices } = useCapabilityChoices(
    conv.bot_id,
    conv.project_id ?? null,
    "chat",
  );
  const [selected, setSelected] = useState("");
  const current = choices.find((item) => item.grant.id === selected);
  const state = useCommand();
  if (!choices.length) return null;
  async function send(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!current) return;
    try {
      const values = capabilityInput(
        new FormData(e.currentTarget),
        current.spec,
      );
      const message = await state.command<Msg>(
        `conversations/${conv.id}/messages`,
        {
          text: current.spec.title,
          thread_id: topic,
          capability: {
            binding_id: current.grant.id,
            action: current.grant.actions[0],
            input: values,
          },
        },
      );
      if (message) sent(message);
    } catch (error) {
      state.setError(String(error));
    }
  }
  return (
    <details className="capability-composer">
      <summary>调用组织能力</summary>
      <form className="module-form" onSubmit={(e) => void send(e)}>
        <label>
          选择能力
          <select
            value={selected}
            onChange={(e) => setSelected(e.target.value)}
            required
          >
            <option value="">请选择</option>
            {choices.map(({ grant, spec }) => (
              <option key={grant.id} value={grant.id}>
                {spec.title} · v{spec.version}
              </option>
            ))}
          </select>
        </label>
        {current && <CapabilityFields key={selected} spec={current.spec} />}
        <button className="button primary" disabled={!current || state.busy}>
          发送能力请求
        </button>
        {state.error && <p role="alert">{state.error}</p>}
      </form>
    </details>
  );
}

export function TaskCreator({
  onCreated,
  initialProject,
}: {
  onCreated: (id: string) => void;
  initialProject: string | null;
}) {
  const [projectId, setProject] = useState(initialProject);
  const [botId, setBot] = useState("");
  const [target, setTarget] = useState("");
  const projects = useData<ProjectChoice[]>("projects");
  const scope = projectScope(projects, projectId);
  const project = scope.kind === "ready" ? scope.project.id : "";
  const directory = useData<
    { id: string; display_name: string; lifecycle: string }[]
  >(project ? "bots?project_id=" + encodeURIComponent(project) : "");
  const bots = directory.data?.filter((b) => b.lifecycle === "active") ?? [];
  const bot = bots.find((b) => b.id === botId) ?? bots[0];
  const { choices } = useCapabilityChoices(
    bot?.id ?? "",
    project || null,
    "task",
  );
  const selected = choices.find((item) => item.grant.id === target);
  const state = useCommand();
  const request = useRef<{ signature: string; key: string } | undefined>(
    undefined,
  );
  async function create(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!project || !bot || (target && !selected)) return;
    const form = new FormData(e.currentTarget);
    try {
      const values = selected
        ? capabilityInput(form, selected.spec)
        : undefined;
      const objective = String(form.get("objective"));
      const title = String(form.get("title"));
      const input = { project_id: project, title, objective };
      const signature = JSON.stringify(input);
      if (request.current?.signature !== signature)
        request.current = { signature, key: crypto.randomUUID() };
      const req = await api<{ id: string }>(
        "requests",
        input,
        request.current.key,
      );
      const result = await state.command<{ id: string }>("tasks", {
        request_id: req.id,
        title,
        objective,
        assignee_bot_id: bot.id,
        execution_mode: selected ? "capability" : "agent_runtime",
        ...(selected && {
          capability: {
            binding_id: selected.grant.id,
            action: selected.grant.actions[0],
            input: values,
          },
        }),
      });
      if (result) onCreated(result.id);
    } catch (error) {
      state.setError(String(error));
    }
  }
  return (
    <details className="task-creator">
      <summary>创建任务</summary>
      <form className="module-form" onSubmit={(e) => void create(e)}>
        <label>
          项目
          <select
            value={project}
            disabled={scope.kind === "loading" || scope.kind === "error"}
            onChange={(e) => {
              setProject(e.target.value);
              setBot("");
              setTarget("");
            }}
            required
          >
            <option value="" disabled>请选择项目</option>
            {projects.data?.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title}
              </option>
            ))}
          </select>
        </label>
        <label>
          执行成员
          <select
            value={bot?.id ?? ""}
            onChange={(e) => {
              setBot(e.target.value);
              setTarget("");
            }}
            required
          >
            {bots.map((b) => (
              <option key={b.id} value={b.id}>
                {b.display_name}
              </option>
            ))}
          </select>
        </label>
        <label>
          执行目标
          <select value={target} onChange={(e) => setTarget(e.target.value)}>
            <option value="">默认 Agent 绑定</option>
            {choices.map(({ grant, spec }) => (
              <option key={grant.id} value={grant.id}>
                {spec.title} · v{spec.version}
              </option>
            ))}
          </select>
        </label>
        <label>
          标题
          <input name="title" required maxLength={200} />
        </label>
        <label>
          任务目标
          <textarea name="objective" required />
        </label>
        {selected && <CapabilityFields spec={selected.spec} key={target} />}
        <button
          className="button primary"
          disabled={state.busy || !project || !bot}
        >
          提交任务
        </button>
        {state.error && <p role="alert">{state.error}</p>}
      </form>
      <ProjectScopeNotice scope={scope} retry={projects.refresh} hasProjects={!!projects.data?.length} />
    </details>
  );
}
