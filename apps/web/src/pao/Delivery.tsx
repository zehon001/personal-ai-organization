import { effortLabel } from "./effort";
import { SelectField } from "./SelectField";
import { useState } from "react";
import {
  ArrowRight,
  CheckCheck,
  FileText,
  ListChecks,
  ShieldAlert,
} from "lucide-react";
import { type Preview, type RecordDetail } from "./api";
import { Modal, Notice } from "./studio/ui";

export const grants: Record<string, string> = {
  read: "只读",
  workspace: "工作区写入",
  full: "完全访问",
};
export const agents: Record<string, string> = {
  desktop: "DSH Desktop",
  codex: "Codex",
  acp: "DSH CLI · ACP",
};
export const statuses: Record<string, string> = {
  queued: "正在准备",
  running: "正在处理",
  stopped: "已停止",
  unknown: "待核验",
  verifying: "正在核验",
  checking: "正在核验",
  undelivered: "未送达",
  failed: "已送达但失败",
  done: "已完成",
};
const evidence: Record<string, string> = {
  ...statuses,
  attachment: "附件",
  instructions: "角色指令",
  context: "上下文",
  tool: "工具",
  session: "原生会话已建立",
  written: "已发起写入",
  accepted: "宿主已接收",
  stopping: "正在停止",
  usage: "用量更新",
};
export function Delivery({
  item,
  error,
  busy,
  close,
  confirm,
  update,
  attempt,
}: {
  item: Preview | RecordDetail;
  error: string;
  busy: boolean;
  close: () => void;
  confirm: (authorized: boolean) => void;
  update: (excluded: string[], rebuild: boolean) => void;
  attempt: (id: string) => void;
}) {
  const [view, setView] = useState<"sources" | "raw">("sources");
  const [auth, setAuth] = useState(false);
  const saved = "attempt" in item ? item : null;
  const { selection: s } = item;
  const elevated = s.permission !== "read";
  return (
    <Modal
      title={
        saved
          ? "发送详情"
          : auth
            ? "确认本轮权限"
            : item.switching
              ? "核对上下文交接"
              : "发送预览"
      }
      icon={auth ? ShieldAlert : ListChecks}
      onClose={close}
      busy={busy}
      className="delivery"
      actions={
        <>
          <button
            disabled={busy}
            onClick={() => (auth ? setAuth(false) : close())}
          >
            {auth ? "返回" : saved ? "关闭" : "取消"}
          </button>
          {!saved && (
            <button
              disabled={busy}
              className={auth ? "st-danger-fill" : "st-primary"}
              onClick={() =>
                elevated && !auth ? setAuth(true) : confirm(auth)
              }
            >
              {auth ? "授权本轮并发送" : elevated ? "核对权限" : "确认发送"}
              <ArrowRight size={15} />
            </button>
          )}
        </>
      }
    >
      <div className="st-body st-stack">
        <div className="facts">
          <b>
            {item.switching && item.previous
              ? agents[item.previous.agent] + " → "
              : ""}
            {agents[s.agent]} · {s.model} {effortLabel(s.effort)}
          </b>
          <small>
            {s.identity} · {grants[s.permission]} · v{item.version} ·{" "}
            {item.resume ? "续用原生会话" : "独立原生会话"}
          </small>
          <small>Bot 工作区 · {item.workspace}</small>
          {item.instructions && item.instructions.cwd !== item.workspace && (
            <small>DSH 工作目录 · {item.instructions.cwd}</small>
          )}
        </div>
        <Notice>{error}</Notice>
        {auth ? (
          <Notice>
            {s.permission === "full"
              ? "允许本轮读写工作区以外的目录、运行命令及访问网络。这可能影响本机其他资料。"
              : "允许本轮修改上方工作区内的文件并使用宿主提供的写入工具。"}{" "}
            已经发生的变更不会因停止而自动撤销。
          </Notice>
        ) : (
          <>
            {saved && (
              <section className="receipt">
                {saved.attempts.length > 1 && (
                  <SelectField
                    label="发送尝试"
                    hideLabel
                    disabled={busy}
                    value={saved.attempts[saved.attempt - 1]}
                    onChange={attempt}
                    options={saved.attempts.map((id, i) => ({
                      value: id,
                      label: "第 " + (i + 1) + " 次尝试",
                    }))}
                  />
                )}
                <b>
                  <CheckCheck size={16} /> {statuses[saved.state]} ·{" "}
                  {saved.accepted
                    ? "宿主已接收"
                    : saved.written
                      ? "已尝试写出，未证实接收"
                      : "无正文写出记录"}
                </b>
                <details>
                  <summary>原生回执与交付渠道</summary>
                  <small>
                    会话 {saved.native || "未知"} · 轮次 {saved.turn || "未知"}
                  </small>
                  {saved.events.map((e, i) => (
                    <div key={i}>
                      {evidence[e.kind] ?? e.kind} {e.text}
                    </div>
                  ))}
                </details>
              </section>
            )}
            {!saved && item.resume && (
              <button className="btn" onClick={() => update([], true)}>
                改用独立原生会话并预览历史
              </button>
            )}
            {item.resume && (
              <small>
                续用此前的原生会话。历史未重复发送，宿主实际保留范围未知。
              </small>
            )}
            {item.history.length > 0 && !saved && (
              <details>
                <summary>选择交接历史 · 已省略 {item.omitted} 条</summary>
                {item.history.map((m) => (
                  <label key={m.id} className="excerpt">
                    <input
                      type="checkbox"
                      disabled={busy}
                      checked={!item.excluded.includes(m.id)}
                      onChange={(e) =>
                        update(
                          e.target.checked
                            ? item.excluded.filter((id) => id !== m.id)
                            : [...item.excluded, m.id],
                          true,
                        )
                      }
                    />
                    <span>
                      {m.label}
                      <small>{m.text}</small>
                    </span>
                  </label>
                ))}
              </details>
            )}
            <div className="segments">
              <button
                aria-pressed={view === "sources"}
                onClick={() => setView("sources")}
              >
                按来源
              </button>
              <button
                aria-pressed={view === "raw"}
                onClick={() => setView("raw")}
              >
                {saved?.written ? "提交原文" : "待提交原文"}
              </button>
            </div>
            {item.instructions && (
              <details>
                <summary>角色指令 · {item.instructions.channel}</summary>
                {saved?.events.some((e) => e.kind === "context") && (
                  <small>DSH 已注入上下文</small>
                )}
                {item.instructions.channel === "AGENTS.md" && (
                  <small>{item.instructions.cwd}/AGENTS.md</small>
                )}
                <pre>{item.instructions.text}</pre>
              </details>
            )}
            {view === "raw" ? (
              <div className="st-stack st-compact">
                <b>消息正文</b>
                <pre>{item.prompt || "仅附件"}</pre>
              </div>
            ) : (
              item.sources.map((src, i) => (
                <details key={i} open={src.label === "当前问题"}>
                  <summary>{src.label}</summary>
                  <pre>{src.text}</pre>
                </details>
              ))
            )}
            {item.files.map((f) => (
              <small key={f.id}>
                <FileText size={14} /> {f.name} · {f.mime} · {f.size} B ·{" "}
                {f.sha256}
              </small>
            ))}
            {view === "sources" && item.skills.length > 0 && (
              <details>
                <summary>工作区技能副本</summary>
                {item.skills.map((x) => (
                  <div key={x.name}>
                    {x.name} · {x.status}
                  </div>
                ))}
              </details>
            )}
            <small>
              仅展示 PAO 提供的内容和可核验的宿主回执。模型内部请求不可见。
            </small>
          </>
        )}
      </div>
    </Modal>
  );
}
