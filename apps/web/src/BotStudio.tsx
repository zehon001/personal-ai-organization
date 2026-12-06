import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
  type RefObject,
} from "react";
import {
  ArrowLeft,
  Bot as BotIcon,
  Check,
  ClipboardCheck,
  Component,
  Cable,
  FlaskConical,
  IdCard,
  LoaderCircle,
  Pencil,
  PanelRightClose,
  Plus,
  Save,
  ShieldCheck,
  X,
} from "lucide-react";
import {
  api,
  HttpError,
  useData,
  type LocalBot,
} from "./core-client";
import { href } from "./data";
import { State, Tag } from "./ui";
import {
  sections,
  skillField,
  toolField,
  type FieldSpec,
  type Values,
  type Value,
} from "./studio-fields";
import {
  asList,
  asValues,
  lifeNames,
  profileAvatarSrc,
  profileIdentity,
  type Version,
} from "./bot-profile";
import { ProfileCardsEditor } from "./ProfileCardsEditor";
import { formatTextCards, parseTextCards } from "./studio-text";
import { StudioSelect } from "./StudioSelect";
import { SessionsPanel } from "./AgentPanels";
import { PreviewBindingSelect, RuntimeBindingPanel, type PreviewSelection } from "./RuntimeBindingPanel";
import { readSaved, saveLocal, savedKeys } from "./draft-storage";
import { WorkspacePanel } from "./WorkspacePanel";
import { BotCapabilities, useCommand } from "./Capabilities";
import { ProjectScopeNotice, projectFromQuery, projectScope } from "./project-scope";
import { BotSetup } from "./BotSetup";
import "./bot-studio.css";

const sectionGroups = [
  { name: "开始使用", icon: ClipboardCheck, sections: ["setup"] },
  { name: "角色与行为", icon: IdCard, sections: ["role_card", "behavior_norms"] },
  { name: "运行与会话", icon: Cable, sections: ["bindings", "sessions", "workspace"] },
  { name: "能力", icon: Component, sections: ["capabilities", "tools"] },
  { name: "权限与版本", icon: ShieldCheck, sections: ["permissions", "history"] },
  { name: "高级设置", icon: Pencil, sections: ["runtime", "context", "behavior", "memory_policy", "knowledge_policy", "notifications", "appearance", "advanced"] },
];
const requiredCards = {
  context: ["system_instruction"],
} as Record<string, string[] | undefined>;
const avatarImageTypes = ["image/png", "image/jpeg", "image/webp"];
type Draft = {
  profile: Values;
  revision: number;
  dirty: boolean;
  base_published_version_id: string | null;
};
type Issue = { path: string; message: string };
type Validation = { revision: number; errors: Issue[]; warnings: Issue[] };
type Trial = {
  id: string;
  draft_revision: number;
  status: string;
  result: string | null;
  created_at: string;
  profile_version_id: string;
  binding_version_id: string | null;
  invocation_id: string | null;
  context_preview?: string[];
};
type Diff = { path: string; before: Value; after: Value };
const equals = (a: unknown, b: unknown) =>
  JSON.stringify(a) === JSON.stringify(b);
const fieldsIn: Record<string, string[]> = {
  appearance: ["role_card"],
  behavior: ["behavior_norms", "policy"],
  context: ["organization_context"],
  runtime: ["organization_context"],
  advanced: ["organization_context"],
  knowledge_policy: ["organization_context", "knowledge_policy"],
  notifications: ["organization_context", "notifications"],
  permissions: ["organization_permissions"],
  tools: ["organization_permissions"],
};
const sectionPath = (id: string) => fieldsIn[id] ?? [id];
function sectionValues(profile: Values, id: string): Values {
  return sectionPath(id).reduce((group, key) => asValues(group[key]), profile);
}
function writeSection(profile: Values, id: string, fields: Values): Values {
  const [group, nested] = sectionPath(id);
  const part = asValues(profile[group]);
  return {
    ...profile,
    [group]: nested
      ? { ...part, [nested]: { ...asValues(part[nested]), ...fields } }
      : { ...part, ...fields },
  };
}
const configPath = (id: string, key: string) => [...sectionPath(id), key].join(".");
function sectionFor(path: string) {
  const [group, child] = path.split(".");
  if (group === "behavior_norms" && child === "policy") return "behavior";
  if (group === "organization_permissions") return child === "tools" ? "tools" : "permissions";
  if (group === "role_card" && ["accent_color", "display_label"].includes(child)) return "appearance";
  if (group !== "organization_context") return group;
  if (child === "skill_refs") return "knowledge_policy";
  if (child === "custom_prompt_appendix") return "advanced";
  if (["session_policy", "response_mode"].includes(child)) return "runtime";
  return ["knowledge_policy", "notifications"].includes(child) ? child : "context";
}
const clean = (value: Value): Value =>
  Array.isArray(value)
    ? value.filter((item) => typeof item !== "string" || item.trim()).map(clean)
    : value && typeof value === "object"
      ? Object.fromEntries(
          Object.entries(value).map(([key, val]) => [key, clean(val)]),
        )
      : value;

function Field({
  spec,
  value,
  set,
  path,
  issues,
}: {
  spec: FieldSpec;
  value: Value | undefined;
  set: (value: Value) => void;
  path: string;
  issues: Issue[];
}) {
  const {
    key,
    label,
    kind,
    fields = [],
    initial,
    options = [],
    hint,
    readonly,
  } = spec;
  const name = "config-" + path;
  const invalid = issues.find((i) => i.path === path);
  const list = asList(value);
  const text =
    typeof value === "string" || typeof value === "number" ? value : "";
  let control;
  if (kind === "object") {
    const row = asValues(value);
    return (
      <fieldset className="studio-group">
        <legend>{label}</legend>
        {value == null ? (
          <button
            type="button"
            className="button"
            onClick={() => set(initial ?? {})}
          >
            设置{label}
          </button>
        ) : (
          <>
            {fields.map((field) => (
              <Field
                key={field.key}
                spec={field}
                path={path + "." + field.key}
                value={row[field.key]}
                set={(v) => set({ ...row, [field.key]: v })}
                issues={issues}
              />
            ))}
            {initial && (
              <button
                type="button"
                className="text-action"
                onClick={() => set(null)}
              >
                清除时段
              </button>
            )}
          </>
        )}
      </fieldset>
    );
  }
  if (kind === "rows") {
    return (
      <fieldset className="studio-group" id={name}>
        <legend>{label}</legend>
        {list.map((entry, index) => (
          <fieldset className="studio-row" key={index}>
            <legend>
              {label} {index + 1}
            </legend>
            {fields.map((field) => (
              <Field
                key={field.key}
                spec={field}
                path={path + "." + index + "." + field.key}
                value={asValues(entry)[field.key]}
                set={(v) =>
                  set(
                    list.map((item, i) =>
                      i === index
                        ? { ...asValues(item), [field.key]: v }
                        : item,
                    ),
                  )
                }
                issues={issues}
              />
            ))}
            <button
              type="button"
              className="text-action"
              onClick={() => set(list.filter((_, i) => i !== index))}
            >
              移除这项
            </button>
          </fieldset>
        ))}
        <button
          type="button"
          className="button"
          onClick={() => set([...list, initial ?? {}])}
        >
          <Plus size={15} />
          添加{label}
        </button>
      </fieldset>
    );
  }
  if (kind === "multi") {
    return (
      <fieldset className="studio-group" id={name}>
        <legend>{label}</legend>
        {options.length ? (
          options.map(([id, name]) => (
            <label className="studio-check" key={id}>
              <input
                type="checkbox"
                checked={list.includes(id)}
                onChange={(e) =>
                  set(
                    e.target.checked
                      ? [...list, id]
                      : list.filter((v) => v !== id),
                  )
                }
              />{" "}
              {name}
            </label>
          ))
        ) : (
          <small>暂无可用选项</small>
        )}
        {issues
          .filter((i) => i.path === path || i.path.startsWith(path + "."))
          .map((issue) => (
            <small className="field-error" key={issue.path}>
              {issue.message}
            </small>
          ))}
      </fieldset>
    );
  }
  if (kind === "flag") {
    return (
      <label className="studio-check">
        <input
          type="checkbox"
          id={name}
          checked={!!value}
          onChange={(e) => set(e.target.checked)}
        />{" "}
        {label}
        {invalid && <small className="field-error">{invalid.message}</small>}
      </label>
    );
  }
  if (kind === "choice") {
    const values = [...options];
    if (
      key.endsWith("_id") &&
      key !== "provider_connection_id" &&
      key !== "model_profile_id" &&
      !values.some(([id]) => id === "")
    )
      values.unshift(["", "请选择"]);
    if (text && !values.some(([id]) => id === text)) {
      values.push(
        key === "model_profile_id"
          ? [String(text), "已保存模型（暂不可用）"]
          : [String(text), String(text), "当前引用"],
      );
    }
    control = (
      <StudioSelect
        id={name}
        label={label}
        value={String(text)}
        options={values}
        invalid={!!invalid}
        disabled={readonly}
        onChange={(next) => set(next || null)}
      />
    );
  } else if (kind === "multiline" || kind === "lines") {
    control = (
      <textarea
        id={name}
        rows={kind === "lines" ? 3 : 4}
        value={kind === "lines" ? list.join("\n") : text}
        onChange={(e) =>
          set(kind === "lines" ? e.target.value.split("\n") : e.target.value)
        }
      />
    );
  } else {
    control = (
      <input
        id={name}
        value={text}
        readOnly={readonly}
        type={kind === "number" ? "number" : "text"}
        step="any"
        onChange={(e) =>
          set(
            kind === "number"
              ? e.target.value === ""
                ? null
                : e.target.valueAsNumber
              : kind === "nullable"
                ? e.target.value || null
                : e.target.value,
          )
        }
      />
    );
  }
  return (
    <div className="studio-field">
      <div className="studio-field-label">
        <label htmlFor={name}>{label}</label>
        {(hint || kind === "lines") && <small>{hint ?? "每行一项"}</small>}
      </div>
      <div className="studio-field-input">
        {control}
        {invalid && (
          <small className="field-error" id={name + "-error"}>
            {invalid.message}
          </small>
        )}
      </div>
    </div>
  );
}

const cardText = (field: FieldSpec, value: Value | undefined) =>
  field.kind === "lines" ? asList(value).join("\n") : String(value ?? "");

function TextCard({
  field,
  value,
  path,
  issues,
  onChange,
}: {
  field: FieldSpec;
  value: Value | undefined;
  path: string;
  issues: Issue[];
  onChange: (next: Value) => void;
}) {
  const text = cardText(field, value);
  const issue = issues.find(
    (item) => item.path === path || item.path.startsWith(path + "."),
  );
  const id = "config-" + path;
  const hint =
    field.hint ||
    (field.kind === "lines" ? "每行一项" : "在此编辑" + field.label);
  return (
    <div className="studio-text-card">
      <div className="studio-card-head">
        <label htmlFor={id}>{field.label}</label>
        <small>{Array.from(text).length} 字</small>
      </div>
      <textarea
        id={id}
        rows={Math.max(3, Math.min(10, text.split("\n").length + 1))}
        value={text}
        placeholder={hint}
        aria-invalid={!!issue}
        aria-describedby={issue ? id + "-error" : undefined}
        onChange={(event) =>
          onChange(
            field.kind === "lines"
              ? event.target.value.split("\n")
              : event.target.value,
          )
        }
      />
      {issue && (
        <small id={id + "-error"} className="field-error">
          {issue.message}
        </small>
      )}
    </div>
  );
}

type StudioProps = {
  id: string;
  query: URLSearchParams;
  guard: RefObject<(() => boolean) | null>;
  onPublished?: () => void;
};

export default function BotStudio(props: StudioProps) {
  const { id, query } = props;
  return (
    <StudioRoute
      key={JSON.stringify([id, query.get("section"), projectFromQuery(query)])}
      {...props}
    />
  );
}

function StudioRoute({ id, query, guard, onPublished }: StudioProps) {
  const bot = useData<LocalBot>("bots/" + id);
  const base = "bots/" + id + "/profile";
  const saved = useData<Draft>(base + "/draft");
  if (!bot.data || !saved.data)
    return (
      <State
        kind={bot.error || saved.error ? "error" : "loading"}
        body={(bot.error ?? saved.error)?.message}
        retry={() => {
          bot.refresh();
          saved.refresh();
        }}
      />
    );
  return (
    <StudioEditor
      bot={bot.data}
      original={saved.data}
      base={base}
      query={query}
      guard={guard}
      onPublished={onPublished}
    />
  );
}

function StudioEditor({
  bot,
  original,
  base,
  query,
  guard,
  onPublished,
}: {
  bot: LocalBot;
  original: Draft;
  base: string;
  query: URLSearchParams;
  guard: RefObject<(() => boolean) | null>;
  onPublished?: () => void;
}) {
  const [saved, setSaved] = useState(original);
  const [value, setValue] = useState(original.profile);
  const initialSection = sections.find(
    (item) => item.id === sectionFor(query.get("section") ?? ""),
  );
  const [index, setIndex] = useState(
    initialSection ? sections.indexOf(initialSection) : sections.findIndex(({ id }) => id === "role_card"),
  );
  const [life, setLife] = useState(bot.lifecycle);
  const [defaultChat, setDefaultChat] = useState(bot.default_conversation_id);
  const [validation, setValidation] = useState<Validation>();
  const [issues, setIssues] = useState<Issue[]>([]);
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [summary, setSummary] = useState(() => window.innerWidth > 760);
  const [modal, setModal] = useState<
    "test" | "publish" | "restore" | ""
  >("");
  const [restore, setRestore] = useState<Version>();
  const [reason, setReason] = useState("");
  const [testText, setTestText] = useState("");
  const [testProject, setTestProject] = useState("");
  const [testBinding, setTestBinding] = useState<PreviewSelection>();
  const [polishBinding, setPolishBinding] = useState<PreviewSelection>();
  const [bindingDirty, setBindingDirty] = useState(false);
  const [view, setView] = useState("");
  const [left, setLeft] = useState("");
  const [right, setRight] = useState("");
  const [whole, setWhole] = useState<{
    text: string;
    fields: FieldSpec[];
  } | null>(null);
  const [openedCards, setOpenedCards] = useState<string[]>([]);
  const [cardError, setCardError] = useState("");
  const [nameDraft, setNameDraft] = useState<string | null>(null);
  const [nameError, setNameError] = useState("");
  const [uploadingAvatar, setUploadingAvatar] = useState(false);
  const [failedAvatar, setFailedAvatar] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  const avatarInput = useRef<HTMLInputElement>(null);
  const renameButton = useRef<HTMLButtonElement>(null);
  const subnav = useRef<HTMLElement>(null);
  const lastSection = useRef(new Map<string, string>());
  const receipts = useRef(new Map<string, string>());
  function receipt(path: string, body: unknown) {
    const fingerprint = JSON.stringify([path, body]);
    const existing = receipts.current.get(fingerprint);
    if (existing) return existing;
    const key = crypto.randomUUID();
    receipts.current.set(fingerprint, key);
    return key;
  }
  const readOnly =
    life === "archived" || life === "retired" || query.has("view") || !!view;
  const [fileDirty, setFileDirty] = useState(false);
  useEffect(() => {
    const check = () =>
      setFileDirty(
        savedKeys(`pao-workspace-draft:bots/${bot.id}/workspace:`).some(
          (key) =>
            !/:operation(?::\d+)?$/.test(key) ||
            readSaved<{ state: string }>(key)?.state !== "complete",
        ),
      );
    check();
    window.addEventListener("pao-drafts-changed", check);
    return () => window.removeEventListener("pao-drafts-changed", check);
  }, [bot.id]);
  const dirty = !!cardError || !equals(value, saved.profile);
  const selected = sections[index];
  const profileCardsSection =
    selected.id === "role_card" || selected.id === "behavior_norms";
  const group =
    sectionGroups.find((item) => item.sections.includes(selected.id)) ??
    sectionGroups[0];
  const textFields = selected.fields.filter(
    (field) =>
      requiredCards[selected.id] &&
      (field.kind === "multiline" || field.kind === "lines"),
  );
  const versions = useData<Version[]>(base + "/versions");
  const runs = useData<Trial[]>(base + "/tests", 1500);
  const projects = useData<{ id: string; title: string }[]>("projects");
  const current = versions.data?.find(
    (v) => v.id === saved.base_published_version_id,
  );
  const viewed = versions.data?.find((v) => v.id === view);
  const shown =
    viewed?.profile ??
    (query.has("view") || life === "archived" || life === "retired"
      ? current?.profile
      : undefined) ??
    value;
  const identity = profileIdentity(shown);
  const displayName = String(identity.display_name ?? bot.display_name);
  const avatarSrc = profileAvatarSrc(bot.id, identity.avatar_asset_id);
  const headerDisabled = busy || !!cardError;
  const differences = useData<Diff[]>(
    left && right
      ? base + "/diff?" + new URLSearchParams({ from: left, to: right })
      : "",
  );
  const activeRun = runs.data?.[0];
  const scope = asList(asValues(value.organization_permissions).project_allowlist).map(String);
  const testScopes = saved.base_published_version_id
    ? projects.data?.filter((project) => scope.includes(project.id)) ?? []
    : [];
  const back = query.get("return") || "organization/" + bot.id;
  const requestedProject = projectFromQuery(query);
  const [setupProject, setSetupProject] = useState(requestedProject);

  function openSection(id: string) {
    const position = sections.findIndex((section) => section.id === id);
    if (position >= 0) choose(position);
  }

  useEffect(() => {
    if (!dirty && !bindingDirty && !fileDirty && !busy) return;
    guard.current = () =>
      !busy &&
      ((!dirty && !bindingDirty && !fileDirty) ||
        window.confirm(
          fileDirty
            ? "有未提交的文件草稿或待确认操作，已在本浏览器保留。关闭工作台？"
            : "当前有未保存的修改，离开工作台？",
        ));
    const unload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", unload);
    return () => {
      guard.current = null;
      window.removeEventListener("beforeunload", unload);
    };
  }, [guard, dirty, bindingDirty, fileDirty, busy]);

  useEffect(() => {
    subnav.current
      ?.querySelector('[aria-current="true"]')
      ?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [index]);

  function choose(i: number) {
    if (bindingDirty && sections[i].id !== "bindings" &&
        !window.confirm("运行绑定有未发布的修改。离开当前分区？")) return;
    if (i === index || cardError) return;
    lastSection.current.set(group.name, selected.id);
    setWhole(null);
    setIndex(i);
    document.querySelector(".studio-editor")?.scrollTo({ top: 0 });
  }

  function change(path: string, next: Value) {
    setValue((profile) => writeSection(
      profile, path === "skill_refs" ? "context" : selected.id, { [path]: next },
    ));
    setValidation(undefined);
    setIssues([]);
    setFeedback("");
  }

  async function action(work: () => Promise<void>) {
    if (busy || cardError) return;
    setBusy(true);
    setFeedback("");
    setError("");
    setIssues([]);
    try {
      await work();
    } catch (reason) {
      const err = reason as HttpError;
      setError(err.message);
      if (err.issues?.length) {
        setIssues(err.issues);
        const firstPath = err.issues[0].path;
        const idx = sections.findIndex((s) => s.id === sectionFor(firstPath));
        if (idx >= 0) choose(idx);
      }
    } finally {
      setBusy(false);
    }
  }

  function editIdentity(key: string, next: string) {
    setValue((previous) => ({
      ...previous,
      role_card: {
        ...asValues(previous.role_card),
        identity: { ...profileIdentity(previous), [key]: next },
      },
    }));
    setValidation(undefined);
    setIssues([]);
    setError("");
    setFeedback("");
  }

  function finishRename(apply: boolean) {
    if (apply) {
      const next = nameDraft?.trim();
      if (!next) {
        setNameError("名字不能为空");
        return;
      }
      if (next !== displayName) editIdentity("display_name", next);
    }
    setNameDraft(null);
    setNameError("");
    requestAnimationFrame(() => renameButton.current?.focus());
  }

  function uploadAvatar(event: ChangeEvent<HTMLInputElement>) {
    const file = event.currentTarget.files?.[0];
    event.currentTarget.value = "";
    if (!file || readOnly || headerDisabled) return;
    void action(async () => {
      if (!avatarImageTypes.includes(file.type))
        throw new Error("请选择 PNG、JPEG 或 WebP 图片");
      if (file.size > 5 * 1024 * 1024) throw new Error("头像不能超过 5 MB");
      setUploadingAvatar(true);
      try {
        const data = new FormData();
        data.append("file", file);
        const response = await fetch("/api/v1/" + base + "/avatar", {
          method: "POST",
          body: data,
        });
        const body = await response.json().catch(() => ({}));
        if (!response.ok || !profileAvatarSrc(bot.id, body.avatar_asset_id)) {
          throw new Error(
            typeof body.detail === "string" ? body.detail : "上传头像失败",
          );
        }
        editIdentity("avatar_asset_id", body.avatar_asset_id);
        setFeedback("头像已应用到草稿");
      } finally {
        setUploadingAvatar(false);
        requestAnimationFrame(() =>
          document.getElementById("studio-avatar-button")?.focus(),
        );
      }
    });
  }

  function copySection(target: Values, source: Values, part: string) {
    const active = sectionValues(source, part);
    const keys = part === "role_card"
      ? ["identity", "cards", "active_card_id", "expertise_references"]
      : part === "behavior_norms"
        ? ["lead", "sections"]
        : part === "tools"
          ? ["tools"]
          : sections.find((section) => section.id === part)?.fields.map((field) => field.key) ?? [];
    const edits = Object.fromEntries(keys.map((key) => [key, clean(active[key])]));
    const updated = writeSection(target, part, edits);
    return part === "knowledge_policy"
      ? writeSection(updated, "context", { skill_refs: clean(asValues(source.organization_context).skill_refs) })
      : updated;
  }

  async function save(part?: string) {
    const profile = part ? copySection(saved.profile, value, part) : asValues(clean(value));
    if (equals(profile, saved.profile)) {
      if (part) setFeedback("已保存本分区");
      return saved;
    }
    const request = { expected_revision: saved.revision, profile };
    const next = await api<Draft>(base + "/draft", request, receipt("draft", request), "PUT");
    setSaved(next);
    setValue((previous) => part ? copySection(previous, next.profile, part) : next.profile);
    setValidation(undefined);
    setFeedback(part ? "已保存本分区" : "草稿已保存");
    return next;
  }

  function start(kind: typeof modal, version?: Version) {
    if (cardError) return;
    setModal(kind);
    setRestore(version);
    setReason(kind === "publish" && !saved.base_published_version_id ? "首次发布角色与行为规范" : "");
    setError("");
    dialog.current?.showModal();
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    await action(async () => {
      if (modal === "test") {
        if (!testBinding) return;
        const r = await save();
        const request = {
          expected_revision: r.revision,
          text: testText,
          project_id: testProject || null,
          ...testBinding,
        };
        await api(base + "/test", request, receipt("test", request));
        setSummary(true);
        runs.refresh();
        setFeedback("已提交本机沙盒测试");
      } else {
        const r = modal === "restore" ? saved : await save();
        const request = {
          expected_revision: r.revision,
          change_reason: reason,
        };
        const route = restore ? "/rollback/" + restore.id : "/publish";
        const result = await api<Version>(
          base + route,
          request,
          receipt(route, request),
        );
        onPublished?.();
        const next = await api<Draft>(base + "/draft");
        setValue(next.profile);
        setSaved(next);
        setValidation(undefined);
        setView("");
        if (result.default_conversation_id) setDefaultChat(result.default_conversation_id);
        if (["draft", "configured"].includes(life)) setLife("active");
        versions.refresh();
        setFeedback("已发布 v" + result.version_number);
      }
      dialog.current?.close();
    });
  }

  const allIssues = [...issues, ...(validation?.errors ?? [])];
  const partValue = sectionValues(shown, selected.id);
  const visibleCards = textFields.filter((field) => {
    const path = configPath(selected.id, field.key);
    return (
      requiredCards[selected.id]?.includes(field.key) ||
      openedCards.includes(path) ||
      cardText(field, partValue[field.key]).trim() ||
      allIssues.some(
        (issue) => issue.path === path || issue.path.startsWith(path + "."),
      )
    );
  });
  const sectionFields = selected.fields.filter(
    (field) => !textFields.includes(field),
  );
  const editField = (field: FieldSpec) => (
    <Field
      key={field.key}
      spec={field.key === "project_allowlist"
        ? { ...field, options: projects.data?.map((p) => [p.id, p.title]) }
        : field}
      value={partValue[field.key]}
      set={(next) => change(field.key, next)}
      path={configPath(selected.id, field.key)}
      issues={allIssues}
    />
  );
  const cardsFirst = selected.id === "context";
  function changeWhole(next: string) {
    if (!whole) return;
    setWhole({ ...whole, text: next });
    try {
      const parsed = parseTextCards(whole.fields, next);
      setValue((previous) => writeSection(previous, selected.id, parsed));
      setCardError("");
      setValidation(undefined);
      setIssues([]);
      setFeedback("");
    } catch (reason) {
      setCardError((reason as Error).message);
    }
  }
  const avatarImage =
    avatarSrc && avatarSrc !== failedAvatar ? (
      <img src={avatarSrc} alt="" onError={() => setFailedAvatar(avatarSrc)} />
    ) : (
      <BotIcon size={22} aria-hidden="true" />
    );
  return (
    <div className="studio">
      <header className="studio-header">
        {!onPublished && (
          <>
            <a href={href(back)} className="button" aria-label="返回工作区">
              <ArrowLeft size={17} />
              <span>返回工作区</span>
            </a>
            <span className="studio-separator" />
          </>
        )}
        {readOnly ? (
          <span className="studio-mark" aria-hidden="true">
            {avatarImage}
          </span>
        ) : (
          <>
            <button
              type="button"
              id="studio-avatar-button"
              className="studio-mark studio-avatar-button"
              aria-label="更换头像"
              aria-busy={uploadingAvatar}
              title="点击更换头像"
              disabled={headerDisabled || uploadingAvatar}
              onClick={() => avatarInput.current?.click()}
            >
              {avatarImage}
              <span className="studio-avatar-overlay" aria-hidden="true">
                {uploadingAvatar ? <LoaderCircle size={16} /> : "更换头像"}
              </span>
            </button>
            <input
              ref={avatarInput}
              type="file"
              hidden
              data-profile-avatar-input
              accept={avatarImageTypes.join(",")}
              onChange={uploadAvatar}
            />
          </>
        )}
        <div className="grow">
          <div className="studio-hero-name">
            {nameDraft !== null && !readOnly ? (
              <>
                <input
                  className="studio-name-input"
                  aria-label="显示名称"
                  value={nameDraft}
                  maxLength={40}
                  autoFocus
                  aria-invalid={!!nameError}
                  aria-describedby={nameError ? "studio-name-error" : undefined}
                  disabled={headerDisabled}
                  onChange={(event) => {
                    setNameDraft(event.target.value);
                    setNameError("");
                  }}
                  onKeyDown={(event) => {
                    if (event.nativeEvent.isComposing) return;
                    if (event.key !== "Enter" && event.key !== "Escape") return;
                    event.preventDefault();
                    event.stopPropagation();
                    finishRename(event.key === "Enter");
                  }}
                />
                <button
                  type="button"
                  className="icon-button"
                  title="保存名字"
                  aria-label="保存名字"
                  disabled={headerDisabled}
                  onClick={() => finishRename(true)}
                >
                  <Check size={14} aria-hidden="true" />
                </button>
                <button
                  type="button"
                  className="icon-button"
                  title="取消"
                  aria-label="取消修改名字"
                  onClick={() => finishRename(false)}
                >
                  <X size={14} aria-hidden="true" />
                </button>
              </>
            ) : (
              <>
                <h1 title={displayName}>{displayName}</h1>
                {!readOnly && (
                  <button
                    ref={renameButton}
                    type="button"
                    className="icon-button"
                    aria-label="修改名字"
                    title="修改名字"
                    disabled={headerDisabled}
                    onClick={() => setNameDraft(displayName)}
                  >
                    <Pencil size={13} aria-hidden="true" />
                  </button>
                )}
              </>
            )}
          </div>
          {nameError && nameDraft !== null && !readOnly && (
            <small className="field-error" id="studio-name-error" role="alert">
              {nameError}
            </small>
          )}
          <small>Bot 配置</small>
        </div>
        <Tag tone={life === "active" ? "jade" : "amber"}>{lifeNames[life]}</Tag>
        <button
          type="button"
          className="icon-button"
          aria-label={summary ? "收起摘要" : "展开摘要"}
          aria-expanded={summary}
          onClick={() => setSummary(!summary)}
        >
          <PanelRightClose size={19} />
        </button>
      </header>
      <div className="studio-tabs">
        <div className="studio-groups" role="group" aria-label="配置分类">
          {sectionGroups.map((item) => (
            <button
              key={item.name}
              type="button"
              aria-pressed={group === item}
              disabled={!!cardError}
              onClick={() => {
                if (group !== item)
                  choose(
                    sections.findIndex(
                      (section) =>
                        section.id ===
                        (lastSection.current.get(item.name) ??
                          item.sections[0]),
                    ),
                  );
              }}
            >
              <item.icon size={18} />
              {item.name}
            </button>
          ))}
        </div>
        {group.sections.length > 1 && <nav className="studio-nav" ref={subnav} aria-label="Bot 配置分区">
          {group.sections.map((id) => {
            const i = sections.findIndex((s) => s.id === id);
            const s = sections[i];
            return (
                <button
                  key={s.id}
                  type="button"
                  className={i === index ? "selected" : ""}
                  disabled={!!cardError && i !== index}
                  aria-current={i === index ? "true" : undefined}
                  onClick={() => choose(i)}
                >
                  <span>{s.name}</span>
                  {allIssues.some(
                    (issue) => sectionFor(issue.path) === s.id,
                  ) && (
                    <span className="studio-error-dot" aria-label="有错误" />
                  )}
                </button>
            );
          })}
        </nav>}
      </div>
      <div className={"studio-body " + (summary ? "has-summary" : "")}>
        <section
          className="studio-editor"
          data-section={selected.id}
          aria-label={selected.name}
        >
          <div className="studio-editor-inner">
            {!["workspace", "setup"].includes(selected.id) && !profileCardsSection && (
              <div className="studio-title">
                <div>
                  <h2>{selected.name}</h2>
                  <p>{selected.description}</p>
                </div>
                {!["history", "bindings", "capabilities"].includes(selected.id) && (
                  <Tag
                    tone={
                      selected.future
                        ? "amber"
                        : validation?.errors.length === 0
                          ? "jade"
                          : ""
                    }
                  >
                    {allIssues.some(
                      (item) => sectionFor(item.path) === selected.id,
                    )
                      ? "存在错误"
                      : selected.future
                        ? "尚未接入"
                        : validation
                          ? "有效"
                          : "未校验"}
                  </Tag>
                )}
              </div>
            )}
            {viewed && (
              <p className="notice">
                正在查看 v{viewed.version_number} ·{" "}
                <button
                  type="button"
                  className="text-action"
                  onClick={() => setView("")}
                >
                  返回草稿
                </button>
              </p>
            )}
            {selected.id === "setup" ? (
              <BotSetup
                botId={bot.id}
                defaultChat={defaultChat}
                published={!!saved.base_published_version_id}
                editable={!readOnly && !busy}
                requestedProject={setupProject}
                changeProject={(project) => {
                  if (onPublished) setSetupProject(project);
                  else {
                    const target = new URLSearchParams(query);
                    target.set("section", "setup");
                    if (project) target.set("project", project);
                    else target.delete("project");
                    location.hash = href(`bots/${bot.id}/studio?${target}`);
                  }
                }}
                readyProjects={current ? asList(asValues(current.profile.organization_permissions).project_allowlist).map(String) : null}
                draftProjects={scope}
                openSection={openSection}
                publish={() => start("publish")}
                allow={(project) => {
                  setValue((profile) => writeSection(profile, "permissions", {
                    project_allowlist: [...new Set([...scope, project])],
                  }));
                  setValidation(undefined);
                  start("publish");
                }}
              />
            ) : selected.id === "workspace" ? (
              <WorkspacePanel
                key={JSON.stringify(projectFromQuery(query))}
                botId={bot.id}
                description={selected.description}
                readOnly={readOnly}
                initialProject={projectFromQuery(query)}
              />
            ) : selected.id === "sessions" ? (
              <SessionsPanel botId={bot.id} readOnly={readOnly} />
            ) : selected.id === "bindings" ? (
              <RuntimeBindingPanel
                key={bot.id}
                botId={bot.id}
                conversationId={bot.default_conversation_id}
                focusBinding={query.get("binding")}
                initialProject={setupProject}
                returnToStudio={`bots/${bot.id}/studio?${new URLSearchParams({ ...Object.fromEntries(query), section: "bindings" })}`}
                readOnly={readOnly}
                onDirtyChange={setBindingDirty}
              />
            ) : selected.id === "capabilities" ? (
              <BotCapabilities key={JSON.stringify(projectFromQuery(query))} botId={bot.id} readOnly={readOnly}
                initialProject={projectFromQuery(query)} />
            ) : selected.id === "history" ? (
              <div className="studio-history">
                {versions.error && (
                  <State
                    kind="error"
                    body={versions.error.message}
                    retry={versions.refresh}
                  />
                )}
                {versions.data?.length === 0 && (
                  <State kind="empty" title="尚未发布版本" />
                )}
                {versions.data?.map((v) => (
                  <article key={v.id}>
                    <div>
                      <b>v{v.version_number}</b>{" "}
                      <Tag tone={v.status === "published" ? "jade" : ""}>
                        {v.status === "published" ? "当前发布" : "历史版本"}
                      </Tag>
                      <p>{v.change_reason}</p>
                      <small>
                        {new Date(v.created_at).toLocaleString("zh-CN")}
                        {v.restored_from_id && " · 回滚生成"}
                      </small>
                    </div>
                    <div className="actions">
                      <button
                        type="button"
                        className="button"
                        onClick={() => {
                          setView(v.id);
                          openSection("role_card");
                        }}
                      >
                        查看快照
                      </button>
                      {!readOnly && v.status !== "published" && (
                        <button
                          type="button"
                          className="button"
                          onClick={() => start("restore", v)}
                        >
                          回滚到 v{v.version_number}
                        </button>
                      )}
                    </div>
                  </article>
                ))}
                {!!versions.data && versions.data.length > 1 && (
                  <div className="studio-diff">
                    <h3>版本差异</h3>
                    <div className="studio-columns">
                      {[
                        [left, setLeft, "起始版本"],
                        [right, setRight, "目标版本"],
                      ].map(([id, setter, label]) => (
                        <label key={String(label)}>
                          {String(label)}
                          <select
                            value={String(id)}
                            onChange={(e) =>
                              (setter as (s: string) => void)(e.target.value)
                            }
                          >
                            <option value="">选择版本</option>
                            {versions.data?.map((v) => (
                              <option value={v.id} key={v.id}>
                                v{v.version_number}
                              </option>
                            ))}
                          </select>
                        </label>
                      ))}
                    </div>
                    {differences.error && (
                      <p role="alert">{differences.error.message}</p>
                    )}
                    {differences.data?.length === 0 && <p>两版配置一致。</p>}
                    {differences.data?.map((d) => (
                      <div className="studio-diff-item" key={d.path}>
                        <code>{d.path}</code>
                        <div className="studio-columns">
                          <pre>{JSON.stringify(d.before, null, 2)}</pre>
                          <pre>{JSON.stringify(d.after, null, 2)}</pre>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ) : profileCardsSection ? (
              <>
              {!readOnly && (
                <PreviewBindingSelect
                  label="润色运行版本"
                  botId={bot.id}
                  projectId={null}
                  value={polishBinding}
                  onChange={setPolishBinding}
                />
              )}
              <ProfileCardsEditor
                key={`${selected.id}-${view}`}
                kind={selected.id === "role_card" ? "card" : "norms"}
                value={partValue}
                slug={bot.slug}
                dirty={!equals(partValue, sectionValues(saved.profile, selected.id))}
                disabled={readOnly || busy}
                issues={allIssues}
                onSave={
                  readOnly
                    ? undefined
                    : () =>
                        void action(async () => {
                          await save(selected.id);
                        })
                }
                onChange={(next) => {
                  setValue((previous) => ({
                    ...previous,
                    [selected.id]: next,
                  }));
                  setValidation(undefined);
                  setIssues([]);
                  setFeedback("");
                }}
                onPolish={async (request) => {
                  if (!polishBinding) throw new Error("请选择润色运行版本");
                  const frozen = await save();
                  const command = { ...request, ...polishBinding, expected_revision: frozen.revision };
                  let preview = await api<Trial>(base + "/polish", command, receipt("polish", command));
                  runs.refresh();
                  for (let check = 0; check < 95 && ["queued", "running"].includes(preview.status); check++) {
                    await new Promise((resolve) => setTimeout(resolve, 1500));
                    preview = await api<Trial>(base + "/tests/" + preview.id);
                  }
                  runs.refresh();
                  if (preview.status === "completed" && preview.result) return { text: preview.result };
                  throw new Error(preview.result || "润色结果仍在预览历史中等待核验");
                }}
              />
              </>
            ) : (
              <>
                <fieldset className="studio-fields" disabled={readOnly || busy || !!selected.future}>
                  {!cardsFirst && sectionFields.map(editField)}
                  {!!textFields.length && (
                    <div className="studio-card-bar">
                      <div
                        className="workbench-segment"
                        role="group"
                        aria-label="卡片编辑方式"
                      >
                        <button
                          type="button"
                          aria-pressed={whole === null}
                          onClick={() => {
                            if (
                              cardError &&
                              !window.confirm("放弃当前无法解析的整段修改？")
                            )
                              return;
                            setWhole(null);
                            setCardError("");
                          }}
                        >
                          分节
                        </button>
                        <button
                          type="button"
                          aria-pressed={whole !== null}
                          onClick={() => {
                            if (whole === null) {
                              setOpenedCards((previous) => [
                                ...new Set([
                                  ...previous,
                                  ...visibleCards.map(
                                    (field) => configPath(selected.id, field.key),
                                  ),
                                ]),
                              ]);
                              setWhole({
                                fields: visibleCards,
                                text: formatTextCards(visibleCards, partValue),
                              });
                            }
                          }}
                        >
                          整段
                        </button>
                      </div>
                      <small>
                        {visibleCards.length} 节 ·{" "}
                        {visibleCards.reduce(
                          (total, field) =>
                            total +
                            Array.from(cardText(field, partValue[field.key]))
                              .length,
                          0,
                        )}{" "}
                        字
                      </small>
                    </div>
                  )}
                  {whole !== null && (
                    <div className="studio-text-card">
                      <div className="studio-card-head">
                        <label htmlFor="studio-whole">整段编辑</label>
                        <small id="studio-whole-help">
                          保留标题，列表以「- 」开头
                        </small>
                      </div>
                      <textarea
                        id="studio-whole"
                        aria-describedby="studio-whole-help"
                        aria-invalid={!!cardError}
                        value={whole.text}
                        onChange={(event) => changeWhole(event.target.value)}
                        rows={14}
                        spellCheck={false}
                      />
                      {cardError && (
                        <p className="field-error" role="alert">
                          {cardError}
                        </p>
                      )}
                    </div>
                  )}
                  {whole === null && !!visibleCards.length && (
                    <div className="studio-text-cards">
                      {visibleCards.map((field) => (
                        <TextCard
                          key={field.key}
                          field={field}
                          value={partValue[field.key]}
                          path={configPath(selected.id, field.key)}
                          issues={allIssues}
                          onChange={(next) => change(field.key, next)}
                        />
                      ))}
                      {!readOnly && visibleCards.length < textFields.length && (
                        <div className="studio-add-cards">
                          <small>添加一节</small>
                          {textFields
                            .filter((field) => !visibleCards.includes(field))
                            .map((field) => (
                              <button
                                key={field.key}
                                type="button"
                                aria-label={"添加" + field.label}
                                onClick={() => {
                                  const path = configPath(selected.id, field.key);
                                  setOpenedCards((previous) => [
                                    ...previous,
                                    path,
                                  ]);
                                  requestAnimationFrame(() =>
                                    document
                                      .getElementById("config-" + path)
                                      ?.focus(),
                                  );
                                }}
                              >
                                <Plus size={13} aria-hidden="true" />{" "}
                                {field.label}
                              </button>
                            ))}
                        </div>
                      )}
                    </div>
                  )}
                  {cardsFirst && sectionFields.map(editField)}
                  {selected.id === "knowledge_policy" && (
                    <Field
                      spec={skillField}
                      value={asValues(shown.organization_context).skill_refs}
                      set={(v) => change("skill_refs", v)}
                      path="organization_context.skill_refs"
                      issues={allIssues}
                    />
                  )}
                  {selected.id === "tools" && (
                    <Field
                      spec={toolField}
                      value={asValues(shown.organization_permissions).tools}
                      set={(v) => change("tools", v)}
                      path="organization_permissions.tools"
                      issues={allIssues}
                    />
                  )}
                </fieldset>
                {!readOnly && !selected.future && (
                  <button
                    type="button"
                    className="button studio-save-section"
                    disabled={busy || !!cardError}
                    onClick={() =>
                      void action(async () => {
                        await save(selected.id);
                      })
                    }
                  >
                    <Save size={15} />
                    保存本分区
                  </button>
                )}
              </>
            )}
          </div>
        </section>
        {summary && (
          <aside className="studio-summary">
            <h3>配置摘要</h3>
            <dl>
              <div>
                <dt>当前发布</dt>
                <dd>{current ? "v" + current.version_number : "尚未发布"}</dd>
              </div>
              <div>
                <dt>草稿修订</dt>
                <dd>{saved.revision}</dd>
              </div>
              <div>
                <dt>未保存修改</dt>
                <dd>{dirty ? "有" : "无"}</dd>
              </div>
              <div>
                <dt>草稿允许的项目</dt>
                <dd>
                  {scope.map((id) => projects.data?.find((project) => project.id === id)?.title ?? "项目待核验").join("、") || "未设置"}
                </dd>
              </div>
            </dl>
            <div className="studio-summary-section">
              <h3>校验</h3>
              <p>
                {validation
                  ? validation.errors.length
                    ? validation.errors.length + " 项需要修正"
                    : "校验通过"
                  : "尚未校验当前修订"}
              </p>
              {[...allIssues, ...(validation?.warnings ?? [])].map((i, n) => (
                <button
                  type="button"
                  className="studio-issue"
                  key={i.path + n}
                  onClick={() => {
                    const position = sections.findIndex(
                      (s) => s.id === sectionFor(i.path),
                    );
                    if (position >= 0) {
                      choose(position);
                      if (window.innerWidth <= 760) setSummary(false);
                      requestAnimationFrame(() =>
                        document.getElementById("config-" + i.path)?.focus(),
                      );
                    }
                  }}
                >
                  <code>{i.path}</code>
                  <span>{i.message}</span>
                </button>
              ))}
            </div>
            <div className="studio-summary-section">
              <h3>最近预览</h3>
              {activeRun ? (
                <>
                  <Tag
                    tone={activeRun.status === "completed" ? "jade" : "amber"}
                  >
                    {{
                      queued: "排队",
                      running: "生成中",
                      completed: "已完成",
                      failed: "失败",
                      unknown_outcome: "结果待核验",
                      interrupted: "已停止",
                    }[activeRun.status] ?? activeRun.status}
                  </Tag>
                  <p>
                    修订 {activeRun.draft_revision} ·{" "}
                    Profile {activeRun.profile_version_id.slice(0, 8)} · 绑定 {activeRun.binding_version_id?.slice(0, 8) ?? "历史记录"}
                  </p>
                  <p className="studio-test-result">{activeRun.result}</p>
                  {activeRun.context_preview && (
                    <details>
                      <summary>查看输入快照</summary>
                      <pre className="studio-test-result">
                        {activeRun.context_preview.join("\n\n")}
                      </pre>
                    </details>
                  )}
                </>
              ) : (
                <p>暂无测试</p>
              )}
            </div>
          </aside>
        )}
      </div>
      <footer className="studio-footer">
        <div aria-live="polite" className="studio-feedback">
          {error ? (
            <span role="alert">{error}</span>
          ) : feedback ? (
            <>
              <Check size={15} />
              {feedback}
            </>
          ) : readOnly ? (
            "只读快照"
          ) : dirty ? (
            "存在未保存的修改"
          ) : saved.dirty ? (
            "草稿待发布"
          ) : (
            "当前配置已同步"
          )}
        </div>
        {!readOnly && (
          <div className="actions">
            <button
              type="button"
              className="button"
              disabled={busy || !!cardError}
              onClick={() =>
                void action(async () => {
                  await save();
                })
              }
            >
              <Save size={15} />
              保存草稿
            </button>
            <button
              type="button"
              className="button"
              disabled={busy || !!cardError}
              onClick={() =>
                void action(async () => {
                  const r = await save();
                  const result = await api<Validation>(base + "/validate", {
                    expected_revision: r.revision,
                  });
                  setValidation(result);
                  setSummary(true);
                  setFeedback(
                    result.errors.length
                      ? "校验发现 " + result.errors.length + " 项错误"
                      : "校验通过",
                  );
                })
              }
            >
              <ClipboardCheck size={15} />
              校验
            </button>
            <button
              type="button"
              className="button"
              disabled={busy || !!cardError}
              onClick={() => start("test")}
            >
              <FlaskConical size={15} />
              沙盒测试
            </button>
            <button
              type="button"
              className="button primary"
              disabled={busy || !!cardError || (!dirty && !saved.dirty)}
              onClick={() => start("publish")}
            >
              发布
            </button>
          </div>
        )}
      </footer>
      <dialog
        ref={dialog}
        className="studio-dialog"
        aria-labelledby="studio-dialog-title"
        onClose={() => setModal("")}
      >
        <form className="stack-form" onSubmit={(e) => void submit(e)}>
          <div className="studio-dialog-title">
            <h2 id="studio-dialog-title">
              {modal === "test"
                ? "沙盒测试"
                : modal === "restore"
                  ? "回滚到 v" + restore?.version_number
                  : "发布 Bot Profile"}
            </h2>
            <button
              type="button"
              className="icon-button"
              aria-label="关闭"
              onClick={() => dialog.current?.close()}
            >
              <X size={18} />
            </button>
          </div>
          {modal === "test" ? (
            <>
              <p>固定当前草稿和所选运行版本，在隔离会话中只读执行。</p>
              <label>
                测试消息
                <textarea
                  required
                  value={testText}
                  onChange={(e) => setTestText(e.target.value)}
                />
              </label>
              {testScopes.length > 0 && (
                <label>
                  沙盒项目
                  <select
                    value={testProject}
                    onChange={(e) => {
                      setTestProject(e.target.value);
                      setTestBinding(undefined);
                    }}
                  >
                    <option value="">组织范围</option>
                    {testScopes.map((project) => (
                      <option key={project.id} value={project.id}>
                        {project.title}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <PreviewBindingSelect
                label="沙盒运行版本"
                botId={bot.id}
                projectId={testProject || null}
                value={testBinding}
                onChange={setTestBinding}
              />
            </>
          ) : (
            <>
              <p>
                {restore
                  ? "旧版本会生成一条新发布记录。请确认当前草稿可被覆盖。"
                  : saved.base_published_version_id
                    ? "新会话将采用发布版本。"
                    : "发布首版后启用 Bot。可在配置进度核对项目访问与 Agent 连接。"}
              </p>
              <label>
                变更理由
                <input
                  required
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                />
              </label>
              <p>项目访问由项目成员授权独立管理。</p>
            </>
          )}
          {error && (
            <p role="alert" className="field-error">
              {error}
            </p>
          )}
          {issues.length > 0 && (
            <ul>
              {issues.map((i, n) => (
                <li key={i.path + n}>{i.message}</li>
              ))}
            </ul>
          )}
            <button
              type="submit"
              className="button primary"
              disabled={
                busy ||
                (modal === "test" && !testBinding)
              }
            >
              {modal === "test"
                ? "运行测试"
                : modal === "restore"
                  ? "确认回滚"
                  : "确认发布"}
            </button>
        </form>
      </dialog>
    </div>
  );
}

export function NewBot({ query }: { query: URLSearchParams }) {
  const source = query.get("from");
  const registry = useData<LocalBot[]>("bots");
  const projects = useData<{ id: string; title: string }[]>("projects");
  const sources = registry.data?.filter((bot) => !["archived", "retired"].includes(bot.lifecycle));
  const sourceBot = sources?.find((bot) => bot.id === source);
  const [requestedProject, setProject] = useState(projectFromQuery(query));
  const scope = projectScope(projects, requestedProject);
  const project = scope.kind === "ready" ? scope.project : undefined;
  const [generatedSlug] = useState(() => "bot-" + crypto.randomUUID());
  const command = useCommand();
  const back = query.get("return") ?? "organization";
  const context = new URLSearchParams({ return: back, ...(project ? { project: project.id } : {}) });

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (command.busy || (source && !sourceBot) || (requestedProject !== null && !project)) return;
    const form = new FormData(event.currentTarget);
    const name = String(form.get("name") ?? "").trim();
    const slug = String(form.get("slug") || generatedSlug);
    const lead = String(form.get("lead") ?? "").trim();
    if (!name) {
      command.setError("请填写 Bot 的显示名称。");
      return;
    }
    const record = source
      ? await command.command<LocalBot>("bots/" + source + "/duplicate", {
          slug, display_name: name, change_reason: "从成员复制",
          ...(project && { initial_project_id: project.id }),
        })
      : await command.command<LocalBot>("bots", {
          slug,
          profile: {
            role_card: {
              identity: { display_name: name },
              active_card_id: "default",
              cards: [{ id: "default", name: "默认角色卡", tags: [], lead, sections: [] }],
            },
          },
          ...(project && { initial_project_id: project.id }),
          change_reason: "创建 Bot 草稿",
        });
    if (!record) return;
    if (project) saveLocal("pao-project-setup:" + project.id, { botId: record.id });
    context.set("section", "setup");
    location.hash = href("bots/" + record.id + "/studio?" + context);
  }

  return (
    <div className="studio-wizard">
      <a className="button" href={href(back)}><ArrowLeft size={17} />返回工作区</a>
      <div className="studio-wizard-card">
        <h1>{source ? "复制 Bot" : "新建 Bot"}</h1>
        {source && sourceBot && <p>复制来源为 {sourceBot.display_name}</p>}
        {source && !sourceBot && <State kind={registry.loading ? "loading" : "error"}
          title={registry.loading ? "正在读取原 Bot" : "无法读取原 Bot"} retry={registry.refresh} />}
        {!source && !!sources?.length && (
          <details className="wizard-options">
            <summary>从已有 Bot 复制</summary>
            {sources.map((bot) => (
              <a className="button" key={bot.id}
                href={href("bots/new/studio?" + new URLSearchParams([...context, ["from", bot.id]]))}>
                {bot.display_name}
              </a>
            ))}
          </details>
        )}
        <form className="stack-form" onSubmit={(event) => void create(event)}>
          <label>显示名称<input name="name" required maxLength={40} autoComplete="off" /></label>
          {!source && <label>开场与职责<textarea name="lead" rows={4} maxLength={12000}
            placeholder="例如整理项目材料，回答时附上来源" /></label>}
          <label>关联项目
            <select value={project?.id ?? (scope.kind === "invalid" ? " " : "")}
              onChange={(event) => setProject(event.target.value || null)}
              disabled={scope.kind === "loading" || scope.kind === "error"}>
              {scope.kind === "invalid" && <option value=" " disabled>请选择有效项目</option>}
              <option value="">先准备组织聊天</option>
              {projects.data?.map(({ id, title }) => <option value={id} key={id}>{title}</option>)}
            </select>
          </label>
          {project && !source && <p className="muted">将 {project.title} 加入角色草稿的项目范围。发布后可单独授予成员访问。</p>}
          {requestedProject !== null && !project && <ProjectScopeNotice scope={scope} retry={projects.refresh} />}
          <details className="wizard-options">
            <summary>高级选项</summary>
            <label>稳定标识<input name="slug" pattern="[a-z0-9]+(?:-[a-z0-9]+)*"
              maxLength={64} placeholder="自动生成" /></label>
          </details>
          {command.error && <p role="alert" className="field-error">{command.error}</p>}
          <div className="actions">
            <button className="button primary" disabled={command.busy || (!!source && !sourceBot) || (requestedProject !== null && !project)}>
              {command.busy ? "正在保存…" : "保存草稿"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
