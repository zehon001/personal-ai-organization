import { useState } from "react";
import {
  dshPermissionNames,
  organizationScopeName,
  useData,
  type AgentSession,
  type RuntimePreview,
  type ThreadAgentSession,
} from "./core-client";
import { href } from "./data";
import type { Catalog, ConnectionInstance } from "./DshConnection";
import type { Directory } from "./RuntimeBindingPanel";
import { Info, Tag } from "./ui";

const agentNames: Record<string, string> = {
  "dsh.desktop": "DSH Desktop",
  "codex.app_server": "Codex",
  "pao.turn_based": "受控逐轮",
};

const agentName = (id?: string | null) =>
  id ? (agentNames[id] ?? id) : "待选择";
const permissionName = (mode?: string | null) =>
  mode ? (dshPermissionNames[mode] ?? mode) : "待选择";
const modelName = (model?: string | null, provider?: string | null) =>
  model ? [model, provider].filter(Boolean).join(" · ") : "待选择";

export function runtimeSettings(botId: string, projectId: string | null) {
  const params = new URLSearchParams({
    section: "bindings",
    view: "published",
  });
  if (projectId) params.set("project", projectId);
  return href(`bots/${botId}/studio?${params}`);
}

export function preflightPath(
  botId: string,
  projectId: string | null,
  purpose: "chat" | "task" = "chat",
) {
  const params = new URLSearchParams({ purpose });
  if (projectId) params.set("project_id", projectId);
  return `bots/${botId}/agent-runtime-preflight?${params}`;
}

export function FixedAgentConfiguration({
  session,
  accepted,
}: {
  session: ThreadAgentSession;
  accepted?: boolean;
}) {
  return (
    <>
      <dl className="agent-config-values">
        <Info label="Agent">
          {agentName(session.agent_type ?? session.runtime_adapter)}
        </Info>
        <Info label="连接 Profile">{session.connection ?? "待选择"}</Info>
        <Info label="模型">{modelName(session.model, session.provider)}</Info>
        <Info label="推理强度">
          {session.reasoning ?? (session.model ? "未提供档位" : "待选择")}
        </Info>
        <Info label="原生权限">
          {permissionName(session.permission_snapshot?.permission)}
        </Info>
        <Info label="运行版本">
          {session.binding_name && session.binding_version
            ? `${session.binding_name} · v${session.binding_version}`
            : (session.runtime_binding_version_id ?? "待选择")}
        </Info>
        <Info label="会话固定配置">
          {session.profile_version
            ? `角色 v${session.profile_version}`
            : "角色已固定"}{" "}
          · 上下文第 {session.generation} 代
        </Info>
      </dl>
      {session.native_configuration_confirmed ? (
        <p className="agent-confirmation">
          <Tag tone="jade">原生模型与权限已确认</Tag>
          {(accepted ?? !!session.native_turn_accepted_at) ? (
            <small>原生轮次已接收 · 推理档取自轮次提交值</small>
          ) : (
            <small>等待原生轮次 · 推理档待提交</small>
          )}
        </p>
      ) : (
        <p className="agent-confirmation">
          <Tag>
            {session.agent_type === "pao.turn_based"
              ? "受控逐轮"
              : "等待原生确认"}
          </Tag>
        </p>
      )}
    </>
  );
}

export function AgentConfigurationComparison({
  botId,
  projectId,
  purpose = "chat",
  session,
}: {
  botId: string;
  projectId: string | null;
  purpose?: "chat" | "task";
  session?: ThreadAgentSession | null;
}) {
  const saved = useData<Directory>(`bots/${botId}/agent-runtime-bindings`);
  const preferences = saved.data?.preferences?.[purpose];
  const primary = saved.data?.bindings?.find(
    (item) => item.id === preferences?.default_binding_id,
  );
  const backup = saved.data?.bindings?.find(
    (item) => item.id === preferences?.backup_binding_id,
  );
  const instances = useData<ConnectionInstance[]>(
    primary ? "agent-runtime/instances" : "",
  );
  const instance = instances.data?.find(
    (item) => item.id === primary?.runtime_instance_id,
  );
  const config = primary?.version.native_configuration;
  const configuredModel =
    typeof config?.model === "string" ? config.model : null;
  const dsh = instance?.agent_type_id === "dsh.desktop";
  const catalog = useData<Catalog>(
    dsh && primary && configuredModel !== "dsh-default"
      ? `agent-runtime/instances/${primary.runtime_instance_id}/configuration`
      : "",
  );
  const chosenModel = catalog.data?.choices.model?.find(
    (option) => option.value === configuredModel,
  );
  const preflight = useData<RuntimePreview>(
    preflightPath(botId, projectId, purpose),
  );
  const next = preflight.data;
  const scope = projectId ?? organizationScopeName;
  const applies =
    primary &&
    primary.enabled &&
    primary.version.purposes.includes(purpose) &&
    (projectId === null
      ? primary.version.allow_organization
      : primary.version.project_ids.includes(projectId));
  const different =
    session?.runtime_binding_version_id &&
    next?.binding_version_id &&
    (session.runtime_binding_version_id !== next.binding_version_id ||
      session.model !== next.model ||
      session.provider !== next.provider ||
      session.reasoning !== next.reasoning);

  return (
    <div className="agent-config-comparison" aria-label="运行配置对照">
      <section aria-label="已保存配置">
        <h4>已保存配置</h4>
        {saved.error ? (
          <p role="alert">{saved.error.message}</p>
        ) : primary ? (
          <>
            <dl className="agent-config-values">
              <Info label="默认绑定">
                {primary.version.display_name} · v
                {primary.version.version_number}
              </Info>
              <Info label="Agent">{agentName(instance?.agent_type_id)}</Info>
              <Info label="连接 Profile">
                {instance?.display_name ?? "暂未读取"}
              </Info>
              <Info label="模型">
                {dsh
                  ? configuredModel === "dsh-default"
                    ? "跟随 Profile 默认模型"
                    : (chosenModel?.label ?? "固定模型（目录暂未读取）")
                  : (configuredModel ?? "跟随连接默认")}
              </Info>
              <Info label="推理强度">
                {String(
                  config?.thinking_level ??
                    (configuredModel === "dsh-default"
                      ? "跟随 Profile 默认档"
                      : "使用模型默认档"),
                )}
              </Info>
              <Info label="原生权限">
                {permissionName(String(config?.native_permission ?? ""))}
              </Info>
              {backup && (
                <Info label="备用绑定">
                  {backup.version.display_name} · v
                  {backup.version.version_number}
                </Info>
              )}
            </dl>
            {!applies && <small>默认绑定当前无法用于此范围。</small>}
          </>
        ) : (
          <p>{saved.loading ? "正在读取…" : "尚未保存默认运行绑定。"}</p>
        )}
        <a href={runtimeSettings(botId, projectId)}>打开运行配置</a>
      </section>
      <section aria-label="下次新执行预检">
        <h4>下次新执行预检</h4>
        <small>
          {scope} · {purpose === "chat" ? "聊天" : "任务"}
        </small>
        {preflight.error || next?.error ? (
          <p role="alert">{preflight.error?.message ?? next?.error?.message}</p>
        ) : next?.binding_id ? (
          <dl className="agent-config-values">
            <Info label="选路">
              {next.selected_by === "backup" ? "备用" : "默认"} ·{" "}
              {next.binding_name} · v{next.binding_version}
            </Info>
            <Info label="Agent">{agentName(next.agent_type)}</Info>
            <Info label="连接 Profile">{next.connection}</Info>
            <Info label="模型">{modelName(next.model, next.provider)}</Info>
            <Info label="推理强度">{next.reasoning ?? "未提供档位"}</Info>
            <Info label="原生权限">{permissionName(next.permission)}</Info>
          </dl>
        ) : (
          <p role="status">正在核对可用配置…</p>
        )}
        {next?.default_error && (
          <p>默认不可用 · {next.default_error.message}</p>
        )}
        {next && (
          <small>
            核对时间 {new Date(next.observed_at).toLocaleTimeString("zh-CN")}
          </small>
        )}
        <button
          type="button"
          className="text-action"
          disabled={preflight.loading}
          onClick={() => {
            saved.refresh();
            instances.refresh();
            catalog.refresh();
            preflight.refresh();
          }}
        >
          重新预检
        </button>
      </section>
      <section aria-label="本次固定与实际">
        <h4>本次固定与实际</h4>
        {different && (
          <p>当前上下文仍沿用固定配置。建立新上下文后会重新选路。</p>
        )}
        {session ? (
          <FixedAgentConfiguration session={session} />
        ) : (
          <p>等待首轮建立上下文。</p>
        )}
      </section>
    </div>
  );
}

export function AgentRunConfiguration({
  sessionId,
  projectId,
  compare = false,
  accepted,
}: {
  sessionId: string;
  projectId: string | null;
  compare?: boolean;
  accepted?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const session = useData<AgentSession>(
    open ? `agent-sessions/${sessionId}` : "",
    open ? 5000 : 0,
  );
  return (
    <details
      className="agent-run-configuration"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>本次运行配置</summary>
      {session.error ? (
        <p role="alert">{session.error.message}</p>
      ) : session.data ? (
        compare ? (
          <AgentConfigurationComparison
            botId={session.data.bot_id}
            projectId={projectId}
            purpose="task"
            session={session.data}
          />
        ) : (
          <FixedAgentConfiguration session={session.data} accepted={accepted} />
        )
      ) : open ? (
        <p role="status">正在读取本次运行配置…</p>
      ) : null}
    </details>
  );
}
