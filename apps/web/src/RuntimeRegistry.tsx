import { useEffect, useState, type FormEvent } from "react";
import { ArrowLeft, RefreshCw } from "lucide-react";
import { api, useData } from "./core-client";
import { useCommand } from "./Capabilities";
import { Action, Heading, Info, Panel, State, Tag } from "./ui";
import "./runtime-registry.css";

type AgentProvider = { id: string; display_name: string };
type AgentType = {
  id: string;
  provider_id: string;
  display_name: string;
};

type RuntimeInstance = {
  id: string;
  agent_type_id: string;
  adapter_id: string;
  display_name: string;
  enabled: boolean;
  revision: number;
  declared_capabilities: Record<string, boolean>;
  effective_capabilities: Record<string, boolean | null>;
  health: {
    status: "ready" | "unavailable" | "unknown";
    reason: string | null;
    observed_at: string | null;
    expires_at: string | null;
    observed_capabilities: Record<string, boolean>;
    observed_permission_modes: string[] | null;
    error: { code: string; message: string } | null;
  };
};

const statuses = { ready: "可用", unavailable: "暂不可用", unknown: "未知" };
const reasons: Record<string, string> = {
  not_checked: "尚未检测此实例。",
  disabled: "此实例已停用。",
  expired: "观测已过期，请重新检测。",
  disconnected: "无法连接实例，请检查运行器服务。",
  no_models: "实例已连接，当前没有可用模型。",
  timeout: "检测超时，请稍后重试。",
  probe_failed: "未能读取运行器状态，请重试。",
};
const capabilityNames: Record<string, string> = {
  turn_based: "逐轮执行",
  native_session: "原生会话",
  native_workspace: "原生工作区",
  session_inspection: "核验原生会话",
  session_close: "关闭原生会话",
  reconcile: "查询原调用回执",
  permission_update: "原地更新权限",
  native_attachments: "原生附件",
  streaming: "流式输出",
  resume: "续接原生会话",
  interrupt: "中断运行",
  working_directory: "指定工作目录",
  model_override: "选择模型",
  permission_mode: "配置原生权限模式",
  read_only: "只读执行",
  file_tools: "文件工具",
  tool_events: "工具事件",
  token_usage: "回报 Token 用量",
  file_input: "文件输入",
  vision: "图像输入",
  structured_output: "结构化输出",
  approval_policy: "原生审批策略",
};
const observationTime = new Intl.DateTimeFormat("zh-CN", {
  dateStyle: "short",
  timeStyle: "medium",
});

function Capability({ value }: { value?: boolean | null }) {
  return (
    <Tag tone={value === true ? "jade" : undefined}>
      {value == null ? "未观测" : value ? "支持" : "不支持"}
    </Tag>
  );
}

function InstanceCard({
  instance,
  type,
  provider,
  refresh,
}: {
  instance: RuntimeInstance;
  type: AgentType | undefined;
  provider: AgentProvider | undefined;
  refresh: () => void;
}) {
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState("");
  const [expiredAt, setExpiredAt] = useState<string>();
  const state = useCommand(refresh);
  const { health } = instance;
  const expiry = health.expires_at;
  useEffect(() => {
    if (!expiry || health.status === "unknown") return;
    const timer = window.setTimeout(
      () => setExpiredAt(expiry),
      Math.max(0, Date.parse(expiry) - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [expiry, health.status]);
  const expired = health.reason === "expired" || expiry === expiredAt;
  const permissionModes = expired ? null : health.observed_permission_modes;
  const probeError = expired ? null : health.error;
  const status = expired ? "unknown" : health.status;
  const reason = expired ? "expired" : health.reason;
  const statusText = !instance.enabled
    ? "已停用"
    : reason === "not_checked"
      ? "未检测"
      : statuses[status];

  async function checkHealth() {
    setChecking(true);
    setError("");
    try {
      await api(`agent-runtime/instances/${instance.id}/health`);
      refresh();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setChecking(false);
    }
  }

  return (
    <Panel className="runtime-instance">
      <div className="runtime-instance-header">
        <div>
          <h2>{instance.display_name}</h2>
          <div className="runtime-health" role="status">
            <Tag
              tone={
                status === "ready"
                  ? "jade"
                  : status === "unavailable"
                    ? "amber"
                    : undefined
              }
            >
              {statusText}
            </Tag>
            {probeError ? (
              <span>
                {probeError.message} <code>{probeError.code}</code>
              </span>
            ) : reason && reasons[reason] ? (
              <span>{reasons[reason]}</span>
            ) : null}
          </div>
        </div>
        <div className="module-actions">
          <button
            className="button"
            type="button"
            disabled={checking || !instance.enabled}
            onClick={() => void checkHealth()}
          >
            <RefreshCw size={16} aria-hidden="true" />
            {checking ? "检测中…" : "检测连接"}
          </button>
          <button
            type="button"
            className="button"
            disabled={state.busy}
            onClick={() =>
              void state.command(
                `agent-runtime/instances/${instance.id}/enabled`,
                {
                  enabled: !instance.enabled,
                  expected_revision: instance.revision,
                  reason: "运行实例管理",
                },
                "PUT",
              )
            }
          >
            {instance.enabled ? "停用实例" : "启用实例"}
          </button>
        </div>
      </div>
      {(error || state.error) && (
        <p className="runtime-health-error" role="alert">
          {error || state.error}
        </p>
      )}
      <dl className="runtime-instance-info">
        <Info label="提供方">{provider?.display_name ?? "—"}</Info>
        <Info label="Agent 类型">
          {type?.display_name ?? instance.agent_type_id}
        </Info>
        <Info label="Adapter">{instance.adapter_id}</Info>
        <Info label="最近观测">
          {health.observed_at ? (
            <time dateTime={health.observed_at}>
              {observationTime.format(new Date(health.observed_at))}
            </time>
          ) : (
            "—"
          )}
        </Info>
        <Info label="可选原生权限模式">
          {instance.declared_capabilities.permission_mode === false
            ? "不支持"
            : permissionModes
              ? permissionModes.join("、") || "无可选模式"
              : "未观测"}
        </Info>
      </dl>
      <table className="runtime-capabilities" aria-label="实例能力">
        <thead>
          <tr>
            <th scope="col">能力</th>
            <th scope="col">声明</th>
            <th scope="col">观测</th>
            <th scope="col">实际可用</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(instance.declared_capabilities).map(
            ([key, declared]) => (
              <tr key={key}>
                <th scope="row">{capabilityNames[key] ?? key}</th>
                <td>
                  <Capability value={declared} />
                </td>
                <td>
                  <Capability
                    value={expired ? null : health.observed_capabilities[key]}
                  />
                </td>
                <td>
                  <Capability
                    value={
                      expired && declared
                        ? null
                        : instance.effective_capabilities[key]
                    }
                  />
                </td>
              </tr>
            ),
          )}
        </tbody>
      </table>
    </Panel>
  );
}

export default function RuntimeRegistry() {
  const providers = useData<AgentProvider[]>("agent-runtime/providers");
  const types = useData<AgentType[]>("agent-runtime/types");
  const instances = useData<RuntimeInstance[]>("agent-runtime/instances");
  const error = providers.error ?? types.error ?? instances.error;
  const registration = useCommand(instances.refresh);

  async function register(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    const created = await registration.command("agent-runtime/instances", {
      agent_type_id: values.get("type"),
      instance_key: values.get("key"),
      display_name: values.get("name"),
    });
    if (created) form.reset();
  }

  function refresh() {
    providers.refresh();
    types.refresh();
    instances.refresh();
  }

  return (
    <div className="runtime-registry">
      <Heading title="运行目录">
        <Action to="plugins" icon={ArrowLeft}>
          返回插件
        </Action>
      </Heading>
      {types.data && (
        <Panel>
          <h2>登记本机运行实例</h2>
          <form
            className="module-form"
            onSubmit={(event) => void register(event)}
          >
            <label>
              Agent 类型
              <select name="type" required defaultValue="">
                <option value="">请选择</option>
                {types.data.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.display_name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              实例标识
              <input name="key" pattern="[a-z][a-z0-9\-]{1,63}" required />
            </label>
            <label>
              显示名称
              <input name="name" required maxLength={200} />
            </label>
            <button className="button primary" disabled={registration.busy}>
              登记实例
            </button>
            {registration.error && <p role="alert">{registration.error}</p>}
          </form>
        </Panel>
      )}
      {error ? (
        <Panel>
          <State kind="error" body={error.message} retry={refresh} />
        </Panel>
      ) : !providers.data || !types.data || !instances.data ? (
        <Panel>
          <State kind="loading" title="正在读取运行目录" />
        </Panel>
      ) : instances.data.length === 0 ? (
        <Panel>
          <State kind="empty" title="尚未登记运行实例" />
        </Panel>
      ) : (
        instances.data.map((instance) => {
          const type = types.data?.find(
            (entry) => entry.id === instance.agent_type_id,
          );
          return (
            <InstanceCard
              key={instance.id}
              instance={instance}
              type={type}
              provider={providers.data?.find(
                (entry) => entry.id === type?.provider_id,
              )}
              refresh={instances.refresh}
            />
          );
        })
      )}
    </div>
  );
}
