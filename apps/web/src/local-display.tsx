import { Bot as BotIcon } from "lucide-react";
import type { ReactNode } from "react";
import { bots } from "./data";
import { State, type ViewState } from "./ui";
import { HttpError, type LocalBot } from "./core-client";
import { lifeNames, profileAvatarSrc } from "./bot-profile";

export function Pending({
  error,
  retry,
  title,
  actions,
}: {
  error?: Error;
  retry?: () => void;
  title?: string;
  actions?: ReactNode;
}) {
  const status = error instanceof HttpError ? error.status : undefined;
  let kind: ViewState = "loading";
  let body: string | undefined;
  if (status === 401 || status === 403) kind = "denied";
  else if (status === 404) kind = "missing";
  else if (error instanceof TypeError) {
    kind = "offline";
    body = "连接暂时中断。恢复连接后可在当前页面重新加载。";
  } else if (error) {
    kind = "error";
    body = error.message;
  }
  return <State kind={kind} title={title} body={body} actions={actions}
    retry={kind === "error" || kind === "offline" ? retry : undefined} />;
}
const statusNames: Record<string, string> = {
  ...lifeNames,
  candidate: "候选",
  validated: "已验证",
  published: "已发布",
  deprecated: "已废弃",
  tested: "已测试",
  waiting_owner: "待决策",
  queued: "待调度",
  assigned: "已分派",
  running: "执行中",
  waiting_for_input: "等待输入",
  waiting_approval: "待审批",
  completed: "已完成",
  failed: "失败",
  blocked: "阻塞",
  cancelled: "已取消",
  unknown_outcome: "结果待核验",
  retrying: "重试中",
};
export const statusName = (s: string) => statusNames[s] ?? s;
export function botDisplay(b: LocalBot) {
  const style = bots.find((o) => o.slug === b.slug);
  return {
    id: b.id,
    slug: b.slug,
    name: b.display_name,
    short: b.display_name,
    icon: style?.icon ?? BotIcon,
    avatarSrc: profileAvatarSrc(b.id, b.avatar_asset_id),
    color: style?.color ?? "slate",
    role: b.description,
    state: statusName(b.lifecycle),
    work: "",
    project: "",
  };
}
export function time(value: string) {
  return value
    ? new Date(value).toLocaleString("zh-CN", {
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      })
    : "";
}
