import { useConfirmation } from "./Confirmation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, dshPermissionNames, HttpError, useData, type BindingPreferences, type RuntimePreferences } from "./core-client";
import { Info, State, Tag } from "./ui";
import { DshConnectionEditor, dshType, type ConnectionInstance } from "./DshConnection";
import "./runtime-bindings.css";

type Purpose = "chat" | "task";
type VersionSettings = {
  display_name: string;
  purposes: Purpose[];
  allow_organization: boolean;
  project_ids: string[];
  change_reason: string;
};
type Version = VersionSettings & {
  id: string;
  version_number: number;
  native_configuration: Record<string, unknown> | null;
  confirmed_high_permission: boolean;
  restored_from_id: string | null;
  created_at: string;
};
type Binding = {
  id: string;
  runtime_instance_id: string;
  enabled: boolean;
  version: Version;
};
type Instance = ConnectionInstance;
type Project = { id: string; title: string };
export type Directory = {
  editable: boolean;
  bindings: Binding[];
  preferences: RuntimePreferences;
  projects: Project[];
  allowed_dsh_permissions?: string[];
  configuration_suggestion?: {
    draft_revision: number;
    native_configuration: Record<string, unknown>;
  } | null;
};

const purposeNames = { chat: "聊天", task: "任务" };
const shortId = (id: string) => id.slice(0, 8);
const applies = (binding: Binding, purpose: Purpose, projectId: string | null) =>
  binding.enabled &&
  binding.version.native_configuration !== null &&
  binding.version.purposes.includes(purpose) &&
  (projectId === null ? binding.version.allow_organization : binding.version.project_ids.includes(projectId));

export type PreviewSelection = {
  binding_id: string;
  binding_version_id: string;
};

export function PreviewBindingSelect({ botId, projectId, label, value, onChange }: {
  botId: string;
  projectId: string | null;
  label: string;
  value: PreviewSelection | undefined;
  onChange: (selection: PreviewSelection | undefined) => void;
}) {
  const directory = useData<Directory>(`bots/${botId}/agent-runtime-bindings`);
  const options = (directory.data?.bindings ?? []).filter((binding) => applies(binding, "chat", projectId));
  return (
    <label className="runtime-binding-choice">
      <span>{label}</span>
      <select value={value?.binding_version_id ?? ""} onChange={(event) => {
        const binding = options.find((item) => item.version.id === event.target.value);
        onChange(binding && { binding_id: binding.id, binding_version_id: binding.version.id });
      }} disabled={!options.length}>
        <option value="">{options.length ? "选择已发布版本" : "范围内暂无可用运行版本"}</option>
        {options.map(({ version }) => (
          <option key={version.id} value={version.id}>{version.display_name} · v{version.version_number}</option>
        ))}
      </select>
      {directory.error && <small role="alert">{directory.error.message}</small>}
    </label>
  );
}

export function RuntimeBindingSelect({
  botId,
  projectId,
  purpose,
  value,
  onChange,
  disabled,
}: {
  botId: string;
  projectId: string | null;
  purpose: Purpose;
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
}) {
  const directory = useData<Directory>(
    botId ? `bots/${botId}/agent-runtime-bindings` : "",
  );
  const options = directory.data?.bindings?.filter(
    (binding) => applies(binding, purpose, projectId),
  );
  return (
    <label className="runtime-binding-choice">
      <span>运行绑定</span>
      <select
        value={value}
        onChange={(event) => onChange(event.target.value)}
        disabled={disabled || !options?.length}
      >
        <option value="">{purpose === "chat" ? "选择运行绑定" : "使用 Bot 默认绑定"}</option>
        {options?.map((binding) => (
          <option key={binding.id} value={binding.id}>
            {binding.version.display_name} · v{binding.version.version_number}
          </option>
        ))}
      </select>
      {directory.error && <small role="alert">{directory.error.message}</small>}
    </label>
  );
}

function useCommand() {
  const last = useRef<{ signature: string; key: string } | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");

  async function send(path: string, body: object, method = "POST") {
    const signature = JSON.stringify([method, path, body]);
    if (signature !== last.current?.signature) {
      last.current = { signature, key: crypto.randomUUID() };
    }
    setPending(true);
    setError("");
    try {
      await api(path, body, last.current?.key, method);
      last.current = null;
      return true;
    } catch (reason) {
      setError(
        reason instanceof HttpError
          ? reason.issues?.map((issue) => issue.message).join("。") ||
              reason.message
          : "连接失败，请重试。",
      );
      return false;
    } finally {
      setPending(false);
    }
  }

  return { pending, error, send, clearError: () => setError("") };
}

function PreferenceForm({
  purpose,
  path,
  current,
  choices,
  editable,
  refresh,
}: {
  path: string;
  purpose: Purpose;
  current: BindingPreferences;
  choices: Binding[];
  editable: boolean;
  refresh: () => void;
}) {
  const command = useCommand();
  const [draft, setDraft] = useState<BindingPreferences | null>(null);
  const selected = draft ?? current;
  const eligible = (item: Binding) => item.enabled && item.version.purposes.includes(purpose);

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!draft || !editable) return;
    if (
      await command.send(
        path,
        {
          purpose,
          default_binding_id: draft.default_binding_id,
          backup_binding_id: draft.backup_binding_id,
          expected_revision: draft.revision,
        },
        "PUT",
      )
    ) {
      setDraft(null);
      refresh();
    }
  }

  return (
    <form
      className="bwc-card binding-preferences"
      onSubmit={(event) => void save(event)}
    >
      <h3>{purposeNames[purpose]}运行选择</h3>
      {!current.default_binding_id && <p>尚未选择默认绑定。</p>}
      <div className="binding-selects">
        <label>
          {purposeNames[purpose]}默认绑定
          <select
            disabled={!editable || command.pending}
            value={selected.default_binding_id ?? ""}
            onChange={(event) => {
              const id = event.target.value || null;
              setDraft({
                ...selected,
                default_binding_id: id,
                backup_binding_id:
                  id && id !== selected.backup_binding_id
                    ? selected.backup_binding_id
                    : null,
              });
            }}
          >
            <option value="">未设置</option>
            {choices.filter((item) => eligible(item) || item.id === selected.default_binding_id).map((item) => (
              <option key={item.id} value={item.id} disabled={!eligible(item)}>
                {item.version.display_name}{!eligible(item) && "（当前用途不可用）"}
              </option>
            ))}
          </select>
        </label>
        <label>
          {purposeNames[purpose]}备用绑定
          <select
            disabled={
              !editable || command.pending || !selected.default_binding_id
            }
            value={selected.backup_binding_id ?? ""}
            onChange={(event) =>
              setDraft({
                ...selected,
                backup_binding_id: event.target.value || null,
              })
            }
          >
            <option value="">未设置</option>
            {choices
              .filter((item) => item.id !== selected.default_binding_id && (eligible(item) || item.id === selected.backup_binding_id))
              .map((item) => (
                <option key={item.id} value={item.id} disabled={!eligible(item)}>
                  {item.version.display_name}{!eligible(item) && "（当前用途不可用）"}
                </option>
              ))}
          </select>
        </label>
      </div>
      {command.error && <p role="alert">{command.error}</p>}
      {editable && (
        <div className="actions">
          <button
            className="button primary"
            disabled={!draft || command.pending}
            type="submit"
          >
            {command.pending ? "正在保存…" : `保存${purposeNames[purpose]}运行选择`}
          </button>
          {command.error && (
            <button
              type="button"
              className="button"
              onClick={() => {
                setDraft(null);
                command.clearError();
                refresh();
              }}
            >
              重新读取选择
            </button>
          )}
        </div>
      )}
    </form>
  );
}

type SettingSchema = {
  type?: string;
  default?: unknown;
  enum?: string[];
  const?: string;
  maxItems?: number;
  maxProperties?: number;
};
type NativeSetting = "provider" | "model" | "thinking_level" | "native_permission" | "tools" | "session_parameters" | "adapter_configuration";
const nativeLabels: Record<NativeSetting, string> = {
  provider: "模型供应方",
  model: "模型",
  thinking_level: "思考强度",
  native_permission: "原生文件权限",
  tools: "原生工具",
  session_parameters: "原生会话参数",
  adapter_configuration: "Adapter 配置",
};
const nativeSettings = Object.keys(nativeLabels) as NativeSetting[];
type SettingsContract = {
  configuration_schema: { properties: Partial<Record<NativeSetting | "adapter_config_version", SettingSchema>> };
  choices: {
    model?: { value: string; label: string; provider?: string; thinking_levels?: string[] }[];
    native_permission?: string[];
    tools?: { value: string; label: string; description?: string }[];
  };
  high_permission_modes: string[];
};

function VersionEditor({
  base,
  binding,
  instances,
  projects,
  close,
  saved,
  suggestion,
  initialProject,
  chatPreferences,
  onDirtyChange,
}: {
  base: string;
  binding: Binding | null;
  instances: Instance[];
  projects: Project[];
  close: () => void;
  saved: () => void;
  suggestion: Directory["configuration_suggestion"];
  initialProject?: Project;
  chatPreferences: BindingPreferences;
  onDirtyChange?: (dirty: boolean) => void;
}) {
  const previous = binding?.version;
  const firstInstance = instances.find((item) => item.enabled);
  const [makeChatDefault, setChatDefault] = useState(() =>
    !binding && !!initialProject && !chatPreferences.default_binding_id,
  );
  const [chatDefaultRevision] = useState(chatPreferences.revision);
  const [instanceId, setInstanceId] = useState(
    firstInstance?.id ?? "",
  );
  const [value, update] = useState<VersionSettings>(() => ({
    display_name: previous?.display_name ?? (initialProject && firstInstance ? firstInstance.display_name + " · 聊天" : ""),
    purposes: previous?.purposes ?? ["chat"],
    allow_organization: previous?.allow_organization ?? !initialProject,
    project_ids:
      previous?.project_ids.filter((id) =>
        projects.some((project) => project.id === id),
      ) ?? (initialProject ? [initialProject.id] : []),
    change_reason: !previous && initialProject ? "配置项目聊天运行" : "",
  }));
  const command = useCommand();
  const [settings, setSettings] = useState<Record<string, unknown>>(previous?.native_configuration ?? {});
  const [jsonEdits, setJsonEdits] = useState<Partial<Record<NativeSetting, string>>>({});
  const [highConfirmed, setHighConfirmed] = useState(false);
  const [settingsError, setSettingsError] = useState("");
  const contract = useData<SettingsContract>(`agent-runtime/instances/${binding?.runtime_instance_id ?? instanceId}/configuration`);
  const properties = contract.data?.configuration_schema.properties;
  const native = {
    ...Object.fromEntries(Object.entries(properties ?? {}).flatMap(([key, property]) =>
      property.default === undefined ? [] : [[key, property.default]]
    )),
    ...settings,
  };
  const high = contract.data?.high_permission_modes.includes(String(native.native_permission));
  const selectedModel = contract.data?.choices.model?.find((model) => model.value === native.model);
  const dirty = Object.keys(settings).length !== Object.keys(previous?.native_configuration ?? {}).length ||
    JSON.stringify(settings) !== JSON.stringify(previous?.native_configuration ?? {}) ||
    Object.keys(jsonEdits).length > 0 || !!value.change_reason ||
    value.display_name !== (previous?.display_name ?? "") ||
    value.allow_organization !== (previous?.allow_organization ?? true) ||
    JSON.stringify(value.project_ids) !== JSON.stringify(previous?.project_ids ?? []) ||
    JSON.stringify(value.purposes) !== JSON.stringify(previous?.purposes ?? ["chat"]);
  const nameInput = useRef<HTMLInputElement>(null);
  useEffect(() => nameInput.current?.focus(), []);
  useEffect(() => {
    onDirtyChange?.(dirty);
    return () => onDirtyChange?.(false);
  }, [dirty, onDirtyChange]);

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!contract.data || (high && !highConfirmed)) return;
    let parsed: Record<string, unknown>;
    try {
      parsed = Object.fromEntries(Object.entries(jsonEdits).map(([key, text]) => [key, JSON.parse(text)]));
    } catch {
      setSettingsError("请修正原生配置中的 JSON。");
      return;
    }
    const body = { ...value, native_configuration: { ...native, ...parsed }, confirm_high_permission: highConfirmed };
    const result =
      binding && previous
        ? await command.send(`${base}/${binding.id}/versions`, {
            ...body,
            expected_revision: previous.version_number,
          })
        : await command.send(base, {
            ...body,
            runtime_instance_id: instanceId,
            expected_revision: 0,
          ...(makeChatDefault && value.purposes.includes("chat") && { chat_default_revision: chatDefaultRevision }),
          });
    if (result) saved();
  }

  return (
    <form
      className="bwc-card binding-editor"
      onSubmit={(event) => void save(event)}
    >
      <h3>{binding ? "追加绑定版本" : "新增运行绑定"}</h3>
      <label>
        绑定名称
        <input
          ref={nameInput}
          required
          maxLength={200}
          disabled={command.pending}
          value={value.display_name}
          onChange={(event) =>
            update({ ...value, display_name: event.target.value })
          }
        />
      </label>
      {!binding && (
        <label>
          运行实例
          <select
            required
            disabled={command.pending}
            value={instanceId}
            onChange={(event) => {
              setInstanceId(event.target.value);
              setSettings({});
              setJsonEdits({});
              setHighConfirmed(false);
            }}
          >
            <option value="">选择实例</option>
            {instances
              .filter((item) => item.enabled)
              .map((item) => (
                <option key={item.id} value={item.id}>
                  {item.display_name}
                </option>
              ))}
          </select>
        </label>
      )}
      {!binding && value.purposes.includes("chat") && (
        <label className="binding-check">
          <input type="checkbox" checked={makeChatDefault} onChange={(event) => setChatDefault(event.target.checked)} />
          用作聊天默认
        </label>
      )}
      {contract.error && <State kind="error" body={contract.error.message} retry={contract.refresh} />}
      {!!instanceId && !contract.data && !contract.error && <State kind="loading" />}
      {properties && (
        <fieldset disabled={command.pending} onChange={command.clearError}>
          <legend>原生配置</legend>
          {suggestion && (
            <button type="button" className="button" onClick={() => {
              setSettings(suggestion.native_configuration);
              setJsonEdits({});
              setHighConfirmed(false);
            }}>载入历史草稿修订 {suggestion.draft_revision} 的运行配置</button>
          )}
          {nativeSettings.map((key) => {
            const property = properties[key];
            if (!property || property.type === "null" || property.const ||
                property.maxItems === 0 || property.maxProperties === 0) return null;
            if (key === "tools" && contract.data?.choices.tools?.length) {
              const tools = Array.isArray(native.tools) ? native.tools : [];
              return (
                <fieldset key={key}>
                  <legend>{nativeLabels.tools}</legend>
                  {contract.data.choices.tools.map(({ value, label, description }) => (
                    <label key={value} className="binding-check">
                      <input type="checkbox" checked={tools.includes(value)} onChange={(event) => {
                        setSettings({
                          ...settings,
                          tools: event.target.checked ? [...tools, value] : tools.filter((tool) => tool !== value),
                        });
                      }} />
                      <span>{label}{description && <small> · {description}</small>}</span>
                    </label>
                  ))}
                </fieldset>
              );
            }
            if (property.type === "array" || property.type === "object") {
              return (
                <label key={key}>{nativeLabels[key]}
                  <textarea rows={3} value={jsonEdits[key] ?? JSON.stringify(native[key] ?? (property.type === "array" ? [] : {}), null, 2)}
                    onChange={(event) => {
                      setJsonEdits({ ...jsonEdits, [key]: event.target.value });
                      setSettingsError("");
                    }} />
                </label>
              );
            }
            const values = key === "model" ? contract.data?.choices.model :
              key === "thinking_level" ? selectedModel?.thinking_levels?.map((value) => ({ value, label: value })) :
              key === "native_permission" ? (contract.data?.choices.native_permission ?? property.enum)?.map((value) => ({ value, label: dshPermissionNames[value] ?? value })) :
              property.enum?.map((value) => ({ value, label: value }));
            const current = String(native[key] ?? "");
            const change = (value: string) => {
              const match = contract.data?.choices.model?.find((option) => option.value === value);
              setSettings({
                ...settings,
                [key]: (value || property.default) ?? null,
                ...(key === "model" ? { provider: match?.provider ?? null, thinking_level: null } : {}),
              });
              setHighConfirmed(false);
            };
            return (
              <label key={key}>{nativeLabels[key]}
                {values?.length ? (
                  <select value={current} onChange={(event) => change(event.target.value)}>
                    <option value="">使用实例默认</option>
                    {current && !values.some((option) => option.value === current) &&
                      <option value={current}>{current}</option>}
                    {values.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
                  </select>
                ) : (
                  <input value={current} onChange={(event) => change(event.target.value)} />
                )}
              </label>
            );
          })}
          {high && (
            <label className="binding-check">
              <input type="checkbox" checked={highConfirmed} onChange={(event) => setHighConfirmed(event.target.checked)} />
              确认完全访问。Agent 可访问和修改会话工作区以外的本机文件。
            </label>
          )}
          {settingsError && <p role="alert">{settingsError}</p>}
        </fieldset>
      )}
      <fieldset disabled={command.pending}>
        <legend>允许的用途</legend>
        {(Object.keys(purposeNames) as Purpose[]).map((purpose) => (
          <label key={purpose} className="binding-check">
            <input
              type="checkbox"
              checked={value.purposes.includes(purpose)}
              onChange={(event) =>
                update({
                  ...value,
                  purposes: event.target.checked
                    ? [...value.purposes, purpose]
                    : value.purposes.filter((item) => item !== purpose),
                  allow_organization:
                    purpose === "chat" && !event.target.checked
                      ? false
                      : value.allow_organization,
                })
              }
            />
            {purposeNames[purpose]}
          </label>
        ))}
      </fieldset>
      <fieldset disabled={command.pending}>
        <legend>授权范围</legend>
        <label className="binding-check">
          <input
            type="checkbox"
            disabled={!value.purposes.includes("chat")}
            checked={value.allow_organization}
            onChange={(event) =>
              update({ ...value, allow_organization: event.target.checked })
            }
          />
          组织聊天
        </label>
        {projects.map((project) => (
          <label key={project.id} className="binding-check">
            <input
              type="checkbox"
              checked={value.project_ids.includes(project.id)}
              onChange={(event) =>
                update({
                  ...value,
                  project_ids: event.target.checked
                    ? [...value.project_ids, project.id]
                    : value.project_ids.filter((id) => id !== project.id),
                })
              }
            />
            {project.title}
          </label>
        ))}
      </fieldset>
      <label>
        变更说明
        <input
          required
          maxLength={200}
          disabled={command.pending}
          value={value.change_reason}
          onChange={(event) =>
            update({ ...value, change_reason: event.target.value })
          }
        />
      </label>
      {command.error && <p role="alert">{command.error}</p>}
      {dirty && <small role="status">运行绑定有未发布的修改</small>}
      <div className="actions">
        <button
          className="button primary"
          disabled={command.pending || !contract.data || (high && !highConfirmed)}
          type="submit"
        >
          {command.pending
            ? "正在保存…"
            : binding
              ? "发布新版本"
              : "创建运行绑定"}
        </button>
        <button
          type="button"
          className="button"
          disabled={command.pending}
          onClick={() => {
            if (!dirty || window.confirm("放弃运行绑定的未发布修改？")) close();
          }}
        >
          取消
        </button>
      </div>
    </form>
  );
}

function VersionDetails({
  version,
  projects,
  instance,
}: {
  version: Version;
  projects: Project[];
  instance?: string;
}) {
  const scopes = version.project_ids.map(
    (id) => projects.find((project) => project.id === id)?.title ?? id,
  );
  return (
    <dl className="binding-metadata">
      {instance && <Info label="运行实例">{instance}</Info>}
      <Info label="用途">
        {version.purposes.map((purpose) => purposeNames[purpose]).join("、")}
      </Info>
      <Info label="范围">
        {[...(version.allow_organization ? ["组织聊天"] : []), ...scopes].join(
          "、",
        )}
      </Info>
      {version.native_configuration
        ? nativeSettings
            .filter((key) => {
              const value = version.native_configuration?.[key];
              return typeof value === "string" && value.length > 0;
            })
            .map((key) => (
              <Info key={key} label={nativeLabels[key]}>
                {String(version.native_configuration?.[key])}
              </Info>
            ))
        : <Info label="原生配置">待确认</Info>}
      {version.restored_from_id && <Info label="回滚来源">{shortId(version.restored_from_id)}</Info>}
      <Info label="变更说明">{version.change_reason}</Info>
    </dl>
  );
}

function VersionHistory({
  path,
  binding,
  projects,
  editable,
  refresh,
}: {
  path: string;
  binding: Binding;
  projects: Project[];
  editable: boolean;
  refresh: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [restore, setRestore] = useState<string>();
  const [reason, setReason] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const command = useCommand();
  const data = useData<Version[]>(
    open ? path : "",
    0,
    binding.version.version_number,
  );
  return (
    <details onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary aria-label={`${binding.version.display_name}的版本历史`}>
        版本历史
      </summary>
      {data.error ? (
        <State kind="error" body={data.error.message} retry={data.refresh} />
      ) : data.data ? (
        <ol className="binding-history">
          {data.data.map((version) => (
            <li key={version.id}>
              <strong>
                v{version.version_number} · {version.display_name}
              </strong>
              <time dateTime={version.created_at}>
                {new Date(version.created_at).toLocaleString("zh-CN")}
              </time>
              <VersionDetails version={version} projects={projects} />
              {version.id !== binding.version.id && (
                <details>
                  <summary>与当前版本比较</summary>
                  <ul>
                    {(["display_name", "purposes", "allow_organization", "project_ids", ...nativeSettings] as const)
                      .flatMap((key) => {
                        const oldValue = key in version ? version[key as keyof Version] : version.native_configuration?.[key];
                        const current = key in binding.version ? binding.version[key as keyof Version] : binding.version.native_configuration?.[key];
                        return JSON.stringify(oldValue) === JSON.stringify(current) ? [] : [
                          <li key={key}>{nativeLabels[key as NativeSetting] ?? {
                            display_name: "绑定名称", purposes: "用途", allow_organization: "组织范围", project_ids: "项目范围",
                          }[key as "display_name"]} 由 {JSON.stringify(current) ?? "未设置"} 改为 {JSON.stringify(oldValue) ?? "未设置"}</li>,
                        ];
                      })}
                  </ul>
                </details>
              )}
              {editable && version.id !== binding.version.id && !!version.native_configuration && (
                restore === version.id ? (
                  <form className="binding-editor" onSubmit={async (event) => {
                    event.preventDefault();
                    if (await command.send(`${path}/${version.id}/rollback`, {
                      expected_revision: binding.version.version_number,
                      change_reason: reason,
                      confirm_high_permission: confirmed,
                    })) {
                      setRestore(undefined);
                      refresh();
                    }
                  }}>
                    <label>回滚原因<input required value={reason} onChange={(event) => setReason(event.target.value)} /></label>
                    {version.confirmed_high_permission && (
                      <label className="binding-check">
                        <input type="checkbox" required checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} />
                        确认恢复原生完全访问
                      </label>
                    )}
                    {command.error && <p role="alert">{command.error}</p>}
                    <div className="actions">
                      <button type="submit" className="button primary" disabled={command.pending}>发布回滚版本</button>
                      <button type="button" className="button" disabled={command.pending} onClick={() => setRestore(undefined)}>取消</button>
                    </div>
                  </form>
                ) : (
                  <button type="button" className="button" onClick={() => {
                    command.clearError();
                    setReason("");
                    setConfirmed(false);
                    setRestore(version.id);
                  }}>{`回滚到 v${version.version_number}`}</button>
                )
              )}
            </li>
          ))}
        </ol>
      ) : (
        <State kind="loading" />
      )}
    </details>
  );
}

function Unbind({ path, binding, refresh }: { path: string; binding: Binding; refresh: () => void }) {
  const command = useCommand();
  const confirm = useConfirmation();
  return <>
    <button type="button" className="button" disabled={command.pending} onClick={async () => {
      if (await confirm({
        title: "解除运行绑定",
        detail: `${binding.version.display_name} 将停止接受新的执行。聊天和执行记录仍可回查，可以建立新上下文后继续聊天。`,
        label: "确认解除",
      }) && await command.send(`${path}/${binding.id}`, {}, "DELETE")) refresh();
    }}>解除绑定</button>
    {command.error && <p role="alert">{command.error}</p>}
  </>;
}

export function RuntimeBindingPanel({
  botId,
  conversationId,
  focusBinding,
  initialProject,
  returnToStudio,
  readOnly,
  onDirtyChange,
}: {
  botId: string;
  conversationId?: string | null;
  focusBinding?: string | null;
  initialProject?: string | null;
  returnToStudio?: string;
  readOnly: boolean;
  onDirtyChange?: (dirty: boolean) => void;
}) {
  const base = `bots/${botId}/agent-runtime-bindings`;
  const directory = useData<Directory>(base);
  const instances = useData<Instance[]>("agent-runtime/instances");
  const [editor, setEditor] = useState<Binding | null | undefined>(undefined);
  const [agent, setAgent] = useState<string>();
  const data = directory.data;
  const editable = data?.editable === true && !readOnly;
  const primary = data?.bindings.find((item) =>
    item.id === data.preferences.chat.default_binding_id && item.enabled && item.version.purposes.includes("chat"),
  );
  const primaryInstance = instances.data?.find((item) => item.id === primary?.runtime_instance_id);
  const configuredDsh = primaryInstance?.agent_type_id === dshType ? primaryInstance : undefined;
  const showDsh = (agent ?? (configuredDsh ? "dsh" : "bindings")) === "dsh";
  const setupProject = data?.projects.find((project) => project.id === initialProject);

  return (
    <div className="studio-runtime-bindings">
      {directory.error ? (
        <State
          kind="error"
          body={directory.error.message}
          retry={directory.refresh}
        />
      ) : !data ? (
        <State kind="loading" />
      ) : (
        <>
          {(editable || showDsh) && <section className="bwc-card binding-editor">
            <label>Agent
              <select value={showDsh ? "dsh" : "bindings"} disabled={!editable} onChange={(event) => {
                setAgent(event.target.value);
                setEditor(undefined);
              }}>
                <option value="bindings">{primaryInstance && !configuredDsh ? primaryInstance.display_name : "选择 Agent"}</option>
                <option value="dsh">DSH Desktop</option>
              </select>
            </label>
            {showDsh && <DshConnectionEditor botId={botId} conversationId={conversationId} current={configuredDsh} bindings={data.bindings}
              projects={data.projects}
              allowed={data.allowed_dsh_permissions ?? ["read-only"]} disabled={!editable}
              refresh={() => { directory.refresh(); instances.refresh(); }} dirtyChanged={onDirtyChange} />}
          </section>}
          <details open={!showDsh || !!focusBinding || editor !== undefined}>
            <summary>运行绑定与版本</summary>
          {(["chat", "task"] as const).map((purpose) => <PreferenceForm
            key={purpose}
            purpose={purpose}
            path={`bots/${botId}/agent-runtime-preferences`}
            current={data.preferences[purpose]}
            choices={data.bindings}
            editable={editable}
            refresh={directory.refresh}
          />)}
          <div className="section-head">
            <h2>运行实例绑定</h2>
            {editable && editor === undefined && (
              <button
                type="button"
                className="button"
                disabled={!instances.data?.some((entry) => entry.enabled)}
                onClick={() => setEditor(null)}
              >
                新增运行绑定
              </button>
            )}
          </div>
          {instances.error && (
            <State
              kind="error"
              body={instances.error.message}
              retry={instances.refresh}
            />
          )}
          {editable && editor !== undefined && instances.data && (
            <VersionEditor
              key={editor?.id ?? "new"}
              base={base}
              binding={editor}
              instances={instances.data}
              projects={data.projects}
              suggestion={data.configuration_suggestion}
              initialProject={setupProject}
              chatPreferences={data.preferences.chat}
              onDirtyChange={onDirtyChange}
              close={() => setEditor(undefined)}
              saved={() => {
                setEditor(undefined);
                directory.refresh();
              }}
            />
          )}
          {!data.bindings.length && !showDsh && (
            <>
              <State kind="empty" title="尚未设置 Agent" body="选择 DSH Desktop，或从已登记的本机连接建立运行绑定。" />
              <a className="button" href={returnToStudio ? `#/runtime?return=${encodeURIComponent(returnToStudio)}` : "#/runtime"}>管理本机连接</a>
            </>
          )}
          {data.bindings.map((binding) => (
            <section className="bwc-card" key={binding.id} aria-label={binding.version.display_name}>
              <header>
                <h3>{binding.version.display_name}</h3>
                <Tag tone={binding.enabled ? "jade" : undefined}>
                  {binding.enabled
                    ? `v${binding.version.version_number}`
                    : "已停用"}
                </Tag>
              </header>
              <VersionDetails
                version={binding.version}
                projects={data.projects}
                instance={
                  instances.data?.find(
                    (item) => item.id === binding.runtime_instance_id,
                  )?.display_name ?? shortId(binding.runtime_instance_id)
                }
              />
              {editable && binding.enabled && editor === undefined && (
                <div className="actions">
                  <button type="button" className="button" onClick={() => setEditor(binding)}>追加版本</button>
                  <Unbind path={base} binding={binding} refresh={directory.refresh} />
                </div>
              )}
              <VersionHistory
                path={`${base}/${binding.id}/versions`}
                binding={binding}
                projects={data.projects}
                editable={editable && binding.enabled}
                refresh={directory.refresh}
              />
            </section>
          ))}
          </details>
        </>
      )}
    </div>
  );
}
