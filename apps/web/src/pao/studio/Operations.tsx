import { useState } from "react";
import { Copy, ListChecks, Square } from "lucide-react";
import { api, type State } from "../api";
import { Notice, Spinner, useAction } from "./ui";

type Operation = {
  id: string;
  kind: "polish" | "install";
  state: "running" | "unknown" | "staged";
  agent: string;
  created: number;
};
export type Staging = { operation_id: string; path: string; text: string; issues?: string[] };
type Result = { state: string; path?: string; text?: string; operation_id?: string; issues?: string[] };

// Reconciliation reads an existing receipt. It never resubmits or edits a draft.
export function Operations({
  state,
  kind,
  botId,
  onRecover,
}: {
  state: State;
  kind?: Operation["kind"];
  botId?: string;
  onRecover?: (stage: Staging) => void;
}) {
  const [list, setList] = useState<Operation[]>();
  const [result, setResult] = useState<Result>();
  const [stopping, setStopping] = useState<string[]>([]);
  const [copied, setCopied] = useState("");
  const { busy, run, error } = useAction();
  const query = botId ? "?bot_id=" + encodeURIComponent(botId) : "";
  async function load() {
    const items = await api<Operation[]>("/operations" + query);
    setList(items.filter((item) => !kind || item.kind === kind));
  }
  function act(item: Operation, action: "verify" | "stop") {
    void run(async () => {
      const answer = await api<Result>("/operations/" + item.id + "/" + action, {});
      if (action === "verify") {
        setResult(answer);
        setCopied("");
      } else setStopping((prev) => [...prev, item.id]);
      await load();
    });
  }
  const recovered =
    result?.path && result.operation_id
      ? {
          operation_id: result.operation_id,
          path: result.path,
          text: result.text ?? "",
          issues: result.issues,
        }
      : undefined;
  function copy(value: string) {
    void run(async () => {
      await navigator.clipboard.writeText(value);
      setCopied(value);
    });
  }
  return (
    <div className="st-stack st-compact">
      <div className="st-actions st-wrap">
        <button disabled={busy} onClick={() => void run(load)}>
          {busy ? <Spinner /> : <ListChecks size={15} />}
          {list ? "刷新未决操作" : "查看未决操作"}
        </button>
        {!kind && <small>核对 AI 写作和技能安装的原请求。</small>}
      </div>
      {list?.length === 0 && <small>没有未决的平台操作。</small>}
      {list?.map((item) => (
        <div key={item.id} className="st-row st-wrap">
          <div className="st-grow">
            <h4>
              {item.kind === "polish" ? "AI 写作" : "技能安装"} ·{" "}
              {state.agents.find((a) => a.id === item.agent)?.name ?? item.agent}
            </h4>
            <small>
              {new Date(item.created * 1000).toLocaleString()} ·{" "}
              {item.state === "staged"
                ? "暂存待处理"
                : item.state === "unknown"
                  ? "待核验"
                  : stopping.includes(item.id)
                    ? "已请求停止"
                    : "执行中"}
            </small>
          </div>
          {item.state === "running" ? (
            <button
              disabled={busy || stopping.includes(item.id)}
              className="st-danger"
              onClick={() => act(item, "stop")}
            >
              <Square size={13} />
              停止
            </button>
          ) : (
            <button disabled={busy} onClick={() => act(item, "verify")}>
              {item.state === "staged" ? "查看暂存" : "核验原请求"}
            </button>
          )}
        </div>
      ))}
      <Notice>{error}</Notice>
      {result && (
        <div className="st-inset st-stack st-compact">
          <h4>核验结果</h4>
          <Notice>{result.issues?.join("，")}</Notice>
          {result.text && <pre>{result.text}</pre>}
          {result.path && (
            <p>
              暂存目录 <code>{result.path}</code>
            </p>
          )}
          {recovered && (
            <div className="st-actions st-wrap">
              {onRecover && (
                <button
                  disabled={busy}
                  className="st-soft"
                  onClick={() => {
                    setResult(undefined);
                    onRecover(recovered);
                  }}
                >
                  检查并入库
                </button>
              )}
              <button
                disabled={busy}
                onClick={() =>
                  void run(async () => {
                    await api("/operations/" + recovered.operation_id + "/release", {});
                    setResult(undefined);
                  })
                }
              >
                清理暂存
              </button>
            </div>
          )}
          {[result.text, result.path].map(
            (value) =>
              value && (
                <button key={value} disabled={busy} onClick={() => copy(value)}>
                  <Copy size={14} />
                  {value === copied ? "已复制" : value === result.path ? "复制暂存路径" : "复制结果"}
                </button>
              ),
          )}
        </div>
      )}
    </div>
  );
}
