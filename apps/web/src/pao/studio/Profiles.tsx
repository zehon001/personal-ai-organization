import { Operations } from "./Operations";
import { useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  Check,
  CheckCheck,
  FilePlus2,
  List,
  NotebookText,
  Plus,
  Save,
  Sparkles,
  Trash2,
  Undo2,
  WandSparkles,
} from "lucide-react";
import { api, type Bot, type Profile, type State } from "../api";
import { Decision, Modal, Notice, Spinner, useAction } from "./ui";
import {
  type Body,
  type Kind,
  type Section,
  formatTitle,
  invalidTitle,
  leadName,
  parse,
  serialize,
} from "./profile";

const suggestions = {
  cards: ["身份", "背景", "角色定位", "职责与非职责", "专业领域", "性格与人设", "表达方式"],
  norms: ["工作原则", "沟通规则", "工作质量标准", "工作方法指导", "禁止行为", "异常处理与升级规则"],
};
type Whole = { raw: string; issue: string } | null;
type Props = {
  state: State;
  bot: Bot;
  draft: Profile;
  kind: Kind;
  selected: string;
  dirty: boolean;
  edit: (patch: Partial<Profile>) => void;
  select: (id: string) => void;
  save: () => void;
  whole: Whole;
  setWhole: (value: Whole) => void;
};

export function Profiles({
  state,
  bot,
  draft,
  kind,
  selected,
  dirty,
  edit,
  select,
  save,
  whole,
  setWhole,
}: Props) {
  const [remove, setRemove] = useState(false);
  const cards = kind === "cards";
  const title = cards ? "角色卡" : "行为规范";
  const card = draft.cards.find((c) => c.id === selected) ?? draft.cards[0];
  const body = cards ? card : draft.norms;
  function add() {
    if (!cards) {
      edit({ norms: { lead: "", sections: [] } });
      return;
    }
    const id = crypto.randomUUID();
    edit({
      cards: [...draft.cards, { id, name: "新角色卡", tags: [], lead: "", sections: [] }],
      active_card: draft.active_card || id,
    });
    select(id);
    requestAnimationFrame(() => document.getElementById("st-card-name")?.focus());
  }
  function removePart() {
    if (cards) {
      const next = draft.cards.filter((c) => c.id !== card.id);
      edit({ cards: next, active_card: card.id === draft.active_card ? "" : draft.active_card });
      select(next[0]?.id ?? "");
    } else edit({ norms: null });
    setWhole(null);
    setRemove(false);
  }
  function updateCard(patch: Partial<typeof card>) {
    edit({ cards: draft.cards.map((c) => (c.id === card.id ? { ...c, ...patch } : c)) });
  }
  return (
    <div className={cards ? "st-profiles" : "st-norms"}>
      {cards && (
        <aside className="st-card-list">
          <h4>
            角色卡 <small>{draft.cards.length}</small>
          </h4>
          {draft.cards.map((c) => (
            <button key={c.id} aria-pressed={card.id === c.id} onClick={() => select(c.id)}>
              <span>{c.name.trim() || "未命名角色卡"}</span>
              {draft.active_card === c.id && (
                <em className="st-tag">
                  <Check size={12} />
                  使用中
                </em>
              )}
              {c.tags.some((t) => t.trim()) && <small>{c.tags.filter((t) => t.trim()).join(" · ")}</small>}
            </button>
          ))}
          <button className="st-add" onClick={add} disabled={!!whole?.issue}>
            <Plus size={15} />
            新增角色卡
          </button>
        </aside>
      )}
      <div className="st-stack">
        <div className="st-row st-wrap">
          <div className="st-grow">
            <h3>编辑{title}</h3>
            <p>
              {cards
                ? draft.active_card
                  ? "使用中的角色卡决定新会话的人设。"
                  : "请选择要使用的角色卡。"
                : "前言定义行为边界，分节补充具体约定。"}
            </p>
          </div>
          <div className="st-actions">
            {cards && card && card.id !== draft.active_card && (
              <button onClick={() => edit({ active_card: card.id })}>
                <CheckCheck size={15} />
                设为使用
              </button>
            )}
            {body && (
              <button className="st-danger st-quiet" onClick={() => setRemove(true)}>
                <Trash2 size={14} />
                删除
              </button>
            )}
            <button onClick={save} className="st-soft" disabled={!dirty || !!whole?.issue}>
              {dirty ? (
                <>
                  <Save size={14} />
                  保存本分区
                </>
              ) : (
                <>
                  <Check size={14} />
                  已保存
                </>
              )}
            </button>
          </div>
        </div>
        {cards && card && (
          <div className="st-card-fields">
            <label className="st-field">
              名字
              <input
                id="st-card-name"
                value={card.name}
                maxLength={60}
                onChange={(e) => updateCard({ name: e.target.value })}
              />
            </label>
            <label className="st-field">
              标签
              <input
                value={card.tags.join("，")}
                placeholder="以逗号分隔"
                onChange={(e) => updateCard({ tags: e.target.value ? e.target.value.split(/[,，]/) : [] })}
              />
            </label>
            <label className="st-field">
              稳定标识
              <input readOnly value={bot.slug} />
            </label>
          </div>
        )}
        {body ? (
          <TextSections
            key={cards ? card.id : "norms"}
            kind={kind}
            state={state}
            bot={bot}
            draft={draft}
            value={body}
            onChange={(next) => (cards ? updateCard(next) : edit({ norms: next }))}
            whole={whole}
            setWhole={setWhole}
          />
        ) : (
          <div className="st-empty">
            <FilePlus2 size={28} />
            <p>尚未添加{title}</p>
            <button className="st-soft" onClick={add}>
              <Plus size={14} />
              新增{title}
            </button>
          </div>
        )}
      </div>
      {remove && (
        <Decision
          title={"删除" + title}
          confirm="确认删除"
          destructive
          onAccept={removePart}
          onClose={() => setRemove(false)}
        >
          <p>将从编辑草稿移除「{cards ? card.name : "行为规范"}」。保存后写入草稿，已发布版本不受影响。</p>
          {cards && card.id === draft.active_card && <p>此卡正在使用，发布前请另设一张使用中的角色卡。</p>}
        </Decision>
      )}
    </div>
  );
}

function TextSections({
  kind,
  state,
  bot,
  draft,
  value,
  onChange,
  whole,
  setWhole,
}: Pick<Props, "kind" | "state" | "bot" | "draft" | "whole" | "setWhole"> & {
  value: Body;
  onChange: (next: Body) => void;
}) {
  const [removing, setRemoving] = useState<Section>();
  const [removed, setRemoved] = useState<{ section: Section; position: number }>();
  const [request, setRequest] = useState<Section>();
  const { lead, sections } = value;
  const first = { id: "", text: lead, title: leadName(kind) };
  const pieces = [first, ...sections];
  const count = pieces.reduce((n, s) => n + Array.from(s.text).length, 0);
  function patch(id: string, change: Partial<Section>) {
    onChange(
      !id
        ? { lead: change.text ?? lead, sections }
        : { lead, sections: sections.map((s) => (s.id === id ? { ...s, ...change } : s)) },
    );
  }
  function insert(section: Section, position = sections.length) {
    const next = sections.slice();
    next.splice(position, 0, section);
    onChange({ lead, sections: next });
    requestAnimationFrame(() =>
      document.getElementById(`st-${section.title ? "body" : "title"}-${section.id}`)?.focus(),
    );
  }
  function add(title: string) {
    insert({ id: crypto.randomUUID(), title, text: "" });
  }
  function move(section: Section, offset: number) {
    const index = sections.indexOf(section);
    const next = sections.slice();
    next.splice(index, 1);
    next.splice(index + offset, 0, section);
    onChange({ lead, sections: next });
    requestAnimationFrame(() =>
      document.getElementById("st-title-" + section.id)?.scrollIntoView({ block: "nearest" }),
    );
  }
  function remove(section: Section) {
    setRemoved({ section, position: sections.indexOf(section) });
    onChange({ lead, sections: sections.filter((s) => s.id !== section.id) });
    setRemoving(undefined);
  }
  function changeRaw(raw: string) {
    try {
      const parsed = parse(kind, raw, value);
      setWhole({ raw, issue: "" });
      onChange(parsed);
    } catch (error) {
      setWhole({ raw, issue: (error as Error).message });
    }
  }
  return (
    <div className="st-stack st-compact">
      <div className="st-row">
        <div className="st-switch" role="group" aria-label="编辑方式">
          <button aria-pressed={!whole} disabled={!!whole?.issue} onClick={() => setWhole(null)}>
            <List size={15} />
            分节
          </button>
          <button
            aria-pressed={!!whole}
            onClick={() => {
              if (!whole) changeRaw(serialize(kind, value));
            }}
          >
            <NotebookText size={15} />
            整段
          </button>
        </div>
        <small className="st-push">
          {pieces.length} 节 · {count} 字
        </small>
      </div>
      {whole ? (
        <div className="st-stack st-compact">
          <p>
            用独立一行的 <code>{formatTitle(kind, "标题")}</code> 分节。正文中同样的行请在行首加{" "}
            <code>\</code>。
          </p>
          <textarea
            id="st-whole"
            aria-label="整段编辑"
            rows={13}
            value={whole.raw}
            aria-invalid={!!whole.issue}
            onChange={(e) => changeRaw(e.target.value)}
          />
          {whole.issue && (
            <Notice>
              {whole.issue}{" "}
              <button className="st-quiet" onClick={() => setWhole(null)}>
                放弃这次无效输入
              </button>
            </Notice>
          )}
        </div>
      ) : (
        <>
          {pieces.map((s, i) => {
            const label = s.title.trim() || "未命名小节";
            return (
              <section key={s.id} className={`st-piece st-tone-${i % 6}`} aria-label={label}>
                <div className="st-piece-head">
                  <div className="st-label">
                    {i === 0 ? (
                      <label htmlFor="st-lead">{s.title}</label>
                    ) : (
                      <input
                        id={"st-title-" + s.id}
                        aria-label="小节标题"
                        aria-invalid={invalidTitle(s.title)}
                        maxLength={200}
                        value={s.title}
                        placeholder="输入小节标题"
                        onChange={(e) => patch(s.id, { title: e.target.value })}
                      />
                    )}
                  </div>
                  <small>{Array.from(s.text).length} 字</small>
                  <div className="st-actions">
                    {i > 0 && (
                      <>
                        <button
                          className="st-icon"
                          aria-label="小节上移"
                          title="上移"
                          disabled={i === 1}
                          onClick={() => move(s, -1)}
                        >
                          <ArrowUp size={15} />
                        </button>
                        <button
                          className="st-icon"
                          aria-label="小节下移"
                          title="下移"
                          disabled={i === sections.length}
                          onClick={() => move(s, 1)}
                        >
                          <ArrowDown size={15} />
                        </button>
                        <button
                          className="st-icon st-danger"
                          aria-label="删除小节"
                          title="删除"
                          onClick={() => (s.text.trim() ? setRemoving(s) : remove(s))}
                        >
                          <Trash2 size={14} />
                        </button>
                      </>
                    )}
                    <button className="st-ai" onClick={() => setRequest(s)}>
                      <Sparkles size={15} />
                      {s.text.trim() ? "AI 润色" : "AI 写一版"}
                    </button>
                  </div>
                </div>
                {i > 0 && invalidTitle(s.title) && <small role="alert">请填写小节标题，去掉分节标记。</small>}
                <textarea
                  id={i ? "st-body-" + s.id : "st-lead"}
                  aria-label={label}
                  rows={Math.max(3, Math.min(18, s.text.split("\n").length + 1))}
                  value={s.text}
                  onChange={(e) => patch(s.id, { text: e.target.value })}
                  placeholder={
                    i
                      ? "写下这一节的内容。"
                      : kind === "cards"
                        ? "介绍你的身份、擅长的事和能提供的帮助。"
                        : "概述行为准则的目标和适用范围。"
                  }
                />
              </section>
            );
          })}
          {removed && (
            <div className="st-row">
              <p>已移除「{removed.section.title || "未命名小节"}」</p>
              <button
                className="st-quiet"
                onClick={() => {
                  insert(removed.section, removed.position);
                  setRemoved(undefined);
                }}
              >
                <Undo2 size={14} />
                撤销移除
              </button>
            </div>
          )}
          <div className="st-templates">
            <small>加一节</small>
            {suggestions[kind].map((title) => (
              <button key={title} aria-label={"添加" + title} onClick={() => add(title)}>
                {title}
              </button>
            ))}
            <button onClick={() => add("")}>
              <Plus size={14} />
              自己起名
            </button>
          </div>
        </>
      )}
      {removing && (
        <Decision
          title="移除小节"
          confirm="确认移除"
          destructive
          onAccept={() => remove(removing)}
          onClose={() => setRemoving(undefined)}
        >
          <p>移除「{removing.title || "未命名小节"}」及其正文。可在当前分区撤销。</p>
        </Decision>
      )}
      {request && (
        <Writing
          state={state}
          bot={bot}
          draft={draft}
          request={request}
          kind={kind}
          stale={pieces.find((p) => p.id === request.id)?.text !== request.text}
          onApply={(text) => {
            patch(request.id, { text });
            setRequest(undefined);
          }}
          onClose={() => setRequest(undefined)}
        />
      )}
    </div>
  );
}

function Writing({
  state,
  bot,
  draft,
  request,
  kind,
  stale,
  onClose,
  onApply,
}: Pick<Props, "state" | "bot" | "draft" | "kind"> & {
  request: Section;
  stale: boolean;
  onClose: () => void;
  onApply: (text: string) => void;
}) {
  const [background, setBackground] = useState([draft.name, draft.specialty].filter(Boolean).join(" · "));
  const [result, setResult] = useState("");
  const [warning, setWarning] = useState("");
  const { settings } = state;
  const agent = state.agents.find((a) => a.id === settings.default_agent);
  const ready =
    agent?.available && agent.permissions.includes("read") && !settings.disabled.includes(agent.id);
  const { busy, run, error } = useAction();
  const title = Array.from(
    (kind === "cards" ? "角色卡" : "行为规范") + " · " + (request.title || "自定义小节"),
  )
    .slice(0, 200)
    .join("");
  function generate() {
    void run(async () => {
      const answer = await api<{ text: string; issues?: string[] }>("/polish", {
        bot_id: bot.id,
        title,
        text: request.text,
        background,
      });
      if (!answer.text?.trim()) throw new Error("Agent 没有返回正文，请调整背景后重试。");
      setResult(answer.text);
      setWarning(answer.issues?.join("，") ?? "");
    });
  }
  return (
    <Modal
      title={request.text.trim() ? "AI 润色" : "AI 写一版"}
      icon={WandSparkles}
      busy={busy}
      onClose={onClose}
      actions={
        <>
          <button disabled={busy} onClick={onClose}>
            {result ? "保留原文" : "取消"}
          </button>
          {result ? (
            <button className="st-primary" disabled={stale} onClick={() => onApply(result)}>
              应用到草稿
            </button>
          ) : (
            <button className="st-primary" disabled={!ready || busy} onClick={generate}>
              {busy ? <Spinner /> : <Sparkles size={16} />}
              {busy ? "生成中" : "确认生成"}
            </button>
          )}
        </>
      }
    >
      <div className="st-body st-stack">
        <h3>{title}</h3>
        <p>
          将小节标题、原文和下方背景交给 {agent?.name || "默认 Agent"} {settings.default_model}
          。不会创建聊天。
        </p>
        {!!request.text && (
          <div className="st-inset">
            <h4>原文</h4>
            <pre>{request.text}</pre>
          </div>
        )}
        <label className="st-field">
          必要背景
          <textarea
            disabled={busy || !!result}
            rows={2}
            maxLength={5000}
            value={background}
            onChange={(e) => setBackground(e.target.value)}
            placeholder="可留空"
          />
        </label>
        {result && (
          <div className="st-inset">
            <h4>AI 建议</h4>
            <pre>{result}</pre>
          </div>
        )}
        <Notice>{warning}</Notice>
        {stale && <Notice>原文有变动，请复制建议后重新核对。</Notice>}
        {!ready && <Notice>请先在设置中选择可用的默认 Agent。</Notice>}
        <Notice>{error}</Notice>
        {(busy || error) && <Operations state={state} kind="polish" botId={bot.id} />}
      </div>
    </Modal>
  );
}
