import { useEffect, useState, type FormEvent } from "react";
import { RefreshCw } from "lucide-react";
import { api, useData } from "./core-client";
import { useCommand } from "./Capabilities";
import { Action, Heading, Info, Panel, State, Tag } from "./ui";
import {
  DiscoveryHelp,
  ProfilePicker,
  dshProfilesPath,
  dshType,
  type DshDiscovery,
} from "./DshConnection";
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
  dsh_profile_id: string | null;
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

type Dependencies = {
  bots: { bot_id: string; bot_name: string; binding_id: string }[];
  tasks: { id: string; title: string }[];
  unsettled_sessions: number;
  has_history: boolean;
};

function RemoveConnection({
  id,
  refresh,
  cancel,
}: {
  id: string;
  refresh: () => void;
  cancel: () => void;
}) {
  const path = `agent-runtime/instances/${id}`;
  const usage = useData<Dependencies>(`${path}/dependencies`);
  const removal = useCommand(refresh);
  return (
    <section
      id={`remove-${id}`}
      className="connection-removal"
      aria-label="移除连接"
    >
      {usage.error ? (
        <State kind="error" body={usage.error.message} retry={usage.refresh} />
      ) : !usage.data ? (
        <p role="status">正在核对连接用途…</p>
      ) : (
        <>
          {usage.data.bots.length > 0 && (
            <>
              <p>请先为以下 Bot 换绑或解绑。</p>
              <ul>
                {usage.data.bots.map((bot) => (
                  <li key={bot.binding_id}>
                    <Action
                      to={`bots/${bot.bot_id}/studio?section=bindings&binding=${bot.binding_id}`}
                    >
                      {bot.bot_name} · 修改运行配置
                    </Action>
                  </li>
                ))}
              </ul>
            </>
          )}
          {usage.data.tasks.length > 0 && (
            <>
              <p>请先处理以下任务。</p>
              <ul>
                {usage.data.tasks.map((task) => (
                  <li key={task.id}>
                    <Action to={`tasks/${task.id}`}>{task.title}</Action>
                  </li>
                ))}
              </ul>
            </>
          )}
          {usage.data.unsettled_sessions > 0 && (
            <p>还有 {usage.data.unsettled_sessions} 个会话需要结束或核验。</p>
          )}
          {!usage.data.bots.length &&
            !usage.data.tasks.length &&
            !usage.data.unsettled_sessions && (
              <>
                <p>
                  {usage.data.has_history
                    ? "移除后保留原聊天与审计，日常列表和新绑定将隐藏此连接。"
                    : "此连接没有引用，可以删除登记。"}
                </p>
                <p>
                  移除仅处理 PAO 登记。DSH Desktop 保留其插件、工作区和会话。
                </p>
                <button
                  type="button"
                  className="button"
                  disabled={removal.busy}
                  onClick={async () => {
                    if (!(await removal.command(path, {}, "DELETE")))
                      usage.refresh();
                  }}
                >
                  确认移除连接
                </button>
              </>
            )}
        </>
      )}
      {removal.error && <p role="alert">{removal.error}</p>}
      <button className="button" type="button" onClick={cancel}>
        取消
      </button>
    </section>
  );
}

function InstanceCard({
  instance,
  type,
  provider,
  refresh,
  discovery,
  refreshDiscovery,
}: {
  instance: RuntimeInstance;
  type: AgentType | undefined;
  provider: AgentProvider | undefined;
  refresh: () => void;
  discovery?: DshDiscovery;
  refreshDiscovery: () => void;
}) {
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState("");
  const [expiredAt, setExpiredAt] = useState<string>();
  const [profileId, setProfileId] = useState("");
  const [removing, setRemoving] = useState(false);
  const state = useCommand(refresh);
  const dsh = instance.agent_type_id === dshType;
  const profile = discovery?.profiles.find(
    (item) => item.id === instance.dsh_profile_id,
  );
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
          {(!dsh || !instance.enabled) && (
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
              {instance.enabled ? "停用连接" : "启用连接"}
            </button>
          )}
          <button
            className="button"
            type="button"
            aria-expanded={removing}
            aria-controls={`remove-${instance.id}`}
            onClick={() => setRemoving(!removing)}
          >
            移除连接
          </button>
        </div>
      </div>
      {removing && (
        <RemoveConnection
          id={instance.id}
          refresh={refresh}
          cancel={() => setRemoving(false)}
        />
      )}
      {(error || state.error) && (
        <p className="runtime-health-error" role="alert">
          {error || state.error}
        </p>
      )}
      {dsh &&
        !instance.dsh_profile_id &&
        discovery &&
        (discovery.profiles.length ? (
          <form
            className="module-form"
            onSubmit={(event) => {
              event.preventDefault();
              if (profileId)
                void state
                  .command("agent-runtime/dsh/connections", {
                    profile_id: profileId,
                    legacy_instance_id: instance.id,
                  })
                  .then((result) => {
                    if (result) refreshDiscovery();
                  });
            }}
          >
            <ProfilePicker
              profiles={discovery.profiles}
              value={profileId}
              onChange={setProfileId}
              disabled={state.busy}
            />
            <button
              type="submit"
              className="button"
              disabled={!profileId || state.busy}
            >
              关联旧连接
            </button>
          </form>
        ) : (
          <DiscoveryHelp discovery={discovery} retry={refreshDiscovery} />
        ))}
      {dsh &&
        instance.dsh_profile_id &&
        status === "unavailable" &&
        !profile &&
        discovery && (
          <DiscoveryHelp
            discovery={discovery}
            profileId={instance.dsh_profile_id}
            retry={() => {
              refreshDiscovery();
              void checkHealth();
            }}
          />
        )}
      {profile && (
        <p className="muted">
          {profile.name} · 桥接 {profile.plugin_version}
        </p>
      )}
      <details>
        <summary>连接详情</summary>
        <dl className="runtime-instance-info">
          <Info label="提供方">{provider?.display_name ?? "—"}</Info>
          <Info label="Agent 类型">
            {type?.display_name ?? instance.agent_type_id}
          </Info>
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
      </details>
    </Panel>
  );
}

export default function RuntimeRegistry({ returnTo }: { returnTo: string | null }) {
  const providers = useData<AgentProvider[]>("agent-runtime/providers");
  const types = useData<AgentType[]>("agent-runtime/types");
  const instances = useData<RuntimeInstance[]>("agent-runtime/instances");
  const discovery = useData<DshDiscovery>(
    instances.data?.some((item) => item.agent_type_id === dshType)
      ? dshProfilesPath
      : "",
  );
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
      <Heading
        title="运行连接"
        sub="检测或移除连接。在 Bot 的运行配置中选择 DSH Desktop。"
      >
        {returnTo && <Action to={returnTo}>返回 Bot 配置</Action>}
      </Heading>
      {error ? (
        <Panel>
          <State kind="error" body={error.message} retry={refresh} />
        </Panel>
      ) : !providers.data || !types.data || !instances.data ? (
        <Panel>
          <State kind="loading" title="正在读取运行连接" />
        </Panel>
      ) : instances.data.length === 0 ? (
        <Panel>
          <State kind="empty" title="暂无运行连接" />
          <Action to="organization">前往组织成员</Action>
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
              discovery={discovery.data}
              refreshDiscovery={discovery.refresh}
            />
          );
        })
      )}
      {types.data?.some((item) => item.id !== dshType) && (
        <Panel className="other-agent-registration">
          <details>
            <summary>登记其他本机 Agent</summary>
            <form
              className="module-form"
              onSubmit={(event) => void register(event)}
            >
              <label>
                Agent 类型
                <select name="type" required defaultValue="">
                  <option value="">请选择</option>
                  {types.data
                    .filter((item) => item.id !== dshType)
                    .map((item) => (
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
          </details>
        </Panel>
      )}
    </div>
  );
}
