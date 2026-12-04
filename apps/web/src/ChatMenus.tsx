import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { Bot as BotIcon, Ellipsis, MessageSquare, Plus } from "lucide-react";
import { api, type LocalBot } from "./core-client";
import { href } from "./data";
import BotStudioModal from "./BotStudioModal";

function useChatMenu() {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("click", close);
    return () => document.removeEventListener("click", close);
  }, [open]);
  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Escape") {
      setOpen(false);
      root.current?.querySelector("button")?.focus();
    }
  }
  return { open, setOpen, root, onKeyDown };
}

export function ChatCreateMenu({
  newConversation,
}: {
  newConversation: () => void;
}) {
  const { open, setOpen, root, onKeyDown } = useChatMenu();
  return (
    <div
      className="chat-more"
      ref={root}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }}
      onKeyDown={onKeyDown}
    >
      <button
        type="button"
        className="icon-button chat-create-trigger"
        aria-label="新建 Bot 或会话"
        title="新建 Bot 或会话"
        aria-expanded={open}
        aria-controls="chat-create-actions"
        onClick={() => setOpen(!open)}
      >
        <Plus size={19} />
      </button>
      {open && (
        <div
          id="chat-create-actions"
          className="chat-dropdown"
          aria-label="新建操作"
        >
          <a href={href("bots/new/studio?return=chat")}>
            <BotIcon size={16} />
            新建 Bot
          </a>
          <button
            type="button"
            onClick={() => {
              setOpen(false);
              newConversation();
            }}
          >
            <MessageSquare size={16} />
            新建会话
          </button>
        </div>
      )}
    </div>
  );
}

export function BotMenu({
  bot,
  back,
  refresh,
  newConversation,
}: {
  bot: LocalBot;
  back: string;
  refresh: () => void;
  newConversation: () => void;
}) {
  const { open, setOpen, root, onKeyDown } = useChatMenu();
  const [problem, setProblem] = useState("");
  const [studio, setStudio] = useState<string | null>(null);
  function edit(options: Record<string, string> = {}) {
    setOpen(false);
    setStudio(new URLSearchParams(options).toString());
  }
  async function change(life: string, action: string) {
    if (!window.confirm(action + "「" + bot.display_name + "」？")) return;
    setProblem("");
    try {
      await api("bots/" + bot.id + "/lifecycle", {
        lifecycle: life,
        reason: "Owner " + action,
      });
      setOpen(false);
      refresh();
    } catch (err) {
      setProblem((err as Error).message);
    }
  }
  return (
    <div className="chat-more" ref={root} onKeyDown={onKeyDown}>
      <button
        type="button"
        className="icon-button"
        aria-label="Bot 更多操作"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <Ellipsis size={21} />
      </button>
      {open && (
        <div className="chat-dropdown" aria-label="Bot 操作">
          {!["retired", "archived"].includes(bot.lifecycle) && (
            <button type="button" onClick={() => edit()}>
              编辑 Bot
            </button>
          )}
          <button type="button" onClick={() => edit({ view: "published" })}>
            查看 Bot Profile
          </button>
          {bot.lifecycle === "active" && (
            <button
              type="button"
              onClick={() => {
                setOpen(false);
                newConversation();
              }}
            >
              新建会话
            </button>
          )}
          <a
            href={href(
              "bots/new/studio?" +
                new URLSearchParams({ from: bot.id, return: back }),
            )}
          >
            复制 Bot
          </a>
          {["active", "paused"].includes(bot.lifecycle) && (
            <button
              type="button"
              onClick={() =>
                void change(
                  bot.lifecycle === "paused" ? "active" : "paused",
                  bot.lifecycle === "paused" ? "恢复 Bot" : "暂停 Bot",
                )
              }
            >
              {bot.lifecycle === "paused" ? "恢复 Bot" : "暂停 Bot"}
            </button>
          )}
          <button type="button" onClick={() => edit({ section: "history" })}>
            版本历史
          </button>
          {bot.lifecycle !== "archived" && (
            <button
              className="danger-menu"
              type="button"
              onClick={() => void change("archived", "归档 Bot")}
            >
              归档 Bot
            </button>
          )}
          {problem && (
            <p role="alert" className="field-error">
              {problem}
            </p>
          )}
        </div>
      )}
      {studio !== null && (
        <BotStudioModal
          id={bot.id}
          query={new URLSearchParams(studio)}
          onClose={(published) => {
            setStudio(null);
            if (published) refresh();
            root.current?.querySelector("button")?.focus();
          }}
        />
      )}
    </div>
  );
}
