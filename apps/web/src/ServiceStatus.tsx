import { useState } from "react";
import { useData } from "./core-client";
import { Info, Panel, State } from "./ui";

type Worker = "ready" | "stale" | "not_started";
type Health = {
  api: string;
  db: string;
  worker: Worker;
  worker_last_seen: string | null;
  chat_worker: Worker;
  chat_worker_last_seen: string | null;
};
const workerLabel = {
  ready: "就绪",
  stale: "心跳已延迟",
  not_started: "等待首次心跳",
};
const time = (value: string | null) =>
  value ? new Date(value).toLocaleTimeString("zh-CN") : "暂无";

export function useServiceStatus(enabled: boolean) {
  return useData<Health>(enabled ? "health" : "", 15000);
}

export function ServiceStatus({
  health,
}: {
  health: ReturnType<typeof useServiceStatus>;
}) {
  const instances = useData<
    { id: string; display_name: string; enabled: boolean }[]
  >("agent-runtime/instances");
  const [selected, setSelected] = useState("");
  const instance = instances.data?.find((item) => item.id === selected);
  const connection = useData<{ status: string; reason: string | null }>(
    instance ? `agent-runtime/instances/${instance.id}/health` : "",
  );
  return (
    <Panel className="module-stack">
      <h2>本地服务状态</h2>
      {health.error ? (
        <State
          kind="error"
          title="无法访问本地 API"
          body="检查本机服务后重新加载。"
          retry={health.refresh}
        />
      ) : health.data ? (
        <dl className="binding-metadata">
          <Info label="API">
            {health.data.api === "ready" ? "就绪" : "不可用"}
          </Info>
          <Info label="数据库">
            {health.data.db === "postgresql" ? "已连接" : "不可用"}
          </Info>
          <Info label="聊天 Worker">
            {workerLabel[health.data.chat_worker]} ·{" "}
            {time(health.data.chat_worker_last_seen)}
          </Info>
          <Info label="任务 Worker">
            {workerLabel[health.data.worker]} ·{" "}
            {time(health.data.worker_last_seen)}
          </Info>
        </dl>
      ) : (
        <State kind="loading" title="正在检查本地服务" />
      )}
      <label>
        检查 Agent 连接
        <select
          value={instance?.id ?? ""}
          onChange={(event) => setSelected(event.target.value)}
        >
          <option value="">选择已登记的连接</option>
          {instances.data?.map(({ id, display_name }) => (
            <option value={id} key={id}>
              {display_name}
            </option>
          ))}
        </select>
      </label>
      {instance && (
        <p role="status">
          {instance.enabled
            ? connection.error
              ? "无法核验连接"
              : connection.data?.status === "ready"
                ? "连接就绪"
                : connection.data
                  ? "连接不可用"
                  : "正在检测…"
            : "连接已停用"}
        </p>
      )}
    </Panel>
  );
}
