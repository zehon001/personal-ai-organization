import { Pending } from "./local-display";
import { useState, type ComponentType, type FormEvent } from "react";
import {
  CapabilityFields,
  CapabilityReceipt,
  capabilityInput,
  CommandFeedback,
  useCommand,
} from "./Capabilities";
import {
  useData,
  type CapabilityInvocation,
  type CapabilityManifest,
} from "./core-client";
import { Action, Panel, State } from "./ui";

type PanelProps = {
  query: URLSearchParams;
  project: string;
  registry: CapabilityManifest[];
  uiKey: string;
};

function Actions({ project, registry, uiKey }: PanelProps) {
  const choices = registry.filter(
    (spec) => spec.ui_key === uiKey && spec.owner_action,
  );
  const [selected, select] = useState("");
  const spec = choices.find((entry) => entry.id === selected) ?? choices[0];
  const [receipt, setReceipt] = useState<CapabilityInvocation>();
  const state = useCommand();
  async function run(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      const values = capabilityInput(new FormData(event.currentTarget), spec);
      const result = await state.command<CapabilityInvocation>(
        "capability-invocations",
        {
          capability_id: spec.id,
          version: spec.version,
          project_id: project,
          input: values,
        },
      );
      if (result) setReceipt(result);
    } catch (error) {
      state.setError(String(error));
    }
  }
  if (!spec) return <State kind="empty" title="暂无可直接调用的能力" />;
  return (
    <Panel>
      <form className="module-form" onSubmit={(e) => void run(e)}>
        <label>
          操作
          <select
            value={spec.id}
            onChange={(e) => {
              select(e.target.value);
              setReceipt(undefined);
            }}
          >
            {choices.map((entry) => (
              <option key={entry.id} value={entry.id}>
                {entry.title}
              </option>
            ))}
          </select>
        </label>
        <CapabilityFields key={spec.id} spec={spec} />
        <button className="button primary" disabled={state.busy}>
          执行能力
        </button>
      </form>
      {state.error && <p role="alert">{state.error}</p>}
      {receipt && (
        <>
          <p role="status">{receipt.result?.text ?? "原调用结果待核验"}</p>
          <CapabilityReceipt id={receipt.id} />
        </>
      )}
    </Panel>
  );
}

function Documents(props: PanelProps) {
  const [revision, bump] = useState(0);
  const docs = useData<{ id: string; title: string; checksum: string }[]>(
    "documents?project_id=" + encodeURIComponent(props.project),
    0,
    revision,
  );
  const state = useCommand(() => bump((n) => n + 1));
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (docs.loading || docs.error || !docs.data || state.busy) return;
    const form = new FormData(event.currentTarget);
    await state.command("documents", {
      project_id: props.project,
      title: form.get("title"),
      body: form.get("body"),
    });
  }
  return (
    <>
      <Panel>
        <h2>项目文档版本</h2>
        {docs.data?.map((d) => (
          <div className="list-row" key={d.id}>
            <div className="grow">
              <strong>{d.title}</strong>
              <small>{d.id}</small>
            </div>
            <button
              type="button"
              className="button"
              onClick={() => void navigator.clipboard.writeText(d.id)}
            >
              复制版本 ID
            </button>
          </div>
        ))}
        <form className="module-form" onSubmit={(e) => void save(e)}>
          <label>
            文档标题
            <input name="title" required />
          </label>
          <label>
            文档内容
            <textarea name="body" rows={4} required />
          </label>
          <button className="button primary" disabled={docs.loading || !!docs.error || !docs.data || state.busy}>
            保存文档版本
          </button>
        </form>
        {(docs.error || state.error) && (
          <p role="alert">{docs.error?.message ?? state.error}</p>
        )}
      </Panel>
      {docs.data && !docs.error && <Actions {...props} />}
    </>
  );
}

export const capabilityUI: Record<
  string,
  { title: string; Panel: ComponentType<PanelProps> }
> = {
  questions: { title: "项目问答", Panel: Actions },
  documents: { title: "文档", Panel: Documents },
};

export function Extensions({ onChange }: { onChange: () => void }) {
  const data =
    useData<
      { id: string; title: string; enabled: boolean; revision: number }[]
    >("domain-extensions");
  const state = useCommand(() => {
    data.refresh();
    onChange();
  });
  return (
    <Panel>
      <h2>可选集成</h2>
      {!data.data && <Pending error={data.error} retry={data.refresh}
        title={data.error ? undefined : "正在读取可选集成"} />}
      {data.data?.length === 0 && <State kind="empty" title="暂无可选集成"
        body="此工作区尚未登记可选集成。可在运行连接查看本机 Agent。"
        actions={<Action to="runtime">查看运行连接</Action>} />}
      {data.data?.map((entry) => (
        <div className="list-row" key={entry.id}>
          <div className="grow">
            <strong>{entry.title}</strong>
            <small>{entry.enabled ? "已启用" : "已停用"}</small>
          </div>
          <button
            type="button"
            className="button"
            disabled={state.busy}
            onClick={() =>
              void state.command(
                `domain-extensions/${entry.id}/enabled`,
                { enabled: !entry.enabled, expected_revision: entry.revision },
                "PUT",
              )
            }
          >
            {entry.enabled ? "停用" : "启用"}
          </button>
        </div>
      ))}
      <CommandFeedback state={state} success="集成状态已更新。" />
    </Panel>
  );
}
