import { useState } from "react";
import { Bot as BotIcon, FolderOpen, FolderLock, Plus } from "lucide-react";
import { api, type Bot, type Conversation, type State } from "../api";
import { SettingsWindow } from "./Settings";
import { AvatarField, GroupField } from "./Identity";
import { Editor } from "./Editor";
import { Decision, Modal, Notice, Spinner, joinPath, useAction } from "./ui";
import "./studio.css";

export type StudioProps = {
  mode: "create" | "edit" | "settings";
  bot?: Bot;
  conversation?: Conversation;
  state: State;
  refresh: () => Promise<void>;
  onClose: (selectedId?: string) => void;
  notify: (message: string) => void;
  onLocate?: (conversationId: string, runId: string) => void;
};

export function Studio(props: StudioProps) {
  if (props.mode === "create") return <Create {...props} />;
  if (props.mode === "settings") return <SettingsWindow {...props} />;
  if (!props.bot) return null;
  return <Editor key={props.bot.id} {...props} bot={props.bot} />;
}

function Create({ state, refresh, onClose, notify }: StudioProps) {
  const [name, setName] = useState("");
  const [customSlug, setCustomSlug] = useState<string>();
  const [specialty, setSpecialty] = useState("");
  const [avatar, setAvatar] = useState("");
  const [group, setGroup] = useState("");
  const [root, setRoot] = useState(state.settings.data_root);
  const [confirm, setConfirm] = useState(false);
  const [attempted, setAttempted] = useState(false);
  const { error, setError, busy, run } = useAction();
  const [key] = useState(() => crypto.randomUUID());
  const rootPath = state.initialized ? state.settings.data_root : root;
  const workspaceRoot = state.initialized ? state.settings.workspace_root : joinPath(rootPath, "workspaces");
  const slug = (
    customSlug ??
    name
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .slice(0, 64)
      .replace(/^-|-$/g, "")
  ).trim();
  const slugError = !slug
    ? "请输入稳定标识。"
    : !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug)
      ? "请使用小写英文或数字，词间可加单个连字符。"
      : state.bots.some((b) => b.slug === slug)
        ? "稳定标识已存在，请换一个。"
        : "";
  const nameError = attempted && !name.trim();
  const invalidSlug = !!slugError && (attempted || customSlug !== undefined);

  function create() {
    void run(async () => {
      if (!state.initialized) {
        await api("/init", { data_root: root.trim() });
        await refresh();
      }
      const created = await api<Bot>("/bots", {
        key,
        slug,
        name: name.trim(),
        group,
        specialty: specialty.trim(),
        avatar,
      });
      await refresh();
      notify("已创建 " + created.name + "，请填写人设并发布首版。");
      onClose(created.id);
    }).finally(() => setConfirm(false));
  }
  function submit() {
    setAttempted(true);
    setError("");
    if (!name.trim() || slugError) return;
    if (!state.initialized) setConfirm(true);
    else create();
  }

  return (
    <Modal
      title="创建 Bot"
      icon={BotIcon}
      busy={busy}
      onClose={() => onClose()}
      actions={
        <>
          <button type="button" disabled={busy} onClick={() => onClose()}>
            取消
          </button>
          <button type="submit" form="st-create" className="st-primary" disabled={busy}>
            {busy ? <Spinner /> : <Plus size={16} />}创建 Bot
          </button>
        </>
      }
    >
      <form
        id="st-create"
        className="st-body st-stack"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <div className="st-row">
          <AvatarField avatar={avatar} onChange={setAvatar} />
          <label className="st-field st-grow">
            显示名称
            <input
              autoComplete="off"
              data-initial-focus
              maxLength={60}
              value={name}
              aria-invalid={nameError}
              onChange={(e) => setName(e.target.value)}
              placeholder="例如，设计伙伴"
            />
            {nameError && <span role="alert">请填写显示名称。</span>}
          </label>
        </div>
        <label className="st-field">
          稳定标识
          <input
            autoComplete="off"
            value={customSlug ?? slug}
            maxLength={64}
            spellCheck={false}
            placeholder="如 design-partner"
            aria-invalid={invalidSlug}
            onChange={(e) => setCustomSlug(e.target.value)}
          />
          {invalidSlug ? (
            <span role="alert">{slugError}</span>
          ) : (
            <small>用作目录名，保存后不可更改。可用小写英文、数字和单连字符。</small>
          )}
        </label>
        <div className="st-grid">
          <GroupField state={state} value={group} onChange={setGroup} />
          <label className="st-field">
            专业方向
            <input
              value={specialty}
              maxLength={120}
              placeholder="选填"
              onChange={(e) => setSpecialty(e.target.value)}
            />
          </label>
        </div>
        {!state.initialized && (
          <label className="st-field">
            数据目录
            <input value={root} onChange={(e) => setRoot(e.target.value)} placeholder="~/.pao" />
          </label>
        )}
        <div className="st-inset st-stack st-compact">
          <div className="st-path">
            <FolderLock size={16} />
            Bot 资料<code>{slugError ? "—" : joinPath(rootPath, "bots", slug)}</code>
          </div>
          <div className="st-path">
            <FolderOpen size={16} />
            工作区<code>{slugError ? "—" : joinPath(workspaceRoot, slug)}</code>
          </div>
        </div>
        <p>创建后仅保存草稿。填写开场和行为前言，再校验并发布，便可开始对话。</p>
        <Notice>{error}</Notice>
      </form>
      {confirm && (
        <Decision
          title="启用空数据目录"
          confirm="启用并创建 Bot"
          busy={busy}
          onAccept={create}
          onClose={() => setConfirm(false)}
        >
          <code>{root.trim()}</code>
          <p>这里将保存本机数据库和私有资料。请确认目录为空，启用后位置只读。</p>
        </Decision>
      )}
    </Modal>
  );
}
