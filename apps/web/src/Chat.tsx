import {
  ArrowUp,
  ChevronRight,
  ListChecks,
  PanelRightClose,
  PanelRightOpen,
  Paperclip,
  ShieldCheck,
} from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import RichText from "./RichText";
import { bots, botFor, href } from "./data";
import { Avatar, Heading, Info, Tag } from "./ui";

type Message = { role: "owner" | "bot"; text: string; time: string };
const first: Record<string, Message[]> = {
  pa: [
    {
      role: "owner",
      text: "帮我看看 Dolphin 组件错误有什么异常，先分析。",
      time: "09:15",
    },
    {
      role: "bot",
      text: "已将请求分给错误报表和问题排查两位成员。报表会核对统计口径，排查会收集能够支持判断的证据。",
      time: "09:16",
    },
  ],
  di: [
    {
      role: "bot",
      text: "目前正在核对异常样本。在证据完整前，根因会保留为假设。",
      time: "10:08",
    },
  ],
  dr: [
    {
      role: "bot",
      text: "组件错误分布日报已整理。报告保留了统计窗口和样本量。",
      time: "09:05",
    },
  ],
  qa: [
    {
      role: "bot",
      text: "请提供 SDK 项目和版本，我会在对应范围查询已确认记录。",
      time: "09:48",
    },
  ],
};
function read(id: string): Message[] {
  try {
    return (
      JSON.parse(localStorage.getItem("org-demo-chat-" + id) || "null") ??
      first[id] ??
      []
    );
  } catch {
    return first[id] ?? [];
  }
}
export default function Chat({ detail }: { detail: string }) {
  const bot = botFor(detail),
    id = bot.id;
  const [msgs, setMsgs] = useState<Message[]>(() => read(id));
  const [input, setInput] = useState(""),
    [context, setContext] = useState(() => window.innerWidth > 1100),
    [persistError, setPersistError] = useState(false);
  const log = useRef<HTMLDivElement>(null);
  useEffect(() => {
    setMsgs(read(id));
    setInput("");
  }, [id]);
  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [msgs]);
  function send(e: FormEvent) {
    e.preventDefault();
    const value = input.trim();
    if (!value) return;
    const time = new Intl.DateTimeFormat("zh-CN", {
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }).format(new Date());
    const next: Message[] = [
      ...msgs,
      { role: "owner", text: value, time },
      {
        role: "bot",
        text: "已记录这条演示消息。切换到本地服务可持久保存会话并创建关联任务。",
        time,
      },
    ];
    try {
      localStorage.setItem("org-demo-chat-" + id, JSON.stringify(next));
    } catch {
      setPersistError(true);
    }
    setMsgs(next);
    setInput("");
  }
  return (
    <>
      <Heading
        title="聊天"
        sub="与总助手和专业成员对话，跟踪关联任务与证据。"
      />
      <div className={"chat-layout " + (context ? "with-context" : "")}>
        <aside className="conversation-list">
          <div className="list-title">
            我的会话 <span>4</span>
          </div>
          {bots.map((b) => (
            <a
              key={b.id}
              className={"conv " + (b.id === id ? "selected" : "")}
              href={href("chat/" + b.id)}
              aria-current={id === b.id ? "page" : undefined}
            >
              <Avatar bot={b} />
              <span>
                <strong>{b.short}</strong>
                <small>{b.work}</small>
              </span>
            </a>
          ))}
        </aside>
        <section className="chat-main">
          <div className="chat-top">
            <Avatar bot={bot} />
            <div className="grow">
              <strong>{bot.name}</strong>
              <small>{bot.project} · 演示会话</small>
            </div>
            <button
              className="icon-button"
              aria-label={context ? "收起上下文" : "展开上下文"}
              aria-expanded={context}
              onClick={() => setContext(!context)}
            >
              {context ? (
                <PanelRightClose size={19} />
              ) : (
                <PanelRightOpen size={19} />
              )}
            </button>
          </div>
          <div ref={log} className="messages" role="log">
            <div className="day-separator">演示会话记录</div>
            {msgs.map((m, i) => (
              <div key={i} className={"message " + m.role}>
                <div className="author">
                  {m.role === "owner" ? "我" : bot.short}
                  <time>{m.time}</time>
                </div>
                <RichText text={m.text} />
                {id === "pa" && i === 1 && (
                  <a className="inline-card" href={href("tasks/t1")}>
                    <ListChecks size={18} />
                    <span>关联任务 · 核查异常样本的证据链</span>
                    <ChevronRight size={15} />
                  </a>
                )}
              </div>
            ))}
          </div>
          <form className="composer" onSubmit={send}>
            <textarea
              aria-label="消息"
              value={input}
              maxLength={8000}
              placeholder={"给" + bot.short + "发消息…"}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (
                  e.key === "Enter" &&
                  !e.shiftKey &&
                  !e.nativeEvent.isComposing
                ) {
                  e.preventDefault();
                  send(e);
                }
              }}
            />
            <div>
              <span>
                <Paperclip size={14} />
                演示会话仅支持文本
              </span>
              <button
                className="send"
                type="submit"
                aria-label="发送消息"
                disabled={!input.trim()}
              >
                <ArrowUp size={17} />
              </button>
            </div>
          </form>
          {persistError && (
            <p role="alert">浏览器存储空间不足，本次消息仅在本页保留。</p>
          )}
        </section>
        {context && (
          <aside className="context">
            <div className="list-title">会话上下文</div>
            <ShieldCheck size={25} className="ink-jade" />
            <h3>{bot.short}</h3>
            <p>{bot.role}</p>
            <dl>
              <Info label="项目范围">{bot.project}</Info>
              <Info label="执行模式">
                <Tag tone="jade">只读演示</Tag>
              </Info>
              <Info label="关联任务">
                <a
                  href={href(
                    "tasks/" +
                      ({ pa: "t1", di: "t1", dr: "t2", qa: "t3" }[id] ?? "t1"),
                  )}
                >
                  查看任务详情 ↗
                </a>
              </Info>
            </dl>
          </aside>
        )}
      </div>
    </>
  );
}
