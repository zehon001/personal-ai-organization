import { Bot as BotIcon } from "lucide-react";
import { bots } from "./data";
import { State } from "./ui";
import { HttpError, type LocalBot } from "./core-client";
import { lifeNames, profileAvatarSrc } from "./bot-profile";

export function Pending({
  error,
  retry,
}: {
  error?: Error;
  retry?: () => void;
}) {
  return (
    <State
      kind={
        error instanceof HttpError && [401, 403].includes(error.status)
          ? "denied"
          : error
            ? "error"
            : "loading"
      }
      body={error ? "本地服务暂时无法返回此内容。" + error.message : undefined}
      retry={error ? retry : undefined}
    />
  );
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
