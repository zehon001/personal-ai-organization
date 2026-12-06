import {
  ArrowRight,
  CircleAlert,
  CircleCheck,
  Clock3,
  Info as InfoIcon,
  CloudOff,
  Inbox,
  LoaderCircle,
  LockKeyhole,
  type LucideIcon,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { href, type Bot } from "./data";

export function Avatar({ bot, size = "" }: { bot: Bot; size?: string }) {
  const Icon = bot.icon;
  const [failedSrc, setFailedSrc] = useState<string>();
  return (
    <span className={"avatar " + bot.color + " " + size} aria-hidden="true">
      {bot.avatarSrc && bot.avatarSrc !== failedSrc ? (
        <img
          src={bot.avatarSrc}
          alt=""
          onError={() => setFailedSrc(bot.avatarSrc)}
        />
      ) : (
        <Icon size={19} />
      )}
    </span>
  );
}
export function Tag({
  children,
  tone = "",
}: {
  children: ReactNode;
  tone?: string;
}) {
  return <span className={"tag " + tone}>{children}</span>;
}
export function Action({
  to,
  children,
  primary = false,
  icon: Icon,
}: {
  to: string;
  children: ReactNode;
  primary?: boolean;
  icon?: LucideIcon;
}) {
  return (
    <a className={"button " + (primary ? "primary" : "")} href={href(to)}>
      {Icon && <Icon size={16} />} {children}
    </a>
  );
}
export function More({
  to,
  children = "查看全部",
}: {
  to: string;
  children?: ReactNode;
}) {
  return (
    <a className="more" href={href(to)}>
      {children}
      <ArrowRight size={14} />
    </a>
  );
}
export function Heading({
  title,
  sub,
  children,
}: {
  title: string;
  sub?: string;
  children?: ReactNode;
}) {
  return (
    <div className="page-title">
      <div>
        <h1>{title}</h1>
        {sub && <p>{sub}</p>}
      </div>
      {children}
    </div>
  );
}
export function Section({
  title,
  children,
  to,
}: {
  title: string;
  children?: ReactNode;
  to?: string;
}) {
  return (
    <div className="section-head">
      <h2>{title}</h2>
      {to ? <More to={to} /> : children}
    </div>
  );
}
export function Info({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <div className="info">
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}
export function Panel({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return <section className={"panel " + className}>{children}</section>;
}
export const states = {
  empty: ["暂无记录", "此范围内还没有可展示的内容。", Inbox],
  loading: ["加载中", "正在读取工作区内容。", LoaderCircle],
  error: ["读取失败", "重新加载以再次读取当前工作区。", CircleAlert],
  denied: ["无权访问", "当前身份没有此范围的读取权限。", LockKeyhole],
  offline: ["服务未接入", "当前工作区尚未连接此项服务。", CloudOff],
  missing: ["记录不可用", "请返回列表选择可访问的记录。", Inbox],
} as const;
export type ViewState = keyof typeof states;
export function State({
  kind,
  title,
  body,
  retry,
  actions,
}: {
  kind: ViewState;
  title?: string;
  body?: string;
  retry?: () => void;
  actions?: ReactNode;
}) {
  const [t, d, Icon] = states[kind];
  return (
    <div
      className={"state " + kind}
      role={kind === "error" ? "alert" : "status"}
    >
      <Icon size={24} aria-hidden="true" />
      <h3>{title ?? t}</h3>
      <p>{body ?? d}</p>
      {kind === "loading" && <div className="state-skeleton" aria-hidden="true"><span /><span /></div>}
      {(retry || actions) && <div className="state-actions">
        {retry && <button type="button" className="button" onClick={retry}>重新加载</button>}
        {actions}
      </div>}
    </div>
  );
}

const feedbackIcons = {
  info: InfoIcon,
  pending: Clock3,
  success: CircleCheck,
  warning: CircleAlert,
  error: CircleAlert,
};

export function Feedback({ kind = "info", children, toast = false, dismiss }: {
  kind?: keyof typeof feedbackIcons;
  children: ReactNode;
  toast?: boolean;
  dismiss?: () => void;
}) {
  const Icon = feedbackIcons[kind];
  return (
    <div className={`feedback feedback-${kind}${toast ? " toast" : ""}`} role={kind === "error" ? "alert" : "status"}>
      <Icon size={15} aria-hidden="true" />
      <div className="grow">{children}</div>
      {dismiss && <button className="icon-button" type="button" aria-label="关闭提示" onClick={dismiss}>×</button>}
    </div>
  );
}
