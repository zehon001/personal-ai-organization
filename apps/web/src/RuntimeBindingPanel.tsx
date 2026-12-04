import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, HttpError, useData } from "./core-client";
import { Info, State, Tag } from "./ui";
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
  source_profile_version_id: string;
  created_at: string;
};
type Binding = {
  id: string;
  runtime_instance_id: string;
  enabled: boolean;
  version: Version;
};
type Preferences = {
  default_binding_id: string | null;
  backup_binding_id: string | null;
  revision: number;
};
type Instance = { id: string; display_name: string; enabled: boolean };
type Project = { id: string; title: string };
type Directory = {
  editable: boolean;
  bindings: Binding[];
  preferences: Preferences;
  projects: Project[];
};

const purposeNames = { chat: "聊天", task: "任务" };
const shortId = (id: string) => id.slice(0, 8);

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
    (binding) =>
      binding.enabled &&
      binding.version.purposes.includes(purpose) &&
      (projectId === null
        ? binding.version.allow_organization
        : binding.version.project_ids.includes(projectId)),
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
  path,
  current,
  choices,
  editable,
  refresh,
}: {
  path: string;
  current: Preferences;
  choices: Binding[];
  editable: boolean;
  refresh: () => void;
}) {
  const command = useCommand();
  const [draft, setDraft] = useState<Preferences | null>(null);
  const selected = draft ?? current;

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!draft || !editable) return;
    if (
      await command.send(
        path,
        {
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
      <h3>运行选择</h3>
      {!current.default_binding_id && <p>尚未选择默认绑定。</p>}
      <div className="binding-selects">
        <label>
          默认绑定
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
            {choices.map((item) => (
              <option key={item.id} value={item.id} disabled={!item.enabled}>
                {item.version.display_name}
              </option>
            ))}
          </select>
        </label>
        <label>
          备用绑定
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
              .filter((item) => item.id !== selected.default_binding_id)
              .map((item) => (
                <option key={item.id} value={item.id} disabled={!item.enabled}>
                  {item.version.display_name}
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
            {command.pending ? "正在保存…" : "保存运行选择"}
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

function VersionEditor({
  base,
  binding,
  instances,
  projects,
  close,
  saved,
}: {
  base: string;
  binding: Binding | null;
  instances: Instance[];
  projects: Project[];
  close: () => void;
  saved: () => void;
}) {
  const previous = binding?.version;
  const [instanceId, setInstanceId] = useState(
    instances.find((item) => item.enabled)?.id ?? "",
  );
  const [value, update] = useState<VersionSettings>(() => ({
    display_name: previous?.display_name ?? "",
    purposes: previous?.purposes ?? ["chat"],
    allow_organization: previous?.allow_organization ?? true,
    project_ids:
      previous?.project_ids.filter((id) =>
        projects.some((project) => project.id === id),
      ) ?? [],
    change_reason: "",
  }));
  const command = useCommand();
  const nameInput = useRef<HTMLInputElement>(null);
  useEffect(() => nameInput.current?.focus(), []);

  async function save(event: FormEvent) {
    event.preventDefault();
    const result =
      binding && previous
        ? await command.send(`${base}/${binding.id}/versions`, {
            ...value,
            expected_revision: previous.version_number,
          })
        : await command.send(base, {
            ...value,
            runtime_instance_id: instanceId,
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
            onChange={(event) => setInstanceId(event.target.value)}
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
      <div className="actions">
        <button
          className="button primary"
          disabled={command.pending}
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
          onClick={close}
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
      <Info label="配置来源">
        已发布 Profile · {shortId(version.source_profile_version_id)}
      </Info>
      <Info label="变更说明">{version.change_reason}</Info>
    </dl>
  );
}

function VersionHistory({
  path,
  binding,
  projects,
}: {
  path: string;
  binding: Binding;
  projects: Project[];
}) {
  const [open, setOpen] = useState(false);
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
            </li>
          ))}
        </ol>
      ) : (
        <State kind="loading" />
      )}
    </details>
  );
}

export function RuntimeBindingPanel({
  botId,
  readOnly,
}: {
  botId: string;
  readOnly: boolean;
}) {
  const base = `bots/${botId}/agent-runtime-bindings`;
  const directory = useData<Directory>(base);
  const instances = useData<Instance[]>("agent-runtime/instances");
  const [editor, setEditor] = useState<Binding | null | undefined>(undefined);
  const data = directory.data;
  const editable = data?.editable === true && !readOnly;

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
          <PreferenceForm
            path={`bots/${botId}/agent-runtime-preferences`}
            current={data.preferences}
            choices={data.bindings}
            editable={editable}
            refresh={directory.refresh}
          />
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
              close={() => setEditor(undefined)}
              saved={() => {
                setEditor(undefined);
                directory.refresh();
              }}
            />
          )}
          {!data.bindings.length && (
            <State kind="empty" title="尚未登记运行绑定" />
          )}
          {data.bindings.map((binding) => (
            <section className="bwc-card" key={binding.id}>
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
              {editable && editor === undefined && (
                <button
                  type="button"
                  className="button"
                  onClick={() => setEditor(binding)}
                >
                  追加版本
                </button>
              )}
              <VersionHistory
                path={`${base}/${binding.id}/versions`}
                binding={binding}
                projects={data.projects}
              />
            </section>
          ))}
        </>
      )}
    </div>
  );
}
