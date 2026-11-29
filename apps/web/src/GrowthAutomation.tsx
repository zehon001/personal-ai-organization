import { useRef, useState, type FormEvent, type ReactNode } from "react";
import {
  ChevronRight,
  CalendarClock,
  ClipboardCheck,
  FileText,
} from "lucide-react";
import { Heading, Panel, Section, State, Tag } from "./ui";
import { href } from "./data";
import { useData } from "./core-client";

type Bot = { id: string; slug: string; display_name: string };
type Rule = {
  id: string;
  title: string;
  project_id: string;
  enabled: boolean;
  trigger_type: string;
  max_runs: number;
  max_concurrency: number;
  runtime_seconds: number;
  next_run_at: string | null;
};
type AutoRun = {
  id: string;
  decision: string;
  reason: string;
  created_at: string;
  task_id: string | null;
};
type Doc = { id: string; title: string };
type Control = { stopped: boolean; max_runs_per_day: number };
type EvalRun = {
  id: string;
  bot_id: string;
  suite: string;
  signature: string;
  sample_count: number;
  pass_count: number;
  created_at: string;
  profile_version_id: string;
  skill_version_id: string | null;
};
type Sample = {
  asset_id: string | null;
  id: string;
  suite: string;
  bot_id: string;
  name: string;
  source_ref: string;
};
type Reflection = {
  id: string;
  summary: string;
  expected_actual: string;
  limits: string;
  evidence_refs: string[];
  task_id: string | null;
};
type Detail = EvalRun & {
  results: {
    case_id: string;
    name: string;
    source_ref: string;
    passed: boolean;
    expected: object;
    actual: object;
    duration_ms: number;
  }[];
};
type Version = {
  asset_id: string;
  version_id: string;
  title: string;
  version_number: number;
  kind: string;
};

const triggerTitles: Record<string, string> = {
  manual: "手动",
  schedule: "定时",
  event: "事件",
};
const suiteTitles: Record<string, string> = {
  sdk_qa: "SDK 客服问答",
  document_excerpt: "文档摘录",
  skill_regression: "Skill 回归",
};
const automationTargets = [
  {
    id: "document_excerpt",
    project: "documents",
    slug: "personal-assistant",
    title: "文档摘录",
  },
  {
    id: "report_snapshot",
    project: "dolphin",
    slug: "dolphin-reporter",
    title: "统计快照",
  },
];
const when = (date: string) =>
  new Date(date).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });

async function request<T>(
  path: string,
  body?: unknown,
  key?: string,
): Promise<T> {
  const response = await fetch(
    "/api/v1/" + path,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "Idempotency-Key": key ?? crypto.randomUUID(),
          },
          body: JSON.stringify(body),
        },
  );
  const value = await response.json();
  if (!response.ok) {
    const detail = Array.isArray(value.detail)
      ? value.detail.map((part: { msg?: string }) => part.msg).join("；")
      : value.detail;
    throw new Error(detail || "读取失败，请重试");
  }
  return value;
}

function useLoad<T>(path: string, tick: number) {
  const source = useData<T>(path, 0, tick);
  return { path, data: source.data, error: source.error?.message };
}

function LoadState({
  error,
  refresh,
}: {
  error?: string;
  refresh: () => void;
}) {
  return (
    <State
      kind={error ? "error" : "loading"}
      body={error}
      retry={error ? refresh : undefined}
    />
  );
}

function useMutation(refresh: () => void) {
  const [notice, setNotice] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const receipt = useRef({ signature: "", key: "" });
  const pending = useRef(false);
  async function send(
    path: string,
    body: unknown,
    message: string,
    done?: () => void,
  ) {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError("");
    setNotice("");
    const signature = JSON.stringify([path, body]);
    if (receipt.current.signature !== signature)
      receipt.current = { signature, key: crypto.randomUUID() };
    try {
      await request(path, body, receipt.current.key);
      receipt.current = { signature: "", key: "" };
      setNotice(message);
      refresh();
      done?.();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }
  return {
    busy,
    send,
    setError,
    feedback: (
      <>
        {error && (
          <p className="notice" role="alert">
            {error}
          </p>
        )}
        {notice && (
          <p className="notice" role="status">
            {notice}
          </p>
        )}
      </>
    ),
  };
}

function Fieldset({ children, busy }: { children: ReactNode; busy: boolean }) {
  return (
    <fieldset
      disabled={busy}
      className="module-form"
      style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}
    >
      {children}
    </fieldset>
  );
}

function RuleHistory({
  rule,
  tick,
  refresh,
}: {
  rule: Rule;
  tick: number;
  refresh: () => void;
}) {
  const { data, error } = useLoad<AutoRun[]>(
    "automations/" + rule.id + "/runs",
    tick,
  );
  return (
    <div className="finding-result">
      <Section title="运行记录" />
      {data ? (
        data.length ? (
          data.map((run) => (
            <div className="list-row" key={run.id}>
              <div className="grow">
                <strong>
                  {run.decision === "skipped" ? "已跳过" : "已派发"}
                </strong>
                <small>
                  {run.reason} · {when(run.created_at)}
                </small>
              </div>
              {run.task_id && (
                <a className="more" href={href("tasks/" + run.task_id)}>
                  查看任务
                  <ChevronRight size={15} />
                </a>
              )}
            </div>
          ))
        ) : (
          <State kind="empty" title="尚无运行记录" />
        )
      ) : (
        <LoadState error={error} refresh={refresh} />
      )}
    </div>
  );
}

type Budget = {
  project_id: string;
  bot_id: string | null;
  max_runs_per_day: number;
};
function BudgetEditor({
  control,
  tick,
  refresh,
}: {
  control: Control;
  tick: number;
  refresh: () => void;
}) {
  const [preferredProject, setProject] = useState("documents"),
    [scope, setScope] = useState("project");
  const bots = useLoad<Bot[]>("bots", tick);
  const choices = automationTargets.filter((target) =>
    bots.data?.some((bot) => bot.slug === target.slug),
  );
  const project =
    scope === "bot"
      ? (choices.find((target) => target.project === preferredProject)
          ?.project ??
        choices[0]?.project ??
        "")
      : preferredProject;
  const limits = useLoad<Budget[]>(
    "automation/budgets?project_id=" + project,
    tick,
  );
  const role =
    project === "documents" ? "personal-assistant" : "dolphin-reporter";
  const bot = bots.data?.find((b) => b.slug === role);
  const mutation = useMutation(refresh);
  const current =
    scope === "owner"
      ? control.max_runs_per_day
      : limits.data?.find(
          (r) => r.bot_id === (scope === "bot" ? bot?.id : null),
        )?.max_runs_per_day;
  function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (scope === "bot" && !bot) return;
    const n = Number(new FormData(e.currentTarget).get("runs"));
    if (scope === "owner")
      mutation.send(
        "automation/control",
        { max_runs_per_day: n },
        "所有者预算已更新",
      );
    else
      mutation.send(
        "automation/budgets",
        {
          project_id: project,
          bot_id: scope === "bot" ? bot?.id : null,
          max_runs_per_day: n,
        },
        "预算已更新",
      );
  }
  return (
    <details className="finding-result">
      <summary>每日预算与范围</summary>
      <form onSubmit={save}>
        <Fieldset busy={mutation.busy}>
          <label>
            预算层级
            <select value={scope} onChange={(e) => setScope(e.target.value)}>
              <option value="project">项目</option>
              <option value="bot">成员</option>
              <option value="owner">所有者</option>
            </select>
          </label>
          {scope !== "owner" && (
            <label>
              {scope === "bot" ? "成员" : "预算项目"}
              <select
                value={project}
                onChange={(e) => setProject(e.target.value)}
              >
                {scope === "bot" ? (
                  choices.map((target) => (
                    <option key={target.project} value={target.project}>
                      {
                        bots.data?.find((bot) => bot.slug === target.slug)
                          ?.display_name
                      }
                    </option>
                  ))
                ) : (
                  <>
                    <option value="documents">个人文档</option>
                    <option value="dolphin">Dolphin</option>
                  </>
                )}
              </select>
            </label>
          )}
          <label>
            每日最多派发次数
            <input
              key={project + scope + String(current)}
              name="runs"
              type="number"
              min="1"
              max="1000"
              required
              defaultValue={current ?? control.max_runs_per_day}
            />
          </label>
          <small>
            {scope === "bot"
              ? "成员预算覆盖其全部自动化项目。"
              : "每日额度按 UTC 日期计算。"}
            {current === undefined ? "当前沿用所有者上限。" : ""}
          </small>
          <button
            className="button"
            disabled={!limits.data || (scope === "bot" && !bot)}
          >
            保存每日预算
          </button>
          {mutation.feedback}
        </Fieldset>
      </form>
    </details>
  );
}

function Automations() {
  const [tick, bump] = useState(0),
    refresh = () => bump((n) => n + 1);
  const rules = useLoad<Rule[]>("automations", tick),
    control = useLoad<Control>("automation/control", tick),
    docs = useLoad<Doc[]>("automation/documents", tick),
    bots = useLoad<Bot[]>("bots", tick);
  const [tab, setTab] = useState("rules"),
    [selected, setSelected] = useState(""),
    [trigger, setTrigger] = useState("manual"),
    [preferredTarget, setTarget] = useState("document_excerpt");
  const choices = automationTargets.filter((target) =>
    bots.data?.some((bot) => bot.slug === target.slug),
  );
  const target =
    choices.find((target) => target.id === preferredTarget)?.id ??
    choices[0]?.id ??
    "";
  const mutation = useMutation(refresh);
  function saveDoc(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget,
      fields = new FormData(form);
    mutation.send(
      "automation/documents",
      { title: fields.get("title"), body: fields.get("body") },
      "已保存文档及其来源校验和",
      () => form.reset(),
    );
  }
  function saveRule(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!target) return;
    const f = new FormData(e.currentTarget);
    const body = {
      title: f.get("title"),
      target,
      trigger_type: trigger,
      max_runs: Number(f.get("quota")),
      ...(target === "document_excerpt" && trigger !== "event"
        ? { document_id: f.get("doc") }
        : {}),
      ...(trigger === "event"
        ? {
            event_type:
              target === "document_excerpt"
                ? "document.saved"
                : "dolphin.report.imported",
          }
        : {}),
      ...(trigger === "schedule"
        ? {
            interval_minutes: Number(f.get("minutes")),
            first_run_at: new Date(String(f.get("first"))).toISOString(),
          }
        : {}),
    };
    mutation.send("automations", body, "规则已建立，启用后可运行", () =>
      setTab("rules"),
    );
  }
  return (
    <>
      <Heading
        title="自动化"
        sub="授权项目内的只读任务、触发条件与运行记录。"
      />
      <div className="module-tabs">
        {[
          ["rules", "运行规则"],
          ["new", "创建规则"],
          ["docs", "来源文档"],
        ].map(([key, label]) => (
          <button
            type="button"
            key={key}
            className={"button " + (tab === key ? "primary" : "")}
            onClick={() => setTab(key)}
            aria-pressed={tab === key}
          >
            {label}
          </button>
        ))}
      </div>
      <div className="module-stack">
        {mutation.feedback}
        {tab === "docs" ? (
          <>
            <Panel>
              <Section title="保存文档" />
              <form onSubmit={saveDoc}>
                <Fieldset busy={mutation.busy}>
                  <label>
                    标题
                    <input name="title" required maxLength={200} />
                  </label>
                  <label>
                    正文
                    <textarea name="body" required rows={5} maxLength={12000} />
                  </label>
                  <button className="button primary">保存来源</button>
                </Fieldset>
              </form>
            </Panel>
            <Panel>
              <Section title="已保存的来源" />
              {docs.data ? (
                docs.data.length ? (
                  docs.data.map((d) => (
                    <div className="list-row" key={d.id}>
                      <FileText size={17} />
                      <strong>{d.title}</strong>
                    </div>
                  ))
                ) : (
                  <State kind="empty" title="暂无来源文档" />
                )
              ) : (
                <LoadState error={docs.error} refresh={refresh} />
              )}
            </Panel>
          </>
        ) : tab === "new" ? (
          <Panel>
            <Section title="新建只读规则" />
            <form onSubmit={saveRule}>
              <Fieldset busy={mutation.busy}>
                <label>
                  规则名称
                  <input name="title" maxLength={200} required />
                </label>
                <label>
                  目标
                  <select
                    value={target}
                    onChange={(e) => setTarget(e.target.value)}
                  >
                    {choices.map((target) => (
                      <option key={target.id} value={target.id}>
                        {
                          bots.data?.find((bot) => bot.slug === target.slug)
                            ?.display_name
                        }{" "}
                        · {target.title}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  触发方式
                  <select
                    value={trigger}
                    onChange={(e) => setTrigger(e.target.value)}
                  >
                    {Object.entries(triggerTitles).map(([k, v]) => (
                      <option value={k} key={k}>
                        {v}
                      </option>
                    ))}
                  </select>
                </label>
                {trigger === "event" ? (
                  <p>
                    {target === "document_excerpt"
                      ? "每当新文档保存时，摘录该文档前两句。"
                      : "每当新报表导入时，保存该时间窗的统计快照。"}
                  </p>
                ) : target === "document_excerpt" ? (
                  <label>
                    固定文档
                    <select name="doc" required defaultValue="">
                      <option disabled value="">
                        请选择已保存的来源文档
                      </option>
                      {docs.data?.map((d) => (
                        <option key={d.id} value={d.id}>
                          {d.title}
                        </option>
                      ))}
                    </select>
                  </label>
                ) : null}
                {trigger === "schedule" && (
                  <>
                    <label>
                      首次运行（本地时间）
                      <input name="first" required type="datetime-local" />
                    </label>
                    <label>
                      间隔分钟
                      <input
                        name="minutes"
                        type="number"
                        min="1"
                        max="43200"
                        defaultValue="60"
                        required
                      />
                    </label>
                  </>
                )}
                <label>
                  累计运行上限
                  <input
                    type="number"
                    name="quota"
                    min="1"
                    max="100"
                    defaultValue="5"
                    required
                  />
                </label>
                <button className="button primary" disabled={!target}>
                  建立规则
                </button>
              </Fieldset>
            </form>
          </Panel>
        ) : (
          <>
            <Panel>
              <Section title="调度器">
                {control.data && (
                  <button
                    className="button"
                    disabled={mutation.busy}
                    onClick={() =>
                      mutation.send(
                        "automation/control",
                        {
                          stopped: !control.data!.stopped,
                        },
                        "调度开关已更新",
                      )
                    }
                  >
                    {control.data.stopped ? "恢复调度" : "停止全部调度"}
                  </button>
                )}
              </Section>
              {control.data ? (
                <div className="article-meta">
                  <Tag tone={control.data.stopped ? "amber" : "jade"}>
                    {control.data.stopped ? "全局停止" : "可调度"}
                  </Tag>
                  每日最多 {control.data.max_runs_per_day} 次派发 · 本地只读
                </div>
              ) : (
                <LoadState error={control.error} refresh={refresh} />
              )}
              {control.data && (
                <BudgetEditor
                  control={control.data}
                  tick={tick}
                  refresh={refresh}
                />
              )}
            </Panel>
            <Panel>
              <Section title="规则与预算" />
              {rules.data ? (
                rules.data.length ? (
                  rules.data.map((r) => (
                    <div key={r.id}>
                      <div className="list-row">
                        <CalendarClock size={18} />
                        <div className="grow">
                          <strong>{r.title}</strong>
                          <small>
                            {triggerTitles[r.trigger_type]} · {r.project_id} ·
                            上限 {r.max_runs} 次 · 并发 {r.max_concurrency}
                          </small>
                        </div>
                        <Tag tone={r.enabled ? "jade" : ""}>
                          {r.enabled ? "已启用" : "已停用"}
                        </Tag>
                      </div>
                      <div className="module-actions">
                        <button
                          className="button"
                          disabled={mutation.busy}
                          onClick={() =>
                            mutation.send(
                              "automations/" + r.id + "/enabled",
                              { enabled: !r.enabled },
                              r.enabled ? "规则已停用" : "规则已启用",
                            )
                          }
                        >
                          {r.enabled ? "停用" : "启用"}
                        </button>
                        {r.trigger_type === "manual" && (
                          <button
                            className="button"
                            disabled={
                              !r.enabled ||
                              control.data?.stopped ||
                              mutation.busy
                            }
                            onClick={() =>
                              mutation.send(
                                "automations/" + r.id + "/run",
                                {},
                                "触发结果已保存",
                                () => setSelected(r.id),
                              )
                            }
                          >
                            触发一次
                          </button>
                        )}
                        <button
                          className="button"
                          aria-expanded={selected === r.id}
                          onClick={() =>
                            setSelected(selected === r.id ? "" : r.id)
                          }
                        >
                          {selected === r.id ? "收起记录" : "运行记录"}
                        </button>
                      </div>
                      {r.next_run_at && <p>下一窗口 {when(r.next_run_at)}</p>}
                      {selected === r.id && (
                        <RuleHistory rule={r} tick={tick} refresh={refresh} />
                      )}
                    </div>
                  ))
                ) : (
                  <State
                    kind="empty"
                    title="暂无自动化规则"
                    body="创建规则后，可在这里启用调度并查看每次触发结果。"
                  />
                )
              ) : (
                <LoadState error={rules.error} refresh={refresh} />
              )}
            </Panel>
          </>
        )}
      </div>
    </>
  );
}

function EvalDetails({
  id,
  tick,
  refresh,
}: {
  id: string;
  tick: number;
  refresh: () => void;
}) {
  const { data, error } = useLoad<Detail>("evaluation/runs/" + id, tick);
  return (
    <div className="finding-result">
      {data ? (
        <>
          <p>
            固定 Profile 版本 <code>{data.profile_version_id}</code>
          </p>
          {data.results.map((item) => (
            <details key={item.case_id}>
              <summary>
                {item.passed ? "通过" : "失败"} · {item.name}
              </summary>
              <dl>
                <dt>外部预期</dt>
                <dd>
                  <code>{JSON.stringify(item.expected)}</code>
                </dd>
                <dt>实际输出</dt>
                <dd>
                  <code>{JSON.stringify(item.actual)}</code>
                </dd>
                <dt>标注来源</dt>
                <dd>
                  {item.source_ref} · {item.duration_ms} ms
                </dd>
              </dl>
            </details>
          ))}
        </>
      ) : (
        <LoadState error={error} refresh={refresh} />
      )}
    </div>
  );
}

function Growth() {
  const [tick, bump] = useState(0),
    refresh = () => bump((n) => n + 1);
  const [project, setProject] = useState("dolphin"),
    [suite, setSuite] = useState("sdk_qa"),
    [tab, setTab] = useState("results"),
    [expanded, setExpanded] = useState("");
  const [qaExpected, setQaExpected] = useState("unknown"),
    [skillId, setSkillId] = useState(""),
    [chosenBot, setChosenBot] = useState("");
  const q = "?project_id=" + project,
    allRuns = useLoad<EvalRun[]>("evaluation/runs" + q, tick),
    cases = useLoad<Sample[]>("evaluation/cases" + q, tick);
  const refs = useLoad<Reflection[]>("growth/reflections" + q, tick),
    bots = useLoad<Bot[]>("bots", tick),
    versions = useLoad<Version[]>(
      suite === "skill_regression" ? "assets/versions" + q : "",
      tick,
    );
  const mutation = useMutation(refresh);
  const slug = suite === "sdk_qa" ? "sdk-qa" : "personal-assistant";
  const botId =
    suite === "skill_regression"
      ? (bots.data?.find((b) => b.id === chosenBot) ?? bots.data?.[0])?.id
      : bots.data?.find((b) => b.slug === slug)?.id;
  const runs = allRuns.data?.filter(
    (r) =>
      r.suite === suite &&
      r.bot_id === botId &&
      (suite !== "skill_regression" || r.skill_version_id === skillId),
  );
  const selectedAsset = versions.data?.find(
    (v) => v.version_id === skillId,
  )?.asset_id;
  const samples = cases.data?.filter(
    (s) =>
      s.suite === suite &&
      s.bot_id === botId &&
      (suite !== "skill_regression" || s.asset_id === selectedAsset),
  );
  const recent = runs?.[0],
    older = runs
      ?.slice(1)
      .find((r) => recent && r.signature === recent.signature);
  function setScope(next: string) {
    setProject(next);
    setSuite(next === "documents" ? "document_excerpt" : "sdk_qa");
    setExpanded("");
    setSkillId("");
    setChosenBot("");
  }
  function addCase(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget,
      values = new FormData(form);
    let input, expected;
    try {
      if (suite === "document_excerpt") {
        input = { text: values.get("input") };
        expected = { excerpt: values.get("expected") };
      } else if (suite === "sdk_qa") {
        input = { question: values.get("input") };
        expected =
          qaExpected === "confirmed"
            ? {
                status: "confirmed",
                answer: values.get("expected"),
                source_ref: values.get("citation"),
              }
            : { status: "unknown" };
      } else {
        input = JSON.parse(String(values.get("input")));
        expected = { output: JSON.parse(String(values.get("expected"))) };
      }
    } catch {
      mutation.setError("请校对输入和预期输出的 JSON 格式。");
      return;
    }
    mutation.send(
      "evaluation/cases",
      {
        name: values.get("name"),
        project_id: project,
        bot_id: botId,
        suite,
        ...(suite === "skill_regression" ? { asset_id: selectedAsset } : {}),
        input,
        expected,
        source_ref: values.get("source"),
      },
      "独立标注样本已保存",
      () => form.reset(),
    );
  }
  return (
    <>
      <Heading
        title="成长评估"
        sub="用独立标注的样本核对实际结果，保留每次运行的失败案例与版本。"
      />
      <div className="module-filters">
        <label>
          项目
          <select value={project} onChange={(e) => setScope(e.target.value)}>
            <option value="dolphin">Dolphin</option>
            <option value="sdk-sandbox">SDK 沙盒</option>
            <option value="documents">个人文档</option>
          </select>
        </label>
        <label>
          套件
          <select
            value={suite}
            onChange={(e) => {
              setSuite(e.target.value);
              setExpanded("");
            }}
          >
            {Object.entries(suiteTitles)
              .filter(
                ([k]) =>
                  k === "skill_regression" ||
                  (project === "documents"
                    ? k === "document_excerpt"
                    : k === "sdk_qa"),
              )
              .map(([k, v]) => (
                <option value={k} key={k}>
                  {v}
                </option>
              ))}
          </select>
        </label>
        {suite === "skill_regression" && (
          <>
            <label>
              成员
              <select
                value={botId ?? ""}
                onChange={(e) => setChosenBot(e.target.value)}
              >
                {bots.data?.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.display_name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              固定版本
              <select
                value={skillId}
                onChange={(e) => setSkillId(e.target.value)}
              >
                <option value="">选择版本</option>
                {versions.data
                  ?.filter((v) => v.kind === "skill")
                  .map((v) => (
                    <option value={v.version_id} key={v.version_id}>
                      {v.title} v{v.version_number}
                    </option>
                  ))}
              </select>
            </label>
          </>
        )}
      </div>
      <div className="module-tabs">
        {[
          ["results", "评估记录"],
          ["samples", "独立样本"],
          ["reflection", "反思候选"],
        ].map(([id, label]) => (
          <button
            className={"button " + (tab === id ? "primary" : "")}
            key={id}
            aria-pressed={tab === id}
            onClick={() => setTab(id)}
          >
            {label}
          </button>
        ))}
      </div>
      <div className="module-stack">
        {mutation.feedback}
        {tab === "results" ? (
          <>
            <Panel>
              <Section title="最近一次评估">
                <button
                  className="button"
                  disabled={
                    mutation.busy ||
                    !samples?.length ||
                    !botId ||
                    (suite === "skill_regression" && !skillId)
                  }
                  onClick={() =>
                    mutation.send(
                      "evaluation/runs",
                      {
                        suite,
                        project_id: project,
                        bot_id: botId,
                        ...(suite === "skill_regression"
                          ? { skill_version_id: skillId }
                          : {}),
                      },
                      "评估结果和反思候选已保存",
                    )
                  }
                >
                  运行套件
                </button>
              </Section>
              {allRuns.data ? (
                recent ? (
                  <>
                    <div className="report-numbers">
                      <span>
                        <strong>
                          {recent.pass_count}/{recent.sample_count}
                        </strong>
                        通过样本
                      </span>
                      <span>
                        <strong>
                          {recent.sample_count - recent.pass_count}
                        </strong>
                        失败样本
                      </span>
                    </div>
                    <p>
                      {older && recent.sample_count >= 5
                        ? "相同样本集上次通过 " +
                          older.pass_count +
                          "/" +
                          older.sample_count +
                          "，本次通过 " +
                          recent.pass_count +
                          "/" +
                          recent.sample_count +
                          "。"
                        : "趋势数据不足。比较需同一套件有两次相同样本集的运行，并至少覆盖 5 个独立样本。"}
                    </p>
                  </>
                ) : (
                  <State
                    kind="empty"
                    title="暂无评估结果"
                    body={
                      samples?.length
                        ? "运行套件即可生成逐样本结果。"
                        : "先在“独立样本”中保存参考答案与标注来源。"
                    }
                  />
                )
              ) : (
                <LoadState error={allRuns.error} refresh={refresh} />
              )}
            </Panel>
            {runs && runs.length > 0 && (
              <Panel>
                <Section title="历史结果" />
                {runs.map((r) => (
                  <div key={r.id}>
                    <button
                      className="report-row"
                      aria-expanded={expanded === r.id}
                      onClick={() => setExpanded(expanded === r.id ? "" : r.id)}
                    >
                      <ClipboardCheck size={18} />
                      <span>{when(r.created_at)}</span>
                      <Tag>
                        {r.pass_count}/{r.sample_count} 通过
                      </Tag>
                      <ChevronRight size={15} />
                    </button>
                    {expanded === r.id && (
                      <EvalDetails id={r.id} tick={tick} refresh={refresh} />
                    )}
                  </div>
                ))}
              </Panel>
            )}
          </>
        ) : tab === "samples" ? (
          <>
            <Panel>
              <Section title="登记独立样本" />
              <form onSubmit={addCase}>
                <Fieldset
                  busy={
                    mutation.busy ||
                    !botId ||
                    (suite === "skill_regression" && !selectedAsset)
                  }
                >
                  <label>
                    样本名称
                    <input name="name" required maxLength={200} />
                  </label>
                  <label>
                    {suite === "sdk_qa"
                      ? "客户问题"
                      : suite === "document_excerpt"
                        ? "原文"
                        : "输入 JSON"}
                    <textarea rows={3} name="input" required />
                  </label>
                  {suite === "sdk_qa" && (
                    <label>
                      预期状态
                      <select
                        value={qaExpected}
                        onChange={(e) => setQaExpected(e.target.value)}
                      >
                        <option value="unknown">未知</option>
                        <option value="confirmed">有确认记录</option>
                      </select>
                    </label>
                  )}
                  {(suite !== "sdk_qa" || qaExpected === "confirmed") && (
                    <label>
                      {suite === "skill_regression"
                        ? "预期 JSON（拒绝输入时填 null）"
                        : "独立标注的预期答案"}
                      <textarea rows={2} required name="expected" />
                    </label>
                  )}
                  {suite === "sdk_qa" && qaExpected === "confirmed" && (
                    <label>
                      预期引用的证据
                      <input required name="citation" />
                    </label>
                  )}
                  <label>
                    标注来源
                    <input name="source" required maxLength={200} />
                  </label>
                  <button className="button primary">保存样本</button>
                </Fieldset>
              </form>
            </Panel>
            <Panel>
              <Section title="当前套件样本" />
              {samples ? (
                samples.length ? (
                  samples.map((s) => (
                    <div className="list-row" key={s.id}>
                      <div>
                        <strong>{s.name}</strong>
                        <small>{s.source_ref}</small>
                      </div>
                    </div>
                  ))
                ) : (
                  <State kind="empty" />
                )
              ) : (
                <LoadState error={cases.error} refresh={refresh} />
              )}
            </Panel>
          </>
        ) : (
          <Panel>
            <Section title="项目反思候选" />
            {refs.data ? (
              refs.data.length ? (
                refs.data.map((r) => (
                  <details className="finding-result" key={r.id}>
                    <summary>
                      {r.summary} · {r.expected_actual}
                    </summary>
                    <p>{r.limits}</p>
                    <p>
                      证据 <code>{r.evidence_refs.join("、")}</code>
                    </p>
                    {r.task_id && (
                      <a className="more" href={href("tasks/" + r.task_id)}>
                        查看原任务
                      </a>
                    )}
                  </details>
                ))
              ) : (
                <State kind="empty" title="暂无反思候选" />
              )
            ) : (
              <LoadState error={refs.error} refresh={refresh} />
            )}
          </Panel>
        )}
      </div>
    </>
  );
}

export default function GrowthAutomation({ page }: { page: string }) {
  return page === "growth" ? <Growth /> : <Automations />;
}
