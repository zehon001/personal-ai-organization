import { useState } from "react";
import Assets from "./Assets";
import GrowthAutomation from "./GrowthAutomation";
import { capabilityUI, Extensions } from "./CapabilityUIRegistry";
import { useCommand } from "./Capabilities";
import {
  useData,
  type CapabilityManifest,
  type LocalBot,
  type ProjectChoice,
} from "./core-client";
import { Action, Heading, Info, Panel, State, Tag } from "./ui";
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
  reload,
}: {
  value: Approval;
  memberName?: string;
  reload: () => void;
}) {
  const [reason, setReason] = useState("");
  const state = useCommand(reload);
  return (
    <Panel>
      <div className="section-head">
        <h2>{value.summary}</h2>
        <Tag>{statusNames[value.status] ?? value.status}</Tag>
      </div>
      <p>{value.reason}</p>
      <p>
        {value.risk} · {value.project_id ?? "组织范围"} · {value.action}
      </p>
      <p>
        <code>
          {value.resource_type} · {value.resource_id}
          {value.resource_version && " · v" + value.resource_version}
        </code>
      </p>
      <p>
        {new Date(value.execute_after).toLocaleString()} 至{" "}
        {new Date(value.expires_at).toLocaleString()}
      </p>
      <dl>
        <Info label="受批主体">
          {value.bot_id
            ? memberName
              ? <><span>{memberName}</span><code>{value.bot_id}</code></>
              : <code>{value.bot_id}</code>
            : "组织所有者"}
        </Info>
        <Info label="审批参数">
          {Object.keys(value.parameters).length ? (
            <pre className="approval-parameters">
              {JSON.stringify(value.parameters, null, 2)}
            </pre>
          ) : "无附加参数"}
        </Info>
      </dl>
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
      {state.error && <p role="alert">{state.error}</p>}
    </Panel>
  );
}

function Approvals({ id }: { id?: string }) {
  const approvals = useData<Approval[]>(id ? "" : "approvals", 4000);
  const one = useData<Approval>(id ? "approvals/" + id : "");
  const members = useData<LocalBot[]>("bots?include_archived=true");
  const rows = id ? one.data && [one.data] : approvals.data;
  const error = id ? one.error : approvals.error;
  const reload = id ? one.refresh : approvals.refresh;
  return (
    <div className="module-stack">
      <Heading title="组织审批" sub="核对动作范围、参数和执行窗口。" />
      {error ? (
        <State kind="error" body={error.message} retry={reload} />
      ) : !rows ? (
        <State kind="loading" />
      ) : rows.length ? (
        rows.map((value) => (
          <ApprovalCard
            key={value.id}
            value={value}
            memberName={members.data?.find((member) => member.id === value.bot_id)?.display_name}
            reload={reload}
          />
        ))
      ) : (
        <State kind="empty" title="暂无审批票据" />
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
          onClick={() => navigate("assets")}
        >
          知识记录
        </button>
        {tabs.map(([key, item]) => (
          <button
            type="button"
            className={"button " + (key === tab ? "primary" : "")}
            key={key}
            onClick={() => navigate(key)}
          >
            {item.title}
          </button>
        ))}
        <button
          type="button"
          className={"button " + (tab === "integrations" ? "primary" : "")}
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
      ) : catalog.loading ? (
        <State kind="loading" title="正在读取能力目录" />
      ) : (
        !catalog.error && <State kind="empty" title="此范围暂无可用能力" />
      )}
      {catalog.error && (
        <State
          kind="error"
          body={catalog.error.message}
          retry={catalog.refresh}
        />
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
