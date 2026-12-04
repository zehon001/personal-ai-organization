import { useRef, useState, type FormEvent } from "react";
import {
  Boxes,
  Cable,
  ExternalLink,
  Github,
  Plus,
  RefreshCw,
  ShieldCheck,
  Trash2,
  X,
} from "lucide-react";
import { api, dshReady, useData, type DshSettings } from "./core-client";
import { Action, Heading, State, Tag } from "./ui";
import "./plugins.css";

const reference = "https://github.com/kadaliao/dsh-bots";
const tabs = ["已安装", "插件市场", "发现"] as const;
type Tab = (typeof tabs)[number];
type Bundle = {
  name: string;
  version: string;
  source_url: string;
  installed: boolean | null;
  enabled: boolean | null;
};
type Entry = {
  name: string;
  title: string;
  version: string;
  description: string;
};
type Source = {
  id: string;
  title: string;
  url: string;
  entries: Entry[];
  checked_at: string;
};
type Change = { application: "applied" | "restart-required" };
type BundleAction = "enable" | "disable" | "remove";

export default function Plugins() {
  const settings = useData<DshSettings>("plugins/dsh-agent");
  const sources = useData<Source[]>("plugins/sources");
  const bundles = useData<Bundle[]>("plugins/bundles");
  const [tab, setTab] = useState<Tab>("已安装");
  const [address, setAddress] = useState("");
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  const registered = new Set(bundles.data?.map((bundle) => bundle.name));
  function refresh() {
    settings.refresh();
    sources.refresh();
    bundles.refresh();
  }
  async function run(action: () => Promise<string>) {
    setBusy(true);
    setFeedback("");
    setError("");
    try {
      setFeedback(await action());
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function add(url = "") {
    setAddress(url);
    setError("");
    dialog.current?.showModal();
  }
  function submitSource(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      await api<Source>("plugins/sources", { url: address.trim() });
      setTab("发现");
      sources.refresh();
      dialog.current?.close();
      return "已读取并保存 GitHub 来源";
    });
  }
  function manage(bundle: Bundle, action: BundleAction) {
    const confirmation = action !== "disable";
    if (
      confirmation &&
      !window.confirm(
        action === "enable"
          ? "启用 " + bundle.name + " 后，它会在本机 DSH 中运行。确认启用？"
          : "确认从本机 DSH 卸载 " + bundle.name + "？",
      )
    )
      return;
    void run(async () => {
      const result = await api<Change>("plugins/bundles/manage", {
        name: bundle.name,
        action,
        confirm: confirmation,
      });
      bundles.refresh();
      if (result.application === "restart-required")
        return "DSH 已记录变更，重启本机服务后生效";
      return {
        enable: "已启用插件",
        disable: "已停用插件",
        remove: "已卸载插件",
      }[action];
    });
  }
  function install(source: Source, entry: Entry) {
    void run(async () => {
      const result = await api<Change>("plugins/bundles/install", {
        source_id: source.id,
        name: entry.name,
        version: entry.version,
      });
      bundles.refresh();
      return result.application === "restart-required"
        ? "DSH 已记录安装，重启本机服务后可查看"
        : "已安装插件，等待启用";
    });
  }
  const data = tab === "已安装" ? bundles : sources;
  return (
    <div className="plugins-page">
      <Heading
        title="插件"
        sub="配置 DSHAgent，管理本机 DSH 插件和 GitHub 来源。"
      >
        <div className="actions">
          <Action to="plugins/runtime-registry">运行目录</Action>
          <button
            className="button"
            type="button"
            disabled={busy}
            onClick={refresh}
          >
            <RefreshCw size={16} /> 刷新
          </button>
          <button
            className="button primary"
            type="button"
            disabled={busy}
            onClick={() => add()}
          >
            <Plus size={17} /> 添加 GitHub 来源
          </button>
        </div>
      </Heading>
      <div className="workbench-segment" role="group" aria-label="插件视图">
        {tabs.map((item) => (
          <button
            key={item}
            type="button"
            aria-pressed={tab === item}
            onClick={() => setTab(item)}
          >
            {item}
          </button>
        ))}
      </div>
      {feedback && (
        <p className="plugins-feedback" role="status">
          {feedback}
        </p>
      )}
      {error && !dialog.current?.open && (
        <p className="plugins-feedback" role="alert">
          {error}
        </p>
      )}
      {tab === "已安装" && (
        <section className="plugins-group" aria-label="内置插件">
          <h2>内置插件</h2>
          {!settings.data ? (
            <State
              kind={settings.error ? "error" : "loading"}
              body={settings.error?.message}
              retry={settings.refresh}
            />
          ) : (
            <DshCard
              settings={settings.data}
              busy={busy}
              save={(body) =>
                void run(async () => {
                  await api<DshSettings>(
                    "plugins/dsh-agent",
                    body,
                    undefined,
                    "PUT",
                  );
                  settings.refresh();
                  return "已保存 DSHAgent 配置";
                })
              }
            />
          )}
        </section>
      )}
      {data.error && (
        <State kind="error" body={data.error.message} retry={data.refresh} />
      )}
      {tab === "已安装" && !!bundles.data?.length && (
        <section className="plugins-group" aria-label="GitHub 插件">
          <h2>GitHub 插件</h2>
          {bundles.data.map((bundle) => (
            <article className="plugins-row" key={bundle.name}>
              <span className="plugin-mark">
                <Boxes size={22} />
              </span>
              <div className="grow">
                <div className="plugin-title">
                  <h3>{bundle.name}</h3>
                  <Tag>{bundle.version}</Tag>
                  <Tag tone={bundle.enabled ? "jade" : ""}>
                    {bundle.installed == null
                      ? "DSH 未连接"
                      : !bundle.installed
                        ? "待安装"
                        : bundle.enabled
                          ? "已启用"
                          : "已停用"}
                  </Tag>
                </div>
                <a
                  className="plugins-source-link"
                  href={bundle.source_url}
                  target="_blank"
                  rel="noreferrer"
                >
                  GitHub 来源 <ExternalLink size={13} />
                </a>
              </div>
              <div className="actions">
                <button
                  className="button"
                  type="button"
                  disabled={busy || !bundle.installed}
                  onClick={() =>
                    manage(bundle, bundle.enabled ? "disable" : "enable")
                  }
                >
                  {bundle.enabled ? "停用" : "启用"}
                </button>
                <button
                  className="icon-button"
                  type="button"
                  aria-label={"卸载 " + bundle.name}
                  disabled={busy || bundle.installed == null}
                  onClick={() => manage(bundle, "remove")}
                >
                  <Trash2 size={17} />
                </button>
              </div>
            </article>
          ))}
        </section>
      )}
      {tab === "插件市场" && (
        <section className="plugins-group" aria-label="插件市场">
          <h2>推荐来源</h2>
          <article className="plugins-row">
            <span className="plugin-mark">
              <Github size={23} />
            </span>
            <div className="grow">
              <div className="plugin-title">
                <h3>dsh-bots</h3>
              </div>
              <p>DSH 的 Bot 与会话面板，安装版本以 GitHub 清单为准。</p>
              <a
                className="plugins-source-link"
                href={reference}
                target="_blank"
                rel="noreferrer"
              >
                查看源码 <ExternalLink size={13} />
              </a>
            </div>
            <button
              className="button"
              type="button"
              disabled={busy}
              onClick={() => {
                if (sources.data?.some((source) => source.url === reference))
                  setTab("发现");
                else add(reference);
              }}
            >
              {sources.data?.some((source) => source.url === reference)
                ? "查看来源"
                : "添加来源"}
            </button>
          </article>
        </section>
      )}
      {tab === "发现" && sources.data && (
        <section className="plugins-group" aria-label="GitHub 来源">
          <h2>GitHub 来源</h2>
          {!sources.data.length && (
            <State
              kind="empty"
              title="暂无插件来源"
              body="添加公开的 GitHub 仓库或 DSH 插件索引 JSON。"
            />
          )}
          {sources.data.map((source) => (
            <article className="plugins-source" key={source.id}>
              <div className="plugins-row">
                <span className="plugin-mark">
                  <Github size={22} />
                </span>
                <div className="grow">
                  <h3>{source.title}</h3>
                  <a
                    className="plugins-source-link"
                    href={source.url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {source.url} <ExternalLink size={13} />
                  </a>
                  <small>
                    最近读取{" "}
                    {new Date(source.checked_at).toLocaleString("zh-CN")}
                  </small>
                </div>
                <div className="actions">
                  <button
                    className="button"
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      void run(async () => {
                        await api(
                          "plugins/sources/" + source.id + "/refresh",
                          {},
                        );
                        sources.refresh();
                        return "已刷新 GitHub 来源";
                      })
                    }
                  >
                    刷新来源
                  </button>
                  <button
                    className="icon-button"
                    type="button"
                    disabled={busy}
                    aria-label={"移除来源 " + source.title}
                    onClick={() =>
                      void run(async () => {
                        await api(
                          "plugins/sources/" + source.id,
                          {},
                          undefined,
                          "DELETE",
                        );
                        sources.refresh();
                        return "已移除插件来源";
                      })
                    }
                  >
                    <Trash2 size={17} />
                  </button>
                </div>
              </div>
              {source.entries.length === 0 && (
                <p className="plugins-entry">此索引没有受支持的插件版本。</p>
              )}
              {source.entries.map((entry) => (
                <div
                  className="plugins-entry"
                  key={entry.name + "@" + entry.version}
                >
                  <div className="grow">
                    <div className="plugin-title">
                      <h3>{entry.title}</h3>
                      <Tag>{entry.version}</Tag>
                    </div>
                    {entry.description && <p>{entry.description}</p>}
                  </div>
                  <button
                    className="button"
                    type="button"
                    disabled={
                      busy ||
                      !settings.data?.connected ||
                      registered.has(entry.name)
                    }
                    onClick={() => install(source, entry)}
                  >
                    {registered.has(entry.name)
                      ? "已加入管理"
                      : "安装到本机 DSH"}
                  </button>
                </div>
              ))}
            </article>
          ))}
        </section>
      )}
      <dialog
        ref={dialog}
        className="plugins-dialog"
        aria-label="添加 GitHub 来源"
        onClose={() => setError("")}
      >
        <div className="plugin-title">
          <h2 className="grow">添加 GitHub 来源</h2>
          <button
            type="button"
            className="icon-button"
            aria-label="关闭"
            disabled={busy}
            onClick={() => dialog.current?.close()}
          >
            <X size={18} />
          </button>
        </div>
        <form className="stack-form" onSubmit={submitSource}>
          <label>
            GitHub 来源地址
            <input
              type="url"
              value={address}
              onChange={(event) => setAddress(event.target.value)}
              placeholder="https://github.com/owner/repository"
              maxLength={400}
              required
            />
          </label>
          <p>支持公开仓库、仓库内的 DSH format 1 索引 JSON。</p>
          {error && <p role="alert">{error}</p>}
          <button
            type="submit"
            className="button primary"
            disabled={busy || !address.trim()}
          >
            {busy ? "正在读取…" : "读取并添加"}
          </button>
        </form>
      </dialog>
    </div>
  );
}

function DshCard({
  settings,
  busy,
  save,
}: {
  settings: DshSettings;
  busy: boolean;
  save: (value: Pick<DshSettings, "selection" | "enabled">) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [enabled, setEnabled] = useState(settings.enabled);
  return (
    <article className="plugins-card">
      <div className="plugins-row">
        <span className="plugin-mark dsh">
          <Cable size={24} />
        </span>
        <div className="grow">
          <div className="plugin-title">
            <h3>DSHAgent</h3>
            <Tag tone={dshReady(settings) ? "jade" : "amber"}>
              {!settings.enabled
                ? "已停用"
                : dshReady(settings)
                  ? "已连接"
                  : settings.connected
                    ? "待配置模型"
                    : "未连接"}
            </Tag>
          </div>
          <p>在 DSH 项目工作区创建会话。模型和权限可在 Bot Studio 设置。</p>
          {settings.effective_selection && (
            <small>当前默认模型 {settings.effective_selection.model}</small>
          )}
          {settings.message && <small>{settings.message}</small>}
        </div>
        <button
          className="button"
          type="button"
          aria-expanded={editing}
          onClick={() => setEditing(!editing)}
        >
          {editing ? "收起配置" : "配置"}
        </button>
      </div>
      {editing && (
        <form
          className="plugins-config stack-form"
          onSubmit={(event) => {
            event.preventDefault();
            save({ enabled, selection: null });
          }}
        >
          <label className="plugin-check">
            <input
              type="checkbox"
              checked={enabled}
              onChange={(event) => setEnabled(event.target.checked)}
            />{" "}
            启用 DSHAgent
          </label>
          <p className="plugins-scope">
            <ShieldCheck size={17} /> 工作区权限由 Bot Studio 管理
          </p>
          <button className="button primary" type="submit" disabled={busy}>
            保存配置
          </button>
        </form>
      )}
    </article>
  );
}
