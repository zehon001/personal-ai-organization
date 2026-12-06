import { AgentRunConfiguration } from "./AgentConfiguration";
import { useEffect, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  CalendarClock,
  ChevronRight,
  ListTodo,
  MessageCirclePlus,
  Plus,
} from "lucide-react";
import RichText from "./RichText";
import { href } from "./data";
import {
  Action,
  Avatar,
  Heading,
  Info,
  Panel,
  Section,
  State,
  Tag,
} from "./ui";
import {
  api,
  agentLifecycleEvents,
  useData,
  type LocalBot,
  type Task,
  type EventItem,
} from "./core-client";
import { cacheUsage, executionEventName } from "./AgentPanels";
import ProfilePanel from "./ProfilePanel";
import { CapabilityReceipt, TaskCreator } from "./Capabilities";
import { Pending, botDisplay, statusName, time } from "./local-display";
import { projectFromQuery } from "./project-scope";

interface SummaryApproval {
  id: string;
  summary: string;
  status: string;
  project_id: string | null;
  action: string;
}
const holds = [
  "blocked",
  "waiting_for_input",
  "unknown_outcome",
  "waiting_approval",
  "failed",
];
function taskActivity(task: Task) {
  return ["running", "assigned", "queued", "retrying"].includes(task.status);
}

export function LocalOverview() {
  const reg = useData<LocalBot[]>("bots?include_archived=true", 10000),
    jobs = useData<Task[]>("tasks", 5000);
  const members = reg.data?.filter((bot) => bot.lifecycle !== "archived");
  const activity = useData<
    {
      bot_id: string;
      chats: number;
      tasks: number;
      waiting: number;
      uncertain: number;
      interrupted: number;
      runtime_online: boolean;
      worker_online: boolean;
    }[]
  >("organization/agent-activity", 4000);
  const decisions = useData<SummaryApproval[]>(
    "approvals?status=pending",
    8000,
  );
  const summary = useData<{ pending: number }>(
    "approvals/summary",
    8000,
  );
  const projects = useData<{ id: string; title: string }[]>("projects");
  const [selectedProject, setSelectedProject] = useState("");
  const project = projects.data?.find((p) => p.id === selectedProject) ?? projects.data?.[0];
  const readCards = useData<
    { id: string; version_id: string; title: string; status: string }[]
  >(project ? "knowledge/experience-cards?project_id=" + encodeURIComponent(project.id) : "", 12000);
  const pending = decisions.data?.filter((p) => p.status === "pending") ?? [];
  const running = jobs.data?.filter((t) => t.status === "running") ?? [],
    waiting = jobs.data?.filter((t) => holds.includes(t.status)) ?? [];
  const completed = (jobs.data ?? [])
    .filter((t) => t.status === "completed")
    .sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at));
  const ownerOf = (t: Task) =>
    reg.data?.find((b) => b.id === t.assignee_bot_id)?.display_name ??
    "未找到成员";
  const projectTitle = (id: string) => projects.data?.find((item) => item.id === id)?.title ?? id;
  function row(t: Task) {
    return (
      <a className="list-row" key={t.id} href={href("tasks/" + t.id)}>
        <ListTodo size={17} />
        <div className="grow">
          <strong>{t.title}</strong>
          <small>
            {ownerOf(t)} · {projectTitle(t.project_id)}
          </small>
        </div>
        <Tag tone={holds.includes(t.status) ? "amber" : "jade"}>
          {statusName(t.status)}
        </Tag>
      </a>
    );
  }
  const metrics = [
    {
      label: "组织成员",
      value: members?.length,
      to: "organization",
      note: "已登记成员",
    },
    {
      label: "执行中任务",
      value: jobs.data ? running.length : undefined,
      to: "tasks?status=running",
      note: "已进入运行状态",
    },
    {
      label: "待我决策",
      value: summary.data?.pending,
      to: "approvals",
      note: summary.error ? "暂时无法读取审批总数" : "待决策审批",
    },
    {
      label: "已完成任务",
      value: jobs.data ? completed.length : undefined,
      to: "tasks?status=completed",
      note: "可查看运行记录与交付物",
    },
  ];
  return (
    <>
      <Heading title="组织总览" sub="本地工作区的成员协作、阻塞、决策与交付。">
        <Action primary to="chat" icon={MessageCirclePlus}>
          打开聊天
        </Action>
      </Heading>
      {members?.length === 0 && <Panel>
        <Section title="开始设置组织" />
        <div className="actions">
          <Action primary to="projects">创建项目</Action>
          <Action to={"bots/new/studio?" + new URLSearchParams({ return: "overview", ...(project ? { project: project.id } : {}) })}>新建 Bot</Action>
          <Action to="settings">查看可选演示包</Action>
        </div>
      </Panel>}
      <div className="metrics">
        {metrics.map((m) => (
          <a className="metric" href={href(m.to)} key={m.label}>
            <div className="metric-top">
              {m.label}
              <ArrowRight size={15} />
            </div>
            <strong>{m.value ?? "—"}</strong>
            <small>{m.note}</small>
          </a>
        ))}
      </div>
      <div className="overview-mid">
        <Panel>
          <Section title="成员正在处理" to="organization" />
          {members && jobs.data ? (
            members.map((b) => {
              const work = jobs.data!.filter(
                (t) =>
                  t.assignee_bot_id === b.id &&
                  (taskActivity(t) || holds.includes(t.status)),
              );
              const state = activity.data?.find((a) => a.bot_id === b.id);
              const label = !state
                ? "读取中"
                : state.chats
                  ? "聊天中"
                  : state.tasks
                    ? "执行中"
                    : state.waiting
                      ? "等待处理"
                      : state.uncertain
                        ? "待核验"
                        : state.interrupted
                          ? "已中断"
                          : !state.runtime_online || !state.worker_online
                            ? "离线"
                            : "空闲";
              const first = work.find((t) => t.status === "running") ?? work[0];
              return (
                <a
                  className="list-row"
                  key={b.id}
                  href={href(
                    first ? "tasks/" + first.id : "organization/" + b.id,
                  )}
                >
                  <Avatar bot={botDisplay(b)} />
                  <div className="grow">
                    <strong>{b.display_name}</strong>
                    <small>
                      {first
                        ? first.title +
                          (work.length > 1
                            ? " · 共 " + work.length + " 项"
                            : "")
                        : "暂无在办任务"}
                      {state &&
                        (state.chats > 0 || state.tasks > 0) &&
                        ` · ${state.chats} 个聊天 / ${state.tasks} 项任务`}
                    </small>
                  </div>
                  <Tag tone={first ? "blue" : "jade"}>
                    {b.lifecycle === "active" ? label : statusName(b.lifecycle)}
                  </Tag>
                </a>
              );
            })
          ) : (
            <Pending
              error={reg.error ?? jobs.error}
              retry={() => {
                reg.refresh();
                jobs.refresh();
              }}
            />
          )}
        </Panel>
        <Panel>
          <Section title="需要你处理" to="approvals" />
          {decisions.data ? (
            pending.slice(0, 3).map((p) => (
              <a className="list-row" key={p.id} href={href("approvals/" + p.id)}>
                <div className="grow">
                  <strong>{p.summary}</strong>
                  <small>{p.project_id ? projectTitle(p.project_id) : "组织范围"} · {p.action}</small>
                </div>
                <Tag tone="amber">待决策</Tag>
              </a>
            ))
          ) : (
            <Pending error={decisions.error} retry={decisions.refresh} />
          )}
          {waiting.slice(0, 4).map(row)}
          {jobs.data &&
            decisions.data &&
            !waiting.length &&
            !pending.length && (
              <State
                kind="empty"
                title="当前没有待处理事项"
                body="需要补充输入、核对结果或审批的工作会显示在这里。"
              />
            )}
        </Panel>
      </div>
      <div className="overview-bottom">
        <Panel>
          <Section title="最近交付" to="tasks?status=completed" />
          {jobs.data ? (
            completed.length ? (
              completed.slice(0, 4).map(row)
            ) : (
              <State kind="empty" title="尚无完成任务" />
            )
          ) : (
            <Pending error={jobs.error} retry={jobs.refresh} />
          )}
        </Panel>
        <Panel>
          <Section title="知识进展" to={project ? `knowledge?project=${encodeURIComponent(project.id)}` : "knowledge"} />
          {project && <label>项目<select value={project.id} onChange={(e) => setSelectedProject(e.target.value)}>
            {projects.data?.map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}
          </select></label>}
          {!project && projects.data ? <State kind="empty" title="暂无可访问项目" /> : readCards.data ? (
            readCards.data.length ? (
              readCards.data.slice(0, 3).map((c) => (
                <a
                  className="list-row"
                  href={href(project ? `knowledge?project=${encodeURIComponent(project.id)}` : "knowledge")}
                  key={c.version_id}
                >
                  <div className="grow">
                    <strong>{c.title}</strong>
                    <small>经验卡片版本</small>
                  </div>
                  <Tag>{statusName(c.status)}</Tag>
                </a>
              ))
            ) : (
              <State
                kind="empty"
                title="暂无经验版本"
                body="当前项目登记经验候选后会显示在此处。"
              />
            )
          ) : (
            <Pending error={readCards.error} retry={readCards.refresh} />
          )}
        </Panel>
      </div>
    </>
  );
}
export function LocalOrg({ detail }: { detail: string }) {
  const reg = useData<LocalBot[]>("bots?include_archived=true"),
    record = reg.data?.find((b) => b.id === detail);
  const members = reg.data?.filter((bot) => bot.lifecycle !== "archived");
  return (
    <>
      <Heading
        title={record?.display_name ?? "组织成员"}
        sub={record?.description ?? "本地服务登记的成员与当前版本。"}
      >
        {!record && (
          <Action to="bots/new/studio" primary icon={Plus}>
            新建 Bot
          </Action>
        )}
      </Heading>
      {!reg.data ? (
        <Panel>
          <Pending error={reg.error} retry={reg.refresh} />
        </Panel>
      ) : detail && !record ? (
        <State kind="missing" title="成员不可用" body="请从成员列表选择可访问的成员。"
          actions={<Action to="organization">返回成员列表</Action>} />
      ) : record ? (
        <ProfilePanel key={record.id} bot={record} refresh={reg.refresh} />
      ) : !members?.length ? (
        <State kind="empty" title="还没有可用的 Bot" body="新建 Bot 后可以续办角色发布、项目访问和运行配置。" />
      ) : (
        <div className="org-grid">
          {members?.map((b) => (
            <a
              key={b.id}
              className="panel org-card"
              href={href("organization/" + b.id)}
            >
              <div>
                <Avatar bot={botDisplay(b)} />
                <Tag tone={b.lifecycle === "active" ? "jade" : b.lifecycle === "paused" ? "amber" : ""}>{statusName(b.lifecycle)}</Tag>
              </div>
              <h2>{b.display_name}</h2>
              <p>{b.description}</p>
              <footer>
                查看成员资料
                <ArrowRight size={15} />
              </footer>
            </a>
          ))}
        </div>
      )}
      {!detail && reg.data?.some((bot) => bot.lifecycle === "archived") && <Panel>
        <details>
          <summary>已归档成员</summary>
          {reg.data.filter((bot) => bot.lifecycle === "archived").map((bot) => (
            <a className="list-row" key={bot.id} href={href("organization/" + bot.id)}>
              <span className="grow">{bot.display_name}</span>
              <span>查看历史</span>
            </a>
          ))}
        </details>
      </Panel>}
    </>
  );
}
function TaskActions({ task, refresh }: { task: Task; refresh: () => void }) {
  const [reason, setReason] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const commands: [string, string][] = [];
  const runState = task.runs?.at(-1);
  const cannotInterrupt =
    task.status === "running" &&
    runState?.dispatched &&
    runState.interrupt_supported === false;
  if (
    [
      "draft",
      "queued",
      "assigned",
      "running",
      "waiting_for_input",
      "waiting_approval",
      "blocked",
      "retrying",
    ].includes(task.status) &&
    !cannotInterrupt
  )
    commands.push(["cancel", "取消任务"]);
  const confirmed = runState?.agent_invocation_status === "completed";
  if (
    task.status === "failed" &&
    task.retryable &&
    (confirmed || task.attempt < 3)
  )
    commands.push(["retry", confirmed ? "重新交付" : "重试"]);
  const needsReceipt =
    task.status === "unknown_outcome" &&
    task.execution_mode === "agent_runtime";
  if (needsReceipt) commands.push(["reconcile", "核验原回执"]);
  const needsInput =
    task.status === "waiting_for_input" &&
    !!task.requirements?.input_question &&
    !task.requirements.input_answer;
  if (!commands.length && !needsInput)
    return cannotInterrupt ? <p>当前实例不支持中断，原任务继续执行。</p> : null;
  async function run(action: string) {
    setBusy(true);
    setError("");
    try {
      await api(
        "tasks/" + task.id + "/" + action,
        action === "input"
          ? { text: reason }
          : action === "reconcile"
            ? {
                outcome: "verified_receipt",
                receipt_checksum: reason.trim(),
                reason: "核验原调用",
              }
            : { reason },
      );
      refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="stack-form">
      <label>
        {needsInput
          ? task.requirements?.input_question
          : needsReceipt
            ? "原回执 SHA-256"
            : "操作理由"}
        <input
          value={reason}
          maxLength={400}
          onChange={(e) => setReason(e.target.value)}
        />
      </label>
      <div className="actions">
        {needsInput && (
          <button
            className="button primary"
            disabled={busy || !reason.trim()}
            onClick={() => run("input")}
          >
            提交补充信息
          </button>
        )}
        {commands.map(([cmd, label]) => (
          <button
            key={cmd}
            disabled={
              busy ||
              !reason.trim() ||
              (cmd === "reconcile" && !/^[a-f0-9]{64}$/.test(reason.trim()))
            }
            className="button"
            onClick={() => run(cmd)}
          >
            {label}
          </button>
        ))}
      </div>
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
export function LocalTasks({
  detail,
  query,
}: {
  detail: string;
  query: URLSearchParams;
}) {
  const jobs = useData<Task[]>(detail ? "" : "tasks", 4000),
    entry = useData<Task>(detail ? "tasks/" + detail : "", 2000),
    history = useData<EventItem[]>(
      detail ? "tasks/" + detail + "/timeline" : "",
      2000,
    );
  const refreshTask = entry.refresh;
  const refreshTimeline = history.refresh;
  useEffect(() => {
    if (!detail) return;
    const stream = new EventSource(`/api/v1/tasks/${detail}/stream`);
    let refresh = 0;
    function schedule() {
      if (refresh) return;
      refresh = window.requestAnimationFrame(() => {
        refresh = 0;
        refreshTask();
        refreshTimeline();
      });
    }
    stream.onopen = schedule;
    for (const kind of [
      ...agentLifecycleEvents,
      "agent.output_delta",
      "agent.tool_started",
      "agent.tool_completed",
      "task.waiting_approval",
      "task.waiting_for_input",
      "task.completed",
      "task.cancelled",
      "task.failed",
    ])
      stream.addEventListener(kind, schedule);
    return () => {
      stream.close();
      window.cancelAnimationFrame(refresh);
    };
  }, [detail, refreshTask, refreshTimeline]);
  const list = jobs.data?.filter(
    (t) =>
      (!query.get("status") || t.status === query.get("status")) &&
      (!query.get("bot") || t.assignee_bot_id === query.get("bot")) &&
      (!query.get("project") || t.project_id === query.get("project")) &&
      (!query.get("risk") || t.risk_level === query.get("risk")),
  );
  const people = useData<LocalBot[]>("bots?include_archived=true");
  const taskProjects = useData<{id: string; title: string}[]>("projects");
  const taskProjectName = (id: string) => taskProjects.data?.find((item) => item.id === id)?.title ?? id;
  const goals = useData<
    {
      id: string;
      title: string;
      objective: string;
      source_message_id: string | null;
      source_conversation_id: string | null;
      status: string;
      project_id: string;
    }[]
  >("requests");
  const t = entry.data,
    source = goals.data?.find((r) => r.id === t?.request_id);
  const ownerName = (id: string) =>
    people.data?.find((b) => b.id === id)?.display_name ?? id;
  const [kind, setKind] = useState("任务列表");
  function setFilter(name: string, value: string) {
    const next = new URLSearchParams(query);
    if (value) next.set(name, value);
    else next.delete(name);
    location.hash = "/tasks" + (next.size ? "?" + next : "");
  }

  return (
    <>
      {detail && (
        <a className="back" href={href("tasks")}>
          <ArrowLeft size={14} />
          任务列表
        </a>
      )}
      <Heading
        title={t?.title ?? "需求与任务"}
        sub={detail ? "查看持久化任务与实际事件。" : "本地工作区已登记的任务。"}
      />
      {detail ? (
        <Panel className="article">
          {t ? (
            <>
              <div className="article-meta">
                <Tag tone="jade">{statusName(t.status)}</Tag>
                {taskProjectName(t.project_id)}
              </div>
              <h2>任务目标</h2>
              <p>{t.objective}</p>
              <dl>
                <Info label="风险">{t.risk_level}</Info>
                {t.error_message && (
                  <Info label="最近状态说明">{t.error_message}</Info>
                )}
                <Info label="负责人">{ownerName(t.assignee_bot_id)}</Info>
                {t.requirements?.input_answer && (
                  <Info label="已补充的信息">
                    {t.requirements.input_answer}
                  </Info>
                )}
                <Info label="所属需求">{source?.title ?? t.request_id}</Info>
                {source?.source_conversation_id && (
                  <Info label="引用来源">
                    <a
                      href={href(
                        "chat/" +
                          source.source_conversation_id +
                          (source.source_message_id
                            ? "?message=" + source.source_message_id
                            : ""),
                      )}
                    >
                      查看来源消息
                    </a>
                  </Info>
                )}
                <Info label="前置依赖">
                  {t.dependency_ids?.join("、") || "无"}
                </Info>
                <Info label="产物">
                  {t.artifacts?.map((a) => a.name).join("、") || "暂无"}
                </Info>
              </dl>
              <h2>验收条件</h2>
              <ul>
                {t.acceptance_criteria.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
              {t.artifacts?.map((a) => (
                <details key={a.id}>
                  <summary>打开交付物 · {a.name}</summary>
                  <RichText text={a.content} />
                  <small className="digest">SHA-256 · {a.checksum}</small>
                </details>
              ))}
              {t.runs?.map((r) => (
                <details key={r.id}>
                  <summary>
                    运行记录 · {r.runtime_source ?? r.runtime_adapter}
                  </summary>
                  <p>
                    {statusName(r.status)} · Profile {r.profile_version_id}
                  </p>
                  {r.pao_session_id && (
                    <dl>
                      <Info label="PAO 会话">{r.pao_session_id}</Info>
                      <Info label="绑定版本">
                        {r.runtime_binding_version_id ?? "待选择"}
                      </Info>
                      <Info label="原调用">{r.agent_invocation_id}</Info>
                      {r.agent_invocation_status === "completed" && (
                        <Info label="模型用量">
                          {cacheUsage(r.cost_metadata?.cached_input_tokens)}
                        </Info>
                      )}
                    </dl>
                  )}
                  {r.pao_session_id && <AgentRunConfiguration sessionId={r.pao_session_id} projectId={t.project_id} compare />}
                  {r.capability_invocation_id && <CapabilityReceipt id={r.capability_invocation_id} />}
                </details>
              ))}
              <TaskActions
                task={t}
                refresh={() => {
                  entry.refresh();
                  history.refresh();
                }}
              />
              <h2>事件时间线</h2>
              {history.data ? (
                <div className="timeline">
                  {history.data.map((e) => (
                    <div key={e.event_id}>
                      <small>{time(e.occurred_at)}</small>
                      <strong>{executionEventName(e.event_type)}</strong>
                    </div>
                  ))}
                </div>
              ) : (
                <Pending error={history.error} retry={history.refresh} />
              )}
            </>
          ) : (
            <Pending error={entry.error} retry={entry.refresh} />
          )}
        </Panel>
      ) : (
        <Panel>
          <TaskCreator key={JSON.stringify(projectFromQuery(query))} initialProject={projectFromQuery(query)}
            onCreated={(id) => { location.hash = "/tasks/" + id; }} />
          <div className="tabs">
            {["任务列表", "需求列表"].map((k) => (
              <button
                className={k === kind ? "active" : ""}
                key={k}
                onClick={() => setKind(k)}
              >
                {k}
              </button>
            ))}
          </div>
          {kind === "任务列表" && (
            <div className="filters">
              <label>
                状态
                <select
                  aria-label="任务状态"
                  value={query.get("status") ?? ""}
                  onChange={(e) => setFilter("status", e.target.value)}
                >
                  <option value="">全部状态</option>
                  {[
                    "draft",
                    "queued",
                    "assigned",
                    "running",
                    "waiting_for_input",
                    "waiting_approval",
                    "blocked",
                    "retrying",
                    "unknown_outcome",
                    "completed",
                    "failed",
                    "cancelled",
                  ].map((k) => (
                    <option value={k} key={k}>
                      {statusName(k)}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                负责人
                <select
                  aria-label="任务负责人"
                  value={query.get("bot") ?? ""}
                  onChange={(e) => setFilter("bot", e.target.value)}
                >
                  <option value="">全部成员</option>
                  {people.data
                    ?.filter((b) => b.lifecycle !== "archived")
                    .map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.display_name}
                      </option>
                    ))}
                </select>
              </label>
              <label>
                项目
                <select
                  aria-label="任务项目"
                  value={query.get("project") ?? ""}
                  onChange={(e) => setFilter("project", e.target.value)}
                >
                  <option value="">全部项目</option>
                  {[...new Set(jobs.data?.map((t) => t.project_id))].map(
                    (v) => (
                      <option key={v} value={v}>{taskProjectName(v)}</option>
                    ),
                  )}
                </select>
              </label>
              <label>
                风险
                <select
                  aria-label="任务风险"
                  value={query.get("risk") ?? ""}
                  onChange={(e) => setFilter("risk", e.target.value)}
                >
                  <option value="">全部风险</option>
                  {["R0", "R1", "R2", "R3"].map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </select>
              </label>
              {query.size > 0 && <Action to="tasks">清除筛选</Action>}
            </div>
          )}
          {kind === "需求列表" ? (
            goals.data ? (
              goals.data.length ? (
                goals.data.map((r) => (
                  <details className="goal-row" key={r.id}>
                    <summary>
                      {r.title}
                      <Tag>{statusName(r.status)}</Tag>
                    </summary>
                    <p>{r.objective}</p>
                    <small>{taskProjectName(r.project_id)}</small>
                    {jobs.data
                      ?.filter((t) => t.request_id === r.id)
                      .map((t) => (
                        <a
                          className="list-row"
                          key={t.id}
                          href={href("tasks/" + t.id)}
                        >
                          <ListTodo size={16} />
                          {t.title} · {statusName(t.status)}
                        </a>
                      ))}
                  </details>
                ))
              ) : (
                <State kind="empty" title="暂无需求"
                  body="展开本页的创建表单，从项目目标开始记录需求。" />
              )
            ) : (
              <Pending error={goals.error} retry={goals.refresh} />
            )
          ) : list ? (
            list.length ? (
              list.map((t) => (
                <a key={t.id} href={href("tasks/" + t.id)} className="list-row">
                  <ListTodo size={19} />
                  <div className="grow">
                    <strong>{t.title}</strong>
                    <small>
                      {ownerName(t.assignee_bot_id)} · {taskProjectName(t.project_id)} ·{" "}
                      {t.risk_level}
                    </small>
                  </div>
                  <Tag>{statusName(t.status)}</Tag>
                  <ChevronRight size={15} />
                </a>
              ))
            ) : (
              <State kind="empty"
                title={query.size ? "没有符合筛选的任务" : "暂无任务"}
                body={query.size ? "调整筛选条件可查看其他任务。" : "可在聊天中引用消息为任务，也可从本页创建。"}
                actions={query.size ? <Action to="tasks">查看全部任务</Action> : <Action to="chat">打开聊天</Action>} />
            )
          ) : (
            <Pending error={jobs.error} retry={jobs.refresh} />
          )}
        </Panel>
      )}
    </>
  );
}
export function LocalActivity() {
  const list = useData<EventItem[]>("events");
  return (
    <>
      <Heading title="组织动态" sub="从本地事件记录查看组织活动。" />
      <Panel>
        <Section title="事件流" />
        {list.data ? (
          list.data.length ? (
            list.data.map((e) => (
              <div key={e.event_id} className="list-row">
                <CalendarClock size={18} />
                <div className="grow">
                  <strong>{e.event_type}</strong>
                  <small>
                    {e.aggregate_type} · {e.aggregate_id}
                  </small>
                </div>
                <small>{time(e.occurred_at)}</small>
              </div>
            ))
          ) : (
            <State kind="empty" title="暂无组织活动"
              body="项目、聊天和任务的操作会在此留下记录。"
              actions={<Action to="projects">打开项目</Action>} />
          )
        ) : (
          <Pending error={list.error} retry={list.refresh} />
        )}
      </Panel>
    </>
  );
}
