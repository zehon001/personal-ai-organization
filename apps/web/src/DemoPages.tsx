import {
  ArrowLeft,
  ArrowRight,
  ChevronRight,
  Clock3,
  FileCheck2,
  GitPullRequest,
  LockKeyhole,
  Network,
  ShieldCheck,
} from "lucide-react";
import { useState } from "react";
import { bots, botFor, events, href, nav, tasks } from "./data";
import {
  Action,
  Avatar,
  Heading,
  Info,
  Panel,
  Section,
  State,
  Tag,
} from "./ui";

export function DemoTasks({
  detail,
  query,
}: {
  detail: string;
  query: URLSearchParams;
}) {
  const task = tasks.find((t) => t.id === detail);
  const [bot, setBot] = useState("全部成员"),
    [project, setProject] = useState("全部项目"),
    [risk, setRisk] = useState("全部风险"),
    [view, setView] = useState("任务看板");
  const status = query.get("status") ?? "全部状态";
  if (task)
    return (
      <>
        <a className="back" href={href("tasks")}>
          <ArrowLeft size={15} />
          需求与任务
        </a>
        <Heading title={task.title} sub={"DEMO · " + task.project}>
          <Tag tone="blue">{task.status}</Tag>
        </Heading>
        <div className="article-grid">
          <Panel className="article">
            <Section title="任务目标" />
            <p>{task.goal}</p>
            <h2>验收条件</h2>
            <p>{task.acceptance}</p>
            <h2>事件时间线</h2>
            <div className="timeline">
              {task.timeline.map(([time, label]) => (
                <div key={time}>
                  <small>{time}</small>
                  <strong>{label}</strong>
                </div>
              ))}
            </div>
            <details>
              <summary>
                <FileCheck2 size={16} />
                产物与证据
              </summary>
              <p>
                {task.id === "t4"
                  ? "DEMO 交接摘要包含已完成事项、负责人和文档版本。"
                  : "待任务完成后关联正式产物。当前证据来自演示快照。"}
              </p>
            </details>
          </Panel>
          <Panel className="metadata">
            <Section title="任务详情" />
            <Avatar bot={botFor(task.bot)} />
            <h3>{botFor(task.bot).name}</h3>
            <dl>
              <Info label="风险级别">{task.risk} · 只读</Info>
              <Info label="所属项目">{task.project}</Info>
              <Info label="依赖 / 审批">无前置依赖 · 无写入审批</Info>
            </dl>
            <Action to={"chat/" + task.bot}>查看会话</Action>
          </Panel>
        </div>
      </>
    );
  const filtered = tasks.filter(
    (t) =>
      (bot === "全部成员" || t.bot === bot) &&
      (project === "全部项目" || t.project === project) &&
      (risk === "全部风险" || t.risk === risk) &&
      (status === "全部状态" || t.status === status),
  );
  return (
    <>
      <Heading
        title="需求与任务"
        sub="按负责人、项目和状态定位任务，沿事件查看实际进度。"
      />
      <div className="tabs">
        {["任务看板", "需求列表", "时间线"].map((s) => (
          <button
            key={s}
            onClick={() => setView(s)}
            className={s === view ? "active" : ""}
          >
            {s}
          </button>
        ))}
      </div>
      <div className="filters">
        <label>
          状态
          <select
            value={status}
            onChange={(e) => {
              location.hash =
                "/tasks?status=" + encodeURIComponent(e.target.value);
            }}
          >
            {["全部状态", "待分派", "执行中", "等待输入", "已完成"].map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </label>
        <label>
          负责人
          <select value={bot} onChange={(e) => setBot(e.target.value)}>
            <option>全部成员</option>
            {bots.map((b) => (
              <option key={b.id} value={b.id}>
                {b.short}
              </option>
            ))}
          </select>
        </label>
        <label>
          项目
          <select value={project} onChange={(e) => setProject(e.target.value)}>
            {["全部项目", "文档交接", "项目手册"].map((p) => (
              <option key={p}>{p}</option>
            ))}
          </select>
        </label>
        <label>
          风险
          <select value={risk} onChange={(e) => setRisk(e.target.value)}>
            {["全部风险", "R0", "R1", "R2", "R3"].map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </label>
      </div>
      {filtered.length === 0 ? (
        <Panel>
          <State kind="empty" />
        </Panel>
      ) : view === "任务看板" ? (
        <div className="board">
          {["待分派", "执行中", "等待输入", "已完成"]
            .filter((s) => status === "全部状态" || status === s)
            .map((s) => (
              <section key={s}>
                <h3>
                  <i
                    className={
                      "dot " +
                      (s === "等待输入"
                        ? "amber"
                        : s === "执行中"
                          ? "blue"
                          : "jade")
                    }
                  />
                  {s}
                  <span>{filtered.filter((t) => t.status === s).length}</span>
                </h3>
                {filtered
                  .filter((t) => t.status === s)
                  .map((t) => (
                    <a
                      key={t.id}
                      href={href("tasks/" + t.id)}
                      className="task-card"
                    >
                      <Tag>{t.project}</Tag>
                      <h3>{t.title}</h3>
                      <small>
                        {botFor(t.bot).short} · {t.risk}
                      </small>
                    </a>
                  ))}
              </section>
            ))}
        </div>
      ) : (
        <Panel>
          <Section title={view} />
          {filtered.map((t) => (
            <a key={t.id} className="list-row" href={href("tasks/" + t.id)}>
              <Clock3 size={18} />
              <div className="grow">
                <strong>
                  {view === "时间线" ? t.timeline.at(-1)?.[1] : t.goal}
                </strong>
                <small>
                  {t.title} · {t.status}
                </small>
              </div>
              <ChevronRight size={15} />
            </a>
          ))}
        </Panel>
      )}
    </>
  );
}
export function DemoOrg({ detail }: { detail: string }) {
  const bot = bots.find((b) => b.id === detail);
  const [tab, setTab] = useState("Profile");
  if (bot)
    return (
      <>
        <a className="back" href={href("organization")}>
          <ArrowLeft size={15} />
          组织成员
        </a>
        <Heading title={bot.name} sub={bot.role}>
          <Action to={"chat/" + bot.id}>打开会话</Action>
        </Heading>
        <div className="tabs">
          {[
            "Profile",
            "会话",
            "任务",
            "记忆",
            "Skills",
            "成长",
            "权限",
            "历史",
          ].map((t) => (
            <button
              key={t}
              onClick={() => setTab(t)}
              className={t === tab ? "active" : ""}
            >
              {t}
            </button>
          ))}
        </div>
        <Panel className="article">
          <Avatar bot={bot} size="large" />
          <h2>{tab}</h2>
          {tab === "Profile" ? (
            <dl>
              <Info label="职责">{bot.role}</Info>
              <Info label="项目范围">{bot.project}</Info>
              <Info label="行为要求">
                信息不足时先澄清，输出结论时保留来源。
              </Info>
              <Info label="升级条件">
                涉及项目写入或组织授权时交由 Owner 决策。
              </Info>
            </dl>
          ) : tab === "会话" ? (
            <Action to={"chat/" + bot.id}>进入成员会话</Action>
          ) : tab === "任务" ? (
            tasks.filter((t) => t.bot === bot.id).length ? (
              tasks
                .filter((t) => t.bot === bot.id)
                .map((t) => (
                  <a
                    className="list-row"
                    key={t.id}
                    href={href("tasks/" + t.id)}
                  >
                    {t.title}
                    <ArrowRight size={16} />
                  </a>
                ))
            ) : (
              <State kind="empty" />
            )
          ) : tab === "权限" ? (
            <p>演示只读 · {bot.project} · 私有记忆仅限本成员。</p>
          ) : (
            <State kind="empty" title={"暂无" + tab + "记录"} />
          )}
        </Panel>
      </>
    );
  return (
    <>
      <Heading title="组织成员" sub="查看成员的职责、所属项目与运行状态。" />
      <div className="tabs">
        <a
          href={href("organization")}
          className={detail !== "runtime" ? "active" : ""}
        >
          组织结构
        </a>
        <a
          href={href("organization/runtime")}
          className={detail === "runtime" ? "active" : ""}
        >
          运行视图
        </a>
      </div>
      <div className="org-grid">
        {bots.map((b) => (
          <a
            key={b.id}
            className="panel org-card"
            href={href("organization/" + b.id)}
          >
            <div>
              <Avatar bot={b} size="large" />
              <Tag tone={detail === "runtime" ? "blue" : ""}>
                {detail === "runtime" ? b.state : b.project}
              </Tag>
            </div>
            <h2>{b.name}</h2>
            <p>{detail === "runtime" ? b.work : b.role}</p>
            <footer>
              查看成员资料
              <ArrowRight size={15} />
            </footer>
          </a>
        ))}
      </div>
    </>
  );
}
export function DemoOther({ page }: { page: string }) {
  const label = nav.find((n) => n.id === page)?.label ?? page;
  const [member, setMember] = useState(bots[0].id);
  if (page === "approvals")
    return (
      <>
        <Heading title="审批中心" sub="审查动作、证据和影响范围后作出决策。" />
        <Panel className="article">
          <div className="article-meta">
            <GitPullRequest size={18} />
            任务申请 <Tag tone="amber">待决策</Tag>
          </div>
          <h2>审批项目文档摘录</h2>
          <p>
            请核对授权项目和固定的文档版本，再确认执行窗口。
          </p>
          <dl>
            <Info label="申请者 / 资源">
              Personal Assistant · 文档交接
            </Info>
            <Info label="请求动作">从固定版本生成文档摘录</Info>
            <Info label="风险与影响">R0 · 读取已授权文档</Info>
            <Info label="证据">DEMO-EV-02 · 交付申请与版本清单</Info>
            <Info label="有效期">
              示例申请窗口 24 小时
            </Info>
          </dl>
          <div className="notice">
            演示审批仅供查看。切换至本地服务可处理真实的本地申请。
          </div>
        </Panel>
      </>
    );
  if (page === "activity")
    return (
      <>
        <Heading title={label} sub="按时间查看任务、证据和交付事件。" />
        <Panel>
          <Section title="工作区事件" />
          {events.map((e) => (
            <a key={e.time} className="list-row" href={href(e.href)}>
              <small className="mono">{e.time}</small>
              <Avatar bot={botFor(e.bot)} />
              <div className="grow">
                <strong>{e.title}</strong>
                <small>{botFor(e.bot).name}</small>
              </div>
              <Tag>{e.type}</Tag>
            </a>
          ))}
        </Panel>
      </>
    );
  if (page === "memory")
    return (
      <>
        <Heading title={label} sub="按成员查看独立记忆与来源。" />
        <div className="filters">
          <label>
            成员
            <select value={member} onChange={(e) => setMember(e.target.value)}>
              {bots.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
          </label>
        </div>
        <Panel>
          <div className="article-meta">
            <LockKeyhole size={17} />
            {botFor(member).short} · 私有范围
          </div>
          <State
            kind="empty"
            title="暂无已确认记忆"
            body="有来源的候选完成确认后，会出现在该成员的记忆列表中。"
          />
        </Panel>
      </>
    );
  if (page === "growth")
    return (
      <>
        <Heading
          title={label}
          sub="通过样本、证据覆盖与任务评估观察长期变化。"
        />
        <Panel>
          <Section title="领域评估" />
          <State
            kind="empty"
            title="评估样本不足"
            body="当前样本数为 0，积累独立评估记录后展示趋势。"
          />
        </Panel>
      </>
    );
  return (
    <>
      <Heading title={label} sub="查看触发方式、权限、运行预算与历史记录。" />
      <Panel>
        <div className="article-meta">
          <Network size={17} />
          自动化运行
        </div>
        <State
          kind="offline"
          title="演示工作区未接入调度器"
          body="切换至本地服务可查询已配置的自动化。"
        />
      </Panel>
    </>
  );
}
export function ModeSettings({
  mode,
  setMode,
}: {
  mode: string;
  setMode: (mode: "demo" | "local") => void;
}) {
  return (
    <>
      <Heading title="设置" sub="选择工作区的数据来源和运行方式。" />
      <Panel className="settings">
        <Section title="数据来源" />
        <div className="mode-options">
          {(
            [
              {
                id: "demo",
                name: "演示工作区",
                description: "打开示例组织和浏览器内的交互预览，适合了解产品。",
                icon: Network,
              },
              {
                id: "local",
                name: "本地服务",
                description: "连接本机 API，读取持久化的成员、消息和任务。",
                icon: ShieldCheck,
              },
            ] as const
          ).map((m) => (
            <button
              key={m.id}
              aria-pressed={m.id === mode}
              className={"mode-option " + (m.id === mode ? "selected" : "")}
              onClick={() => setMode(m.id)}
            >
              <m.icon size={22} />
              <span>
                <strong>{m.name}</strong>
                <small>{m.description}</small>
              </span>
              <span className="radio" />
            </button>
          ))}
        </div>
        <details>
          <summary>数据连接详情</summary>
          <dl>
            <Info label="本地服务">与当前控制台同源</Info>
            <Info label="执行范围">当前本地工作区</Info>
          </dl>
        </details>
      </Panel>
    </>
  );
}
