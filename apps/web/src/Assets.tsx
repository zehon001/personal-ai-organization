import { useRef, useState, type FormEvent, type ReactNode } from "react";
import { ChevronRight, BookOpen, Files } from "lucide-react";
import { Action, Feedback, Heading, Panel, State, Tag } from "./ui";
import { useConfirmation, type Confirmation } from "./Confirmation";
import { Pending } from "./local-display";
import { api as request, HttpError, useData, type ProjectChoice } from "./core-client";
import { ProjectScopeNotice, projectScope } from "./project-scope";
import { SkillEditor, SkillImpact, SkillReceipt, type Usage as SkillUsage } from "./Skills";

type Memory = {
  id: string;
  statement: string;
  source_ref: string;
  status: string;
  memory_type: string;
  confidence: number;
  valid_until: string | null;
  supersedes_id: string | null;
};
type Version = {
  version_id: string;
  asset_id: string;
  version_number: number;
  project_id: string;
  author_bot_id: string;
  kind: "skill" | "experience" | "knowledge";
  title: string;
  summary: string;
  stage: string;
  body: Record<string, unknown>;
};
type Evidence = {
  id: string;
  summary: string;
  source_ref: string;
  observed_at: string;
};
type Review = {
  stage: string;
  reason: string;
  created_at: string;
  detail: { tests?: { name: string; passed: boolean }[] };
};
type Adoption = {
  id: string;
  asset_id: string;
  version_id: string;
  bot_id: string;
  ended_at: string | null;
};
type Request = {
  id: string;
  version_id: string;
  bot_id: string;
  reason: string;
  status: string;
};
type Usage = { id: string; outcome: string; output: unknown };
type History = {
  reviews: Review[];
  evidence: Evidence[];
  feedback: { outcome: string; notes: string; created_at: string }[];
  invocations?: SkillUsage[];
};
type Task = {
  id: string;
  title: string;
  project_id: string;
  assignee_bot_id: string;
};
const names: Record<string, string> = {
  candidate: "待验证",
  validated: "已验证",
  proposed_for_sharing: "待共享审批",
  approved: "已批准",
  published: "已发布",
  drafted: "草稿",
  sandbox_tested: "测试通过",
  reviewed: "已评审",
  released: "已发布",
  deprecated: "已废弃",
  withdrawn: "已撤回",
  rejected: "已拒绝",
  active: "已生效",
  superseded: "已有纠正",
  expired: "已失效",
  success: "有效",
  failed: "失败",
  partial: "部分有效",
  outdated: "已过时",
  not_applicable: "不适用",
};
const label = (s: string) => names[s] ?? s;
const list = (s: unknown): string[] => (Array.isArray(s) ? s.map(String) : []);
const lines = (s: string) =>
  s
    .split(/\r?\n/)
    .map((x) => x.trim())
    .filter(Boolean);

function api<T>(path: string, body?: unknown, method = "POST", key?: string) {
  return request<T>(path, body, key, method);
}

function useRead<T>(path: string, revision: number) {
  const source = useData<T>(path, 0, revision);
  return {
    value: source.data,
    error: source.error,
    refresh: source.refresh,
  };
}

const formText = (f: FormData, key: string) => String(f.get(key) ?? "").trim();
function Field({
  name,
  title,
  initial,
  area = false,
  required = true,
  placeholder,
}: {
  name: string;
  title: string;
  initial?: string;
  area?: boolean;
  required?: boolean;
  placeholder?: string;
}) {
  return (
    <label>
      {title}
      {area ? (
        <textarea
          style={{ width: "100%", minHeight: 70 }}
          name={name}
          defaultValue={initial}
          required={required}
          placeholder={placeholder}
        />
      ) : (
        <input
          name={name}
          defaultValue={initial}
          required={required}
          placeholder={placeholder}
        />
      )}
    </label>
  );
}
function Submit({
  children,
  onSubmit,
  label: button,
  done,
  confirmation,
  success = "提交已确认。",
}: {
  children: ReactNode;
  onSubmit: (f: FormData, key: string) => Promise<unknown>;
  label: string;
  done: () => void;
  confirmation?: Confirmation | ((values: FormData) => Confirmation | undefined);
  success?: string;
}) {
  const confirm = useConfirmation();
  const working = useRef(false);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: "success" | "error" | "warning"; message: string }>();
  const operation = useRef<{ signature: string; key: string } | undefined>(undefined);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (working.current) return;
    working.current = true;
    try {
      const form = new FormData(e.currentTarget);
      const question = typeof confirmation === "function" ? confirmation(form) : confirmation;
      if (question && !(await confirm(question))) return;
      const signature = JSON.stringify([...form]);
      if (operation.current?.signature !== signature)
        operation.current = { signature, key: crypto.randomUUID() };
      setBusy(true);
      setFeedback(undefined);
      await onSubmit(form, operation.current.key);
      operation.current = undefined;
      setFeedback({ kind: "success", message: success });
      done();
    } catch (err) {
      const uncertain = err instanceof TypeError || (err instanceof HttpError && err.status >= 500);
      const detail = err instanceof Error ? err.message : String(err);
      setFeedback({
        kind: uncertain ? "warning" : "error",
        message: uncertain ? "结果待核验。重试原操作会沿用同一提交身份。" + detail : detail,
      });
    } finally {
      working.current = false;
      setBusy(false);
    }
  }
  return (
    <form className="module-form" onSubmit={submit}>
      {children}
      <button className="button primary" disabled={busy}>
        {busy ? "正在提交…" : button}
      </button>
      {feedback && <Feedback kind={feedback.kind}>{feedback.message}</Feedback>}
    </form>
  );
}
function Memories({
  project,
  bot,
  revision,
  reload,
}: {
  project: string;
  bot: string;
  revision: number;
  reload: () => void;
}) {
  const result = useRead<Memory[]>(
    "bots/" + bot + "/memories?project_id=" + project,
    revision,
  );
  const [filter, setFilter] = useState(""),
    [lookup, setLookup] = useState<Memory[] | null>(null),
    [correct, setCorrect] = useState("");
  const [query, setQuery] = useState("");
  function refresh() {
    setLookup(null);
    reload();
  }
  const payload = (f: FormData) => ({
    bot_id: bot,
    project_id: project,
    statement: formText(f, "statement"),
    source_ref: formText(f, "source"),
  });
  return (
    <div className="module-stack">
      <Panel>
        <details>
          <summary>记录记忆候选</summary>
          <Submit
            label="保存候选"
            done={refresh}
            onSubmit={(f, key) => api("memory/candidates", payload(f), "POST", key)}
          >
            <Field name="statement" title="需要记住的内容" area />
            <Field
              name="source"
              title="来源"
              placeholder="会话、任务或其他可核对来源"
            />
          </Submit>
        </details>
      </Panel>
      <Panel>
        <div className="section-head">
          <h2>成员私有记忆</h2>
          <select
            aria-label="记忆状态"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          >
            <option value="">全部状态</option>
            {["candidate", "active", "superseded", "expired", "rejected"].map(
              (s) => (
                <option key={s} value={s}>
                  {label(s)}
                </option>
              ),
            )}
          </select>
        </div>
        <details>
          <summary>检索生效记忆</summary>
          <Submit
            label="检索"
            done={() => {}}
            success="检索完成。"
            onSubmit={async (form) =>
              setLookup(
                await api<Memory[]>("memory/retrieve", {
                  project_id: project,
                  bot_id: bot,
                  query: formText(form, "query"),
                }),
              )
            }
          >
            <label>
              包含的文字
              <input name="query" value={query} onChange={(e) => setQuery(e.target.value)} />
            </label>
          </Submit>
          {lookup &&
            (lookup.length ? (
              <ul>
                {lookup.map((m) => (
                  <li key={m.id}>{m.statement}</li>
                ))}
              </ul>
            ) : (
              <p>未命中授权范围内的生效记忆。</p>
            ))}
        </details>
        {!result.value ? (
          <Pending error={result.error} retry={result.refresh} />
        ) : !result.value.filter((m) => !filter || m.status === filter)
            .length ? (
          <State kind="empty" title="此范围暂无记忆" />
        ) : (
          result.value
            .filter((m) => !filter || m.status === filter)
            .map((m) => (
              <article key={m.id + m.status}>
                <div className="section-head">
                  <h3>{m.statement}</h3>
                  <Tag>{label(m.status)}</Tag>
                </div>
                <p>
                  {m.source_ref} · 可信度 {m.confidence} ·{" "}
                  {m.valid_until ?? "长期有效"}
                </p>
                {m.supersedes_id && <small>纠正记录 {m.supersedes_id}</small>}
                {(m.status === "candidate" || m.status === "active") && (
                  <details>
                    <summary>处理记忆</summary>
                    <Submit
                      label="保存决定"
                      done={refresh}
                      onSubmit={(f, key) =>
                        api("memories/" + m.id + "/" + formText(f, "action"), {
                          reason: formText(f, "reason"),
                        }, "POST", key)
                      }
                    >
                      <label>
                        操作
                        <select name="action">
                          {m.status === "candidate" ? (
                            <>
                              <option value="promote">确认生效</option>
                              <option value="reject">拒绝候选</option>
                            </>
                          ) : (
                            <option value="expire">标记失效</option>
                          )}
                        </select>
                      </label>
                      <Field name="reason" title="理由" />
                    </Submit>
                    {m.status === "active" && (
                      <button
                        className="button"
                        onClick={() => setCorrect(correct === m.id ? "" : m.id)}
                      >
                        纠正内容
                      </button>
                    )}
                    {correct === m.id && (
                      <Submit
                        label="提交更正候选"
                        done={() => {
                          setCorrect("");
                          refresh();
                        }}
                        onSubmit={(f, key) =>
                          api("memories/" + m.id + "/correct", payload(f), "POST", key)
                        }
                      >
                        <Field
                          name="statement"
                          title="更正内容"
                          initial={m.statement}
                        />
                        <Field name="source" title="更正依据" />
                      </Submit>
                    )}
                  </details>
                )}
              </article>
            ))
        )}
      </Panel>
    </div>
  );
}
function shareSkillSample() {
  const schema = (field: string) => ({
    type: "object",
    properties: { [field]: { type: "integer" } },
    required: [field],
    additionalProperties: false,
  });
  return {
    kind: "skill",
    applicability: ["输入含整数 n"],
    limitations: ["仅支持本地只读字段投影"],
    preconditions: [],
    steps: ["将 n 映射为 value"],
    stop_conditions: ["字段类型不符"],
    error_handling: "返回字段错误",
    risk: "R0",
    tools: ["builtin.select_fields"],
    dependencies: "builtin.select_fields@1",
    projection: { value: "n" },
    input_schema: schema("n"),
    output_schema: schema("value"),
    tests: [
      { name: "正向", input: { n: 2 }, expected: { value: 2 } },
      { name: "类型边界", input: { n: "x" }, expected: null },
    ],
  };
}
function VersionEditor({
  project,
  bot,
  version,
  reload,
}: {
  project: string;
  bot: string;
  version?: Version;
  reload: () => void;
}) {
  const [kind, setKind] = useState(version?.kind ?? "experience");
  const b = version?.body;
  async function save(f: FormData, key: string) {
    const body =
      kind === "knowledge"
          ? {
              kind,
              knowledge_type: f.get("knowledge_type"),
              content: formText(f, "content"),
              source_refs: lines(formText(f, "sources")),
              applicability: lines(formText(f, "scope")),
              limitations: lines(formText(f, "limits")),
            }
          : {
              kind,
              problem_context: formText(f, "context"),
              observations: lines(formText(f, "observations")),
              root_cause: {
                statement: formText(f, "cause"),
                certainty: formText(f, "certainty"),
              },
              recommended_steps: lines(formText(f, "steps")),
              applicability: lines(formText(f, "scope")),
              limitations: lines(formText(f, "limits")),
              risks: lines(formText(f, "risks")),
              source_refs: lines(formText(f, "sources")),
              related_skill_version_ids: b?.related_skill_version_ids ?? [],
            };
    if (body.kind !== kind) throw new Error("清单类型与所选资产不一致");
    await api("assets/versions", {
      project_id: project,
      author_bot_id: version?.author_bot_id ?? bot,
      title: formText(f, "title"),
      summary: formText(f, "summary"),
      body,
      asset_id: version?.asset_id ?? null,
      expected_version: version?.version_number ?? 0,
    }, "POST", key);
  }
  return (
    <details>
      <summary>{version ? "修订并创建新版本" : "创建知识记录"}</summary>
      <Submit label="保存草稿版本" onSubmit={save} done={reload}>
        {!version && (
          <label>
            类型
            <select
              name="kind"
              value={kind}
              onChange={(e) => setKind(e.target.value as typeof kind)}
            >
              <option value="experience">经验卡片</option>
              <option value="knowledge">知识记录</option>
              <option value="skill">Skill</option>
            </select>
          </label>
        )}
        <Field
          title="标题（至少八个字符）"
          name="title"
          initial={version?.title}
        />
        <Field
          title="一句话结论或用途"
          name="summary"
          initial={version?.summary}
        />
        {kind === "knowledge" ? (
          <>
            <label>
              知识类型
              <select
                name="knowledge_type"
                defaultValue={String(b?.knowledge_type ?? "fact")}
              >
                <option value="fact">事实</option>
                <option value="reference">参考</option>
                <option value="decision">决策</option>
                <option value="guide">指南</option>
              </select>
            </label>
            <Field
              name="content"
              title="正文"
              area
              initial={String(b?.content ?? "")}
            />
            <Field
              name="sources"
              title="来源（每行一条）"
              area
              initial={list(b?.source_refs).join("\n")}
            />
            <Field
              name="scope"
              title="适用条件"
              initial={list(b?.applicability).join("\n")}
            />
            <Field
              name="limits"
              title="不适用条件"
              required={false}
              initial={list(b?.limitations).join("\n")}
            />
          </>
        ) : (
          <>
            <Field
              name="context"
              title="问题背景"
              initial={String(b?.problem_context ?? "")}
            />
            <Field
              name="observations"
              title="观察记录（每行一条）"
              area
              initial={list(b?.observations).join("\n")}
            />
            <Field
              name="cause"
              title="根因说明"
              initial={String(
                (b?.root_cause as { statement?: string })?.statement ?? "",
              )}
            />
            <label>
              确定性
              <select
                name="certainty"
                defaultValue={String(
                  (b?.root_cause as { certainty?: string })?.certainty ??
                    "unknown",
                )}
              >
                <option value="unknown">未知</option>
                <option value="hypothesis">假设</option>
                <option value="probable">较可能</option>
                <option value="confirmed">已确认</option>
              </select>
            </label>
            {(
              [
                ["steps", "推荐步骤", "recommended_steps"],
                ["scope", "适用条件", "applicability"],
                ["limits", "不适用条件", "limitations"],
                ["risks", "风险", "risks"],
                ["sources", "来源", "source_refs"],
              ] as const
            ).map(([name, title, k]) => (
              <Field
                key={name}
                name={name}
                title={title + "（每行一条）"}
                required={name !== "limits" && name !== "risks"}
                area
                initial={list(b?.[k]).join("\n")}
              />
            ))}
          </>
        )}
      </Submit>
    </details>
  );
}
function EvidenceForm({
  project,
  reload,
}: {
  project: string;
  reload: () => void;
}) {
  return (
    <details>
      <summary>确认一条验证证据</summary>
      <Submit
        label="确认来源并登记"
        done={reload}
        onSubmit={(f, key) =>
          api("assets/evidence", {
            project_id: project,
            kind: formText(f, "kind"),
            source_ref: formText(f, "source"),
            summary: formText(f, "summary"),
            observed_at: new Date(formText(f, "observed")).toISOString(),
            valid_until: f.get("end")
              ? new Date(formText(f, "end")).toISOString()
              : null,
          }, "POST", key)
        }
      >
        <label>
          证据类型
          <select name="kind">
            <option value="case">已核对案例</option>
            <option value="authoritative_source">权威来源</option>
          </select>
        </label>
        <Field name="source" title="可追溯来源" />
        <Field name="summary" title="观察结论" />
        <label>
          观察时间
          <input required type="datetime-local" name="observed" />
        </label>
        <label>
          有效截止（可选）
          <input type="datetime-local" name="end" />
        </label>
      </Submit>
    </details>
  );
}
const nextSteps: Record<string, [string, string][]> = {
  candidate: [
    ["validate", "验证证据"],
    ["reject", "拒绝候选"],
  ],
  validated: [["propose", "申请共享"]],
  proposed_for_sharing: [
    ["approve", "批准本项目共享"],
    ["reject", "拒绝共享"],
  ],
  approved: [["publish", "发布到本项目"]],
  drafted: [
    ["test", "执行契约与边界测试"],
    ["withdraw", "撤回草稿"],
    ["reject", "拒绝草稿"],
  ],
  sandbox_tested: [["review", "确认评审"], ["withdraw", "撤回待评审版本"]],
  reviewed: [["release", "发布固定版本"], ["withdraw", "撤回待发布版本"]],
  released: [["deprecate", "停用版本"]],
  published: [["deprecate", "废弃版本"]],
};
function VersionDetail({
  v,
  previous,
  bot,
  botName,
  revision,
  reload,
  selectVersion,
  latest,
}: {
  v: Version;
  previous?: Version;
  bot: string;
  botName: string;
  revision: number;
  reload: () => void;
  selectVersion: (id: string) => void;
  latest: boolean;
}) {
  const h = useRead<History>(
      "assets/versions/" + v.version_id + "/history",
      revision,
    ),
    ev = useRead<Evidence[]>(
      "assets/evidence?project_id=" + v.project_id,
      revision,
    );
  const ads = useRead<Adoption[]>(
      "assets/adoptions?project_id=" + v.project_id,
      revision,
    ),
    requests = useRead<Request[]>(
      "assets/adoption-requests?project_id=" + v.project_id,
      revision,
    ),
    tasks = useRead<Task[]>("tasks", revision);
  const current = ads.value?.find(
      (a) => a.bot_id === bot && a.asset_id === v.asset_id && !a.ended_at,
    ),
    isPinned = current?.version_id === v.version_id;
  const [use, setUse] = useState<Usage | null>(null);
  const latestReview = h.value?.reviews.at(-1);
  const published = ["released", "published"].includes(v.stage);
  const pending = requests.value?.filter((item) => item.version_id === v.version_id && item.bot_id === bot && item.status === "pending") ?? [];
  const usableTasks =
    tasks.value?.filter(
      (t) => t.assignee_bot_id === bot && t.project_id === v.project_id,
    ) ?? [];
  return (
    <div className="module-stack">
      <Panel className="article">
        <div className="article-meta">
          <Tag tone="jade">{label(v.stage)}</Tag>
          <span>
            v{v.version_number} · {v.project_id}
          </span>
        </div>
        <h2>{v.title}</h2>
        <p className="conclusion">{v.summary}</p>
        {v.kind === "skill" && v.body.source != null && <p>来源为经预检确认的 SKILL.md</p>}
        <div className="scope">
          <strong>适用范围</strong> {list(v.body.applicability).join("；")}
        </div>
        {v.kind === "knowledge" ? (
          <>
            <h2>正文</h2>
            <p>{String(v.body.content)}</p>
          </>
        ) : (
          <>
            <h2>{v.kind === "experience" ? "推荐步骤" : "执行步骤"}</h2>
            <ol className="steps">
              {list(v.body.recommended_steps ?? v.body.steps).map((s, i) => (
                <li key={i}>
                  <span>{i + 1}</span>
                  {s}
                </li>
              ))}
            </ol>
          </>
        )}
        <details>
          <summary>限制与来源</summary>
          <p>{list(v.body.limitations).join("；") || "尚无额外限制"}</p>
          <p>
            {list(v.body.source_refs).join("、") ||
              String(v.body.dependencies ?? "")}
          </p>
          {v.kind === "experience" && (
            <>
              <p>{String(v.body.problem_context)}</p>
              <p>{list(v.body.observations).join("；")}</p>
              <p>
                根因（
                {String((v.body.root_cause as { certainty: string }).certainty)}
                ）·{" "}
                {String((v.body.root_cause as { statement: string }).statement)}
              </p>
              <p>风险 · {list(v.body.risks).join("；") || "未登记"}</p>
            </>
          )}
        </details>
        <details>
          <summary>证据、验证记录与反馈</summary>
          {!h.value ? (
            <Pending error={h.error} retry={h.refresh} />
          ) : (
            <>
              <ul>
                {h.value.reviews.map((r, i) => (
                  <li key={i}>
                    {label(r.stage)} · {r.reason} ·{" "}
                    {new Date(r.created_at).toLocaleDateString("zh-CN")}
                    {r.detail.tests && (
                      <ul>
                        {r.detail.tests.map((t, j) => (
                          <li key={j}>
                            {t.name} · {t.passed ? "通过" : "失败"}
                          </li>
                        ))}
                      </ul>
                    )}
                  </li>
                ))}
              </ul>
              {h.value.evidence.map((e) => (
                <p key={e.id}>
                  {e.summary} · {e.source_ref}
                </p>
              ))}
              <h4>使用反馈</h4>
              {h.value.feedback.length ? (
                h.value.feedback.map((f, i) => (
                  <p key={i}>
                    {label(f.outcome)} · {f.notes}
                  </p>
                ))
              ) : (
                <p>尚无使用反馈</p>
              )}
            </>
          )}
        </details>
        {previous && (
          <details>
            <summary>与 v{previous.version_number} 对比</summary>
            {Object.entries({
              标题: [previous.title, v.title],
              结论: [previous.summary, v.summary],
              ...Object.fromEntries(
                [
                  ...new Set([
                    ...Object.keys(previous.body),
                    ...Object.keys(v.body),
                  ]),
                ].map((k) => [k, [previous.body[k], v.body[k]]]),
              ),
            })
              .filter(
                ([, values]) =>
                  JSON.stringify(values[0]) !== JSON.stringify(values[1]),
              )
              .map(([key, values]) => (
                <div key={key}>
                  <h4>{key}</h4>
                  <p>
                    旧版 ·{" "}
                    {typeof values[0] === "string"
                      ? values[0]
                      : JSON.stringify(values[0])}
                  </p>
                  <p>
                    当前 ·{" "}
                    {typeof values[1] === "string"
                      ? values[1]
                      : JSON.stringify(values[1])}
                  </p>
                </div>
              ))}
            {previous.title === v.title &&
              previous.summary === v.summary &&
              JSON.stringify(previous.body) === JSON.stringify(v.body) && (
                <p>两个版本的内容相同。</p>
              )}
          </details>
        )}
        {v.kind === "skill" ? latest && !!bot && <details>
          <summary>修订并创建新版本</summary>
          <SkillEditor project={v.project_id} bot={v.author_bot_id} version={v} saved={(id) => { reload(); selectVersion(id); }} />
        </details> : <VersionEditor
          version={v}
          project={v.project_id}
          bot={bot}
          reload={reload}
        />}
      </Panel>
      {v.kind === "skill" && <Panel>
        <h2>使用记录</h2>
        {h.error ? <Pending error={h.error} retry={h.refresh} /> : !h.value ? <State kind="loading" /> : !h.value.invocations?.length
          ? <p>已采用的 Bot 可在项目对话中使用此版本。投影结果和 Agent 执行状态会保存在这里。</p>
          : h.value.invocations.map(({ id }) => <SkillReceipt key={id} id={id} source="registry" />)}
      </Panel>}
      {nextSteps[v.stage] && (
        <Panel>
          <h2>版本审核</h2>
          {v.kind === "skill" && published && <SkillImpact version={v.version_id} />}
          {v.kind === "skill" && latestReview?.detail.tests?.length && (
            <ul aria-label="最近测试结果">{latestReview.detail.tests.map(({ name, passed }, index) =>
              <li key={index}>{name} · {passed ? "通过" : "失败"}</li>)}</ul>
          )}
          <Submit
            label="提交本次操作"
            done={reload}
            confirmation={(form) => formText(form, "action") === "deprecate" ? {
              title: "停用此版本",
              detail: `${v.title} v${v.version_number} 将停止接受新的使用。已保存的历史回执仍可回查。`,
              label: "确认停用",
            } : undefined}
            onSubmit={(f, key) =>
              api("assets/versions/" + v.version_id + "/review", {
                action: formText(f, "action"),
                reason: formText(f, "reason"),
                evidence_ids: f.get("evidence") ? [f.get("evidence")] : [],
              }, "POST", key)
            }
          >
            <label>
              操作
              <select name="action">
                {nextSteps[v.stage].map(([k, name]) => (
                  <option key={k} value={k}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
            {v.stage === "candidate" && (
              <label>
                验证证据
                <select name="evidence">
                  <option value="">选择已核对的来源</option>
                  {ev.value?.map((e) => (
                    <option value={e.id} key={e.id}>
                      {e.summary}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <Field name="reason" title="决定依据" />
          </Submit>
        </Panel>
      )}
      {!!bot && (published || isPinned) && (
        <Panel>
          <h2>{botName} 的固定采用</h2>
          {isPinned ? (
            <>
              <Tag tone="jade">已采用 v{v.version_number}</Tag>
              {v.kind === "skill" && <p>可在该 Bot 的项目聊天中打开「使用 Skill」。新采用通过新会话或上下文重置生效。</p>}
              {v.kind === "skill" && <SkillImpact version={v.version_id} bot={bot} />}
              {v.kind === "skill" && <details>
                <summary>撤销采用</summary>
                <Submit label="撤销此授权" done={reload}
                  confirmation={{
                    title: "撤销 Skill 采用",
                    detail: `${botName} 之后无法在此项目使用 ${v.title} v${v.version_number}。已有消息和执行回执继续可查。`,
                    label: "确认撤销采用",
                  }}
                  onSubmit={(f, key) =>
                  api(`assets/adoptions/${current.id}/revoke`, { reason: formText(f, "reason") }, "POST", key)}>
                  <Field name="reason" title="撤销理由" />
                </Submit>
              </details>}
              {usableTasks.length && published ? (
                <Submit
                  label="在任务中使用此版本"
                  done={reload}
                  onSubmit={async (f, key) =>
                    setUse(
                      await api<Usage>(
                        "assets/adoptions/" + current.id + "/use",
                        {
                          task_id: f.get("task"),
                          input:
                            v.kind === "skill"
                              ? JSON.parse(formText(f, "input"))
                              : {},
                        }, "POST", key,
                      ),
                    )
                  }
                >
                  <label>
                    关联任务
                    <select name="task">
                      {usableTasks.map((t) => (
                        <option key={t.id} value={t.id}>
                          {t.title}
                        </option>
                      ))}
                    </select>
                  </label>
                  {v.kind === "skill" && (
                    <Field name="input" title="输入 JSON" initial="{}" />
                  )}
                </Submit>
              ) : (
                <p>此成员在本项目有任务后可登记实际使用。</p>
              )}
            </>
          ) : pending.length === 0 && (
            <Submit
              label={current ? "申请切换到此版本" : "申请固定采用"}
              done={reload}
              onSubmit={(f, key) =>
                api("assets/versions/" + v.version_id + "/adoptions", {
                  bot_id: bot,
                  expected_adoption_id: current?.id ?? null,
                  reason: formText(f, "reason"),
                }, "POST", key)
              }
            >
              {v.kind === "skill" && current && <SkillImpact version={current.version_id} bot={bot} />}
              <Field name="reason" title="用途与适用性" />
            </Submit>
          )}
          {pending.map((r) => (
              <details key={r.id} open>
                <summary>待决定的采用申请</summary>
                <p>{r.reason}</p>
                <Submit
                  label="保存采用决定"
                  done={reload}
                  onSubmit={(f, key) =>
                    api("assets/adoption-requests/" + r.id + "/decide", {
                      decision: f.get("decision"),
                      reason: formText(f, "reason"),
                    }, "POST", key)
                  }
                >
                  <label>
                    决定
                    <select name="decision">
                      <option value="approve">批准</option>
                      <option value="reject">拒绝</option>
                    </select>
                  </label>
                  <Field name="reason" title="审批理由" />
                </Submit>
              </details>
            ))}
          {use && (
            <>
              <p>
                {label(use.outcome)} · {JSON.stringify(use.output)}
              </p>
              <Submit
                label="提交使用反馈"
                done={() => {
                  setUse(null);
                  reload();
                }}
                onSubmit={(f, key) =>
                  api("assets/invocations/" + use.id + "/feedback", {
                    outcome: f.get("outcome"),
                    notes: formText(f, "notes"),
                  }, "POST", key)
                }
              >
                <label>
                  效果
                  <select name="outcome">
                    {[
                      "success",
                      "partial",
                      "failed",
                      "outdated",
                      "not_applicable",
                    ].map((s) => (
                      <option key={s} value={s}>
                        {label(s)}
                      </option>
                    ))}
                  </select>
                </label>
                <Field name="notes" title="具体反馈" />
              </Submit>
            </>
          )}
        </Panel>
      )}
    </div>
  );
}
type MemberPair = { bot_id: string; project_id: string };
type MemberChoice = MemberPair & { project_name: string; display_name: string };
type Audience = {
  id: string;
  name: string;
  kind: string;
  revision: number;
  members: MemberPair[];
};
type ArtifactChoice = {
  preview: string;
  id: string;
  name: string;
  checksum: string;
  created_at: string;
};
type ShareEntry = {
  id: string;
  status: string;
  reason: string;
  snapshot: {
    title: string;
    summary: string;
    steps: string[];
    applicability: string[];
    limitations: string[];
    skill?: unknown;
  };
  source_result: string;
  source_excerpt: string;
  target_excerpt: string;
  target_result: string;
  source_artifact_id: string;
  target_artifact_id: string;
  audience_id: string;
  target_project: string;
  decision_reason: string | null;
};
const groupKinds: Record<string, string> = {
  team: "团队",
  domain: "领域",
  organization: "组织",
};
const memberKey = (m: MemberPair) => m.project_id + "/" + m.bot_id;
function MemberChecks({
  options,
  members = [],
}: {
  options: MemberChoice[];
  members?: MemberPair[];
}) {
  return (
    <fieldset>
      <legend>项目与成员</legend>
      {options.map((m) => (
        <label
          key={memberKey(m)}
          style={{ display: "flex", alignItems: "center", gap: 7 }}
        >
          <input
            type="checkbox"
            name="member"
            value={memberKey(m)}
            defaultChecked={members.some((x) => memberKey(x) === memberKey(m))}
          />
          {m.project_name} · {m.display_name}
        </label>
      ))}
    </fieldset>
  );
}
const pairs = (form: FormData) =>
  form.getAll("member").map((choice) => {
    const [project_id, bot_id] = String(choice).split("/");
    return { project_id, bot_id };
  });
function SharedAssets({
  project,
  versions,
  revision,
  reload,
}: {
  project: string;
  versions: Version[];
  revision: number;
  reload: () => void;
}) {
  const choices = useRead<MemberChoice[]>(
      "sharing/membership-options",
      revision,
    ),
    groups = useRead<Audience[]>("sharing/audiences", revision),
    inbox = useRead<ShareEntry[]>(
      "sharing/requests?project_id=" + project,
      revision,
    ),
    proofs = useRead<ArtifactChoice[]>(
      "sharing/validation-artifacts?project_id=" + project,
      revision,
    );
  const [dest, chooseDest] = useState(""),
    [gid, chooseGroup] = useState(""),
    [vid, chooseVersion] = useState("");
  const projects = Array.from(
    new Map(choices.value?.map((m) => [m.project_id, m.project_name]) ?? []),
  );
  const target = projects.some(([id]) => id === dest && id !== project)
    ? dest
    : (projects.find(([id]) => id !== project)?.[0] ?? "");
  const targetProofs = useRead<ArtifactChoice[]>(
    target ? "sharing/validation-artifacts?project_id=" + target : "",
    revision,
  );
  const published = versions.filter(
    (v) => v.stage === "published" || v.stage === "released",
  );
  const version = published.find((v) => v.version_id === vid) ?? published[0];
  const activeGroup =
    groups.value?.find((g) => g.id === gid) ?? groups.value?.[0];
  const recipients =
    activeGroup?.members.filter((m) => m.project_id === target) ?? [];
  const proofSelect = (
    name: string,
    title: string,
    rows: ArtifactChoice[] | undefined,
  ) => (
    <label>
      {title}
      <select name={name} required>
        <option value="">选取已完成任务的产物</option>
        {rows?.map((a) => (
          <option key={a.id} value={a.id}>
            {a.name} · {new Date(a.created_at).toLocaleString("zh-CN")} ·{" "}
            {a.checksum.slice(0, 10)}
          </option>
        ))}
      </select>
    </label>
  );
  if (!choices.value || !groups.value || !inbox.value)
    return <Pending error={choices.error ?? groups.error ?? inbox.error} retry={() => { choices.refresh(); groups.refresh(); inbox.refresh(); }} />;
  return (
    <details>
      <summary>跨项目共享与采用</summary>
      <div className="module-stack">
        <details>
          <summary>管理共享范围</summary>
          <Submit
            label="创建共享范围"
            done={reload}
            onSubmit={(f, key) =>
              api("sharing/audiences", {
                name: formText(f, "name"),
                kind: f.get("kind"),
                members: pairs(f),
              }, "POST", key)
            }
          >
            <Field name="name" title="范围名称" />
            <label>
              范围类型
              <select name="kind">
                {Object.entries(groupKinds).map(([key, n]) => (
                  <option value={key} key={key}>
                    {n}
                  </option>
                ))}
              </select>
            </label>
            <MemberChecks options={choices.value} />
          </Submit>
          {groups.value.map((g) => (
            <details key={g.id + g.revision}>
              <summary>
                {groupKinds[g.kind]} · {g.name}（{g.members.length} 项成员授权）
              </summary>
              <Submit
                label="更新成员授权"
                done={reload}
                onSubmit={(f, key) =>
                  api(
                    "sharing/audiences/" + g.id + "/members",
                    {
                      expected_revision: g.revision,
                      members: pairs(f),
                      reason: formText(f, "reason"),
                    },
                    "PUT", key,
                  )
                }
              >
                <MemberChecks
                  options={choices.value ?? []}
                  members={g.members}
                />
                <Field name="reason" title="变更理由" />
              </Submit>
            </details>
          ))}
        </details>
        <details>
          <summary>申请发布脱敏版本</summary>
          {!version || !activeGroup ? (
            <p>请先发布本项目的原始版本，并创建包含双方维护者的共享范围。</p>
          ) : (
            <Submit
              label="提交跨项目共享审批"
              done={reload}
              onSubmit={(f, key) =>
                api("assets/versions/" + version.version_id + "/sharing", {
                  audience_id: activeGroup.id,
                  target_project: target,
                  steward_bot_id: f.get("steward"),
                  source_artifact_id: f.get("sourceProof"),
                  target_artifact_id: f.get("targetProof"),
                  source_excerpt: formText(f, "sourceExcerpt"),
                  target_excerpt: formText(f, "targetExcerpt"),
                  source_result: formText(f, "sourceResult"),
                  target_result: formText(f, "targetResult"),
                  reason: formText(f, "reason"),
                  snapshot: {
                    title: formText(f, "title"),
                    summary: formText(f, "summary"),
                    applicability: lines(formText(f, "scope")),
                    limitations: lines(formText(f, "limits")),
                    steps: lines(formText(f, "steps")),
                    skill:
                      version.kind === "skill"
                        ? JSON.parse(formText(f, "skill"))
                        : null,
                  },
                }, "POST", key)
              }
            >
              <label>
                源项目版本
                <select
                  name="sourceVersion"
                  value={version.version_id}
                  onChange={(e) => chooseVersion(e.target.value)}
                >
                  {published.map((v) => (
                    <option key={v.version_id} value={v.version_id}>
                      {v.title} · v{v.version_number}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                共享给
                <select
                  name="audience"
                  value={activeGroup.id}
                  onChange={(e) => chooseGroup(e.target.value)}
                >
                  {groups.value.map((g) => (
                    <option key={g.id} value={g.id}>
                      {groupKinds[g.kind]} · {g.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                消费项目
                <select
                  aria-label="消费项目"
                  name="destination"
                  value={target}
                  onChange={(e) => chooseDest(e.target.value)}
                >
                  {projects
                    .filter(([id]) => id !== project)
                    .map(([id, n]) => (
                      <option key={id} value={id}>
                        {n}
                      </option>
                    ))}
                </select>
              </label>
              <label>
                消费方维护者
                <select name="steward" required>
                  <option value="">选择共同范围中的成员</option>
                  {recipients.map((m) => (
                    <option key={m.bot_id} value={m.bot_id}>
                      {
                        choices.value?.find(
                          (o) => memberKey(o) === memberKey(m),
                        )?.display_name
                      }
                    </option>
                  ))}
                </select>
              </label>
              <Field name="title" title="对方可见的标题（至少八个字符）" />
              <Field name="summary" title="脱敏结论／用途" />
              <Field name="steps" title="脱敏步骤或正文（每行一条）" area />
              <Field name="scope" title="共享方法的适用条件" />
              <Field name="limits" title="限制（可选）" required={false} />
              {version.kind === "skill" && (
                <Field
                  name="skill"
                  title="脱敏后可执行的 Skill 清单"
                  area
                  initial={JSON.stringify(shareSkillSample(), null, 2)}
                />
              )}
              {proofSelect("sourceProof", "源项目独立运行", proofs.value)}
              <details>
                <summary>核对源项目产物摘要</summary>
                {proofs.value?.map((a) => (
                  <p key={a.id}>
                    {a.checksum.slice(0, 10)} · {a.preview}
                  </p>
                ))}
              </details>
              <Field name="sourceExcerpt" title="源项目运行产物原文引用" />
              <Field
                name="sourceResult"
                title="源项目复核结论（仅 Owner 可见）"
              />
              {proofSelect(
                "targetProof",
                "消费项目独立运行",
                targetProofs.value,
              )}
              <details>
                <summary>核对消费项目产物摘要</summary>
                {targetProofs.value?.map((a) => (
                  <p key={a.id}>
                    {a.checksum.slice(0, 10)} · {a.preview}
                  </p>
                ))}
              </details>
              <Field name="targetExcerpt" title="消费项目运行产物原文引用" />
              <Field
                name="targetResult"
                title="消费项目复核结论（仅 Owner 可见）"
              />
              <Field name="reason" title="共享理由" />
            </Submit>
          )}
        </details>
        <h3>共享审批记录</h3>
        {inbox.value.length ? (
          inbox.value.map((x) => (
            <details key={x.id + x.status}>
              <summary>
                {x.snapshot.title} ·{" "}
                {x.status === "pending"
                  ? "待审批"
                  : x.status === "approved"
                    ? "已发布"
                    : x.status === "revoked"
                      ? "已撤回"
                      : "已拒绝"}
              </summary>
              <p>{x.snapshot.summary}</p>
              <ul>
                {x.snapshot.steps.map((s, i) => (
                  <li key={i}>{s}</li>
                ))}
              </ul>
              <p>
                适用 · {x.snapshot.applicability.join("；")} · 限制 ·{" "}
                {x.snapshot.limitations.join("；") || "无"}
              </p>
              {Boolean(x.snapshot.skill) && (
                <pre style={{ overflowX: "auto" }}>
                  {JSON.stringify(x.snapshot.skill, null, 2)}
                </pre>
              )}
              <p>
                范围 · {groups.value?.find((g) => g.id === x.audience_id)?.name}{" "}
                / {x.target_project}
              </p>
              <p>
                源项目 · {x.source_result} ·「{x.source_excerpt}」（
                {x.source_artifact_id}）
              </p>
              <p>
                消费项目 · {x.target_result} ·「{x.target_excerpt}」（
                {x.target_artifact_id}）
              </p>
              <p>理由 · {x.reason}</p>
              {(x.status === "pending" || x.status === "approved") && (
                <Submit
                  label="保存共享决定"
                  done={reload}
                  onSubmit={(f, key) =>
                    api("sharing/requests/" + x.id + "/decision", {
                      decision: f.get("decision"),
                      reason: formText(f, "reason"),
                    }, "POST", key)
                  }
                >
                  <label>
                    决定
                    <select name="decision">
                      {x.status === "approved" ? (
                        <option value="revoke">撤销发布授权</option>
                      ) : (
                        <>
                          <option value="approve">批准此脱敏快照</option>
                          <option value="reject">拒绝</option>
                        </>
                      )}
                    </select>
                  </label>
                  <Field name="reason" title="决定依据" />
                </Submit>
              )}
              {x.decision_reason && <p>{x.decision_reason}</p>}
            </details>
          ))
        ) : (
          <p>暂无共享申请。</p>
        )}
      </div>
    </details>
  );
}

function Registry({
  project,
  bot,
  botName,
  revision,
  reload,
  skills,
  versionId,
}: {
  project: string;
  bot: string;
  botName: string;
  revision: number;
  reload: () => void;
  skills: boolean;
  versionId?: string;
}) {
  const result = useRead<Version[]>(
    "assets/versions?project_id=" + project,
    revision,
  );
  const [matched, setMatched] = useState<Version[] | null>(null);
  const [id, setId] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const versions = result.value?.filter((row) => (row.kind === "skill") === skills);
  const selected = skills ? versionId : id;
  const v = selected ? versions?.find((o) => o.version_id === selected) : versions?.[0];
  function selectVersion(next: string) {
    if (skills) location.hash = "/skills?" + new URLSearchParams({ project, version: next, bot });
    else setId(next);
  }
  return (
    <div className="module-stack">
      {result.error && result.value && <Feedback kind="warning">
        连接暂时中断，显示上一次读取的版本。
        <button type="button" className="text-action" onClick={result.refresh}>重新加载</button>
      </Feedback>}
      <Panel>
        {skills ? bot ? <details open={createOpen} onToggle={(event) => setCreateOpen(event.currentTarget.open)}>
          <summary>创建或导入 Skill</summary>
          <SkillEditor project={project} bot={bot} saved={(id) => { setCreateOpen(false); reload(); selectVersion(id); }} />
        </details> : <p>请在成员选择器选择已获准访问此项目的 Bot。 <Action to={`projects/${encodeURIComponent(project)}`}>打开项目授权</Action></p>
        : <VersionEditor project={project} bot={bot} reload={reload} />}
        {bot && <details>
          <summary>检索成员可见的发布版本</summary>
          <Submit
            label="检索知识"
            success="检索完成。"
            done={() => {}}
            onSubmit={async (f) =>
              setMatched(
                (await api<Version[]>("knowledge/retrieve", {
                  project_id: project,
                  bot_id: bot,
                  query: formText(f, "query"),
                })).filter((row) => (row.kind === "skill") === skills),
              )
            }
          >
            <Field name="query" title="关键词" required={false} />
          </Submit>
          {matched &&
            (matched.length ? (
              matched.map((row) => (
                <button
                  key={row.version_id}
                  className="button"
                  onClick={() => selectVersion(row.version_id)}
                >
                  {row.title} · v{row.version_number}
                </button>
              ))
            ) : (
              <p>本范围没有命中的发布版本。</p>
            ))}
        </details>}
        <EvidenceForm project={project} reload={reload} />
        <SharedAssets
          project={project}
          versions={versions ?? []}
          revision={revision}
          reload={reload}
        />
      </Panel>
      {!result.value ? (
        <Pending error={result.error} retry={result.refresh} />
      ) : !v && !versions?.length ? (
        <Panel>
          <State
            kind="empty"
            title={skills ? "本项目还没有 Skill" : "本项目暂无知识版本"}
            body={skills ? "创建只读投影，或预检并导入一份 SKILL.md。" : "可以从一条有来源的经验开始。"}
          />
        </Panel>
      ) : (
        <div className="module-split">
          <Panel>
            <h2>资产与版本</h2>
            <div className="asset-version-list">
              {versions?.map((row) => (
                <button
                  key={row.version_id}
                  className={
                    "asset-version-row " +
                    (row.version_id === v?.version_id ? "selected" : "")
                  }
                  onClick={() => selectVersion(row.version_id)}
                >
                  {row.kind === "skill" ? (
                    <Files size={17} />
                  ) : (
                    <BookOpen size={17} />
                  )}
                  <span>
                    {row.title}
                    <small>
                      v{row.version_number} · {label(row.stage)}
                    </small>
                  </span>
                  <ChevronRight size={15} />
                </button>
              ))}
            </div>
          </Panel>
          {v ? <VersionDetail
            key={v.version_id + bot + v.stage}
            v={v}
            previous={result.value.find(
              (other) =>
                other.asset_id === v.asset_id &&
                other.version_number === v.version_number - 1,
            )}
            bot={bot}
            botName={botName}
            revision={revision}
            reload={reload}
            selectVersion={selectVersion}
            latest={!versions?.some((item) => item.asset_id === v.asset_id && item.version_number > v.version_number)}
          /> : <State kind="denied" title="此项目没有可访问的指定版本" body="可从此项目的版本列表明确选择。" />}
        </div>
      )}
    </div>
  );
}
export default function Assets({ page, knowledgeProject, selectedVersionId, initialBot }: {
  page: string; knowledgeProject?: string; selectedVersionId?: string; initialBot?: string;
}) {
  const [preferredProject, setProject] = useState<string | null>(null),
    [botId, setBot] = useState(initialBot ?? ""),
    [revision, bump] = useState(0);
  const projects = useData<ProjectChoice[]>(knowledgeProject ? "" : "projects");
  const memberships = useRead<MemberChoice[]>(
    "sharing/membership-options",
    revision,
  );
  const scope = projectScope(projects, preferredProject);
  const project = knowledgeProject ?? (scope.kind === "ready" ? scope.project.id : "");
  const eligible = (memberships.value ?? [])
    .filter((m) => m.project_id === project)
    .map((m) => ({ id: m.bot_id, display_name: m.display_name }));
  const selected = eligible.find((b) => b.id === botId) ?? (page === "skills" ? undefined : eligible[0]);
  const reload = () => bump((n) => n + 1);
  return (
    <div className="module-stack">
      {page !== "skills" && <Heading
        title={page === "memory" ? "私有记忆" : "知识进化"}
        sub={
          page === "memory"
            ? "按项目与成员查看记忆、核对来源和纠正记录。"
            : "按版本验证、共享组织经验，并跟踪成员的实际采用。"
        }
      />}
      <div className="module-filters">
        {!knowledgeProject && <label>
          项目
          <select value={project} onChange={(e) => setProject(e.target.value)}
            disabled={scope.kind === "loading" || scope.kind === "error" || !projects.data?.length}>
            <option value="" disabled>请选择项目</option>
            {projects.data?.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title}
              </option>
            ))}
          </select>
        </label>}
        <label>
          成员
          <select
            value={selected?.id ?? ""}
            onChange={(e) => setBot(e.target.value)}
          >
            {page === "skills" && <option value="" disabled>请选择成员</option>}
            {eligible.map((b) => (
              <option key={b.id} value={b.id}>
                {b.display_name}
              </option>
            ))}
          </select>
        </label>
      </div>
      {!project ? (
        <ProjectScopeNotice scope={scope} retry={projects.refresh} hasProjects={!!projects.data?.length} />
      ) : !selected && page !== "skills" ? (
        memberships.value ? (
          <State kind="empty" title="暂无获准的成员"
            body="选择此项目可访问的成员后，可以查看该成员有权使用的记录。"
            actions={<Action to={`projects/${encodeURIComponent(project)}`}>打开项目授权</Action>} />
        ) : (
          <Pending error={memberships.error} retry={memberships.refresh} />
        )
      ) : page === "memory" ? (
        <Memories
          key={project + selected?.id}
          project={project}
          bot={selected?.id ?? ""}
          revision={revision}
          reload={reload}
        />
      ) : (
        <Registry
          key={project + selected?.id}
          project={project}
          bot={selected?.id ?? ""}
          botName={selected?.display_name ?? ""}
          skills={page === "skills"}
          versionId={selectedVersionId}
          revision={revision}
          reload={reload}
        />
      )}
    </div>
  );
}
