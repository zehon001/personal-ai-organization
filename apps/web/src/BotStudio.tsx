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
  FlaskConical,
  IdCard,
  LoaderCircle,
  Pencil,
  PanelRightClose,
  Plus,
  RefreshCw,
  Save,
  ShieldCheck,
  Wifi,
  WifiOff,
  X,
} from "lucide-react";
import {
  api,
  DSH_ADAPTER,
  DSH_DANGER_PERMISSION,
  DSH_DEFAULT_MODEL,
  DSH_DEFAULT_PERMISSION,
  DSH_PROVIDER,
  dshPermissionNames,
  HttpError,
  useData,
  type DshSettings,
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
  profileModelSelection,
  type Version,
} from "./bot-profile";
import { ProfileCardsEditor } from "./ProfileCardsEditor";
import { formatTextCards, parseTextCards } from "./studio-text";
import { StudioSelect, type StudioOption } from "./StudioSelect";
import { SessionsPanel } from "./AgentPanels";
import { RuntimeBindingPanel } from "./RuntimeBindingPanel";
import { readSaved, savedKeys } from "./draft-storage";
import { WorkspacePanel } from "./WorkspacePanel";
import "./bot-studio.css";

const sectionGroups = [
  { name: "资料", icon: IdCard, sections: ["role_card", "behavior_norms"] },
  {
    name: "能力",
    icon: Component,
    sections: [
      "model",
      "workspace",
      "sessions",
      "bindings",
      "runtime",
      "context",
      "memory_policy",
      "knowledge_policy",
      "tools",
    ],
  },
  {
    name: "管理",
    icon: ShieldCheck,
    sections: [
      "permissions",
      "behavior",
      "notifications",
      "appearance",
      "advanced",
      "history",
    ],
  },
];
const requiredCards = {
  context: ["system_instruction"],
} as Record<string, string[] | undefined>;
const avatarImageTypes = ["image/png", "image/jpeg", "image/webp"];
const reasoningNames: Record<string, string> = {
  off: "关闭",
  minimal: "最低",
  low: "低",
  medium: "中",
  high: "高",
  max: "最高",
};
const dshPermissionDetails: Record<string, string> = {
  [DSH_DEFAULT_PERMISSION]: "可读取文件，禁止写入",
  "workspace-write": "可写入会话工作区与 DSH 允许的临时目录",
  [DSH_DANGER_PERMISSION]: "高风险 · 无常规文件沙箱限制",
};
const dangerWarning =
  "完全访问（danger-full-access）解除 DSH 常规文件沙箱限制。Agent 可访问、修改或删除当前用户能访问的文件，包括会话工作区外的文件。";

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
  model_profile_id: string | null;
  runtime_profile_id: string;
  context_preview?: string[];
};
type Diff = { path: string; before: Value; after: Value };
const equals = (a: unknown, b: unknown) =>
  JSON.stringify(a) === JSON.stringify(b);
const sectionFor = (path: string) => {
  const [section] = path.split(".");
  if (section === "skill_refs") return "knowledge_policy";
  return ["identity", "role", "persona"].includes(section)
    ? "role_card"
    : section;
};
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

export default function BotStudio({
  id,
  query,
  guard,
  onPublished,
}: {
  id: string;
  query: URLSearchParams;
  guard: RefObject<(() => boolean) | null>;
  onPublished?: () => void;
}) {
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
    initialSection ? sections.indexOf(initialSection) : 0,
  );
  const [life, setLife] = useState(bot.lifecycle);
  const [validation, setValidation] = useState<Validation>();
  const [issues, setIssues] = useState<Issue[]>([]);
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [summary, setSummary] = useState(() => window.innerWidth > 760);
  const [modal, setModal] = useState<
    "test" | "publish" | "restore" | "danger" | ""
  >("");
  const [restore, setRestore] = useState<Version>();
  const [reason, setReason] = useState("");
  const [testText, setTestText] = useState("");
  const [testProject, setTestProject] = useState("");
  const [confirmGrants, setConfirmGrants] = useState(false);
  const [confirmDanger, setConfirmDanger] = useState(false);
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
  const dsh = useData<DshSettings>(
    selected.id === "model" ? "plugins/dsh-agent" : "",
  );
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
  const scopeChanged = !equals(
    asValues((restore?.profile ?? value).permissions).project_allowlist,
    asValues(current?.profile.permissions).project_allowlist ?? [],
  );
  const fixedService =
    asValues(value.runtime).response_mode === "deterministic_service";
  const pendingPermission =
    asValues((restore?.profile ?? value).model).dsh_permission ??
    DSH_DEFAULT_PERMISSION;
  const usingDanger = pendingPermission === DSH_DANGER_PERMISSION;
  const publishedPermission =
    asValues(current?.profile.model).dsh_permission ?? DSH_DEFAULT_PERMISSION;
  const permissionChanging = pendingPermission !== publishedPermission;
  const confirmDangerAction =
    !!modal &&
    modal !== "danger" &&
    usingDanger &&
    (modal !== "test" || !fixedService);
  const activeRun = runs.data?.[0];
  const shownFixedService =
    asValues(shown.runtime).response_mode === "deterministic_service";
  const scope = asList(asValues(value.permissions).project_allowlist);
  const testScopes =
    projects.data?.filter((project) => scope.includes(project.id)) ?? [];
  const back = query.get("return") || "organization/" + bot.id;
  const modelConnected = dsh.data?.connected;
  const waitingForModels = selected.id === "model" && !dsh.data && !dsh.error;
  const defaultModel = dsh.data?.effective_selection;
  const catalog = dsh.data?.models ?? [];
  const { modelRef, permissionMode } = profileModelSelection(shown);
  const selectedModel = catalog.find((model) => model.profile_id === modelRef);
  const defaultOption = catalog.find(
    (model) =>
      model.provider === defaultModel?.provider &&
      model.model === defaultModel?.model,
  );
  const defaultName = defaultOption?.label;
  let modelNote = "";
  if (!waitingForModels) {
    if (dsh.error || !modelConnected) {
      modelNote =
        dsh.error?.message || dsh.data?.message || "无法读取 DSH 模型目录。";
    } else if (catalog.length === 0) {
      modelNote = "DSH 暂无可用模型，请刷新模型目录。";
    } else if (modelRef === DSH_DEFAULT_MODEL) {
      modelNote = defaultModel
        ? `当前 DSH 默认 · ${defaultName ?? defaultModel.model}`
        : "DSH 默认模型暂不可用，可从下拉选择其他模型。";
    } else {
      modelNote = selectedModel
        ? `模型 ID · ${selectedModel.model}`
        : "已保存的模型暂不可用，请重新选择。";
    }
  }

  useEffect(() => {
    if (!dirty && !fileDirty && !busy) return;
    guard.current = () =>
      !busy &&
      ((!dirty && !fileDirty) ||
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
  }, [guard, dirty, fileDirty, busy]);

  useEffect(() => {
    subnav.current
      ?.querySelector('[aria-current="true"]')
      ?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [index]);

  function choose(i: number) {
    if (i === index || cardError) return;
    lastSection.current.set(group.name, selected.id);
    setWhole(null);
    setIndex(i);
    document.querySelector(".studio-editor")?.scrollTo({ top: 0 });
  }

  function change(path: string, next: Value) {
    if (selected.id === "tools" || path === "skill_refs") {
      setValue((p) => ({ ...p, [path]: next }));
    } else {
      setValue((p) => {
        const settings = { ...asValues(p[selected.id]), [path]: next };
        if (
          path === "model_profile_id" &&
          typeof settings.reasoning_effort === "string"
        ) {
          const model =
            next === DSH_DEFAULT_MODEL
              ? defaultOption
              : catalog.find((item) => item.profile_id === next);
          if (!model?.efforts.includes(settings.reasoning_effort))
            settings.reasoning_effort = null;
        }
        return { ...p, [selected.id]: settings };
      });
    }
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

  async function save(part?: string) {
    const keys =
      part === "knowledge_policy"
        ? [part, "skill_refs"]
        : part
          ? [part]
          : Object.keys(value);
    const profile = {
      ...saved.profile,
      ...Object.fromEntries(keys.map((k) => [k, clean(value[k])])),
    };
    if (equals(profile, saved.profile)) {
      if (part) setFeedback("已保存本分区");
      return saved;
    }
    const enablingDanger =
      asValues(profile.model).dsh_permission === DSH_DANGER_PERMISSION &&
      asValues(saved.profile.model).dsh_permission !== DSH_DANGER_PERMISSION;
    const request = {
      expected_revision: saved.revision,
      profile,
      ...(enablingDanger ? { confirm_danger_full_access: true } : {}),
    };
    const next = await api<Draft>(
      base + "/draft",
      request,
      receipt("draft", request),
      "PUT",
    );
    setSaved(next);
    setValue((prev) => ({
      ...prev,
      ...Object.fromEntries(keys.map((key) => [key, next.profile[key]])),
    }));
    setValidation(undefined);
    setFeedback(part ? "已保存本分区" : "草稿已保存");
    return next;
  }

  function start(kind: typeof modal, version?: Version) {
    if (cardError) return;
    setModal(kind);
    setRestore(version);
    setReason("");
    setConfirmGrants(false);
    setConfirmDanger(false);
    setError("");
    dialog.current?.showModal();
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (modal === "danger") {
      change("dsh_permission", DSH_DANGER_PERMISSION);
      dialog.current?.close();
      return;
    }
    if (confirmDangerAction && !confirmDanger) return;
    const dangerConfirmation = confirmDangerAction
      ? { confirm_danger_full_access: true }
      : {};
    await action(async () => {
      if (modal === "test") {
        const r = await save();
        const request = {
          expected_revision: r.revision,
          text: testText,
          project_id: testProject || null,
          attachment_ids: [],
          ...dangerConfirmation,
        };
        await api(base + "/test", request);
        runs.refresh();
        setFeedback("已提交本机沙盒测试");
      } else {
        const r = modal === "restore" ? saved : await save();
        const request = {
          expected_revision: r.revision,
          change_reason: reason,
          confirm_project_grants: confirmGrants,
          ...dangerConfirmation,
        };
        const route = restore ? "/rollback/" + restore.id : "/publish";
        const result = await api<Version>(
          base + route,
          request,
          receipt(route, request),
        );
        onPublished?.();
        if (
          !onPublished &&
          !r.base_published_version_id &&
          result.default_conversation_id
        ) {
          guard.current = null;
          dialog.current?.close();
          location.hash = href("chat/" + result.default_conversation_id);
          return;
        }
        const next = await api<Draft>(base + "/draft");
        setValue(next.profile);
        setSaved(next);
        setValidation(undefined);
        setView("");
        if (["draft", "configured"].includes(life)) setLife("active");
        versions.refresh();
        setFeedback("已发布 v" + result.version_number);
      }
      dialog.current?.close();
    });
  }

  const configuredValues: Record<string, string> = {
    provider_connection_id: DSH_PROVIDER,
    model_profile_id: modelRef,
    dsh_permission: permissionMode,
    runtime_adapter_id: shownFixedService ? "内置业务服务" : "DSHAgent",
  };
  const modelOptions: StudioOption[] = [
    [DSH_DEFAULT_MODEL, "跟随 DSH 默认"],
    ...catalog.map((model): StudioOption => [
      model.profile_id,
      model.label,
      model.model,
    ]),
  ];
  const efforts =
    (modelRef === DSH_DEFAULT_MODEL ? defaultOption : selectedModel)?.efforts ??
    [];
  const reasoningOptions: StudioOption[] = [
    ["", "跟随 DSH 默认"],
    ...efforts.map((effort): StudioOption => [
      effort,
      reasoningNames[effort] ?? effort,
    ]),
  ];
  const supportedModes = dsh.data?.permissions ?? [DSH_DEFAULT_PERMISSION];
  const permissionOptions: StudioOption[] = [
    ...new Set([...supportedModes, permissionMode]),
  ].map((permission) => [
    permission,
    dshPermissionNames[permission] ?? permission,
    supportedModes.includes(permission)
      ? permission + (permission === DSH_DANGER_PERMISSION ? " · 高风险" : "")
      : `${permission} · 当前 DSH 暂不可用`,
  ]);
  const allIssues = [...issues, ...(validation?.errors ?? [])];
  const partValue = asValues(shown[selected.id]);
  const visibleCards = textFields.filter((field) => {
    const path = selected.id + "." + field.key;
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
  const fieldOptions: Record<string, StudioOption[] | undefined> = {
    provider_connection_id: [[DSH_PROVIDER, "DSH（DeepSeek Harness）"]],
    model_profile_id: modelOptions,
    reasoning_effort: reasoningOptions,
    dsh_permission: permissionOptions,
    project_allowlist: projects.data?.map((p) => [p.id, p.title]),
  };
  const editField = (field: FieldSpec) => (
    <Field
      key={field.key}
      spec={
        fieldOptions[field.key]
          ? {
              ...field,
              options: fieldOptions[field.key],
              hint:
                field.key === "dsh_permission"
                  ? `${field.hint} ${dshPermissionDetails[permissionMode] ?? ""}`
                  : field.hint,
            }
          : field
      }
      value={configuredValues[field.key] ?? partValue[field.key]}
      set={(v) => {
        if (field.key === "dsh_permission" && v === DSH_DANGER_PERMISSION)
          start("danger");
        else change(field.key, v);
      }}
      path={selected.id + "." + field.key}
      issues={allIssues}
    />
  );
  const cardsFirst = selected.id === "context";
  function changeWhole(next: string) {
    if (!whole) return;
    setWhole({ ...whole, text: next });
    try {
      const parsed = parseTextCards(whole.fields, next);
      setValue((previous) => ({
        ...previous,
        [selected.id]: { ...asValues(previous[selected.id]), ...parsed },
      }));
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
          <small>Bot Studio · {bot.slug}</small>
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
        <nav className="studio-nav" ref={subnav} aria-label="Bot 配置分区">
          {sections.map(
            (s, i) =>
              group.sections.includes(s.id) && (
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
              ),
          )}
        </nav>
      </div>
      <div className={"studio-body " + (summary ? "has-summary" : "")}>
        <section
          className="studio-editor"
          data-section={selected.id}
          aria-label={selected.name}
        >
          <div className="studio-editor-inner">
            {selected.id !== "workspace" && !profileCardsSection && (
              <div className="studio-title">
                <div>
                  <h2>{selected.name}</h2>
                  <p>{selected.description}</p>
                </div>
                {selected.id === "model" && (
                  <div className="studio-title-actions">
                    <span
                      className={
                        "studio-model-connection" +
                        (modelConnected ? " connected" : "")
                      }
                      role="status"
                    >
                      {modelConnected ? (
                        <Wifi size={13} aria-hidden="true" />
                      ) : (
                        <WifiOff size={13} aria-hidden="true" />
                      )}
                      {waitingForModels
                        ? "正在读取模型"
                        : dsh.error
                          ? "模型目录读取失败"
                          : modelConnected
                            ? "DSHAgent 已连接"
                            : "DSHAgent 暂未就绪"}
                    </span>
                    <button
                      type="button"
                      className="icon-button"
                      aria-label="刷新模型目录"
                      disabled={waitingForModels}
                      onClick={dsh.refresh}
                    >
                      <RefreshCw size={13} aria-hidden="true" />
                    </button>
                  </div>
                )}
                {!["history", "model", "bindings"].includes(selected.id) && (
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
            {selected.id === "workspace" ? (
              <WorkspacePanel
                botId={bot.id}
                description={selected.description}
                readOnly={readOnly}
              />
            ) : selected.id === "sessions" ? (
              <SessionsPanel botId={bot.id} readOnly={readOnly} />
            ) : selected.id === "bindings" ? (
              <RuntimeBindingPanel
                key={bot.id}
                botId={bot.id}
                readOnly={readOnly}
              />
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
                          choose(0);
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
              <ProfileCardsEditor
                key={`${selected.id}-${view}`}
                kind={selected.id === "role_card" ? "card" : "norms"}
                value={partValue}
                slug={bot.slug}
                dirty={!equals(partValue, asValues(saved.profile[selected.id]))}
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
                onPolish={(request) =>
                  api<{ text: string }>(base + "/polish", {
                    ...request,
                    expected_revision: saved.revision,
                  })
                }
              />
            ) : (
              <>
                <fieldset className="studio-fields" disabled={readOnly || busy}>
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
                                    (field) => selected.id + "." + field.key,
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
                          path={selected.id + "." + field.key}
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
                                  const path = selected.id + "." + field.key;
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
                      value={shown.skill_refs}
                      set={(v) => change("skill_refs", v)}
                      path="skill_refs"
                      issues={allIssues}
                    />
                  )}
                  {selected.id === "tools" && (
                    <Field
                      spec={toolField}
                      value={shown.tools}
                      set={(v) => change("tools", v)}
                      path="tools"
                      issues={allIssues}
                    />
                  )}
                </fieldset>
                {selected.id === "model" &&
                  permissionMode === DSH_DANGER_PERMISSION && (
                    <p className="studio-model-note field-error">
                      {dangerWarning}
                    </p>
                  )}
                {selected.id === "model" && modelNote && (
                  <p className="studio-model-note" role="status">
                    {modelNote}
                  </p>
                )}
                {selected.id === "runtime" && !readOnly && (
                  <RuntimeHealth
                    adapter={fixedService ? "builtin.service" : DSH_ADAPTER}
                  />
                )}
                {!readOnly && (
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
                <dt>项目范围</dt>
                <dd>
                  {asList(asValues(value.permissions).project_allowlist).join(
                    "、",
                  ) || "未授权"}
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
              <h3>最近沙盒测试</h3>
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
                    }[activeRun.status] ?? activeRun.status}
                  </Tag>
                  <p>
                    修订 {activeRun.draft_revision} ·{" "}
                    {activeRun.model_profile_id || activeRun.runtime_profile_id}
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
              {modal === "danger"
                ? "确认开启完全访问"
                : modal === "test"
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
          {modal === "danger" ? (
            <p className="field-error">{dangerWarning}</p>
          ) : modal === "test" ? (
            <>
              <p>使用当前草稿修订运行测试，结果保存在沙盒。</p>
              <label>
                测试消息
                <textarea
                  required
                  value={testText}
                  onChange={(e) => setTestText(e.target.value)}
                />
              </label>
              {fixedService && (
                <label>
                  沙盒项目
                  <select
                    value={testProject}
                    required
                    onChange={(e) => setTestProject(e.target.value)}
                  >
                    <option value="">选择项目</option>
                    {testScopes.map((project) => (
                      <option key={project.id} value={project.id}>
                        {project.title}
                      </option>
                    ))}
                  </select>
                </label>
              )}
            </>
          ) : (
            <>
              <p>
                {restore
                  ? "旧版本会生成一条新发布记录。请确认当前草稿可被覆盖。"
                  : saved.base_published_version_id
                    ? "新会话将采用发布版本。"
                    : "发布后启用 Bot，并打开组织全局会话。"}
              </p>
              {(permissionChanging || usingDanger) && (
                <p>新会话采用发布后的文件权限。权限收窄时，已有会话须先重置 Agent 上下文。</p>
              )}
              <label>
                变更理由
                <input
                  required
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                />
              </label>
              <label className="studio-check">
                <input
                  type="checkbox"
                  checked={confirmGrants}
                  onChange={(e) => setConfirmGrants(e.target.checked)}
                />
                确认项目授权变更{scopeChanged ? "（范围已修改）" : ""}
              </label>
            </>
          )}
          {confirmDangerAction && (
            <>
              <p className="field-error">{dangerWarning}</p>
              <label className="studio-check">
                <input
                  type="checkbox"
                  checked={confirmDanger}
                  onChange={(e) => setConfirmDanger(e.target.checked)}
                />
                {modal === "test"
                  ? "确认本次沙盒以完全访问权限运行"
                  : "确认完全访问作为 Bot 的默认权限"}
              </label>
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
          {modal === "danger" ? (
            <div className="actions">
              <button
                type="button"
                className="button"
                onClick={() => dialog.current?.close()}
              >
                取消
              </button>
              <button type="submit" className="button studio-workspace-danger">
                确认开启
              </button>
            </div>
          ) : (
            <button
              type="submit"
              className="button primary"
              disabled={
                busy ||
                (scopeChanged && modal !== "test" && !confirmGrants) ||
                (confirmDangerAction && !confirmDanger)
              }
            >
              {modal === "test"
                ? "运行测试"
                : modal === "restore"
                  ? "确认回滚"
                  : "确认发布"}
            </button>
          )}
        </form>
      </dialog>
    </div>
  );
}

export function NewBot({ query }: { query: URLSearchParams }) {
  const source = query.get("from");
  const registry = useData<LocalBot[]>("bots");
  const sources = registry.data?.filter((bot) => bot.lifecycle !== "archived");
  const sourceBot = registry.data?.find((bot) => bot.id === source);
  const [step, setStep] = useState(0);
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [lead, setLead] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const back = query.get("return") ?? "chat";
  async function create(configure: boolean) {
    if (busy) return;
    setBusy(true);
    setProblem("");
    try {
      const record = source
        ? await api<LocalBot>("bots/" + source + "/duplicate", {
            slug,
            display_name: name,
            change_reason: "从成员复制",
          })
        : await api<LocalBot>("bots", {
            slug,
            profile: {
              role_card: {
                identity: { slug, display_name: name },
                active_card_id: "default",
                cards: [
                  {
                    id: "default",
                    name: "默认角色卡",
                    tags: [],
                    lead,
                    sections: [],
                  },
                ],
              },
            },
            change_reason: "创建 Bot 草稿",
          });
      location.hash = href(
        "bots/" +
          record.id +
          "/studio?" +
          new URLSearchParams({
            return: back,
            section: configure ? "model" : "role_card",
          }),
      );
    } catch (reason) {
      setProblem((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="studio-wizard">
      <a className="button" href={href(back)}>
        <ArrowLeft size={17} />
        返回工作区
      </a>
      <div className="studio-wizard-card">
        <div className="studio-kicker">BOT STUDIO</div>
        <h1>{source ? "复制 Bot" : "新建 Bot"}</h1>
        {source && <p>复制来源：{sourceBot?.display_name ?? "正在读取"}</p>}
        {!source && step === 0 && !!sources?.length && (
          <details className="wizard-options">
            <summary>从已有 Bot 复制</summary>
            {sources.map((bot) => (
              <a
                className="button"
                key={bot.id}
                href={href(
                  "bots/new/studio?" +
                    new URLSearchParams({ from: bot.id, return: back }),
                )}
              >
                {bot.display_name}
              </a>
            ))}
          </details>
        )}
        <div className="wizard-steps" aria-label="创建步骤">
          {(source ? ["基本信息", "核对"] : ["基本信息", "角色卡", "核对"]).map(
            (part, i) => (
              <span key={part} aria-current={step === i ? "step" : undefined}>
                {part}
              </span>
            ),
          )}
        </div>
        <form
          className="stack-form"
          onSubmit={(e) => {
            e.preventDefault();
            setStep(step + 1);
          }}
        >
          {step === 0 ? (
            <>
              <label>
                显示名称
                <input
                  required
                  maxLength={40}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                />
              </label>
              <label>
                稳定标识
                <input
                  required
                  pattern="[a-z0-9]+(?:-[a-z0-9]+)*"
                  maxLength={64}
                  placeholder="例如 release-notes"
                  value={slug}
                  onChange={(e) => setSlug(e.target.value)}
                />
              </label>
            </>
          ) : step === 1 && !source ? (
            <label>
              开场
              <textarea
                rows={4}
                maxLength={12000}
                placeholder="写一句开场介绍，保存草稿后可添加小节"
                value={lead}
                onChange={(e) => setLead(e.target.value)}
              />
            </label>
          ) : (
            <>
              <h2>{name}</h2>
              <p>{slug}</p>
              <p>发布后可直接聊天。模型和项目授权可在 Studio 配置。</p>
            </>
          )}
          {problem && (
            <p role="alert" className="field-error">
              {problem}
            </p>
          )}
          <div className="actions">
            {step > 0 && (
              <button
                type="button"
                className="button"
                onClick={() => setStep(step - 1)}
              >
                上一步
              </button>
            )}
            {step < (source ? 1 : 2) ? (
              <button className="button primary">下一步</button>
            ) : (
              <>
                <button
                  type="button"
                  className="button"
                  disabled={busy}
                  onClick={() => void create(false)}
                >
                  保存草稿
                </button>
                <button
                  type="button"
                  className="button primary"
                  disabled={busy}
                  onClick={() => void create(true)}
                >
                  继续配置发布
                </button>
              </>
            )}
          </div>
        </form>
      </div>
    </div>
  );
}

function RuntimeHealth({ adapter }: { adapter: string }) {
  const [result, setResult] = useState("");
  async function check() {
    try {
      const rows = await api<{ health: string }[]>(
        "runtime-adapters/" + encodeURIComponent(adapter) + "/health-check",
        {},
      );
      setResult(
        rows.some((row) => row.health === "ready")
          ? "Runtime 已就绪"
          : "Runtime 暂未就绪",
      );
    } catch (error) {
      setResult((error as Error).message);
    }
  }
  return (
    <div className="studio-connection">
      <button
        type="button"
        className="button"
        disabled={!adapter}
        onClick={() => void check()}
      >
        检查 Runtime
      </button>
      {result && <p role="status">{result}</p>}
    </div>
  );
}
