import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, dshPermissionNames, useData, type ProjectChoice, type RuntimePreferences } from "./core-client";
import { Action, Info, State, Tag } from "./ui";

export const dshType = "dsh.desktop";
export const dshProfilesPath = "agent-runtime/dsh/profiles";

export type DshProfile = {
  id: string;
  name: string;
  directory: string;
  plugin_version: string;
  runtime_instance_id: string | null;
};
export type DshDiscovery = {
  profiles: DshProfile[];
  issues: {
    profile_id: string | null;
    code: string;
    message: string;
    action: string;
  }[];
  marketplace: string;
};
export type ConnectionInstance = {
  id: string;
  display_name: string;
  agent_type_id?: string;
  dsh_profile_id?: string | null;
  enabled: boolean;
};
type Model = {
  value: string;
  label: string;
  provider?: string;
  thinking_levels: string[];
};
export type DshSetting = {
  adapter_config_version: 1;
  model: string;
  provider: string | null;
  thinking_level: string | null;
  native_permission: string;
};
type DshBinding = {
  id: string;
  enabled: boolean;
  version: {
    display_name: string;
    version_number: number;
    purposes: string[];
  };
};
type DshSavePreview = {
  preferences: RuntimePreferences;
  scope_version_id: string | null;
  current_configuration: DshSetting | null;
  allow_organization: boolean;
  project_ids: string[];
  pending_task_count: number;
};
export type Catalog = {
  choices: {
    model?: Model[];
    native_permission?: string[];
    default_model_label?: string | null;
    default_reasoning?: string | null;
  };
};

export const connectDsh = (profile: string, legacy?: string) =>
  api<ConnectionInstance>("agent-runtime/dsh/connections", {
    profile_id: profile,
    ...(legacy ? { legacy_instance_id: legacy } : {}),
  });

export function ProfilePicker({
  profiles,
  value,
  onChange,
  disabled,
}: {
  profiles: DshProfile[];
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
}) {
  return (
    <label className="runtime-binding-choice">
      DSH Profile
      <select
        value={value}
        onChange={(event) => onChange(event.target.value)}
        disabled={disabled}
      >
        <option value="">选择 DSH Profile</option>
        {profiles.map((profile) => (
          <option key={profile.id} value={profile.id}>
            {profile.name} · {profile.directory} · 桥接 {profile.plugin_version}
          </option>
        ))}
      </select>
    </label>
  );
}

export function DiscoveryHelp({
  discovery,
  profileId,
  retry,
}: {
  discovery: DshDiscovery;
  profileId?: string;
  retry: () => void;
}) {
  const issues = discovery.issues.filter(
    (issue) =>
      !profileId || !issue.profile_id || issue.profile_id === profileId,
  );
  return (
    <div className="dsh-connection-status" role="status">
      {issues.length ? (
        issues.map((issue) => (
          <p key={`${issue.profile_id}:${issue.code}`}>
            <strong>{issue.message}</strong> {issue.action}
          </p>
        ))
      ) : (
        <p>此 DSH Profile 当前未发布桥接。请打开相应 Profile，再检测一次。</p>
      )}
      <div className="actions">
        <button className="button" type="button" onClick={retry}>
          重新检测
        </button>
        {issues.some(({ code }) =>
          ["bridge/not-found", "bridge/version"].includes(code),
        ) && (
          <a
            className="button"
            href={discovery.marketplace}
            target="_blank"
            rel="noreferrer"
          >
            DSH 正式市场索引
          </a>
        )}
      </div>
    </div>
  );
}

function DshSettingsForm({
  botId,
  instanceId,
  preview,
  bindings,
  projects,
  previewLoading,
  refreshPreview,
  refreshCatalog,
  catalog,
  allowed,
  profile,
  disabled,
  saved,
  dirtyChanged,
}: {
  botId: string;
  instanceId: string;
  preview: DshSavePreview;
  bindings: DshBinding[];
  projects: ProjectChoice[];
  previewLoading: boolean;
  refreshPreview: () => void;
  refreshCatalog: () => void;
  catalog: Catalog;
  allowed: readonly string[];
  profile: DshProfile;
  disabled: boolean;
  saved: () => void;
  dirtyChanged?: (dirty: boolean) => void;
}) {
  const { choices } = catalog;
  const models = choices.model ?? [];
  const permissionChoices = (choices.native_permission ?? []).filter((mode) =>
    allowed.includes(mode),
  );
  const previous = preview.current_configuration;
  const initialModel = String(previous?.model ?? models[0]?.value ?? "");
  const initialReasoning = String(previous?.thinking_level ?? "");
  const initialPermission = String(previous?.native_permission ?? "read-only");
  const [model, setModel] = useState(initialModel);
  const [reasoning, setReasoning] = useState(initialReasoning);
  const [permission, setPermission] = useState(initialPermission);
  const [baseline, setBaseline] = useState({
    model: initialModel,
    reasoning: initialReasoning,
    permission: initialPermission,
  });
  const [confirmed, setConfirmed] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const key = useRef<{ body: string; key: string } | null>(null);
  const selected = models.find((item) => item.value === model);
  const levels = selected?.thinking_levels ?? [];
  const high = permission === "danger-full-access";
  const dirty =
    model !== baseline.model ||
    reasoning !== baseline.reasoning ||
    permission !== baseline.permission;
  useEffect(() => {
    dirtyChanged?.(dirty);
    return () => dirtyChanged?.(false);
  }, [dirty, dirtyChanged]);
  const { chat, task } = preview.preferences;
  function bindingName(id: string | null, purpose: "chat" | "task") {
    if (!id) return "未设置";
    const binding = bindings.find((item) => item.id === id);
    if (!binding) return "已登记，正在读取名称";
    const { version } = binding;
    const warning = binding.enabled && version.purposes.includes(purpose) ? "" : "（当前用途不可用）";
    return `${version.display_name} · v${version.version_number}${warning}`;
  }
  const scopes = [
    ...(preview.allow_organization ? ["组织聊天"] : []),
    ...preview.project_ids.map((id) => projects.find((item) => item.id === id)?.title ?? "项目访问待核验"),
  ];

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (disabled || saving || previewLoading || !selected || (high && !confirmed)) return;
    const body = {
      runtime_instance_id: instanceId,
      expected_preferences_revision: chat.revision,
      expected_scope_version_id: preview.scope_version_id,
      native_configuration: {
        adapter_config_version: 1,
        model,
        provider: selected?.provider ?? null,
        thinking_level: reasoning || null,
        native_permission: permission,
      } satisfies DshSetting,
      confirm_high_permission: confirmed,
    };
    const signature = JSON.stringify(body);
    if (signature !== key.current?.body)
      key.current = { body: signature, key: crypto.randomUUID() };
    setSaving(true);
    setError("");
    try {
      await api(
        `bots/${botId}/dsh-configuration`,
        body,
        key.current?.key,
        "PUT",
      );
      key.current = null;
      setBaseline({ model, reasoning, permission });
      saved();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="binding-editor" onSubmit={(event) => void save(event)}>
      <div role="status">
        <Tag tone="jade">已连接</Tag> {profile.name}
      </div>
      <fieldset className="binding-editor" disabled={disabled || saving}>
        <legend>聊天运行配置</legend>
        {(!selected || (reasoning && !levels.includes(reasoning))) && (
          <p role="status">
            {selected ? "所选推理档已不可用。请选择目录中的档位或使用默认档。" : "所选模型当前不可用。请刷新目录或重新选择。"}
          </p>
        )}
        <button type="button" className="text-action" onClick={refreshCatalog}>刷新模型目录</button>
        <label>
          模型
          <select
            value={model}
            onChange={(event) => {
              setModel(event.target.value);
              setReasoning("");
            }}
          >
            {!selected && (
              <option value={model} disabled>
                {model ? "已保存模型不可用" : "暂无可用模型"}
              </option>
            )}
            {models.map((option) => (
              <option key={option.value} value={option.value}>
                {option.value === "dsh-default" && choices.default_model_label
                  ? `${option.label}（${choices.default_model_label}）`
                  : option.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          推理强度
          <select
            value={reasoning}
            disabled={!levels.length}
            onChange={(event) => setReasoning(event.target.value)}
          >
            <option value="">
              {model === "dsh-default" ? "跟随 Profile 默认档" : "使用此模型默认档"}
            </option>
            {reasoning && !levels.includes(reasoning) && (
              <option value={reasoning} disabled>
                {reasoning}（不可用）
              </option>
            )}
            {levels.map((level) => (
              <option key={level} value={level}>
                {level}
              </option>
            ))}
          </select>
        </label>
        <label>
          原生会话权限
          <select
            value={permission}
            onChange={(event) => {
              setPermission(event.target.value);
              setConfirmed(false);
            }}
          >
            {!permissionChoices.includes(permission) && (
              <option value={permission} disabled>
                已保存权限不可用
              </option>
            )}
            {permissionChoices.map((mode) => (
              <option key={mode} value={mode}>
                {dshPermissionNames[mode]}
              </option>
            ))}
          </select>
        </label>
        {high && (
          <label className="binding-check">
            <input
              type="checkbox"
              checked={confirmed}
              onChange={(event) => setConfirmed(event.target.checked)}
            />
            确认完全访问。Agent 可访问和修改会话工作区以外的本机文件。
          </label>
        )}
      </fieldset>
      <div className="bwc-card">
        <h3>保存影响</h3>
        <dl className="binding-metadata">
          <Info label="聊天默认">{bindingName(chat.default_binding_id, "chat")} → {profile.name}</Info>
          <Info label="聊天备用">{bindingName(chat.backup_binding_id, "chat")}</Info>
          <Info label="任务默认">{bindingName(task.default_binding_id, "task")}</Info>
          <Info label="任务备用">{bindingName(task.backup_binding_id, "task")}</Info>
          <Info label="新聊天范围">{scopes.join("、")}</Info>
        </dl>
        <p>待执行 Agent 任务 {preview.pending_task_count} 项，继续使用各自的任务绑定。已开始的会话沿用固定版本。</p>
      </div>
      {!models.length && (
        <p role="alert">
          这个 DSH Profile 暂无可用模型。在 DSH Desktop 配置模型后重新检测。
        </p>
      )}
      {error && <div role="alert">
        <p>{error}</p>
        <button type="button" className="button" onClick={refreshPreview}>重新核对保存影响</button>
      </div>}
      {!disabled && (
        <button
          type="submit"
          className="button primary"
          disabled={
            saving ||
            previewLoading ||
            !selected ||
            (!!reasoning && !levels.includes(reasoning)) ||
            !permissionChoices.includes(permission) ||
            (high && !confirmed)
          }
        >
          {saving ? "正在保存…" : "保存运行配置"}
        </button>
      )}
    </form>
  );
}

export function DshConnectionEditor({
  botId,
  conversationId,
  current,
  bindings,
  projects,
  allowed,
  disabled,
  refresh,
  dirtyChanged,
}: {
  botId: string;
  conversationId?: string | null;
  current?: ConnectionInstance;
  bindings: DshBinding[];
  projects: ProjectChoice[];
  allowed: readonly string[];
  disabled: boolean;
  refresh: () => void;
  dirtyChanged?: (dirty: boolean) => void;
}) {
  const discovery = useData<DshDiscovery>(dshProfilesPath);
  const profiles = discovery.data?.profiles ?? [];
  const [choice, setChoice] = useState<string>();
  const [linked, setLinked] = useState<Record<string, ConnectionInstance>>({});
  const [pending, setPending] = useState(false);
  const [failure, setFailure] = useState<{
    profile: string;
    message: string;
  }>();
  const [saved, setSaved] = useState(false);
  const attempted = useRef(new Set<string>());
  const legacy =
    current &&
    !current.dsh_profile_id &&
    !Object.values(linked).some(({ id }) => id === current.id)
      ? current.id
      : undefined;
  const profileId =
    choice ??
    current?.dsh_profile_id ??
    (!legacy && profiles.length === 1 ? profiles[0].id : "");
  const profile = profiles.find((item) => item.id === profileId);
  const instanceId = profile?.runtime_instance_id ?? linked[profileId]?.id;
  const problem = failure?.profile === profileId ? failure.message : "";
  const catalog = useData<Catalog>(
    instanceId && profile
      ? `agent-runtime/instances/${instanceId}/configuration`
      : "",
  );
  const preview = useData<DshSavePreview>(instanceId && profile
    ? `bots/${botId}/dsh-configuration/preview?runtime_instance_id=${instanceId}`
    : "");

  useEffect(() => {
    if (!profile || disabled || legacy) return;
    if (instanceId) {
      attempted.current.add(profile.id);
      return;
    }
    if (attempted.current.has(profile.id)) return;
    attempted.current.add(profile.id);
    void connectDsh(profile.id).then(
      (instance) =>
        setLinked((prior) => ({ ...prior, [profile.id]: instance })),
      (error: Error) =>
        setFailure({ profile: profile.id, message: error.message }),
    );
  }, [disabled, instanceId, legacy, profile]);

  async function link() {
    if (!profile) return;
    setFailure(undefined);
    setPending(true);
    try {
      const instance = await connectDsh(
        profile.id,
        legacy && !profile.runtime_instance_id ? legacy : undefined,
      );
      setLinked((prior) => ({ ...prior, [profile.id]: instance }));
      discovery.refresh();
      refresh();
    } catch (reason) {
      setFailure({ profile: profile.id, message: (reason as Error).message });
    } finally {
      setPending(false);
    }
  }

  if (discovery.error)
    return (
      <State
        kind="error"
        body={discovery.error.message}
        retry={discovery.refresh}
      />
    );
  if (!discovery.data)
    return <State kind="loading" title="正在检测 DSH Desktop" />;

  return (
    <>
      {(legacy || profiles.length > 1 || (profiles.length > 0 && !profile)) && (
        <ProfilePicker
          profiles={profiles}
          value={profile?.id ?? ""}
          disabled={pending || disabled}
          onChange={(id) => {
            setChoice(id);
            setSaved(false);
          }}
        />
      )}
      {!profiles.length || (!profile && profileId) ? (
        <DiscoveryHelp
          discovery={discovery.data}
          profileId={profileId || undefined}
          retry={discovery.refresh}
        />
      ) : null}
      {legacy && profile && !profile.runtime_instance_id && (
        <button
          className="button"
          type="button"
          onClick={() => void link()}
          disabled={disabled || pending}
        >
          关联此 Profile
        </button>
      )}
      {profile && !legacy && !instanceId && !problem && (
        <button
          className="button"
          type="button"
          disabled={pending || disabled}
          onClick={() => void link()}
        >
          连接 {profile.name}
        </button>
      )}
      {problem && (
        <div role="alert">
          <p>{problem}</p>
          <button
            className="button"
            type="button"
            onClick={() => void link()}
            disabled={pending}
          >
            重试连接
          </button>
        </div>
      )}
      {catalog.error && (
        <State
          kind="error"
          body={catalog.error.message}
          retry={() => {
            discovery.refresh();
            catalog.refresh();
          }}
        />
      )}
      {preview.error && <State kind="error" title="无法核对保存影响" body={preview.error.message} retry={preview.refresh} />}
      {preview.loading && !preview.data && <State kind="loading" title="正在核对保存影响" />}
      {profile && instanceId && catalog.data && preview.data && !preview.error && (
        <DshSettingsForm
          key={`${instanceId}:${preview.data.scope_version_id ?? ""}`}
          botId={botId}
          instanceId={instanceId}
          preview={preview.data}
          previewLoading={preview.loading}
          refreshPreview={preview.refresh}
          refreshCatalog={catalog.refresh}
          bindings={bindings}
          projects={projects}
          catalog={catalog.data}
          allowed={allowed}
          profile={profile}
          disabled={disabled}
          dirtyChanged={dirtyChanged}
          saved={() => {
            setSaved(true);
            preview.refresh();
            refresh();
          }}
        />
      )}
      {saved && (
        <div className="actions">
          <p role="status">聊天运行配置已保存。新会话将重新预检，已有上下文可在聊天中核对固定值。</p>
          <Action to={`chat?bot=${botId}`}>新建会话</Action>
          {conversationId && (
            <Action to={`chat/${conversationId}`}>查看已有会话</Action>
          )}
        </div>
      )}
    </>
  );
}
