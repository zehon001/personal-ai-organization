import { useRef, useState } from "react";
import { useConfirmation } from "./Confirmation";
import { Feedback } from "./ui";
import { ArrowDown, ArrowUp, Plus, Save, Sparkles, Trash2 } from "lucide-react";
import { asList } from "./bot-profile";
import type { Values } from "./studio-fields";

type Kind = "card" | "norms";
type Section = { id: string; title: string; text: string };
type Issue = { path: string; message: string };
type PolishRequest = {
  kind: Kind;
  title: string;
  text: string;
  others: string[];
};

const templates = {
  card: [
    "身份",
    "背景",
    "角色定位",
    "职责与非职责",
    "专业领域",
    "性格与人设",
    "表达方式",
  ],
  norms: [
    "工作原则",
    "沟通规则",
    "工作质量标准",
    "工作方法指导",
    "禁止行为",
    "异常处理与升级规则",
  ],
};
const leadId = "";

function headingTitle(kind: Kind, line: string) {
  return (
    /^【(.*)】$/.exec(line)?.[1] ??
    (kind === "norms" ? /^## (.*)$/.exec(line)?.[1] : undefined)
  );
}

function wholeText(kind: Kind, lead: string, sections: Section[]) {
  const escape = (body: string) =>
    body
      .split("\n")
      .map((line) =>
        headingTitle(kind, line) !== undefined || line.startsWith("\\")
          ? "\\" + line
          : line,
      )
      .join("\n");
  return [
    ...(lead ? [escape(lead)] : []),
    ...sections.map(
      ({ title, text }) =>
        `${kind === "card" ? `【${title}】` : `## ${title}`}\n${escape(text)}`,
    ),
  ].join("\n\n");
}

function parseWhole(kind: Kind, document: string, previous: Section[]) {
  const lines = document.replace(/\r\n?/g, "\n").split("\n");
  const starts = lines.flatMap((line, i) => {
    const title = headingTitle(kind, line);
    return title === undefined ? [] : [{ title, i }];
  });
  const body = (start: number, next: number | undefined) => {
    const end =
      next !== undefined && next > start && lines[next - 1] === ""
        ? next - 1
        : next;
    return lines
      .slice(start, end)
      .map((line) => {
        const unescaped = line.slice(1);
        return line.startsWith("\\") &&
          (unescaped.startsWith("\\") ||
            headingTitle(kind, unescaped) !== undefined)
          ? unescaped
          : line;
      })
      .join("\n");
  };
  const sections = starts.map(({ title, i }, index) => ({
    id: "",
    title,
    text: body(i + 1, starts[index + 1]?.i),
  }));
  const available = new Set(previous);
  const matches = [
    (a: Section, b: Section) => a.title === b.title && a.text === b.text,
    (a: Section, b: Section) => a.title === b.title,
    (a: Section, b: Section) => a.text === b.text,
  ];
  for (const match of matches) {
    for (const section of sections.filter((item) => !item.id)) {
      const existing = [...available].find((item) => match(item, section));
      if (existing) {
        section.id = existing.id;
        available.delete(existing);
      }
    }
  }
  return {
    lead: body(0, starts[0]?.i),
    sections: sections.map((section) => ({
      ...section,
      id: section.id || crypto.randomUUID(),
    })),
  };
}

type EditorProps = {
  value: Values;
  disabled: boolean;
  issues: Issue[];
  onChange: (value: Values) => void;
  onPolish: (request: PolishRequest) => Promise<{ text: string }>;
};
function StableSlugField({ value }: { value: string }) {
  return (
    <div className="studio-field">
      <label htmlFor="role-card-slug">稳定标识</label>
      <div className="studio-role-slug-control">
        <input
          id="role-card-slug"
          value={value}
          disabled
          aria-describedby="role-card-slug-help"
        />
        <small id="role-card-slug-help" className="studio-role-slug-help">
          创建 Bot 时设置。
        </small>
      </div>
    </div>
  );
}

function TextSectionsEditor({
  kind,
  root,
  value,
  disabled,
  issues,
  onChange,
  onPolish,
  stableSlug,
}: EditorProps & { kind: Kind; root: string; stableSlug?: string }) {
  const lead = String(value.lead ?? "");
  const sections = asList(value.sections) as Section[];
  const modeKey = "pao.profile-editor." + kind;
  const [whole, setWhole] = useState<string | null>(() => {
    if (disabled) return null;
    try {
      return localStorage.getItem(modeKey) === "whole"
        ? wholeText(kind, lead, sections)
        : null;
    } catch {
      return null;
    }
  });
  const [polishing, setPolishing] = useState<string | null>(null);
  const [suggestions, setSuggestions] = useState<
    Record<string, { original: string; text: string }>
  >({});
  const [polishError, setPolishError] = useState<{
    id: string;
    message: string;
  }>();
  const confirm = useConfirmation();
  const [removed, setRemoved] = useState<{ section: Section; index: number }>();
  const roleCard = kind === "card";
  const leadLabel = roleCard ? "开场" : "前言";

  function changeMode(mode: "split" | "whole") {
    if ((whole === null) === (mode === "split")) return;
    setWhole(mode === "whole" ? wholeText(kind, lead, sections) : null);
    try {
      localStorage.setItem(modeKey, mode);
    } catch {
      // Storage can be unavailable when the console runs in a restricted frame.
    }
  }

  function editSection(id: string, patch: Partial<Section>) {
    if (id === leadId) onChange({ ...value, lead: patch.text ?? lead });
    else
      onChange({
        ...value,
        sections: sections.map((section) =>
          section.id === id ? { ...section, ...patch } : section,
        ),
      });
  }

  function addSection(title: string) {
    const id = crypto.randomUUID();
    onChange({ ...value, sections: [...sections, { id, title, text: "" }] });
    requestAnimationFrame(() =>
      document
        .getElementById(`${root}-${id}-${title ? "text" : "title"}`)
        ?.focus(),
    );
  }

  function moveSection(index: number, offset: number) {
    const next = [...sections];
    const target = index + offset;
    [next[index], next[target]] = [next[target], next[index]];
    onChange({ ...value, sections: next });
  }

  async function deleteSection(section: Section) {
    if (section.text.trim() && !(await confirm({
      title: "移除草稿小节",
      detail: `将从草稿移除「${section.title.trim() || "未命名小节"}」。可在当前编辑区撤销。`,
      label: "确认移除小节",
    }))) return;
    setRemoved({ section, index: sections.findIndex((item) => item.id === section.id) });
    onChange({ ...value, sections: sections.filter((item) => item.id !== section.id) });
  }

  function restoreSection() {
    if (!removed) return;
    const next = [...sections];
    next.splice(removed.index, 0, removed.section);
    onChange({ ...value, sections: next });
    setRemoved(undefined);
    requestAnimationFrame(() => document.getElementById(`${root}-${removed.section.id}-text`)?.focus());
  }

  async function polishSection(section: Section, title: string) {
    setPolishing(section.id);
    setPolishError(undefined);
    try {
      const polishTitle = (value: string) =>
        Array.from(value.trim()).slice(0, 200).join("");
      const { text } = await onPolish({
        kind,
        title: polishTitle(title),
        text: section.text,
        others: sections
          .filter((item) => item.id !== section.id && item.title.trim())
          .slice(0, 20)
          .map((item) => polishTitle(item.title)),
      });
      setSuggestions((existing) => ({
        ...existing,
        [section.id]: { original: section.text, text },
      }));
    } catch (error) {
      setPolishError({ id: section.id, message: (error as Error).message });
    } finally {
      setPolishing(null);
    }
  }

  function renderSection(section: Section, index: number) {
    const fixed = index < 0;
    const title = fixed ? leadLabel : section.title.trim() || "未命名小节";
    const id = `${root}-${section.id || "lead"}`;
    const path = fixed ? `${root}.lead` : `${root}.sections.${index}`;
    const issue = issues.find(
      (item) => item.path === path || item.path.startsWith(path + "."),
    );
    const suggestion = suggestions[section.id];
    const comparing = suggestion?.original === section.text;
    function acceptSuggestion(accept: boolean) {
      if (accept) editSection(section.id, { text: suggestion.text });
      setSuggestions((current) =>
        Object.fromEntries(
          Object.entries(current).filter(([key]) => key !== section.id),
        ),
      );
    }
    return (
      <section
        className="studio-text-card studio-profile-card"
        key={section.id}
        aria-label={title}
      >
        <div className="studio-card-head">
          {fixed ? (
            <label htmlFor={`${id}-text`}>{title}</label>
          ) : (
            <input
              id={`${id}-title`}
              aria-label="小节标题"
              className="studio-card-title"
              placeholder="这一节叫什么"
              value={section.title}
              maxLength={200}
              disabled={comparing || polishing === section.id}
              onChange={(event) =>
                editSection(section.id, { title: event.target.value })
              }
            />
          )}
          <small>{Array.from(section.text).length} 字</small>
          <div className="studio-profile-card-actions">
            {!fixed && (
              <>
                <button
                  type="button"
                  className="icon-button"
                  aria-label="小节上移"
                  title="往上移"
                  disabled={index === 0 || comparing}
                  onClick={() => moveSection(index, -1)}
                >
                  <ArrowUp size={13} aria-hidden="true" />
                </button>
                <button
                  type="button"
                  className="icon-button"
                  aria-label="小节下移"
                  title="往下移"
                  disabled={index === sections.length - 1 || comparing}
                  onClick={() => moveSection(index, 1)}
                >
                  <ArrowDown size={13} aria-hidden="true" />
                </button>
                <button
                  type="button"
                  className="icon-button studio-card-delete"
                  aria-label="删除小节"
                  title="删掉这一节"
                  disabled={comparing || polishing === section.id}
                  onClick={() => void deleteSection(section)}
                >
                  <Trash2 size={13} aria-hidden="true" />
                </button>
              </>
            )}
            <button
              type="button"
              className="studio-card-polish"
              disabled={polishing !== null || comparing}
              onClick={() => void polishSection(section, title)}
            >
              <Sparkles size={13} aria-hidden="true" />
              {polishing === section.id
                ? "润色中"
                : section.text.trim()
                  ? "AI 润色"
                  : "AI 写一版"}
            </button>
          </div>
        </div>
        <textarea
          id={`${id}-text`}
          aria-label={title}
          value={section.text}
          aria-invalid={!!issue}
          aria-describedby={issue ? `${id}-error` : undefined}
          readOnly={comparing || polishing === section.id}
          rows={Math.max(3, Math.min(22, section.text.split("\n").length + 1))}
          placeholder={
            fixed
              ? roleCard
                ? "写下你是谁、核心职责，可以像说话一样自然。"
                : "写下规范的总体目标或适用范围。"
              : "写清楚这一节的内容。"
          }
          onChange={(event) =>
            editSection(section.id, { text: event.target.value })
          }
        />
        {issue && (
          <small id={`${id}-error`} className="field-error">
            {issue.message}
          </small>
        )}
        {comparing && (
          <div className="studio-card-comparison">
            <div className="studio-card-comparison-head">
              <b>AI 润色版</b>
              <div className="actions">
                <button
                  type="button"
                  className="button"
                  onClick={() => acceptSuggestion(false)}
                >
                  保留原版
                </button>
                <button
                  type="button"
                  className="button primary"
                  onClick={() => acceptSuggestion(true)}
                >
                  用润色版
                </button>
              </div>
            </div>
            <pre>{suggestion.text}</pre>
          </div>
        )}
        {polishError?.id === section.id && (
          <p className="field-error" role="alert">
            {polishError.message}
          </p>
        )}
      </section>
    );
  }

  const nameIssue = issues.find((item) => item.path === root + ".name");
  const tagsIssue = issues.find((item) => item.path.startsWith(root + ".tags"));
  return (
    <fieldset
      className="studio-fields studio-profile-editor"
      disabled={disabled}
    >
      {roleCard && (
        <div className="studio-role-meta">
          <div className="studio-field">
            <label htmlFor="role-card-name">名字</label>
            <div>
              <input
                id="role-card-name"
                maxLength={60}
                value={String(value.name ?? "")}
                aria-invalid={!!nameIssue}
                onChange={(event) =>
                  onChange({ ...value, name: event.target.value })
                }
              />
              {nameIssue && (
                <small className="field-error">{nameIssue.message}</small>
              )}
            </div>
          </div>
          <div className="studio-field">
            <label htmlFor="role-card-tags">标签</label>
            <div>
              <input
                id="role-card-tags"
                value={asList(value.tags).join("，")}
                placeholder="用逗号分隔"
                aria-invalid={!!tagsIssue}
                onChange={(event) =>
                  onChange({
                    ...value,
                    tags: event.target.value.split(/[,，]/),
                  })
                }
              />
              {tagsIssue && (
                <small className="field-error">{tagsIssue.message}</small>
              )}
            </div>
          </div>
          {stableSlug !== undefined && <StableSlugField value={stableSlug} />}
        </div>
      )}
      <div className="studio-card-bar">
        <div
          className="workbench-segment"
          role="group"
          aria-label="卡片编辑方式"
        >
          <button
            type="button"
            aria-pressed={whole === null}
            onClick={() => changeMode("split")}
          >
            分节
          </button>
          <button
            type="button"
            aria-pressed={whole !== null}
            onClick={() => changeMode("whole")}
          >
            整段
          </button>
        </div>
        <small>
          {sections.length} 节 ·{" "}
          {
            Array.from(lead + sections.map((section) => section.text).join(""))
              .length
          }{" "}
          字
        </small>
      </div>
      {whole === null ? (
        <div className="studio-text-cards">
          {renderSection({ id: leadId, title: "", text: lead }, -1)}
          {sections.map(renderSection)}
          {removed && <Feedback kind="success">
            已移除草稿小节。{" "}
            <button type="button" className="text-action" onClick={restoreSection}>撤销移除</button>
          </Feedback>}
          <div className="studio-add-cards">
            <small>加一节</small>
            {templates[kind].map((title) => (
              <button
                key={title}
                type="button"
                aria-label={`添加${title}`}
                onClick={() => addSection(title)}
              >
                {title}
              </button>
            ))}
            <button
              type="button"
              className="studio-custom-section"
              onClick={() => addSection("")}
            >
              <Plus size={13} aria-hidden="true" /> 自己起名
            </button>
          </div>
        </div>
      ) : (
        <div className="studio-text-card studio-profile-card">
          <div className="studio-card-head">
            <label htmlFor="studio-whole">整段编辑</label>
            <small id="studio-profile-whole-help">
              用「{roleCard ? "【标题】" : "## 标题"}」划分小节
            </small>
          </div>
          <textarea
            id="studio-whole"
            rows={14}
            value={whole}
            spellCheck={false}
            aria-describedby="studio-profile-whole-help"
            placeholder={roleCard ? "【标题】\n小节正文" : "## 标题\n小节正文"}
            onChange={(event) => {
              const text = event.target.value;
              setWhole(text);
              onChange({ ...value, ...parseWhole(kind, text, sections) });
            }}
          />
        </div>
      )}
    </fieldset>
  );
}

type RoleCard = {
  id: string;
  name: string;
  tags: string[];
  lead: string;
  sections: Section[];
};

export function ProfileCardsEditor({
  kind,
  dirty,
  onSave,
  slug,
  ...props
}: EditorProps & {
  kind: Kind;
  dirty: boolean;
  onSave?: () => void;
  slug: string;
}) {
  const { value, disabled, onChange } = props;
  const confirm = useConfirmation();
  const cardList = useRef<HTMLElement>(null);
  const cards = asList(value.cards) as RoleCard[];
  const [selectedId, setSelectedId] = useState(value.active_card_id);
  const selected = cards.find((card) => card.id === selectedId) ?? cards[0];
  const active = cards.find((card) => card.id === value.active_card_id);
  const save = onSave && (
    <button
      type="button"
      className="button primary"
      disabled={disabled || !dirty}
      onClick={onSave}
    >
      <Save size={14} aria-hidden="true" /> {dirty ? "保存本分区" : "已保存"}
    </button>
  );
  if (kind === "norms")
    return (
      <div className="studio-norms-editor">
        <div className="studio-role-card-head">
          <div>
            <h3>行为规范</h3>
            <p>说明如何工作、沟通及处理异常。</p>
          </div>
          {save}
        </div>
        <TextSectionsEditor {...props} kind={kind} root="behavior_norms" />
      </div>
    );

  function addCard() {
    const id = crypto.randomUUID();
    onChange({
      ...value,
      active_card_id: active?.id ?? id,
      cards: [
        ...cards,
        { id, name: "新角色卡", tags: [], lead: "", sections: [] },
      ],
    });
    setSelectedId(id);
    requestAnimationFrame(() =>
      document.getElementById("role-card-name")?.focus(),
    );
  }

  async function deleteCard(card: RoleCard) {
    if (!(await confirm({
      title: "删除草稿角色卡",
      detail: `将从草稿删除「${card.name.trim() || "未命名角色卡"}」。已发布的版本仍可在版本历史查看。`,
      label: "确认删除角色卡",
    }))) return;
    const next = cards.filter((item) => item.id !== card.id);
    onChange({
      ...value,
      cards: next,
      active_card_id:
        active?.id === card.id ? (next[0]?.id ?? null) : (active?.id ?? null),
    });
    setSelectedId(next[0]?.id);
    requestAnimationFrame(() => cardList.current?.querySelector<HTMLElement>(
      'button[aria-pressed="true"], .studio-role-add'
    )?.focus());
  }

  return (
    <div className="studio-role-card-split">
      <aside ref={cardList} className="studio-role-card-list" aria-label="角色卡列表">
        <h3>角色卡</h3>
        <div className="studio-role-card-items">
          {cards.map((card) => (
            <button
              key={card.id}
              className="studio-role-card-item"
              type="button"
              aria-pressed={card.id === selected?.id}
              onClick={() => setSelectedId(card.id)}
            >
              <span>
                {card.name.trim() || "未命名角色卡"}
                {card.id === active?.id && (
                  <span className="studio-role-current">正在用</span>
                )}
              </span>
              {card.tags.some((tag) => tag.trim()) && (
                <small>
                  {card.tags.filter((tag) => tag.trim()).join("、")}
                </small>
              )}
            </button>
          ))}
          {!cards.length && (
            <p className="studio-role-list-empty">还没有角色卡</p>
          )}
        </div>
        {onSave && (
          <button
            className="studio-role-add"
            type="button"
            onClick={addCard}
            disabled={disabled}
          >
            <Plus size={14} aria-hidden="true" /> 新增角色卡
          </button>
        )}
      </aside>
      <section className="studio-role-card-pane" aria-label="编辑角色卡">
        <header className="studio-role-card-head">
          <div>
            <h3>编辑角色卡</h3>
            <p>发布后，新会话使用当前角色卡。</p>
          </div>
          <div className="actions">
            {onSave && selected && (
              <>
                {selected.id !== active?.id && (
                  <button
                    className="button"
                    type="button"
                    disabled={disabled}
                    onClick={() =>
                      onChange({ ...value, active_card_id: selected.id })
                    }
                  >
                    <Sparkles size={13} aria-hidden="true" /> 设为当前
                  </button>
                )}
                <button
                  className="button studio-role-remove"
                  type="button"
                  disabled={disabled}
                  onClick={() => void deleteCard(selected)}
                >
                  <Trash2 size={13} aria-hidden="true" /> 删除
                </button>
              </>
            )}
            {save}
          </div>
        </header>
        {selected ? (
          <TextSectionsEditor
            {...props}
            key={selected.id}
            kind={kind}
            root={`role_card.cards.${cards.indexOf(selected)}`}
            value={selected}
            stableSlug={slug}
            onChange={(next) =>
              onChange({
                ...value,
                cards: cards.map((card) =>
                  card.id === selected.id ? next : card,
                ),
              })
            }
          />
        ) : (
          <fieldset
            className="studio-fields studio-profile-editor"
            disabled={disabled}
          >
            <div className="studio-role-meta">
              <StableSlugField value={slug} />
            </div>
          </fieldset>
        )}
      </section>
    </div>
  );
}
