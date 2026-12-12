import { SelectField } from "../SelectField";
import { Operations, type Staging } from "./Operations";
import { useState } from "react";
import {
  Check,
  FolderInput,
  GitBranch,
  Library,
  RefreshCw,
  Trash2,
} from "lucide-react";
import { api, type Skill, type State } from "../api";
import type { StudioProps } from "./index";
import {
  Decision,
  Modal,
  Notice,
  Spinner,
  joinPath,
  useAction,
  useStatus,
} from "./ui";

export function source(skill: Skill) {
  return skill.source === "local_import" ? "本地导入" : "Agent 安装";
}
function boundTo(state: State, skill?: Skill) {
  return state.bots
    .filter((b) => skill?.bindings.includes(b.id))
    .map((b) => b.name + " (" + b.slug + ")")
    .join("、");
}
export function matches(skill: Skill, keyword: string) {
  return [skill.name, skill.description, source(skill)].some((v) =>
    v.toLowerCase().includes(keyword.trim().toLowerCase()),
  );
}
export function toggle(list: string[], item: string) {
  return list.includes(item) ? list.filter((n) => n !== item) : [...list, item];
}

type Candidate = Pick<Skill, "name" | "description" | "sha256" | "error"> & {
  path: string;
  conflict: boolean;
};
type ImportMode = "local" | "git";

export function SkillLibrary(props: StudioProps & { unsavedRoot: boolean }) {
  const { state, unsavedRoot, refresh } = props;
  const [keyword, setKeyword] = useState("");
  const [mode, setMode] = useState<ImportMode>();
  const [message, report] = useStatus();
  const [remove, setRemove] = useState<Skill>();
  const [checked, setChecked] = useState<Skill[]>();
  const { busy, error, run, setError } = useAction();
  const all = checked ?? state.skills;
  const shown = all.filter((s) => matches(s, keyword));
  function update(skill: Skill, operation: "enabled" | "delete") {
    setRemove(undefined);
    void run(async () => {
      const result = await api<{ issues?: string[] }>(
        "/skills/" + encodeURIComponent(skill.name) + "/" + operation,
        operation === "enabled"
          ? { enabled: !skill.enabled }
          : { sha256: skill.sha256 },
      );
      if (result.issues?.length)
        setError("记录已删除，文件清理待处理 · " + result.issues.join("，"));
      else
        report(
          operation === "delete"
            ? "已删除技能库副本"
            : skill.enabled
              ? "已停用技能"
              : "已启用技能",
        );
      setChecked(undefined);
      await refresh();
    });
  }
  return (
    <>
      <div>
        <h3>技能库</h3>
        <p>
          保存通过 SKILL.md 校验的完整目录。入库单独生效，取消设置仍会保留。
        </p>
        <code>{joinPath(state.settings.data_root, "skills")}/</code>
      </div>
      {unsavedRoot && <Notice>请先保存或撤销数据目录修改，再导入技能。</Notice>}
      <div className="st-actions st-wrap">
        <button
          className="st-soft"
          disabled={busy || unsavedRoot}
          onClick={() => setMode("local")}
        >
          <FolderInput size={15} />
          本地导入
        </button>
        <button disabled={busy || unsavedRoot} onClick={() => setMode("git")}>
          <GitBranch size={15} />
          从仓库安装
        </button>
        <button
          disabled={busy || !state.initialized}
          onClick={() =>
            void run(async () => setChecked(await api<Skill[]>("/skills")))
          }
        >
          {busy ? (
            <Spinner />
          ) : checked ? (
            <Check size={15} />
          ) : (
            <RefreshCw size={15} />
          )}
          校验技能
        </button>
      </div>
      <Notice>{error}</Notice>
      {!error && <Notice ok>{message}</Notice>}
      <input
        type="search"
        value={keyword}
        aria-label="搜索技能"
        placeholder="搜索名称、说明或入库方式"
        onChange={(e) => setKeyword(e.target.value)}
      />
      {!shown.length && (
        <div className="st-empty">
          <Library size={30} />
          <p>{keyword ? "没有匹配的技能" : "技能库为空"}</p>
        </div>
      )}
      {shown.map((s) => (
        <div className="st-inset st-stack st-compact" key={s.name}>
          <div className="st-row st-wrap">
            <h4>{s.name}</h4>
            <span className="st-tag">{source(s)}</span>
            <div className="st-actions st-push">
              <button
                className="st-quiet"
                disabled={busy}
                onClick={() => update(s, "enabled")}
              >
                {s.enabled ? "停用" : "启用"}
              </button>
              <button
                className="st-icon st-danger"
                disabled={busy}
                aria-label={"删除 " + s.name}
                title="删除"
                onClick={() => setRemove(s)}
              >
                <Trash2 size={15} />
              </button>
            </div>
          </div>
          <p>{s.description}</p>
          <small>
            {new Date(s.imported_at).toLocaleString()} · {s.bindings.length} 个
            Bot ·{" "}
            {checked
              ? s.valid
                ? "校验通过"
                : "校验失败"
              : "指纹 " + s.sha256.slice(0, 12)}
          </small>
          <Notice>{s.error}</Notice>
        </div>
      ))}
      {mode && (
        <ImportDialog
          {...props}
          notify={report}
          modeChoice={mode}
          close={() => {
            setMode(undefined);
            setChecked(undefined);
          }}
        />
      )}
      {remove && (
        <Decision
          title="删除技能副本"
          confirm={remove.bindings.length ? "返回技能库" : "确认删除"}
          destructive={!remove.bindings.length}
          onClose={() => setRemove(undefined)}
          onAccept={() =>
            remove.bindings.length
              ? setRemove(undefined)
              : update(remove, "delete")
          }
        >
          <p>{remove.name}</p>
          <p>
            {remove.bindings.length
              ? "请先解除以下 Bot 的绑定。" + boundTo(state, remove)
              : "将移除库中副本，原始目录保留。若有受管副本仍在使用，删除将停止。"}
          </p>
        </Decision>
      )}
    </>
  );
}

export function ImportDialog({
  state,
  refresh,
  notify,
  modeChoice,
  close,
  recovered,
}: StudioProps & {
  modeChoice: ImportMode;
  close: () => void;
  recovered?: Staging;
}) {
  const local = modeChoice === "local";
  const [path, setPath] = useState("");
  const [installed, setInstalled] = useState<string[]>();
  const [subdir, setSubdir] = useState("");
  const [authorized, setAuthorized] = useState(false);
  const [stage, setStage] = useState<Staging | undefined>(recovered);
  const [retained, setRetained] = useState(false);
  const [list, setList] = useState<Candidate[]>();
  const [chosen, setChosen] = useState<string[]>([]);
  const [done, setDone] = useState<string[]>([]);
  const { busy, run, error, setError } = useAction();
  const { settings } = state;
  const agent = state.agents.find((a) => a.id === settings.default_agent);
  const enabled =
    local ||
    (state.initialized &&
      agent?.available &&
      agent.permissions.includes("read") &&
      !settings.disabled.includes(agent.id));
  const destination = joinPath(settings.data_root, "skills");
  async function release() {
    if (!stage) return;
    try {
      await api("/operations/" + stage.operation_id + "/release", {});
      setStage(undefined);
      setRetained(false);
    } catch (err) {
      setRetained(true);
      throw new Error(
        "暂存目录尚未清理，可再次尝试。" + (err as Error).message,
      );
    }
  }
  function finish(reselect = false) {
    void run(async () => {
      await release();
      if (!reselect) close();
      else {
        setList(undefined);
        setDone([]);
        setChosen([]);
        setAuthorized(false);
      }
    });
  }
  function check() {
    void run(async () => {
      let directory = stage?.path ?? path.trim();
      if (!local && !stage) {
        if (!authorized) return;
        setAuthorized(false);
        const installation = await api<Staging>("/install", {
          url: directory,
          subdir: subdir.trim(),
          authorized: true,
        });
        directory = installation.path;
        setStage(installation);
      }
      const items = await api<Candidate[]>("/skills/check", {
        path: directory,
      });
      setList(items);
      setChosen(
        items.filter((i) => !i.error && !i.conflict).map((i) => i.path),
      );
    });
  }
  function apply() {
    void run(async () => {
      if (!state.initialized) {
        await api("/init", { data_root: settings.data_root });
        await refresh();
      }
      const failures: string[] = [];
      for (const item of list ?? []) {
        if (!chosen.includes(item.path) || done.includes(item.path)) continue;
        try {
          await api("/skills/import", {
            path: item.path,
            sha256: item.sha256,
            replace: item.conflict,
          });
          setDone((prev) => [...prev, item.path]);
        } catch (err) {
          failures.push(item.name + " · " + (err as Error).message);
        }
      }
      await refresh();
      if (failures.length) {
        setError(failures.join("\n"));
        return;
      }
      await release();
      notify("已导入所选技能");
      close();
    });
  }
  return (
    <Modal
      title={local ? "本地导入" : "从仓库安装"}
      icon={local ? FolderInput : GitBranch}
      busy={busy}
      onClose={() => finish()}
      actions={
        <>
          <button disabled={busy} onClick={() => finish()}>
            返回技能库
          </button>
          {list ? (
            <button
              className="st-primary"
              disabled={busy || !chosen.some((item) => !done.includes(item))}
              onClick={apply}
            >
              {busy ? <Spinner /> : null}
              {state.initialized ? "确认入库" : "启用目录并入库"}
            </button>
          ) : (
            <button
              className="st-primary"
              disabled={
                busy ||
                (!stage &&
                  (!path.trim() || !enabled || (!local && !authorized)))
              }
              onClick={check}
            >
              {busy ? <Spinner /> : null}
              {local || stage ? "检查目录" : "开始安装"}
            </button>
          )}
        </>
      }
    >
      <div className="st-body st-stack">
        <label className="st-field">
          {local ? "本地技能目录" : stage ? "暂存目录" : "Git 仓库地址"}
          <input
            data-initial-focus
            value={stage?.path ?? path}
            readOnly={!!stage || !!list || busy}
            placeholder={local ? "如 ~/.agents/skills/my-skill" : "https://…"}
            onChange={(e) => {
              setAuthorized(false);
              setPath(e.target.value);
            }}
          />
          {local && (
            <small>
              填写本机绝对路径或 ~/
              开头的路径。可选择单个技能目录或它们的父目录。
            </small>
          )}
        </label>
        {local && !list && (
          <div className="st-stack st-compact">
            <button
              className="st-soft"
              disabled={busy}
              onClick={() =>
                void run(async () =>
                  setInstalled(await api<string[]>("/skills/discover", {})),
                )
              }
            >
              <Library size={15} />
              发现本机已安装技能
            </button>
            {installed &&
              (installed.length ? (
                <SelectField
                  label="选择目录"
                  value={path}
                  onChange={setPath}
                  options={[
                    { value: "", label: "请选择技能" },
                    ...installed.map((dir) => ({ value: dir, label: dir })),
                  ]}
                />
              ) : (
                <small>
                  未在 ~/.agents/skills 或 ~/.codex/skills
                  发现可直接读取的目录。
                </small>
              ))}
          </div>
        )}
        {!local && (
          <>
            {!stage && (
              <label className="st-field">
                子目录
                <input
                  value={subdir}
                  onChange={(e) => {
                    setAuthorized(false);
                    setSubdir(e.target.value);
                  }}
                  readOnly={!!stage || !!list || busy}
                  placeholder="选填"
                />
              </label>
            )}
            {enabled || stage ? (
              <>
                {!stage && (
                  <p>
                    PAO 获取代码到独立暂存区{" "}
                    <code>{joinPath(settings.data_root, "staging")}/</code>
                    。默认 Agent {agent?.name} {agent?.identity}{" "}
                    只读检查仓库地址、提交号与技能名，不会执行脚本。
                  </p>
                )}
                {!stage && (
                  <label className="st-check">
                    <input
                      type="checkbox"
                      disabled={busy}
                      checked={authorized}
                      onChange={(e) => setAuthorized(e.target.checked)}
                    />
                    仅本次允许 PAO 联网获取上述仓库并写入暂存区
                  </label>
                )}
                {stage && (
                  <div className="st-inset">
                    <h4>Agent 检查结果</h4>
                    <pre>{stage.text}</pre>
                    <Notice>{stage.issues?.join("，")}</Notice>
                    <small>
                      完成入库、重新选择或返回技能库时清理本次暂存目录。
                    </small>
                  </div>
                )}
              </>
            ) : (
              <Notice>请先保存可用的默认 Agent，或返回选择本地导入。</Notice>
            )}
          </>
        )}
        <p>
          目标目录 <code>{destination}/</code>
        </p>
        {!state.initialized && (
          <p>
            首次入库将启用数据目录 <code>{settings.data_root}</code>
            ，请确认目录为空。启用后位置只读。
          </p>
        )}
        {list?.map((item) => {
          const imported = done.includes(item.path);
          const bound = boundTo(
            state,
            state.skills.find((s) => s.name === item.name),
          );
          return (
            <label key={item.path} className="st-check st-inset">
              <input
                type="checkbox"
                checked={chosen.includes(item.path)}
                disabled={busy || !!item.error || imported}
                onChange={() => setChosen(toggle(chosen, item.path))}
              />
              <span className="st-grow">
                <b>{item.name}</b>
                <small>{item.path}</small>
                <small>{item.description}</small>
                {imported ? (
                  <span className="st-tag st-on">已入库</span>
                ) : item.error ? (
                  <span role="alert">{item.error}</span>
                ) : item.conflict ? (
                  <span role="alert">
                    同名内容变更，勾选确认更新库中副本。
                    {bound ? "现有绑定不变，涉及 " + bound : "暂无绑定。"}
                  </span>
                ) : (
                  <span className="st-tag">校验通过</span>
                )}
              </span>
            </label>
          );
        })}
        {(list || stage) && (
          <div className="st-actions">
            <button disabled={busy} onClick={() => finish(true)}>
              重新选择
            </button>
            {retained && (
              <button disabled={busy} onClick={close}>
                保留暂存区并返回
              </button>
            )}
          </div>
        )}
        <Notice>{error}</Notice>
        {!local && !stage && (busy || error) && (
          <Operations
            state={state}
            kind="install"
            onRecover={
              busy
                ? undefined
                : (stage) => {
                    setError("");
                    setStage(stage);
                  }
            }
          />
        )}
      </div>
    </Modal>
  );
}
