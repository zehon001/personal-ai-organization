import SandboxRelease from "./SandboxRelease";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { ChevronRight, FileText } from "lucide-react";
import { Heading, Panel, State, Tag } from "./ui";
import {
  api,
  useData,
  type CapabilityInvocation,
  type CapabilityManifest,
} from "./core-client";
import "./modules.css";

type Report = {
  id: string;
  platform: string;
  appname: string;
  app_label: string;
  begin_time: string;
  end_time: string;
  event_total: number;
  error_total: number;
  distribution: Record<string, number>;
  source_digest: string;
  source_mode: string;
  collected_at: string;
};
type Finding = {
  id: string;
  issue: string;
  scope: {
    appname: string;
    platform: string;
    begin_time: string;
    end_time: string;
  };
  unknowns: string[];
  symptoms: string;
  certainty: string;
  recommendation: string;
  evidence_refs: string[];
};
type Approval = {
  id: string;
  finding_id: string;
  summary: string;
  reason: string;
  validation_plan: string;
  rollback_plan: string;
  status: string;
  digest: string;
  execute_after: string;
  expires_at: string;
  parameters: { label: string };
  project_id: string;
};
const statusText: Record<string, string> = {
  pending: "待决策",
  approved: "已批准",
  rejected: "已拒绝",
  deferred: "已暂缓",
  needs_input: "待补充",
  executed: "已执行",
  rolled_back: "已回滚",
};
function useRows<T>(path: string) {
  const source = useData<T[]>(path);
  return {
    rows: source.data,
    error: source.error?.message,
    reload: source.refresh,
  };
}
function wallClock(value: string) {
  return value.replace("T", " ").slice(0, 19);
}
export function ReportReader({
  query,
  project,
  registry,
}: {
  query: URLSearchParams;
  project: string;
  registry: CapabilityManifest[];
}) {
  const [platform, setPlatform] = useState(query.get("platform") ?? ""),
    [app, setApp] = useState(query.get("app") ?? ""),
    [chosen, setChosen] = useState(query.get("report") ?? ""),
    [issue, setIssue] = useState("");
  const [begin, setBegin] = useState(query.get("begin") ?? ""),
    [end, setEnd] = useState(query.get("end") ?? "");
  const params = new URLSearchParams({ project_id: project });
  if (begin) params.set("begin", begin);
  if (end) params.set("end", end);
  if (platform) params.set("platform", platform);
  if (app) params.set("appname", app);
  const source = useRows<Report>(
    "extensions/dolphin-data/reports?" + params.toString(),
  );
  const report = source.rows?.find((r) => r.id === chosen) ?? source.rows?.[0];
  const findingId =
    query.get("report") === report?.id ? query.get("finding") : null;
  const findingData = useData<Finding>(
    findingId
      ? "extensions/dolphin-data/investigations/" +
          findingId +
          "?project_id=" +
          encodeURIComponent(project)
      : "",
  );
  const finding = findingData.data;
  const selection = useRef("");
  useEffect(() => {
    selection.current = report?.id ?? "";
    return () => {
      selection.current = "";
    };
  }, [report?.id]);
  const [message, setMessage] = useState(""),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    setMessage("");
    setIssue("");
  }, [report?.id]);
  async function investigate(e: FormEvent) {
    e.preventDefault();
    if (!report) return;
    setBusy(true);
    setMessage("");
    try {
      const spec = registry.find(
        (item) => item.id === "dolphin.investigations.from_report",
      );
      if (!spec) throw new Error("当前没有可用的调查能力");
      const receipt = await api<CapabilityInvocation>(
        "capability-invocations",
        {
          capability_id: spec.id,
          version: spec.version,
          project_id: project,
          input: { report_id: report.id, issue },
        },
      );
      if (receipt.result?.status !== "handled")
        throw new Error(receipt.result?.text ?? "原调用结果待核验");
      const candidate = receipt.result.data as unknown as Finding;
      if (selection.current === report.id) {
        const link = new URLSearchParams({
          tab: "reports",
          project,
          report: report.id,
          finding: candidate.id,
        });
        for (const [key, value] of [
          ["platform", platform],
          ["app", app],
          ["begin", begin],
          ["end", end],
        ])
          if (value) link.set(key, value);
        location.hash = "/knowledge?" + link.toString();
      }
    } catch (e) {
      setMessage(String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="module-stack">
      <Heading
        title="Dolphin 报表与调查"
        sub="按应用、平台和原始时间窗口核对只读采集结果。"
      />
      <div className="module-filters">
        <label>
          平台
          <select
            value={platform}
            onChange={(e) => setPlatform(e.target.value)}
          >
            <option value="">全部平台</option>
            <option value="android">Android</option>
            <option value="ios">iOS</option>
          </select>
        </label>
        <label>
          应用代码
          <input
            value={app}
            onChange={(e) => setApp(e.target.value.trim())}
            placeholder="全部应用"
          />
        </label>
        <label>
          窗口起点
          <input
            type="datetime-local"
            step="1"
            value={begin}
            onChange={(e) => setBegin(e.target.value)}
          />
        </label>
        <label>
          窗口终点
          <input
            type="datetime-local"
            step="1"
            value={end}
            onChange={(e) => setEnd(e.target.value)}
          />
        </label>
      </div>
      {source.error ? (
        <State kind="error" body={source.error} retry={source.reload} />
      ) : !source.rows ? (
        <State kind="loading" />
      ) : !report ? (
        <State kind="empty" title="此范围暂无报表" />
      ) : (
        <div className="module-split">
          <Panel>
            <h2>报表记录</h2>
            <div className="report-list">
              {source.rows.map((r) => (
                <button
                  className={
                    "report-row " + (r.id === report.id ? "selected" : "")
                  }
                  key={r.id}
                  onClick={() => setChosen(r.id)}
                >
                  <FileText size={17} />
                  <span>
                    {r.app_label} · {r.platform}
                    <small>{wallClock(r.end_time)}</small>
                  </span>
                  <ChevronRight size={14} />
                </button>
              ))}
            </div>
          </Panel>
          <div className="module-stack">
            <Panel>
              <Tag tone="jade">
                {report.source_mode === "live" ? "只读采集" : "历史回放"}
              </Tag>
              <h2>
                {report.app_label} · {report.platform}
              </h2>
              <p>
                {wallClock(report.begin_time)} 至 {wallClock(report.end_time)}
                （源端时间）
              </p>
              <div className="report-numbers">
                <div>
                  <small>事件总量</small>
                  <strong>{report.event_total.toLocaleString()}</strong>
                </div>
                <div>
                  <small>错误总数</small>
                  <strong>{report.error_total.toLocaleString()}</strong>
                </div>
              </div>
              <dl className="report-distribution">
                {Object.entries(report.distribution).map(([k, v]) => (
                  <div className="info" key={k}>
                    <dt>{k}</dt>
                    <dd>{v.toLocaleString()}</dd>
                  </div>
                ))}
              </dl>
              <details>
                <summary>证据与数据质量</summary>
                <p>
                  已复核应用范围、分类总和与错误率。统计结果可用于定位后续调查范围。
                </p>
                <small>来源 SHA-256</small>
                <code>{report.source_digest}</code>
                <small>
                  产物写入时间{" "}
                  {new Date(report.collected_at).toLocaleString("zh-CN")}
                </small>
              </details>
            </Panel>
            <Panel>
              <h2>从报表开始调查</h2>
              <form className="module-form" onSubmit={investigate}>
                <label>
                  待查问题
                  <input
                    required
                    maxLength={600}
                    value={issue}
                    onChange={(e) => setIssue(e.target.value)}
                    placeholder="输入需要核对的现象"
                  />
                </label>
                <button className="button primary" disabled={busy}>
                  {busy ? "核对中…" : "核对证据"}
                </button>
              </form>
              {findingData.error && (
                <State
                  kind="error"
                  body={findingData.error.message}
                  retry={findingData.refresh}
                />
              )}
              {finding && (
                <div className="finding-result">
                  <div className="section-head">
                    <h3>{finding.issue}</h3>
                    <Tag tone="amber">待补充证据</Tag>
                  </div>
                  <p>{finding.symptoms}</p>
                  <p>根因未知。{finding.recommendation}。</p>
                  <LogPanel
                    key={finding.id}
                    finding={finding.id}
                    report={report}
                    project={project}
                  />
                  <DecisionPanel
                    key={"intent-" + finding.id}
                    project={project}
                    finding={finding.id}
                  />
                  <ChangeHistory project={project} finding={finding.id} />
                </div>
              )}
              {message && <p role="alert">{message}</p>}
            </Panel>
          </div>
        </div>
      )}
    </div>
  );
}
type LogEntry = {
  id: string;
  timeline: { time: string; line: number; observation: string }[];
  ignored_lines: number;
};
function LogPanel({
  finding,
  report,
  project,
}: {
  finding: string;
  report: Report;
  project: string;
}) {
  const path =
    "extensions/dolphin-data/investigations/" + finding + "/log-evidence";
  const read = useRows<LogEntry>(
      path + "?project_id=" + encodeURIComponent(project),
    ),
    [input, setInput] = useState(""),
    [open, setOpen] = useState(false),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  async function add(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api(path, {
        project_id: project,
        platform: report.platform,
        appname: report.appname,
        excerpt: input,
      });
      setInput("");
      setOpen(false);
      read.reload();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="log-evidence">
      <details open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
        <summary>补充同范围日志证据</summary>
        <form className="module-form" onSubmit={add}>
          <label>
            来自 {report.app_label} / {report.platform} 的脱敏日志节选
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              required
              maxLength={64000}
              rows={4}
            />
          </label>
          <small>
            按报表时间窗提取已识别的播放、评分与音频事件，保留时间、原行号和语义。
          </small>
          <button className="button" disabled={busy}>
            提取时间线
          </button>
        </form>
        {error && <p role="alert">{error}</p>}
      </details>
      {read.error && <p role="alert">{read.error}</p>}
      {read.rows?.map((row) => (
        <div className="log-timeline" key={row.id}>
          <h4>证据时间线</h4>
          <ol>
            {row.timeline.map((n) => (
              <li key={n.line}>
                {n.time} · {n.observation}（第 {n.line} 行）
              </li>
            ))}
          </ol>
          <small>{row.ignored_lines} 行未纳入</small>
        </div>
      ))}
    </div>
  );
}
const intentNames: Record<string, string> = {
  monitor: "继续监测",
  no_change: "无需变更",
  need_more_evidence: "补充证据",
  unknown: "待定",
  propose_change: "建议变更",
};
type IntentRecord = {
  id: string;
  decision: string;
  reason: string;
  created_at: string;
};
function DecisionPanel({
  finding,
  project,
}: {
  finding: string;
  project: string;
}) {
  const path =
    "extensions/dolphin-data/investigations/" + finding + "/decisions";
  const read = useRows<IntentRecord>(
    path + "?project_id=" + encodeURIComponent(project),
  );
  const [decision, setDecision] = useState("monitor"),
    [reason, setReason] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const replay = useRef<{ payload: string; id: string } | null>(null);
  async function decide(e: FormEvent) {
    e.preventDefault();
    if (!reason.trim() || busy) return;
    setBusy(true);
    setError("");
    const body = { project_id: project, decision, reason: reason.trim() },
      payload = JSON.stringify(body);
    if (replay.current?.payload !== payload)
      replay.current = { payload, id: crypto.randomUUID() };
    try {
      await api(path, body, replay.current.id);
      replay.current = null;
      setReason("");
      read.reload();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="investigation-intent">
      <h3>调查后的处理决定</h3>
      <form className="module-form" onSubmit={decide}>
        <label>
          调查处理决定
          <select
            aria-label="调查处理决定"
            value={decision}
            onChange={(e) => setDecision(e.target.value)}
          >
            {Object.entries(intentNames).map(([key, name]) => (
              <option key={key} value={key}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label>
          调查决定依据
          <input
            maxLength={500}
            required
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
        </label>
        <button className="button" disabled={busy || !reason.trim()}>
          记录调查决定
        </button>
      </form>
      {error && <p role="alert">{error}</p>}
      {read.error && <p role="alert">{read.error}</p>}
      {read.rows?.map((r) => (
        <div key={r.id} className="intent-entry">
          <Tag>{intentNames[r.decision]}</Tag>
          <p>{r.reason}</p>
          <small>
            Owner · {new Date(r.created_at).toLocaleString("zh-CN")}
          </small>
        </div>
      ))}
    </div>
  );
}
function FindingEvidence({
  findingId,
  project,
}: {
  findingId: string;
  project: string;
}) {
  const [open, setOpen] = useState(false);
  const path = "extensions/dolphin-data/investigations/" + findingId;
  const finding = useData<Finding>(
    open ? path + "?project_id=" + encodeURIComponent(project) : "",
  );
  const logs = useRows<LogEntry>(
    open
      ? path + "/log-evidence?project_id=" + encodeURIComponent(project)
      : "",
  );
  return (
    <details
      className="approval-evidence"
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary>关联调查与证据</summary>
      {open && (
        <>
          {finding.data ? (
            <>
              <strong>{finding.data.issue}</strong>
              <p>{finding.data.symptoms}</p>
              <small>
                {finding.data.scope.appname} · {finding.data.scope.platform} ·{" "}
                {wallClock(finding.data.scope.begin_time)} 至{" "}
                {wallClock(finding.data.scope.end_time)}
              </small>
              <p>待核实：{finding.data.unknowns.join("、")}</p>
            </>
          ) : (
            <State
              kind={finding.error ? "error" : "loading"}
              body={finding.error?.message}
              retry={finding.error ? finding.refresh : undefined}
            />
          )}
          {logs.rows?.length ? (
            logs.rows.map((row) => (
              <ol key={row.id}>
                {row.timeline.map((n) => (
                  <li key={n.line}>
                    {n.time} · {n.observation}（第 {n.line} 行）
                  </li>
                ))}
              </ol>
            ))
          ) : logs.error ? (
            <p role="alert">{logs.error}</p>
          ) : logs.rows ? (
            <small>暂无附加日志证据</small>
          ) : null}
        </>
      )}
    </details>
  );
}
function Propose({
  finding,
  project,
  reload,
}: {
  finding: string;
  project: string;
  reload: () => void;
}) {
  const [message, setMessage] = useState(""),
    [busy, setBusy] = useState(false);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setMessage("");
    try {
      await api("extensions/dolphin-data/changes", {
        finding_id: finding,
        project_id: project,
        summary: f.get("summary"),
        reason: f.get("reason"),
        sandbox_label: f.get("label"),
        validation_plan: f.get("validation"),
        rollback_plan: f.get("rollback"),
        execute_after: new Date(String(f.get("start"))).toISOString(),
        expires_at: new Date(String(f.get("end"))).toISOString(),
      });
      reload();
    } catch (e) {
      setMessage(String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <details>
      <summary>提出开发沙盒变更</summary>
      <Panel>
        <form className="module-form" onSubmit={submit}>
          {(
            [
              ["summary", "变更摘要"],
              ["reason", "变更理由与收益"],
              ["label", "目标标签值"],
              ["validation", "验证计划"],
              ["rollback", "回滚计划"],
            ] as const
          ).map(([name, label]) => (
            <label key={name}>
              {label}
              <input name={name} required />
            </label>
          ))}
          <label>
            最早执行时间
            <input type="datetime-local" name="start" required />
          </label>
          <label>
            批准有效至
            <input type="datetime-local" name="end" required />
          </label>
          <button className="button primary" disabled={busy}>
            提交审批
          </button>
          {message && <p role="alert">{message}</p>}
        </form>
      </Panel>
    </details>
  );
}
function ApprovalItem({ p, reload }: { p: Approval; reload: () => void }) {
  const [reason, setReason] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  async function act(action: string) {
    setError("");
    setBusy(true);
    try {
      if (action === "execute" || action === "rollback")
        await api("extensions/dolphin-data/changes/" + p.id + "/" + action, {
          digest: p.digest,
        });
      else
        await api("approvals/" + p.id + "/decision", {
          digest: p.digest,
          decision: action,
          reason,
        });
      reload();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Panel>
      <div className="section-head">
        <h2>{p.summary}</h2>
        <Tag>{statusText[p.status] ?? p.status}</Tag>
      </div>
      <p>{p.reason}</p>
      <FindingEvidence findingId={p.finding_id} project={p.project_id} />
      <dl className="proposal-facts">
        {[
          ["风险 / 资源", "R2 · 开发库调查标签"],
          ["目标值", p.parameters.label],
          ["验证", p.validation_plan],
          ["回滚", p.rollback_plan],
          [
            "可执行窗口",
            new Date(p.execute_after).toLocaleString() +
              " — " +
              new Date(p.expires_at).toLocaleString(),
          ],
        ].map(([k, v]) => (
          <div key={k} className="info">
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      {["pending", "deferred", "needs_input"].includes(p.status) ? (
        <div className="module-form">
          <label>
            决策理由
            <input value={reason} onChange={(e) => setReason(e.target.value)} />
          </label>
          <div className="module-actions">
            {["approved", "rejected", "deferred", "needs_input"].map((v, i) => (
              <button
                key={v}
                className="button"
                disabled={busy || !reason.trim()}
                onClick={() => act(v)}
              >
                {["批准", "拒绝", "暂缓", "要求补充"][i]}
              </button>
            ))}
          </div>
        </div>
      ) : p.status === "approved" || p.status === "executed" ? (
        <button
          className="button"
          disabled={busy}
          onClick={() => act(p.status === "executed" ? "rollback" : "execute")}
        >
          {p.status === "executed" ? "回滚沙盒标签" : "执行沙盒变更"}
        </button>
      ) : null}
      {["executed", "rolled_back"].includes(p.status) && (
        <SandboxRelease proposal={p.id} executed={p.status === "executed"} />
      )}
      {error && <p role="alert">{error}</p>}
    </Panel>
  );
}
function ChangeHistory({
  project,
  finding,
}: {
  project: string;
  finding: string;
}) {
  const params = new URLSearchParams({
    project_id: project,
    finding_id: finding,
  });
  const source = useRows<Approval>("extensions/dolphin-data/changes?" + params);
  return (
    <div className="module-stack">
      <Propose project={project} finding={finding} reload={source.reload} />
      {source.rows?.map((row) => (
        <ApprovalItem key={row.id} p={row} reload={source.reload} />
      ))}
      {source.error && <p role="alert">{source.error}</p>}
    </div>
  );
}
