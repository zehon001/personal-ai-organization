import { useState, type FormEvent } from "react";
import {
  CapabilityFields,
  CapabilityReceipt,
  capabilityInput,
  useCapabilityChoices,
  useCommand,
} from "./Capabilities";
import {
  useData,
  type CapabilityGrant,
  type CapabilityManifest,
  type LocalBot,
  type ProjectChoice,
} from "./core-client";
import { href } from "./data";
import { Pending } from "./local-display";
import { Action, Heading, Panel, State, Tag } from "./ui";

type Choice = { grant: CapabilityGrant; spec: CapabilityManifest };
type Rule = {
  id: string;
  title: string;
  project_id: string;
  bot_id: string;
  capability_binding_id: string | null;
  trigger_type: string;
  event_type: string | null;
  next_run_at: string | null;
  enabled: boolean;
  max_runs: number;
  max_concurrency: number;
  runtime_seconds: number;
};
type Run = {
  id: string;
  decision: string;
  reason: string;
  task_id: string | null;
  created_at: string;
};
type Budget = {
  project_id: string;
  bot_id: string | null;
  max_runs_per_day: number;
};
type Control = { stopped: boolean; max_runs_per_day: number };
type Evaluation = {
  id: string;
  suite: string;
  sample_count: number;
  pass_count: number;
  profile_version_id: string;
  created_at: string;
};
type EvalResult = {
  case_id: string;
  name: string;
  passed: boolean;
  evidence_match: boolean;
  actual: object;
  expected: object;
  source_ref: string;
  capability_invocation_id: string | null;
};
type Case = {
  id: string;
  suite: string;
  name: string;
  source_ref: string;
  capability_id: string | null;
  capability_version: number | null;
};
type Skill = {
  asset_id: string;
  version_id: string;
  kind: string;
  title: string;
  version_number: number;
};
type Reflection = {
  id: string;
  summary: string;
  expected_actual: string;
  limits: string;
  evidence_refs: string[];
  task_id: string | null;
};

function useScope() {
  const [projectId, setProject] = useState("");
  const [botId, setBot] = useState("");
  const projects = useData<ProjectChoice[]>("projects");
  const project =
    projects.data?.find((p) => p.id === projectId)?.id ??
    projects.data?.[0]?.id ??
    "";
  const members = useData<LocalBot[]>(
    project ? "bots?project_id=" + encodeURIComponent(project) : "",
  );
  const bots = members.data?.filter((b) => b.lifecycle === "active") ?? [];
  const bot = bots.find((b) => b.id === botId)?.id ?? bots[0]?.id ?? "";
  return { projects, members, project, bots, bot, setProject, setBot };
}

function Scope({ scope }: { scope: ReturnType<typeof useScope> }) {
  if (!scope.projects.data)
    return <Pending error={scope.projects.error} retry={scope.projects.refresh} title={scope.projects.error ? undefined : "正在读取项目"} />;
  if (!scope.project)
    return <State kind="empty" title="暂无可访问项目" body="项目是设置规则、记录评估和查看结果的范围。"
      actions={<Action to="projects">打开项目</Action>} />;
  return (
    <>
    <div className="module-filters">
      <label>
        项目
        <select
          value={scope.project}
          onChange={(e) => scope.setProject(e.target.value)}
        >
          {!scope.project && <option value="">暂无可访问项目</option>}
          {scope.projects.data?.map((p) => (
            <option key={p.id} value={p.id}>
              {p.title}
            </option>
          ))}
        </select>
      </label>
      <label>
        成员
        <select
          value={scope.bot}
          disabled={!scope.members.data || !scope.bots.length}
          onChange={(e) => scope.setBot(e.target.value)}
        >
          {!scope.bot && <option value="">{scope.members.data ? "暂无获准成员" : "正在读取成员"}</option>}
          {scope.bots.map((b) => (
            <option key={b.id} value={b.id}>
              {b.display_name}
            </option>
          ))}
        </select>
      </label>
    </div>
    {!scope.members.data ? <Pending error={scope.members.error} retry={scope.members.refresh}
      title={scope.members.error ? undefined : "正在读取成员"} /> :
      !scope.bot && <State kind="empty" title="此项目暂无可用成员" body="发布成员角色并授予项目访问后可继续。"
        actions={<Action to={`projects/${encodeURIComponent(scope.project)}`}>查看项目授权</Action>} />}
    </>
  );
}

function RuleDetails({ rule, refresh }: { rule: Rule; refresh: () => void }) {
  const [expanded, setExpanded] = useState(false);
  const base = "automations/" + rule.id;
  const history = useData<Run[]>(expanded ? base + "/runs" : "", 2500);
  const state = useCommand(() => {
    refresh();
    history.refresh();
  });
  return (
    <details
      className="module-item"
      onToggle={(e) => setExpanded(e.currentTarget.open)}
    >
      <summary>
        {rule.title} · {rule.enabled ? "已启用" : "已停用"}
      </summary>
      <p>
        {rule.event_type ??
          (rule.trigger_type === "schedule" ? "定时" : "手动")}{" "}
        · {rule.runtime_seconds} 秒 · 并发 {rule.max_concurrency} · 上限{" "}
        {rule.max_runs}
      </p>
      {rule.next_run_at && (
        <p>下次运行 {new Date(rule.next_run_at).toLocaleString()}</p>
      )}
      <div className="module-actions">
        <button
          type="button"
          className="button"
          disabled={state.busy || !rule.capability_binding_id}
          onClick={() =>
            void state.command(base + "/enabled", { enabled: !rule.enabled })
          }
        >
          {rule.enabled ? "停用规则" : "启用规则"}
        </button>
        {rule.trigger_type === "manual" && (
          <button
            type="button"
            className="button"
            disabled={state.busy || !rule.enabled}
            onClick={() => void state.command(base + "/run", {})}
          >
            立即运行
          </button>
        )}
      </div>
      {(state.error || history.error) && (
        <p role="alert">{state.error || history.error?.message}</p>
      )}
      {history.data?.map((r) => (
        <div className="list-row" key={r.id}>
          <div className="grow">
            <strong>{r.reason}</strong>
            <small>{new Date(r.created_at).toLocaleString()}</small>
          </div>
          <Tag>{r.decision === "dispatched" ? "已派发" : "已跳过"}</Tag>
          {r.task_id && <a href={href("tasks/" + r.task_id)}>查看任务</a>}
        </div>
      ))}
    </details>
  );
}

function RuleForm({
  project,
  bot,
  choices,
  saved,
}: {
  project: string;
  bot: string;
  choices: Choice[];
  saved: () => void;
}) {
  const [selected, choose] = useState("");
  const [trigger, setTrigger] = useState("manual");
  const row = choices.find((item) => item.grant.id === selected);
  const state = useCommand(saved);
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!row) return;
    const form = new FormData(event.currentTarget);
    try {
      await state.command("automations", {
        project_id: project,
        bot_id: bot,
        title: form.get("title"),
        trigger_type: trigger,
        capability: {
          binding_id: selected,
          action: row.grant.actions[0],
          input: capabilityInput(
            form,
            row.spec,
            trigger === "event" ? row.spec.event_input : null,
          ),
        },
        ...(trigger === "event" && { event_type: form.get("event") }),
        ...(trigger === "schedule" && {
          first_run_at: new Date(String(form.get("first"))).toISOString(),
          interval_minutes: Number(form.get("interval")),
        }),
        max_runs: Number(form.get("runs")),
        max_concurrency: Number(form.get("concurrency")),
        runtime_seconds: Number(form.get("runtime")),
      });
    } catch (error) {
      state.setError(String(error));
    }
  }
  return (
    <Panel>
      <h2>添加规则</h2>
      <form className="module-form" onSubmit={(e) => void save(e)}>
        <label>
          规则标题
          <input name="title" required />
        </label>
        <label>
          执行能力
          <select
            required
            value={selected}
            onChange={(e) => {
              choose(e.target.value);
              setTrigger("manual");
            }}
          >
            <option value="">请选择</option>
            {choices.map(({ grant, spec }) => (
              <option key={grant.id} value={grant.id}>
                {spec.title} · v{spec.version}
              </option>
            ))}
          </select>
        </label>
        <label>
          触发方式
          <select value={trigger} onChange={(e) => setTrigger(e.target.value)}>
            <option value="manual">手动</option>
            <option value="schedule">定时</option>
            {Boolean(row?.spec.source_events.length) && (
              <option value="event">事件</option>
            )}
          </select>
        </label>
        {trigger === "event" && (
          <label>
            来源事件
            <select name="event" required>
              {row?.spec.source_events.map((event) => (
                <option key={event}>{event}</option>
              ))}
            </select>
          </label>
        )}
        {trigger === "schedule" && (
          <div className="module-filters">
            <label>
              首个时间窗口
              <input type="datetime-local" name="first" required />
            </label>
            <label>
              间隔分钟
              <input
                type="number"
                min="1"
                max="43200"
                name="interval"
                defaultValue={60}
                required
              />
            </label>
          </div>
        )}
        {row && (
          <CapabilityFields
            spec={row.spec}
            key={selected + trigger}
            ignored={trigger === "event" ? row.spec.event_input : null}
          />
        )}
        <div className="module-filters">
          <label>
            运行次数
            <input
              name="runs"
              type="number"
              min="1"
              max="100"
              defaultValue={5}
              required
            />
          </label>
          <label>
            并发上限
            <input
              name="concurrency"
              type="number"
              min="1"
              max="4"
              defaultValue={1}
              required
            />
          </label>
          <label>
            单次秒数
            <input
              name="runtime"
              type="number"
              min="1"
              max="60"
              defaultValue={15}
              required
            />
          </label>
        </div>
        <button className="button primary" disabled={state.busy || !row}>
          保存规则
        </button>
        {state.error && <p role="alert">{state.error}</p>}
      </form>
    </Panel>
  );
}

function BudgetPanel({ project, bot }: { project: string; bot: string }) {
  const settings = useData<Control>("automation/control");
  const limits = useData<Budget[]>(
    project
      ? "automation/budgets?project_id=" + encodeURIComponent(project)
      : "",
  );
  const state = useCommand(() => {
    settings.refresh();
    limits.refresh();
  });
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const max = Number(form.get("max"));
    if (form.get("scope") === "owner")
      await state.command("automation/control", { max_runs_per_day: max });
    else
      await state.command("automation/budgets", {
        project_id: project,
        bot_id: form.get("scope") === "bot" ? bot : null,
        max_runs_per_day: max,
      });
  }
  return (
    <Panel>
      <h2>运行控制与预算</h2>
      {settings.data && (
        <>
          <p>
            {settings.data.stopped ? "全局已停止" : "全局运行已启用"} · 组织每日{" "}
            {settings.data.max_runs_per_day} 次
          </p>
          <button
            type="button"
            className="button"
            disabled={state.busy}
            onClick={() =>
              void state.command("automation/control", {
                stopped: !settings.data?.stopped,
              })
            }
          >
            {settings.data.stopped ? "恢复调度" : "全局停止"}
          </button>
        </>
      )}
      {limits.data?.map((r) => (
        <p key={r.bot_id ?? r.project_id}>
          {r.bot_id ? "成员 " + r.bot_id : "项目 " + r.project_id} · 每日{" "}
          {r.max_runs_per_day} 次
        </p>
      ))}
      <form className="module-form" onSubmit={(e) => void save(e)}>
        <label>
          预算范围
          <select name="scope">
            <option value="owner">组织</option>
            {project && <option value="project">当前项目</option>}
            {bot && <option value="bot">当前成员</option>}
          </select>
        </label>
        <label>
          每日运行次数
          <input
            name="max"
            type="number"
            min="1"
            max="1000"
            defaultValue={100}
            required
          />
        </label>
        <button className="button" disabled={state.busy}>
          保存预算
        </button>
      </form>
      {(state.error || limits.error || settings.error) && (
        <p role="alert">
          {state.error || limits.error?.message || settings.error?.message}
        </p>
      )}
    </Panel>
  );
}

function Automations() {
  const scope = useScope();
  const { choices } = useCapabilityChoices(
    scope.bot,
    scope.project || null,
    "automation",
  );
  const rules = useData<Rule[]>("automations", 4000);
  const visible = rules.data?.filter(
    (r) =>
      r.project_id === scope.project && (!scope.bot || r.bot_id === scope.bot),
  );
  return (
    <div className="module-stack">
      <Heading title="自动化" sub="按项目授予能力，设置触发条件和运行预算。" />
      <Scope scope={scope} />
      {scope.project && (visible?.length ? (
        <Panel>
          <h2>项目规则</h2>
          {visible.map((rule) => (
            <RuleDetails key={rule.id} rule={rule} refresh={rules.refresh} />
          ))}
        </Panel>
      ) : !rules.data ? (
        <Pending error={rules.error} retry={rules.refresh} title={rules.error ? undefined : "正在读取规则"} />
      ) : (
        <State kind="empty" title="暂无项目规则" body="为成员授予可用能力后，可以设置触发规则。" />
      ))}
      {scope.project && scope.bot && (
        <RuleForm
          key={scope.project + scope.bot}
          project={scope.project}
          bot={scope.bot}
          choices={choices}
          saved={rules.refresh}
        />
      )}
      <BudgetPanel project={scope.project} bot={scope.bot} />
    </div>
  );
}

function EvaluationDetail({ run }: { run: Evaluation }) {
  const [opened, setOpened] = useState(false);
  const result = useData<Evaluation & { results: EvalResult[] }>(
    opened ? "evaluation/runs/" + run.id : "",
  );
  return (
    <details
      className="module-item"
      onToggle={(e) => setOpened(e.currentTarget.open)}
    >
      <summary>
        {run.suite} · {run.pass_count}/{run.sample_count} 通过
      </summary>
      <p>发布 Profile {run.profile_version_id}</p>
      {result.data?.results.map((r) => (
        <article key={r.case_id}>
          <h3>
            {r.name} · {r.passed ? "通过" : "需复核"}
          </h3>
          <p>
            标注来源 {r.source_ref} ·{" "}
            {r.evidence_match ? "来源一致" : "来源待复核"}
          </p>
          <pre>
            {JSON.stringify({ 预期: r.expected, 实际: r.actual }, null, 2)}
          </pre>
          {r.capability_invocation_id && (
            <CapabilityReceipt id={r.capability_invocation_id} />
          )}
        </article>
      ))}
      {result.error && <p role="alert">{result.error.message}</p>}
    </details>
  );
}

function EvaluationForm({
  project,
  bot,
  choices,
  versions,
  refresh,
}: {
  project: string;
  bot: string;
  choices: Choice[];
  versions: Skill[];
  refresh: () => void;
}) {
  const [target, setTarget] = useState("");
  const state = useCommand(refresh);
  const chosen = choices.find((item) => item.grant.id === target);
  const skill = versions.find((v) => v.version_id === target);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!chosen && !skill) return;
    const form = new FormData(event.currentTarget);
    const button = (event.nativeEvent as SubmitEvent)
      .submitter as HTMLButtonElement | null;
    try {
      const scope = {
        project_id: project,
        bot_id: bot,
        suite: form.get("suite"),
      };
      if (button?.value === "run") {
        await state.command("evaluation/runs", {
          ...scope,
          ...(chosen ? { binding_id: target } : { skill_version_id: target }),
        });
      } else {
        await state.command("evaluation/cases", {
          ...scope,
          ...(chosen ? { binding_id: target } : { asset_id: skill?.asset_id }),
          name: form.get("name"),
          source_ref: form.get("source"),
          expected: JSON.parse(String(form.get("expected"))),
          input: chosen
            ? capabilityInput(form, chosen.spec)
            : JSON.parse(String(form.get("params"))),
        });
      }
    } catch (error) {
      state.setError(String(error));
    }
  }
  return (
    <Panel>
      <h2>标注与运行评估</h2>
      <form className="module-form" onSubmit={(e) => void submit(e)}>
        <label>
          评估对象
          <select
            value={target}
            onChange={(e) => setTarget(e.target.value)}
            required
          >
            <option value="">请选择</option>
            {choices.map((item) => (
              <option key={item.grant.id} value={item.grant.id}>
                {item.spec.title} · v{item.spec.version}
              </option>
            ))}
            {versions.map((v) => (
              <option key={v.version_id} value={v.version_id}>
                {v.title} · Skill v{v.version_number}
              </option>
            ))}
          </select>
        </label>
        <label>
          套件名称
          <input
            name="suite"
            key={target}
            defaultValue={chosen?.spec.id ?? (skill ? "skill_regression" : "")}
            required
          />
        </label>
        <button
          className="button"
          value="run"
          formNoValidate
          disabled={state.busy || !target}
        >
          运行已标注样本
        </button>
        <label>
          样本名
          <input name="name" required />
        </label>
        <label>
          标注来源
          <input name="source" required />
        </label>
        {chosen && <CapabilityFields key={target} spec={chosen.spec} />}
        {skill && (
          <label>
            输入 JSON
            <textarea name="params" defaultValue="{}" required />
          </label>
        )}
        <label>
          独立预期 JSON
          <textarea name="expected" required />
        </label>
        <button
          className="button primary"
          value="add"
          disabled={state.busy || !target}
        >
          登记样本
        </button>
        {state.error && <p role="alert">{state.error}</p>}
      </form>
    </Panel>
  );
}

function Growth() {
  const scope = useScope();
  const { choices } = useCapabilityChoices(
    scope.bot,
    scope.project || null,
    "evaluation",
  );
  const query = scope.project
    ? "?project_id=" + encodeURIComponent(scope.project)
    : "";
  const cases = useData<Case[]>(query && "evaluation/cases" + query);
  const history = useData<Evaluation[]>(query && "evaluation/runs" + query);
  const reviews = useData<Reflection[]>(query && "growth/reflections" + query);
  const skills = useData<Skill[]>(query && "assets/versions" + query);
  return (
    <div className="module-stack">
      <Heading
        title="成长评估"
        sub="用独立标注检验固定版本，回读能力调用和复盘证据。"
      />
      <Scope scope={scope} />
      {scope.bot && (
        <EvaluationForm
          key={scope.project + scope.bot}
          project={scope.project}
          bot={scope.bot}
          choices={choices}
          versions={(skills.data ?? []).filter((item) => item.kind === "skill")}
          refresh={() => {
            cases.refresh();
            history.refresh();
            reviews.refresh();
          }}
        />
      )}
      {scope.project && <>
      <Panel>
        <h2>样本记录</h2>
        {cases.data?.length === 0 && <State kind="empty" title="暂无评估样本" body="在本页准备输入和预期结果，即可登记一条样本。" />}
        {cases.data?.map((item) => (
          <div className="list-row" key={item.id}>
            <div className="grow">
              <strong>{item.name}</strong>
              <small>
                {item.suite} · {item.source_ref}
              </small>
            </div>
          </div>
        ))}
        <h2>运行历史</h2>
        {history.data?.length === 0 && <State kind="empty" title="尚未运行评估" body="样本和可执行版本就绪后，可从本页发起评估。" />}
        {history.data?.map((run) => (
          <EvaluationDetail run={run} key={run.id} />
        ))}
      </Panel>
      <Panel>
        <h2>复盘候选</h2>
        {reviews.data?.map((review) => (
          <article key={review.id}>
            <h3>{review.summary}</h3>
            <p>{review.expected_actual}</p>
            <small>{review.limits}</small>
            {review.task_id && (
              <p>
                <a href={href("tasks/" + review.task_id)}>查看任务证据</a>
              </p>
            )}
          </article>
        ))}
      </Panel>
      {(cases.error || history.error || reviews.error) && (
        <p role="alert">
          {cases.error?.message ??
            history.error?.message ??
            reviews.error?.message}
        </p>
      )}
      </>}
    </div>
  );
}

export default function GrowthAutomation({ page }: { page: string }) {
  return page === "growth" ? <Growth /> : <Automations />;
}
