import {
  ArrowUpRight,
  BookOpenCheck,
  ClipboardCheck,
  FileText,
  ListTodo,
  MessageCirclePlus,
  Network,
  UsersRound,
} from "lucide-react";
import { bots, cards, href, tasks } from "./data";
import { Action, Avatar, Heading, More, Panel, Section, Tag } from "./ui";

function CollaborationMap() {
  return (
    <div className="collab">
      <div className="collab-head">
        <div>
          <div className="panel-kicker">
            <span className="signal" />
            组织脉搏
          </div>
          <h2>成员协作视图</h2>
        </div>
        <a
          className="map-link"
          aria-label="打开组织成员"
          href={href("organization/runtime")}
        >
          <ArrowUpRight size={18} />
        </a>
      </div>
      <div className="network">
        <svg
          className="connections"
          viewBox="0 0 600 200"
          preserveAspectRatio="none"
          aria-hidden="true"
        >
          <g fill="none" stroke="currentColor" strokeWidth="1.5">
            <path d="M116 100 H234 Q246 100 256 86 L279 53 Q290 38 304 38 H383" />
            <path d="M116 100H383" />
            <path d="M116 100 H234 Q246 100 256 114 L279 147 Q290 162 304 162 H383" />
          </g>
          <g fill="var(--jade)">
            <circle cx="250" cy="93" r="3" />
            <circle cx="289" cy="100" r="3" />
            <circle cx="276" cy="141" r="3" />
          </g>
        </svg>
        {bots.map((b, i) => (
          <a
            key={b.id}
            href={href("organization/" + b.id)}
            className={"node node-" + i}
          >
            <span className={"node-mark " + b.color}>
              <b.icon size={i === 0 ? 27 : 18} />
            </span>
            <span>
              <strong>
                {i === 0 ? "Personal Assistant" : b.short + " Bot"}
              </strong>
              <small>
                <i className={"dot " + b.color} />
                {b.state}
              </small>
            </span>
          </a>
        ))}
      </div>
      <div className="map-foot">
        <span>
          <Network size={14} />
          任务路由关系
        </span>
        <span>4 位成员</span>
      </div>
    </div>
  );
}
export default function Overview() {
  const metrics = [
    {
      name: "组织成员",
      value: bots.length,
      hint: "1 位总助手 · 3 位专业成员",
      to: "organization",
      icon: UsersRound,
      color: "jade",
    },
    {
      name: "执行中任务",
      value: tasks.filter((t) => t.status === "执行中").length,
      hint: "分布在 1 个项目",
      to: "tasks?status=执行中",
      icon: ListTodo,
      color: "blue",
    },
    {
      name: "待我决策",
      value: 1,
      hint: "1 项修复建议待评估",
      to: "approvals/p1",
      icon: ClipboardCheck,
      color: "amber",
    },
    {
      name: "经验候选",
      value: cards.length,
      hint: "1 张卡片正在验证",
      to: "knowledge",
      icon: BookOpenCheck,
      color: "violet",
    },
  ];
  return (
    <>
      <Heading title="组织总览" sub="查看成员协作、任务阻塞与最近交付。">
        <Action to="chat/pa" primary icon={MessageCirclePlus}>
          与总助手聊天
        </Action>
      </Heading>
      <div className="metrics">
        {metrics.map((m) => (
          <a className="metric" key={m.name} href={href(m.to)}>
            <div className="metric-top">
              <span>{m.name}</span>
              <m.icon size={17} className={"ink-" + m.color} />
            </div>
            <strong>{m.value}</strong>
            <small>{m.hint}</small>
          </a>
        ))}
      </div>
      <div className="overview-mid">
        <CollaborationMap />
        <Panel className="attention">
          <Section title="需要你处理" />
          <a href={href("approvals/p1")}>
            <div>
              <Tag tone="amber">待决策</Tag>
              <ArrowUpRight size={16} />
            </div>
            <h3>评估 Dolphin 修复建议</h3>
            <p>调查已交付，等待决定是否修复及安排窗口。</p>
          </a>
          <a href={href("tasks/t3")}>
            <div>
              <Tag tone="violet">等待输入</Tag>
              <ArrowUpRight size={16} />
            </div>
            <h3>补充 SDK 版本</h3>
            <p>客服需要项目版本才能继续查询记录。</p>
          </a>
        </Panel>
      </div>
      <div className="overview-bottom">
        <Panel>
          <Section title="正在进行" to="tasks?status=执行中" />
          {tasks.slice(0, 2).map((t) => (
            <a className="list-row" key={t.id} href={href("tasks/" + t.id)}>
              <Avatar bot={bots.find((b) => b.id === t.bot)!} />
              <div className="grow">
                <strong>{t.title}</strong>
                <small>
                  {bots.find((b) => b.id === t.bot)!.name} · {t.project}
                </small>
              </div>
              <Tag tone="blue">执行中</Tag>
            </a>
          ))}
        </Panel>
        <Panel>
          <Section title="最近交付" />
          <a className="list-row" href={href("tasks/t4")}>
            <span className="avatar jade">
              <FileText size={20} />
            </span>
            <div className="grow">
              <strong>组件错误分布日报</strong>
              <small>错误报表 Bot · 09:05</small>
            </div>
            <ArrowUpRight size={16} />
          </a>
          <div className="mini-footer">
            <More to="activity">查看组织动态</More>
          </div>
        </Panel>
      </div>
    </>
  );
}
