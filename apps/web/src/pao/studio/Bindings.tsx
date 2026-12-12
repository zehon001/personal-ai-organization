import { useState } from "react";
import { Blocks, Library, Plus } from "lucide-react";
import { api, type Bot, type Skill } from "../api";
import type { StudioProps } from "./index";
import { SettingsWindow } from "./Settings";
import { matches, source, toggle } from "./Skills";
import { Modal, Notice, Spinner, useAction } from "./ui";

export function BindingPanel(props: StudioProps & { bot: Bot; group: string }) {
  const { bot, state, refresh, notify } = props;
  const [picker, setPicker] = useState<Skill[]>();
  const [library, setLibrary] = useState(false);
  const [selection, setSelection] = useState<string[]>([]);
  const [keyword, setKeyword] = useState("");
  const { busy, error, run, setError } = useAction();
  const names = Object.keys(bot.bindings);
  const available = picker?.filter(
    (s) => s.enabled && s.valid && !names.includes(s.name),
  );
  const picked =
    available
      ?.filter((skill) => selection.includes(skill.name))
      .map((skill) => skill.name) ?? [];
  function showPicker() {
    void run(async () => setPicker(await api<Skill[]>("/skills")));
  }
  function closePicker() {
    setPicker(undefined);
    setSelection([]);
    setKeyword("");
    setError("");
  }
  function bind(next: string[], update: string[] = []) {
    void run(async () => {
      await api("/bots/" + bot.id + "/skills", {
        names: next,
        refresh: update,
        expected: bot.bindings,
      });
      await refresh();
      notify("已保存技能绑定，下一轮将重新核验。");
      closePicker();
    });
  }
  return (
    <div className="st-stack">
      <div className="st-row st-wrap">
        <div className="st-grow">
          <h3>技能</h3>
          <p>
            绑定单独保存。下一轮开始时按实际连接核验加载能力，已有执行不受影响。
          </p>
        </div>
        <button className="st-soft" onClick={showPicker} disabled={busy}>
          {busy ? <Spinner /> : <Plus size={16} />}添加技能
        </button>
      </div>
      {!names.length && (
        <div className="st-empty">
          <Blocks size={30} />
          <p>尚未添加技能</p>
        </div>
      )}
      {names.map((name) => {
        const skill = state.skills.find((s) => s.name === name);
        const changed = skill && skill.sha256 !== bot.bindings[name];
        return (
          <div key={name} className="st-inset st-row st-wrap">
            <div className="st-grow">
              <h4>
                {name} <small>{skill ? source(skill) : "库中缺失"}</small>
              </h4>
              <p>{skill?.description}</p>
              <code>.agents/skills/{name}/</code>
              {skill && !skill.enabled && <small> · 已停用</small>}
              {changed && (
                <p>库中已有不同版本。保留当前绑定，直至你确认更新。</p>
              )}
            </div>
            {changed && (
              <button disabled={busy} onClick={() => bind(names, [name])}>
                更新绑定
              </button>
            )}
            <button
              disabled={busy}
              className="st-danger st-quiet"
              onClick={() => bind(names.filter((n) => n !== name))}
            >
              移除
            </button>
          </div>
        );
      })}
      {!picker && <Notice>{error}</Notice>}
      {picker && (
        <Modal
          title="添加技能"
          icon={Blocks}
          busy={busy}
          onClose={closePicker}
          actions={
            <>
              <button disabled={busy} onClick={closePicker}>
                取消
              </button>
              <button
                disabled={!picked.length || busy}
                className="st-primary"
                onClick={() => bind([...names, ...picked])}
              >
                添加所选技能{picked.length ? " · " + picked.length : ""}
              </button>
            </>
          }
        >
          <div className="st-body st-stack st-compact">
            <input
              type="search"
              aria-label="搜索可添加技能"
              placeholder="搜索可用技能"
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
            />
            {available
              ?.filter((s) => matches(s, keyword))
              .map((s) => (
                <label className="st-check st-inset" key={s.name}>
                  <input
                    type="checkbox"
                    checked={selection.includes(s.name)}
                    onChange={() => setSelection(toggle(selection, s.name))}
                  />
                  <span className="st-grow">
                    <b>{s.name}</b>
                    <small>{s.description}</small>
                  </span>
                </label>
              ))}
            {!available?.some((s) => matches(s, keyword)) && (
              <p>
                没有符合条件的技能。仅列出通过校验、已启用且尚未绑定的技能。
              </p>
            )}
            <button disabled={busy} onClick={() => setLibrary(true)}>
              <Library size={15} />
              前往设置中的技能库
            </button>
            <Notice>{error}</Notice>
          </div>
        </Modal>
      )}
      {library && (
        <SettingsWindow
          {...props}
          mode="settings"
          fromPicker
          onClose={() => {
            setLibrary(false);
            showPicker();
          }}
        />
      )}
    </div>
  );
}
