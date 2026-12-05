import { useState } from "react";
import { Extensions } from "./CapabilityUIRegistry";
import { useData, type CapabilityManifest, type LocalBot } from "./core-client";
import { href } from "./data";
import { Action, Heading, Panel, State, Tag } from "./ui";

const tabs = {
  capabilities: "组织能力",
  tools: "工具",
  plugins: "Agent 插件",
  integrations: "可选集成",
} as const;

export default function CapabilityCenter({
  query,
}: {
  query: URLSearchParams;
}) {
  const tab = query.get("tab");
  const kind =
    tab && Object.hasOwn(tabs, tab)
      ? (tab as keyof typeof tabs)
      : "capabilities";
  const catalog = useData<CapabilityManifest[]>(
    kind === "capabilities" || kind === "tools" ? "capabilities" : "",
  );
  const directory = useData<LocalBot[]>(
    kind === "capabilities" || kind === "tools" ? "bots" : "",
  );
  const [botId, setBot] = useState("");
  const bot = directory.data?.find(
    (row) => row.id === botId && row.lifecycle === "active",
  );
  const entries =
    kind === "tools"
      ? catalog.data?.filter((spec) => !!spec.tool_id)
      : catalog.data;
  return (
    <div className="module-stack">
      <Heading title="能力中心" />
      <nav className="module-tabs" aria-label="能力中心分区">
        {Object.entries(tabs).map(([key, label]) => (
          <a
            className={"button " + (key === kind ? "primary" : "")}
            key={key}
            href={href("capabilities?tab=" + key)}
            aria-current={key === kind ? "page" : undefined}
          >
            {label}
          </a>
        ))}
      </nav>
      {kind === "integrations" ? (
        <Extensions onChange={catalog.refresh} />
      ) : kind === "plugins" ? (
        <Panel>
          <h2>DSH Desktop 会话桥接</h2>
          <p>
            在 DSH Desktop 管理插件的安装、更新与启用，在 PAO
            的运行连接中核验已登记的 Profile。
          </p>
          <div className="actions">
            <Action to="runtime">打开运行连接</Action>
            <a
              className="button"
              href="https://raw.githubusercontent.com/zehon001/dsh-plugins/main/marketplace.json"
              target="_blank"
              rel="noreferrer"
            >
              DSH 正式市场索引
            </a>
          </div>
        </Panel>
      ) : (
        <>
          <Panel>
            <p>
              {kind === "tools"
                ? "工具让 Agent 在获准的能力绑定范围内调用具体动作。授予或撤销工具在对应 Bot 中操作。"
                : "组织能力定义可调用的动作和版本。可在 Bot 中按项目授予，再按用途执行。"}{" "}
              <Action to="skills">管理 Skills</Action>
            </p>
            <div className="module-filters">
              <label>
                选择 Bot
                <select
                  value={bot?.id ?? ""}
                  onChange={(event) => setBot(event.target.value)}
                >
                  <option value="">请选择成员</option>
                  {directory.data
                    ?.filter(({ lifecycle }) => lifecycle === "active")
                    .map(({ id, display_name }) => (
                      <option key={id} value={id}>
                        {display_name}
                      </option>
                    ))}
                </select>
              </label>
              {bot && (
                <Action
                  to={`bots/${bot.id}/studio?section=capabilities&return=capabilities`}
                >
                  打开成员授权
                </Action>
              )}
              {directory.data?.every(
                ({ lifecycle }) => lifecycle !== "active",
              ) && (
                <Action to="bots/new/studio?return=capabilities">
                  新建 Bot
                </Action>
              )}
            </div>
          </Panel>
          <Panel>
            <h2>{tabs[kind]}</h2>
            {catalog.error ? (
              <State
                kind="error"
                body={catalog.error.message}
                retry={catalog.refresh}
              />
            ) : !entries ? (
              <State kind="loading" />
            ) : entries.length === 0 ? (
              <State kind="empty" title="当前目录没有可用条目" />
            ) : (
              entries.map((spec) => (
                <div className="list-row" key={spec.id}>
                  <div className="grow">
                    <strong>
                      {spec.title}
                      {kind === "tools" && "工具"}
                    </strong>
                    <small>
                      {spec.requires_project ? "项目范围" : "组织范围"} · v
                      {spec.version}
                    </small>
                  </div>
                  <Tag>{spec.risk}</Tag>
                </div>
              ))
            )}
          </Panel>
        </>
      )}
    </div>
  );
}
