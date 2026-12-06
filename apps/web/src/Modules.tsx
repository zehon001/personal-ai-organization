import { useEffect, useState } from "react";
import { Pending } from "./local-display";
import Assets from "./Assets";
import GrowthAutomation from "./GrowthAutomation";
import { capabilityUI, Extensions } from "./CapabilityUIRegistry";
import { CommandFeedback, useCommand } from "./Capabilities";
import {
  useData,
  type CapabilityManifest,
  type LocalBot,
  type ProjectChoice,
} from "./core-client";
import { Action, Feedback, Heading, Info, Panel, State, Tag } from "./ui";
import { ProjectScopeNotice, projectFromQuery, projectScope } from "./project-scope";
import "./modules.css";

type Approval = {
  id: string;
  summary: string;
  reason: string;
  status: string;
  digest: string;
  action: string;
  resource_type: string;
  resource_id: string;
  resource_version: string | null;
  project_id: string | null;
  bot_id: string | null;
  parameters: Record<string, unknown>;
  risk: string;
  execute_after: string;
  expires_at: string;
};
const decisions = {
  approved: "批准",
  rejected: "拒绝",
  deferred: "暂缓",
  needs_input: "要求补充",
};
const statusNames: Record<string, string> = {
  pending: "待决策",
  approved: "已批准",
  rejected: "已拒绝",
  deferred: "已暂缓",
  needs_input: "待补充",
  executed: "已执行",
  rolled_back: "已回滚",
};

function ApprovalCard({
  value,
  memberName,
  projectName,
  reload,
}: {
  value: Approval;
  memberName?: string;
  projectName?: string;
  reload: () => void;
}) {
  const [reason, setReason] = useState("");
  const [copied, setCopied] = useState<"done" | "error">();
  const state = useCommand(reload);
  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(undefined), 4800);
    return () => window.clearTimeout(timer);
  }, [copied]);
  async function copy() {
    try {
      await navigator.clipboard.writeText(JSON.stringify(value, null, 2));
      setCopied("done");
    } catch {
      setCopied("error");
    }
  }
  return (
    <Panel>
      <div className="section-head">
        <h2>{value.summary}</h2>
        <Tag>{statusNames[value.status] ?? value.status}</Tag>
      </div>
      <p>{value.reason}</p>
      <dl className="approval-details">
        <Info label="项目">{projectName ?? (value.project_id ? "项目范围" : "组织范围")}</Info>
        <Info label="申请成员">{memberName ?? (value.bot_id ? "成员" : "组织所有者")}</Info>
        <Info label="风险">{value.risk}</Info>
        <Info label="执行窗口">
          {new Date(value.execute_after).toLocaleString("zh-CN")} 至{" "}
          {new Date(value.expires_at).toLocaleString("zh-CN")}
        </Info>
      </dl>
      <details className="approval-diagnostics">
        <summary>原始记录与审批参数</summary>
        <dl>
          <Info label="动作"><code>{value.action}</code></Info>
          <Info label="资源">
            <code>{value.resource_type} · {value.resource_id}{value.resource_version && " · v" + value.resource_version}</code>
          </Info>
          {value.project_id && <Info label="项目标识"><code>{value.project_id}</code></Info>}
          {value.bot_id && <Info label="成员标识"><code>{value.bot_id}</code></Info>}
          <Info label="审批参数">
            {Object.keys(value.parameters).length ? (
              <pre className="approval-parameters">{JSON.stringify(value.parameters, null, 2)}</pre>
            ) : "无附加参数"}
          </Info>
        </dl>
        <button className="button" type="button" onClick={() => void copy()}>复制原始记录</button>
      </details>
      {["pending", "deferred", "needs_input"].includes(value.status) && (
        <div className="module-form">
          <label>
            决策理由
            <input value={reason} onChange={(e) => setReason(e.target.value)} />
          </label>
          <div className="module-actions">
            {Object.entries(decisions).map(([decision, label]) => (
              <button
                key={decision}
                type="button"
                className="button"
                disabled={state.busy || !reason.trim()}
                onClick={() =>
                  void state.command(`approvals/${value.id}/decision`, {
                    decision,
                    reason,
                    digest: value.digest,
                  })
                }
              >
                {label}
              </button>
            ))}
          </div>
        </div>
      )}
      <CommandFeedback state={state} success="审批决定已确认。" />
      {copied && <Feedback toast kind={copied === "done" ? "success" : "error"}
        dismiss={() => setCopied(undefined)}>{copied === "done" ? "已复制审批记录。" : "复制失败，可在详情中选择文本复制。"}</Feedback>}
    </Panel>
  );
}

function Approvals({ id }: { id?: string }) {
  const approvals = useData<Approval[]>(id ? "" : "approvals", 4000);
  const one = useData<Approval>(id ? "approvals/" + id : "");
  const members = useData<LocalBot[]>("bots?include_archived=true");
  const projects = useData<ProjectChoice[]>("projects");
  const rows = id ? one.data && [one.data] : approvals.data;
  const error = id ? one.error : approvals.error;
  const reload = id ? one.refresh : approvals.refresh;
  return (
    <div className="module-stack">
      <Heading title="组织审批" sub="核对动作范围、参数和执行窗口。" />
      {error ? (
        <Pending error={error} retry={reload} actions={id && <Action to="approvals">返回审批列表</Action>} />
      ) : !rows ? (
        <State kind="loading" />
      ) : rows.length ? (
        rows.map((value) => (
          <ApprovalCard
            key={value.id}
            value={value}
            memberName={members.data?.find((member) => member.id === value.bot_id)?.display_name}
            projectName={projects.data?.find((project) => project.id === value.project_id)?.title}
            reload={reload}
          />
        ))
      ) : (
        <State kind="empty" title="暂无审批票据" body="需要确认的任务和能力操作会在此生成票据。"
          actions={<Action to="tasks">查看需求与任务</Action>} />
      )}
    </div>
  );
}

function KnowledgeModules({ query, skills }: { query: URLSearchParams; skills: boolean }) {
  const catalog = useData<CapabilityManifest[]>("capabilities");
  const projects = useData<ProjectChoice[]>("projects");
  const tab = query.get("tab") ?? "assets";
  const tabs = Object.entries(capabilityUI).filter(([key]) =>
    catalog.data?.some((spec) => spec.ui_key === key),
  );
  const component = tabs.find(([key]) => key === tab)?.[1];
  const scope = projectScope(projects, projectFromQuery(query));
  const project = scope.kind === "ready" ? scope.project : undefined;
  function navigate(key: string, nextProject?: string) {
    const newQuery = new URLSearchParams(query);
    if (!skills) newQuery.set("tab", key);
    if (nextProject) {
      newQuery.set("project", nextProject);
      if (nextProject !== project?.id) newQuery.delete("version");
    }
    location.hash = (skills ? "/skills?" : "/knowledge?") + newQuery.toString();
  }
  return (
    <div className="module-stack">
      {skills ? <Heading title="Skills" sub="创建只读字段投影，管理发布版本、成员采用和执行回执。" /> : <div className="module-tabs">
        <button
          type="button"
          className={"button " + (tab === "assets" ? "primary" : "")}
          aria-pressed={tab === "assets"}
          onClick={() => navigate("assets")}
        >
          知识记录
        </button>
        {tabs.map(([key, item]) => (
          <button
            type="button"
            className={"button " + (key === tab ? "primary" : "")}
            aria-pressed={key === tab}
            key={key}
            onClick={() => navigate(key)}
          >
            {item.title}
          </button>
        ))}
        <button
          type="button"
          className={"button " + (tab === "integrations" ? "primary" : "")}
          aria-pressed={tab === "integrations"}
          onClick={() => navigate("integrations")}
        >
          可选集成
        </button>
        <Action to={project ? `skills?project=${encodeURIComponent(project.id)}` : "skills"}>Skills</Action>
      </div>}
      {(skills || tab !== "integrations") && (
        <label>
          项目
          <select
            value={project?.id ?? ""}
            disabled={scope.kind === "loading" || scope.kind === "error" || !projects.data?.length}
            onChange={(e) => navigate(tab, e.target.value)}
          >
            <option value="" disabled>请选择项目</option>
            {projects.data?.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title}
              </option>
            ))}
          </select>
        </label>
      )}
      {!skills && tab === "integrations" ? (
        <Extensions onChange={catalog.refresh} />
      ) : !project ? (
        <ProjectScopeNotice scope={scope} retry={projects.refresh} hasProjects={!!projects.data?.length} />
      ) : skills || tab === "assets" ? (
        <Assets key={JSON.stringify([skills, project.id, query.get("bot")])} page={skills ? "skills" : "knowledge"}
          knowledgeProject={project.id} selectedVersionId={query.get("version") ?? undefined} initialBot={query.get("bot") ?? undefined} />
      ) : component && catalog.data ? (
        <component.Panel
          key={project.id + tab}
          query={query}
          project={project.id}
          registry={catalog.data}
          uiKey={tab}
        />
      ) : !catalog.data && !catalog.error ? (
        <State kind="loading" title="正在读取能力目录" />
      ) : (
        !catalog.error && <State kind="empty" title="此范围暂无可用能力" />
      )}
      {catalog.error && (
        <Pending error={catalog.error} retry={catalog.refresh} />
      )}
    </div>
  );
}

export default function Modules({
  page,
  detail,
  query,
}: {
  page: string;
  detail?: string;
  query: URLSearchParams;
}) {
  if (page === "approvals") return <Approvals id={detail} />;
  if (page === "growth" || page === "automations")
    return <GrowthAutomation page={page} />;
  if (page === "memory") return <Assets page="memory" />;
  return <KnowledgeModules query={query} skills={page === "skills"} />;
}
