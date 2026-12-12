import { effortLabel, orderedEfforts } from "../effort";
import { SelectField } from "../SelectField";
import { Operations, type Staging } from "./Operations";
import { useState } from "react";
import {
  Activity,
  Blocks,
  Bot,
  Cable,
  Check,
  Database,
  FolderTree,
  HardDriveDownload,
  History,
  Plus,
  RefreshCw,
  Save,
  Settings2,
  SlidersHorizontal,
  Trash2,
} from "lucide-react";
import { api, type Agent, type Settings } from "../api";
import type { StudioProps } from "./index";
import { ImportDialog, SkillLibrary } from "./Skills";
import { Decision, Modal, Notice, Spinner, joinPath, useAction } from "./ui";

const tabs = [
  ["connections", "Agent 连接", Cable],
  ["agent", "默认 Agent", Bot],
  ["groups", "Bot 分组", FolderTree],
  ["skills", "技能库", Blocks],
  ["storage", "数据与目录", Database],
  ["general", "通用", SlidersHorizontal],
] as const;
type Tab = (typeof tabs)[number][0];
type Form = { form: Settings; edit: (changes: Partial<Settings>) => void };

export function SettingsWindow(
  props: StudioProps & { fromPicker?: boolean; group?: string },
) {
  const { state, refresh, onClose, notify, fromPicker, group } = props;
  const [form, setForm] = useState(state.settings);
  const [recovered, setRecovered] = useState<Staging>();
  const [tab, setTab] = useState<Tab>(fromPicker ? "skills" : "connections");
  const [confirm, setConfirm] = useState(false);
  const [checked, setChecked] = useState("");
  const [detected, setDetected] = useState<Agent[]>();
  const agents = detected ?? state.agents;
  const { busy, error, setError, run } = useAction();
  function edit(patch: Partial<Settings>) {
    setForm((prev) => ({ ...prev, ...patch }));
    setError("");
  }
  function diagnose() {
    void run(async () => {
      const list = await api<Agent[]>("/discover", {});
      setDetected(list);
      setChecked(new Date().toLocaleTimeString());
      await refresh();
    });
  }
  function save() {
    const names = new Set(["未分组"]);
    for (const g of form.groups) {
      const name = g.name.trim().toLocaleLowerCase();
      if (!name || names.has(name)) {
        setTab("groups");
        setError(name ? "请使用不同的分组名称。" : "请填写分组名称。");
        requestAnimationFrame(() =>
          document.getElementById("st-group-" + g.id)?.focus(),
        );
        return;
      }
      names.add(name);
    }
    if (!form.owner.trim()) {
      setTab("general");
      setError("请填写本机用户名称。");
      return;
    }
    if (!form.workspace_root.trim() || !form.data_root.trim()) {
      setTab("storage");
      setError("请填写目录位置。");
      return;
    }
    if (!state.initialized && !confirm) {
      setConfirm(true);
      return;
    }
    setConfirm(false);
    void run(async () => {
      if (!state.initialized) {
        await api("/init", { data_root: form.data_root.trim() });
        await refresh();
      }
      await api("/settings", { ...form, owner: form.owner.trim() });
      await refresh();
      notify("设置已保存");
      onClose();
    });
  }
  function used(id: string) {
    return (
      id === group ||
      state.bots.some((b) => b.published?.group === id || b.draft.group === id)
    );
  }
  return (
    <Modal
      title="设置"
      icon={Settings2}
      wide
      onClose={() => onClose()}
      busy={busy}
      actions={
        <>
          <button disabled={busy} onClick={() => onClose()}>
            {fromPicker ? "取消并返回技能选择" : "取消"}
          </button>
          <button className="st-primary" disabled={busy} onClick={save}>
            {busy ? <Spinner /> : <Save size={16} />}保存设置
          </button>
        </>
      }
    >
      <div className="st-settings">
        <nav aria-label="设置分区">
          {tabs.map(([id, label, Icon]) => (
            <button
              key={id}
              aria-pressed={tab === id}
              disabled={busy}
              onClick={() => {
                setTab(id);
                setError("");
              }}
            >
              <Icon size={17} />
              {label}
            </button>
          ))}
        </nav>
        <fieldset className="st-body st-stack" disabled={busy} key={tab}>
          {tab === "connections" && (
            <>
              <div className="st-row st-wrap">
                <div className="st-grow">
                  <h3>Agent 连接</h3>
                  <p>
                    凭据由本机宿主管理。检测只检查可用性和能力，不发送消息。
                  </p>
                </div>
                <button onClick={diagnose}>
                  {busy ? <Spinner /> : <RefreshCw size={14} />}重新检测
                </button>
              </div>
              {checked && <small>最近检测 · {checked}</small>}
              {!agents.length && (
                <div className="st-empty">
                  <Cable size={30} />
                  <p>尚未发现连接。请先打开本机 Agent 并登录，再重新检测。</p>
                </div>
              )}
              {agents.map((agent) => {
                const enabled = !form.disabled.includes(agent.id);
                return (
                  <div key={agent.id} className="st-inset st-stack st-compact">
                    <div className="st-row st-wrap">
                      <h4>{agent.name}</h4>
                      <span
                        className={
                          "st-tag" +
                          (enabled && agent.available ? " st-on" : "")
                        }
                      >
                        {!enabled
                          ? "已停用"
                          : agent.available
                            ? "可用"
                            : "不可用"}
                      </span>
                      <label className="st-check st-push">
                        <input
                          type="checkbox"
                          checked={enabled}
                          aria-label={"启用 " + agent.name}
                          onChange={(e) =>
                            edit({
                              disabled: e.target.checked
                                ? form.disabled.filter((a) => a !== agent.id)
                                : [...form.disabled, agent.id],
                            })
                          }
                        />
                        启用
                      </label>
                    </div>
                    {agent.identity && (
                      <small>本机身份 · {agent.identity}</small>
                    )}
                    {agent.detail && <p>{agent.detail}</p>}
                    {agent.available && (
                      <details>
                        <summary>
                          {agent.models.length} 个模型 · 连接能力
                        </summary>
                        <dl className="st-data">
                          <dt>模型</dt>
                          <dd>
                            {agent.models.map((m) => m.id).join("、") ||
                              "由宿主选择"}
                          </dd>
                          <dt>权限</dt>
                          <dd>
                            {agent.permissions
                              .map(permissionLabel)
                              .join("、") || "无法确认"}
                          </dd>
                          <dt>附件</dt>
                          <dd>{agent.attachments.join("、") || "暂不支持"}</dd>
                          <dt>原生会话</dt>
                          <dd>
                            {agent.resume ? "支持恢复" : "无法恢复"} ·{" "}
                            {agent.stop ? "支持停止" : "无法停止"}
                          </dd>
                        </dl>
                      </details>
                    )}
                  </div>
                );
              })}
            </>
          )}
          {tab === "agent" && (
            <DefaultAgent agents={agents} form={form} edit={edit} />
          )}
          {tab === "groups" && (
            <>
              <div>
                <h3>Bot 分组</h3>
                <p>整理左栏中的 Bot。分组名称随设置保存，不改变对话或权限。</p>
              </div>
              <div className="st-stack st-compact">
                <div className="st-row">
                  <input readOnly aria-label="默认分组" value="未分组" />
                  <small>默认</small>
                </div>
                {form.groups.map((g, i) => (
                  <div key={g.id} className="st-row">
                    <input
                      id={"st-group-" + g.id}
                      aria-label={"分组 " + (i + 1) + " 名称"}
                      value={g.name}
                      maxLength={60}
                      placeholder="输入分组名称"
                      onChange={(e) =>
                        edit({
                          groups: form.groups.map((item) =>
                            item.id === g.id
                              ? { ...item, name: e.target.value }
                              : item,
                          ),
                        })
                      }
                    />
                    {used(g.id) ? (
                      <small title="该分组仍被 Bot 或草稿使用">使用中</small>
                    ) : (
                      <button
                        className="st-quiet st-danger"
                        onClick={() =>
                          edit({
                            groups: form.groups.filter(
                              (item) => item.id !== g.id,
                            ),
                          })
                        }
                      >
                        <Trash2 size={14} />
                        删除
                      </button>
                    )}
                  </div>
                ))}
              </div>
              <button
                className="st-add"
                onClick={() => {
                  const id = crypto.randomUUID();
                  edit({ groups: [...form.groups, { id, name: "" }] });
                  requestAnimationFrame(() =>
                    document.getElementById("st-group-" + id)?.focus(),
                  );
                }}
              >
                <Plus size={16} />
                新增分组
              </button>
            </>
          )}
          {tab === "skills" && (
            <SkillLibrary
              {...props}
              unsavedRoot={
                !state.initialized &&
                form.data_root.trim() !== state.settings.data_root
              }
            />
          )}
          {tab === "storage" && (
            <Storage
              form={form}
              edit={edit}
              state={state}
              onRecover={setRecovered}
            />
          )}
          {tab === "general" && (
            <>
              <h3>通用</h3>
              <label className="st-field">
                本机用户名称
                <input
                  value={form.owner}
                  maxLength={60}
                  onChange={(e) => edit({ owner: e.target.value })}
                />
              </label>
              <label className="st-check">
                <input
                  type="checkbox"
                  checked={form.restore_last}
                  onChange={(e) => edit({ restore_last: e.target.checked })}
                />
                启动后恢复上次使用的 Bot 与会话
              </label>
              <label className="st-check">
                <input
                  type="checkbox"
                  checked={form.show_intro}
                  onChange={(e) => edit({ show_intro: e.target.checked })}
                />
                默认显示右侧 Bot 简介
              </label>
            </>
          )}
        </fieldset>
      </div>
      {error && (
        <div className="st-alert-line">
          <Notice>{error}</Notice>
        </div>
      )}
      {recovered && (
        <ImportDialog
          {...props}
          modeChoice="git"
          recovered={recovered}
          close={() => setRecovered(undefined)}
        />
      )}
      {confirm && (
        <Decision
          title="启用空数据目录"
          confirm="启用并保存设置"
          onClose={() => setConfirm(false)}
          onAccept={save}
        >
          <code>{form.data_root}</code>
          <p>
            此目录将保存本机数据库和私有资料。请确认目录为空，启用后位置只读。
          </p>
        </Decision>
      )}
    </Modal>
  );
}

function permissionLabel(permission: string) {
  return permission === "read"
    ? "只读"
    : permission === "workspace"
      ? "工作区读写"
      : permission;
}
function DefaultAgent({ agents, form, edit }: Form & { agents: Agent[] }) {
  const chosen = agents.find((a) => a.id === form.default_agent);
  const model = chosen?.models.find((m) => m.id === form.default_model);
  function choose(id: string) {
    const item = agents.find((a) => a.id === id)?.models[0];
    edit({
      default_agent: id,
      default_identity: agents.find((a) => a.id === id)?.identity ?? "",
      default_model: item?.id ?? "",
      default_effort: item?.efforts[0] ?? "",
      default_permission: "read",
    });
  }
  return (
    <>
      <div>
        <h3>默认 Agent</h3>
        <p>用于 AI 写作、润色和技能安装。主线和讨论串各自选择连接。</p>
      </div>
      <div className="st-agent-options">
        {agents.map((agent) => (
          <button
            key={agent.id}
            disabled={
              !agent.available ||
              !agent.permissions.includes("read") ||
              form.disabled.includes(agent.id)
            }
            aria-pressed={chosen?.id === agent.id}
            onClick={() => choose(agent.id)}
          >
            {chosen?.id === agent.id ? <Check size={16} /> : <Bot size={16} />}
            {agent.name}
          </button>
        ))}
      </div>
      {chosen ? (
        <div className="st-inset st-stack">
          {form.default_identity &&
            form.default_identity !== chosen.identity && (
              <Notice>
                连接身份已变化。请核对上次选择的身份 {form.default_identity}
                ，点击连接以确认新身份。
              </Notice>
            )}
          <small>
            {chosen.identity} · {chosen.detail}
          </small>
          <button className="st-quiet" onClick={() => choose("")}>
            清除默认选择
          </button>
          {chosen.models.length > 0 && (
            <SelectField
              label="模型"
              value={form.default_model}
              onChange={(v) => {
                const next = chosen.models.find((m) => m.id === v);
                edit({
                  default_model: v,
                  default_effort: next?.efforts[0] ?? "",
                });
              }}
              options={[
                ...(!model
                  ? [
                      {
                        value: form.default_model,
                        label: form.default_model || "请选择模型",
                        disabled: true,
                      },
                    ]
                  : []),
                ...chosen.models.map((item) => ({
                  value: item.id,
                  label: item.id,
                })),
              ]}
            />
          )}
          {!!model?.efforts.length && (
            <SelectField
              label="思考强度"
              value={form.default_effort}
              onChange={(v) => edit({ default_effort: v })}
              options={orderedEfforts(model.efforts).map((level) => ({
                value: level,
                label: effortLabel(level),
              }))}
            />
          )}
          <label className="st-field">
            权限
            <input readOnly value="只读" />
            <small>只有经过核验的受限连接可用于平台操作。</small>
          </label>
          {(!chosen.available ||
            form.disabled.includes(chosen.id) ||
            !chosen.permissions.includes("read")) && (
            <Notice>此连接暂不可用，请检查 Agent 连接和受限权限。</Notice>
          )}
          <div>
            <button onClick={() => choose("")}>清除默认选择</button>
          </div>
        </div>
      ) : (
        <p>尚未选择默认 Agent。仍可直接编辑 Bot 和从本地导入技能。</p>
      )}
    </>
  );
}

function Storage({
  form,
  edit,
  state,
  onRecover,
}: Form &
  Pick<StudioProps, "state"> & { onRecover: (stage: Staging) => void }) {
  const [operation, setOperation] = useState<"backup" | "restore">();
  const [snapshot, setSnapshot] = useState("");
  const [target, setTarget] = useState("");
  const [result, setResult] = useState("");
  const { busy, run, error, setError } = useAction();
  async function execute() {
    if (!operation) return;
    const { path } = await api<{ path: string }>(
      "/" + operation,
      operation === "backup"
        ? {}
        : { path: snapshot.trim(), target: target.trim() },
    );
    setResult(
      (operation === "backup" ? "备份已保存到 " : "已核验并原样恢复到 ") + path,
    );
    if (operation === "backup") setSnapshot(path);
    setOperation(undefined);
  }
  function changeDataRoot(value: string) {
    const follows =
      form.workspace_root === joinPath(form.data_root, "workspaces");
    edit({
      data_root: value,
      ...(follows ? { workspace_root: joinPath(value, "workspaces") } : {}),
    });
  }
  function close() {
    setOperation(undefined);
    setError("");
  }
  return (
    <>
      <h3>数据与目录</h3>
      <div className="st-inset st-stack">
        <label className="st-field">
          数据目录
          <input
            value={
              state.initialized ? state.settings.data_root : form.data_root
            }
            readOnly={state.initialized}
            placeholder="~/.pao"
            onChange={(e) => changeDataRoot(e.target.value)}
          />
          <small>
            {state.initialized
              ? "已启用，只读显示。"
              : "首次保存时确认空目录，启用后位置只读。"}
            存放数据库、私有资料和技能库。
          </small>
        </label>
        {!state.initialized && form.data_root !== state.settings.data_root && (
          <div>
            <button onClick={() => changeDataRoot(state.settings.data_root)}>
              撤销更改
            </button>
          </div>
        )}
        <label className="st-field">
          Bot 工作区根目录
          <input
            value={form.workspace_root}
            onChange={(e) => edit({ workspace_root: e.target.value })}
            placeholder="~/.pao/workspaces"
          />
          <small>
            以稳定标识命名子目录。更改仅影响新会话，已有文件保留在原处。
          </small>
        </label>
      </div>
      <details className="st-inset">
        <summary>
          <Activity size={15} />
          本机诊断
        </summary>
        <dl className="st-data">
          <dt>存储</dt>
          <dd>{state.initialized ? "SQLite · 已启用" : "尚未启用"}</dd>
          <dt>连接可用</dt>
          <dd>
            {
              state.agents.filter(
                (a) => a.available && !state.settings.disabled.includes(a.id),
              ).length
            }{" "}
            / {state.agents.length}
          </dd>
          <dt>记录</dt>
          <dd>
            {state.bots.length} 个 Bot · {state.conversations.length} 个会话 ·{" "}
            {state.skills.length} 项技能
          </dd>
        </dl>
      </details>
      {state.initialized && <Operations state={state} onRecover={onRecover} />}
      <div className="st-inset st-stack st-compact">
        <h4>备份与恢复</h4>
        <p>仅处理 PAO 2.0 当前格式。备份包含私有聊天，妥善保管备份目录。</p>
        <div className="st-actions">
          <button
            disabled={!state.initialized}
            onClick={() => setOperation("backup")}
          >
            <HardDriveDownload size={15} />
            创建备份
          </button>
          <button onClick={() => setOperation("restore")}>
            <History size={15} />
            原样恢复
          </button>
        </div>
        <Notice ok>{result}</Notice>
      </div>
      {operation && (
        <Modal
          title={operation === "backup" ? "创建备份" : "原样恢复"}
          busy={busy}
          onClose={close}
          actions={
            <>
              <button disabled={busy} onClick={close}>
                取消
              </button>
              <button
                className="st-primary"
                disabled={
                  busy ||
                  (operation === "restore" &&
                    (!target.trim() || !snapshot.trim()))
                }
                onClick={() => void run(execute)}
              >
                {busy && <Spinner />}
                {operation === "backup" ? "确认备份" : "核验并恢复"}
              </button>
            </>
          }
        >
          <div className="st-body st-stack">
            {operation === "backup" ? (
              <p>
                将当前数据库与受管文件保存到独立目录，外部工作区和宿主凭据除外。未保存的设置不会进入备份。
              </p>
            ) : (
              <>
                <p>
                  仅恢复到新的空目录。快照可能包含后来已删除的聊天内容，当前安装不会被覆盖。恢复后，关闭服务并使用启动参数
                  --restored 指定目标目录。
                </p>
                <label className="st-field">
                  备份目录
                  <input
                    data-initial-focus
                    value={snapshot}
                    onChange={(e) => setSnapshot(e.target.value)}
                  />
                </label>
                <label className="st-field">
                  恢复目标
                  <input
                    value={target}
                    onChange={(e) => setTarget(e.target.value)}
                    placeholder="空目录的绝对路径"
                  />
                </label>
              </>
            )}
            <Notice>{error}</Notice>
          </div>
        </Modal>
      )}
    </>
  );
}
