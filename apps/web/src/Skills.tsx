import { useState, type FormEvent } from "react";
import { useCommand } from "./Capabilities";
import { api, useData, type Conv, type Msg } from "./core-client";
import { Action, Panel, State, Tag } from "./ui";

type Scalar = "string" | "integer" | "number" | "boolean";
const kinds: Record<Scalar, string> = {
  string: "文本",
  integer: "整数",
  number: "数字",
  boolean: "是／否",
};
type ScalarValue = string | number | boolean;
type Schema = {
  type: "object";
  properties: Record<string, { type: Scalar }>;
  required: string[];
  additionalProperties: false;
};
type Example = {
  name: string;
  input: Record<string, ScalarValue>;
  expected: Record<string, ScalarValue> | null;
};
const sections = [
  ["applicability", "用途"],
  ["preconditions", "前置条件"],
  ["steps", "处理步骤"],
  ["limitations", "限制"],
  ["stop_conditions", "停止或拒绝条件"],
] as const;
type Notes = Record<(typeof sections)[number][0], string[]>;
type Source = { name: "SKILL.md"; sha256: string };
type ImportPreview = {
  source: Source;
  title: string;
  summary: string;
  mapped: Notes;
  missing: string[];
  unsupported: string[];
};
type Skill = Notes & {
  source?: Source;
  error_handling: string;
  migration_notes?: string;
  input_schema: Schema;
  output_schema: Schema;
  projection: Record<string, string>;
  tests: Example[];
};
type Draft = {
  asset_id: string;
  version_number: number;
  title: string;
  summary: string;
  body: Record<string, unknown>;
};
type InputField = { name: string; type: Scalar; required: boolean };
type OutputField = InputField & { source: string };
type DraftSample = { id: string; sample: Example };
const lines = (value: string) =>
  value
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
const emptySample = (rejected: boolean): DraftSample => ({
  id: crypto.randomUUID(),
  sample: {
    name: rejected ? "缺少必填字段时拒绝" : "正向示例",
    input: {},
    expected: rejected ? null : {},
  },
});

function schema(fields: InputField[]): Schema {
  return {
    type: "object",
    properties: Object.fromEntries(
      fields.map(({ name, type }) => [name, { type }]),
    ),
    required: fields.filter((field) => field.required).map(({ name }) => name),
    additionalProperties: false,
  };
}

function fields(value: Schema): InputField[] {
  return Object.entries(value.properties).map(([name, { type }]) => ({
    name,
    type,
    required: value.required.includes(name),
  }));
}

function ValuesFields({
  value,
  prefix,
  defaults,
}: {
  value: Schema;
  prefix: string;
  defaults?: Record<string, ScalarValue>;
}) {
  return (
    <div className="module-filters">
      {Object.entries(value.properties)
        .filter(([key]) => key)
        .map(([name, { type }]) => {
          const required = value.required.includes(name);
          const key = prefix + name;
          const initial = String(defaults?.[name] ?? "");
          return (
            <label key={key}>
              {name} · {kinds[type]}
              {type === "boolean" ? (
                <select name={key} defaultValue={initial} required={required}>
                  <option value="">请选择</option>
                  <option value="true">是</option>
                  <option value="false">否</option>
                </select>
              ) : (
                <input
                  name={key}
                  defaultValue={initial}
                  required={required}
                  type={type === "string" ? "text" : "number"}
                  step={type === "integer" ? 1 : "any"}
                  maxLength={2400}
                />
              )}
            </label>
          );
        })}
    </div>
  );
}

function values(form: FormData, fields: Schema, prefix: string) {
  const data: Record<string, ScalarValue> = {};
  for (const [name, { type }] of Object.entries(fields.properties)) {
    const value = String(form.get(prefix + name) ?? "");
    if (!value && !fields.required.includes(name)) continue;
    data[name] =
      type === "string"
        ? value
        : type === "boolean"
          ? value === "true"
          : Number(value);
  }
  return data;
}

export function SkillEditor({
  project,
  bot,
  version,
  saved,
}: {
  project: string;
  bot: string;
  version?: Draft;
  saved: (id: string) => void;
}) {
  const initial = version?.body as Skill | undefined;
  const [title, setTitle] = useState(version?.title ?? "");
  const [summary, setSummary] = useState(version?.summary ?? "");
  const [notes, setNotes] = useState(() =>
    Object.fromEntries(
      sections.map(([key]) => [key, initial?.[key]?.join("\n") ?? ""]),
    ),
  );
  const [source, setSource] = useState(initial?.source);
  const [markdown, setMarkdown] = useState("");
  const [preview, setPreview] = useState<ImportPreview>();
  const [previewing, setPreviewing] = useState(false);
  const [inputs, setInputs] = useState<InputField[]>(() =>
    initial
      ? fields(initial.input_schema)
      : [{ name: "value", type: "string", required: true }],
  );
  const [outputs, setOutputs] = useState<OutputField[]>(() =>
    initial
      ? fields(initial.output_schema).map((field) => ({
          ...field,
          source: initial.projection[field.name],
        }))
      : [{ name: "result", type: "string", required: true, source: "value" }],
  );
  const [samples, setSamples] = useState<DraftSample[]>(() =>
    initial
      ? initial.tests.map((sample) => ({ id: crypto.randomUUID(), sample }))
      : [emptySample(false), emptySample(true)],
  );
  const command = useCommand();
  const inputSchema = schema(inputs),
    outputSchema = schema(outputs);

  async function inspect(file: File) {
    setPreview(undefined);
    setPreviewing(true);
    command.setError("");
    try {
      if (file.size > 300000) throw new Error("SKILL.md 文件超过可预检大小。");
      const text = await file.text();
      setMarkdown(text);
      setPreview(
        await api<ImportPreview>("assets/skills/import-preview", {
          project_id: project,
          markdown: text,
        }),
      );
    } catch (reason) {
      command.setError((reason as Error).message);
    } finally {
      setPreviewing(false);
    }
  }

  function applyImport() {
    if (!preview) return;
    if (preview.title) setTitle(preview.title);
    if (preview.summary) setSummary(preview.summary);
    setNotes((current) => ({
      ...current,
      ...Object.fromEntries(
        Object.entries(preview.mapped)
          .filter(([, list]) => list.length)
          .map(([key, list]) => [key, list.join("\n")]),
      ),
    }));
    setSource(preview.source);
    setPreview(undefined);
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    if (preview || previewing || command.busy) return;
    if (
      Object.keys(inputSchema.properties).length !== inputs.length ||
      Object.keys(outputSchema.properties).length !== outputs.length
    ) {
      command.setError("输入和输出各自需要唯一字段名。");
      return;
    }
    let tests: Example[];
    try {
      tests = samples.map(({ id, sample }) => ({
        name: String(form.get(id + "-name") ?? ""),
        input:
          sample.expected === null
            ? JSON.parse(String(form.get(id + "-invalid") ?? "{}"))
            : values(form, inputSchema, id + "-input-"),
        expected:
          sample.expected === null
            ? null
            : values(form, outputSchema, id + "-expected-"),
      }));
    } catch {
      command.setError("应拒绝样本的输入需为有效的 JSON 对象。");
      return;
    }
    const result = await command.command<{ version_id: string }>(
      "assets/versions",
      {
        project_id: project,
        author_bot_id: bot,
        title,
        summary,
        ...(version && {
          asset_id: version.asset_id,
          expected_version: version.version_number,
        }),
        body: {
          kind: "skill",
          ...Object.fromEntries(
            Object.entries(notes).map(([key, text]) => [key, lines(text)]),
          ),
          ...(source && { source }),
          risk: "R0",
          dependencies: "builtin.select_fields@1",
          tools: ["builtin.select_fields"],
          error_handling: form.get("on-error"),
          migration_notes: form.get("migration") || null,
          input_schema: inputSchema,
          output_schema: outputSchema,
          projection: Object.fromEntries(
            outputs.map(({ name, source: from }) => [name, from]),
          ),
          tests,
        },
      },
    );
    if (result) saved(result.version_id);
  }
  const fieldName = "[a-zA-Z][a-zA-Z0-9_]{0,63}";
  return (
    <Panel className="skill-editor">
      {!version && (
        <details>
          <summary>导入 SKILL.md</summary>
          <label>
            选择 SKILL.md
            <input
              type="file"
              accept=".md,text/markdown,text/plain"
              disabled={previewing}
              onChange={(event) => {
                const file = event.target.files?.[0];
                if (file) void inspect(file);
              }}
            />
          </label>
          {previewing && <p role="status">正在读取 Markdown</p>}
          {preview && (
            <div className="module-stack">
              <h3>导入预检</h3>
              <p>
                识别标题 {preview.title || "待补齐"}。{preview.summary}
              </p>
              <ul>
                {sections
                  .filter(([key]) => preview.mapped[key]?.length)
                  .map(([key, label]) => (
                    <li key={key}>
                      {label} · {preview.mapped[key].join("、")}
                    </li>
                  ))}
              </ul>
              <p>待补齐 {preview.missing.join("、")}</p>
              <p>
                超出内置投影范围{" "}
                {preview.unsupported.join("、") || "无已识别项"}
              </p>
              <details>
                <summary>查看原文资料</summary>
                <pre>{markdown}</pre>
              </details>
              <p>
                执行只使用下方确认的字段映射，原文中的命令和依赖作为资料展示。保存草稿后可送交校验和发布。
              </p>
              <div className="actions">
                <button
                  className="button"
                  type="button"
                  onClick={() => setPreview(undefined)}
                >
                  取消导入
                </button>
                <button
                  className="button primary"
                  type="button"
                  onClick={applyImport}
                >
                  确认映射到草稿
                </button>
              </div>
            </div>
          )}
        </details>
      )}
      {source && (
        <p role="status">已确认 SKILL.md 的可映射内容，可继续编辑。</p>
      )}
      <form className="module-form" onSubmit={(event) => void save(event)}>
        <fieldset>
          <legend>用途与执行边界</legend>
          <label>
            Skill 名称
            <input
              required
              minLength={8}
              maxLength={200}
              value={title}
              onChange={(event) => setTitle(event.target.value)}
            />
          </label>
          <label>
            摘要
            <textarea
              required
              value={summary}
              onChange={(event) => setSummary(event.target.value)}
            />
          </label>
          {sections.map(([key, label]) => (
            <label key={key}>
              {label}（每行一项）
              <textarea
                required={[
                  "applicability",
                  "steps",
                  "stop_conditions",
                ].includes(key)}
                value={notes[key]}
                onChange={(event) =>
                  setNotes({ ...notes, [key]: event.target.value })
                }
              />
            </label>
          ))}
          <label>
            校验失败说明
            <input
              name="on-error"
              required
              defaultValue={
                initial?.error_handling ?? "字段不符合契约时拒绝投影。"
              }
            />
          </label>
        </fieldset>
        <fieldset>
          <legend>输入和输出</legend>
          <h3>输入字段</h3>
          {inputs.map((field, index) => (
            <div className="module-filters" key={index}>
              <label>
                输入字段名
                <input
                  value={field.name}
                  pattern={fieldName}
                  required
                  onChange={(event) => {
                    const name = event.target.value;
                    setInputs(
                      inputs.map((item, i) =>
                        i === index ? { ...item, name } : item,
                      ),
                    );
                    setOutputs(
                      outputs.map((item) =>
                        item.source === field.name
                          ? { ...item, source: name }
                          : item,
                      ),
                    );
                  }}
                />
              </label>
              <label>
                输入类型
                <select
                  value={field.type}
                  onChange={(event) =>
                    setInputs(
                      inputs.map((item, i) =>
                        i === index
                          ? { ...item, type: event.target.value as Scalar }
                          : item,
                      ),
                    )
                  }
                >
                  {Object.entries(kinds).map(([key, label]) => (
                    <option key={key} value={key}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <input
                  type="checkbox"
                  checked={field.required}
                  onChange={(event) =>
                    setInputs(
                      inputs.map((item, i) =>
                        i === index
                          ? { ...item, required: event.target.checked }
                          : item,
                      ),
                    )
                  }
                />
                必填
              </label>
              <button
                type="button"
                className="button"
                disabled={inputs.length < 2}
                onClick={() => setInputs(inputs.filter((_, i) => i !== index))}
              >
                移除输入
              </button>
            </div>
          ))}
          <button
            type="button"
            className="button"
            disabled={inputs.length >= 30}
            onClick={() =>
              setInputs([
                ...inputs,
                { name: "", type: "string", required: true },
              ])
            }
          >
            添加输入字段
          </button>
          <h3>输出字段</h3>
          {outputs.map((field, index) => (
            <div className="module-filters" key={index}>
              <label>
                输出字段名
                <input
                  value={field.name}
                  pattern={fieldName}
                  required
                  onChange={(event) =>
                    setOutputs(
                      outputs.map((item, i) =>
                        i === index
                          ? { ...item, name: event.target.value }
                          : item,
                      ),
                    )
                  }
                />
              </label>
              <label>
                读取哪个输入
                <select
                  required
                  value={
                    inputs.some(
                      (item) => item.name === field.source && item.required,
                    )
                      ? field.source
                      : ""
                  }
                  onChange={(event) => {
                    const from = inputs.find(
                      ({ name }) => name === event.target.value,
                    );
                    if (from)
                      setOutputs(
                        outputs.map((item, i) =>
                          i === index
                            ? { ...item, source: from.name, type: from.type }
                            : item,
                        ),
                      );
                  }}
                >
                  <option value="">请选择必填输入</option>
                  {inputs
                    .filter(({ required, name }) => name && required)
                    .map(({ name }, i) => (
                      <option key={i}>{name}</option>
                    ))}
                </select>
              </label>
              <label>
                输出类型
                <select
                  value={field.type}
                  onChange={(event) =>
                    setOutputs(
                      outputs.map((item, i) =>
                        i === index
                          ? { ...item, type: event.target.value as Scalar }
                          : item,
                      ),
                    )
                  }
                >
                  {Object.entries(kinds).map(([key, label]) => (
                    <option key={key} value={key}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <button
                type="button"
                className="button"
                disabled={outputs.length < 2}
                onClick={() =>
                  setOutputs(outputs.filter((_, i) => i !== index))
                }
              >
                移除输出
              </button>
            </div>
          ))}
          <button
            type="button"
            className="button"
            disabled={outputs.length >= 30}
            onClick={() =>
              setOutputs([
                ...outputs,
                { name: "", type: "string", required: true, source: "" },
              ])
            }
          >
            添加输出字段
          </button>
        </fieldset>
        <fieldset>
          <legend>测试样本</legend>
          {samples.map(({ id, sample }, index) => (
            <details
              key={id}
              open={
                index === 0 ||
                (sample.expected !== null && !Object.keys(sample.input).length)
              }
              className="skill-sample"
            >
              <summary>
                {sample.expected === null ? "应拒绝样本" : "正向样本"} ·{" "}
                {sample.name}
              </summary>
              <label>
                样本名
                <input
                  name={id + "-name"}
                  defaultValue={sample.name}
                  required
                />
              </label>
              {sample.expected === null ? (
                <label>
                  应拒绝的输入
                  <textarea
                    name={id + "-invalid"}
                    defaultValue={JSON.stringify(sample.input)}
                  />
                </label>
              ) : (
                <>
                  <h4>输入</h4>
                  <ValuesFields
                    value={inputSchema}
                    prefix={id + "-input-"}
                    defaults={sample.input}
                  />
                  <h4>独立预期输出</h4>
                  <ValuesFields
                    value={outputSchema}
                    prefix={id + "-expected-"}
                    defaults={sample.expected}
                  />
                </>
              )}
              <button
                type="button"
                className="button"
                disabled={
                  samples.filter(
                    (item) =>
                      (item.sample.expected === null) ===
                      (sample.expected === null),
                  ).length <= 1
                }
                onClick={() =>
                  setSamples(samples.filter((item) => item.id !== id))
                }
              >
                移除样本
              </button>
            </details>
          ))}
          <div className="actions">
            <button
              type="button"
              className="button"
              disabled={samples.length >= 32}
              onClick={() => setSamples([...samples, emptySample(false)])}
            >
              添加正向样本
            </button>
            <button
              type="button"
              className="button"
              disabled={samples.length >= 32}
              onClick={() => setSamples([...samples, emptySample(true)])}
            >
              添加应拒绝样本
            </button>
          </div>
        </fieldset>
        {version && (
          <label>
            兼容性说明（改变已有契约时填写）
            <textarea
              name="migration"
              defaultValue={initial?.migration_notes ?? ""}
            />
          </label>
        )}
        {command.error && <p role="alert">{command.error}</p>}
        <button
          className="button primary"
          disabled={command.busy || previewing || !!preview}
        >
          {version ? "保存为新草稿版本" : "保存 Skill 草稿"}
        </button>
      </form>
    </Panel>
  );
}

type Candidate = {
  adoption_id: string;
  version_id: string;
  version_number: number;
  title: string;
  input_schema: Schema;
  fixed: boolean;
};
export type Usage = {
  id: string;
  outcome: string;
  title: string;
  version_id: string;
  version_number: number;
  output: Record<string, unknown> | null;
  project_id: string;
  task_id: string | null;
  conversation_id: string | null;
  thread_id: string | null;
  bot_id: string;
  message_id: string | null;
  agent_status: string | null;
  agent_invocation_id: string | null;
  agent_received_projection: boolean;
};

export function SkillImpact({
  version,
  bot,
}: {
  version: string;
  bot?: string;
}) {
  const history = useData<{
    count: number;
    sessions: {
      conversation_id: string;
      thread_id: string | null;
      title: string;
    }[];
  }>(`assets/versions/${version}/impact${bot ? "?bot_id=" + bot : ""}`);
  if (history.error)
    return (
      <State
        kind="error"
        title="无法核对会话影响"
        body={history.error.message}
        retry={history.refresh}
      />
    );
  if (!history.data) return <p role="status">正在核对固定会话…</p>;
  if (!history.data.count) return <p>没有打开的会话固定此版本。</p>;
  return (
    <details className="skill-impact">
      <summary>{history.data.count} 个打开的会话或 Thread 固定此版本</summary>
      <p>
        停用、切换或撤销后，可保留历史，并通过重置 Agent
        上下文继续使用当前授权。
      </p>
      {history.data.sessions.map(
        ({ conversation_id, thread_id, title }, index) => (
          <Action
            key={conversation_id + thread_id + index}
            to={`chat/${conversation_id}${thread_id ? "?thread=" + thread_id : ""}`}
          >
            {title}
            {thread_id && " · Thread"}
          </Action>
        ),
      )}
    </details>
  );
}

export function SkillReceipt({
  id,
  source,
}: {
  id: string;
  source: "chat" | "registry";
}) {
  const [open, setOpen] = useState(false);
  const receipt = useData<Usage>(open ? `assets/invocations/${id}` : "", 2200);
  const item = receipt.data;
  return (
    <details
      id={"skill-receipt-" + id}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>Skill 使用回执</summary>
      {receipt.error ? (
        <State
          kind="error"
          body={receipt.error.message}
          retry={receipt.refresh}
        />
      ) : !item ? (
        <State kind="loading" />
      ) : (
        <>
          <strong>
            {item.title} · v{item.version_number}
          </strong>
          <Tag tone={item.outcome === "success" ? "jade" : "amber"}>
            {item.outcome === "success" ? "投影完成" : "字段校验失败"}
          </Tag>
          {item.message_id && (
            <p>
              {item.agent_received_projection &&
              item.agent_status === "completed"
                ? "Agent 已使用本次投影并完成回复"
                : ["failed", "cancelled", "interrupted"].includes(
                      item.agent_status ?? "",
                    )
                  ? "Agent 执行未完成"
                  : item.agent_received_projection
                    ? "已随本轮派发，等待核对结果"
                    : "等待 Agent 处理本轮"}
            </p>
          )}
          {item.output !== null && (
            <pre>{JSON.stringify(item.output, null, 2)}</pre>
          )}
          <div className="actions">
            {source === "chat" && (
              <Action
                to={`skills?${new URLSearchParams({ project: item.project_id, version: item.version_id, bot: item.bot_id })}`}
              >
                查看 Skill 版本
              </Action>
            )}
            {source === "registry" &&
              item.conversation_id &&
              item.message_id && (
                <Action
                  to={`chat/${item.conversation_id}?${new URLSearchParams({
                    message: item.message_id,
                    ...(item.thread_id && { thread: item.thread_id }),
                  })}`}
                >
                  查看聊天消息
                </Action>
              )}
            {item.task_id && (
              <Action to={`tasks/${item.task_id}`}>查看任务</Action>
            )}
          </div>
        </>
      )}
    </details>
  );
}

export function SkillChat({
  conv,
  topic,
  sent,
}: {
  conv: Conv;
  topic?: string;
  sent: (message: Msg) => void;
}) {
  const [open, setOpen] = useState(false);
  const [id, setId] = useState("");
  const available = useData<Candidate[]>(
    open && conv.project_id
      ? `conversations/${conv.id}/skills${topic ? "?thread_id=" + topic : ""}`
      : "",
  );
  const current = available.data?.find(
    ({ adoption_id }) => adoption_id === id && !!id,
  );
  const command = useCommand();
  if (!conv.project_id || conv.status !== "open") return null;
  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!current?.fixed || command.busy || available.loading || available.error)
      return;
    const form = event.currentTarget;
    const data = new FormData(form);
    const message = await command.command<Msg>(
      `conversations/${conv.id}/messages`,
      {
        text: data.get("text"),
        thread_id: topic,
        skill: {
          adoption_id: current.adoption_id,
          input: values(data, current.input_schema, "skill-"),
        },
      },
    );
    if (message) {
      form.reset();
      setId("");
      sent(message);
    }
  }
  return (
    <details
      className="capability-composer"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>使用 Skill</summary>
      {available.error ? (
        <State
          kind="error"
          body={available.error.message}
          retry={available.refresh}
        />
      ) : available.loading && !available.data ? (
        <State kind="loading" />
      ) : available.data?.length === 0 ? (
        <p>
          当前 Bot 还未采用此项目可用的 Skill。{" "}
          <Action to={`skills?project=${encodeURIComponent(conv.project_id)}`}>
            打开 Skills
          </Action>
        </p>
      ) : (
        <form className="module-form" onSubmit={(event) => void send(event)}>
          <label>
            Skill 版本
            <select
              value={id}
              onChange={(event) => setId(event.target.value)}
              required
            >
              <option value="">选择已采用版本</option>
              {available.data?.map((item) => (
                <option key={item.adoption_id} value={item.adoption_id}>
                  {item.title} · v{item.version_number}
                  {item.fixed ? "" : "（需重置会话）"}
                </option>
              ))}
            </select>
          </label>
          {current?.fixed ? (
            <>
              <ValuesFields
                key={id}
                value={current.input_schema}
                prefix="skill-"
              />
              <label>
                给 Bot 的消息
                <textarea name="text" required maxLength={8000} />
              </label>
              <p>提交后先校验字段，Bot 本轮将收到确定版本的投影结果。</p>
            </>
          ) : (
            current && (
              <p role="status">在 Agent 会话详情重置上下文后可使用此版本。</p>
            )
          )}
          {command.error && <p role="alert">{command.error}</p>}
          <button
            className="button primary"
            disabled={!current?.fixed || command.busy || available.loading}
          >
            发送并使用 Skill
          </button>
        </form>
      )}
    </details>
  );
}
