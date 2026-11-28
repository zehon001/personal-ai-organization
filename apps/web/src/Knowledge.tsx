import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  CheckCheck,
  ChevronDown,
  Files,
  GitBranch,
  Layers3,
  MessagesSquare,
} from "lucide-react";
import { useState } from "react";
import { botFor, cards, href } from "./data";
import { Avatar, Heading, Info, Panel, Section, State, Tag } from "./ui";

const tabs = [
  "经验卡片",
  "Skills",
  "共享收件箱",
  "采用申请",
  "使用反馈",
  "冲突与过期",
  "版本历史",
];
export default function Knowledge({ detail }: { detail: string }) {
  const card = cards.find((k) => k.id === detail),
    [tab, setTab] = useState(tabs[0]),
    [filter, setFilter] = useState("全部状态");
  if (card)
    return (
      <>
        <a className="back" href={href("knowledge")}>
          <ArrowLeft size={15} />
          知识进化
        </a>
        <Heading title={card.title} sub={card.scope}>
          <Tag tone="amber">{card.state}</Tag>
        </Heading>
        <div className="article-grid">
          <Panel className="article">
            <div className="article-meta">
              <card.icon size={17} />
              {card.kind}
              <span>·</span>
              <span className="mono">{card.version}</span>
            </div>
            <h2>一句话结论</h2>
            <p className="conclusion">{card.summary}</p>
            <div className="scope">
              <strong>适用范围</strong> {card.scope}
            </div>
            <h2>推荐步骤</h2>
            <ol className="steps">
              {card.steps.map((s, i) => (
                <li key={s}>
                  <span>{i + 1}</span>
                  {s}
                </li>
              ))}
            </ol>
            <h2>限制与风险</h2>
            <p>{card.limit}</p>
            <details>
              <summary>
                <Files size={16} />
                观察证据
                <ChevronDown size={16} />
              </summary>
              <p>{card.source}。来源为本地演示样本。</p>
            </details>
            <details>
              <summary>
                <CheckCheck size={16} />
                验证记录
                <ChevronDown size={16} />
              </summary>
              <p>待真实任务核验。当前验证样本数为 0。</p>
            </details>
            <details>
              <summary>
                <GitBranch size={16} />
                版本差异
                <ChevronDown size={16} />
              </summary>
              <p>{card.changed}</p>
            </details>
            <details>
              <summary>
                <MessagesSquare size={16} />
                使用反馈
                <ChevronDown size={16} />
              </summary>
              <p>尚无采用记录和使用反馈。</p>
            </details>
          </Panel>
          <Panel className="metadata">
            <Section title="卡片信息" />
            <Avatar bot={botFor(card.bot)} />
            <h3>{botFor(card.bot).name}</h3>
            <dl>
              <Info label="版本">{card.version}</Info>
              <Info label="共享范围">项目内候选</Info>
              <Info label="验证状态">尚待真实证据</Info>
              <Info label="根因确定性">未知</Info>
              <Info label="关联 Skill">尚未采用</Info>
            </dl>
          </Panel>
        </div>
      </>
    );
  return (
    <>
      <Heading
        title="知识进化"
        sub="查看从工作中沉淀的经验、固定版本与采用反馈。"
      />
      <div className="tabs" aria-label="知识分类">
        {tabs.map((t) => (
          <button
            key={t}
            className={t === tab ? "active" : ""}
            onClick={() => setTab(t)}
            aria-pressed={tab === t}
          >
            {t}
          </button>
        ))}
      </div>
      {tab === tabs[0] ? (
        <>
          <div className="section-head">
            <h2>
              经验卡片 <span className="count">{cards.length}</span>
            </h2>
            <select
              aria-label="卡片状态"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            >
              {["全部状态", "待验证", "候选"].map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </div>
          <div className="knowledge-cards">
            {cards
              .filter((c) => filter === "全部状态" || c.state === filter)
              .map((c) => (
                <a
                  key={c.id}
                  className={"knowledge-card theme-" + c.color}
                  href={href("knowledge/" + c.id)}
                >
                  <div className="card-cap">
                    <span className={"avatar " + c.color}>
                      <c.icon size={20} />
                    </span>
                    <Tag>{c.state}</Tag>
                  </div>
                  <small>
                    {c.kind} · {c.version}
                  </small>
                  <h2>{c.title}</h2>
                  <p>{c.summary}</p>
                  <span className="scope-line">
                    <BookOpen size={14} />
                    {c.scope}
                  </span>
                  <footer>
                    <span>{botFor(c.bot).short} Bot</span>
                    <ArrowRight size={16} />
                  </footer>
                </a>
              ))}
          </div>
        </>
      ) : tab === "版本历史" ? (
        <Panel>
          <Section title={tab} />
          {cards.map((c) => (
            <a key={c.id} className="list-row" href={href("knowledge/" + c.id)}>
              <Layers3 size={19} />
              <div>
                <strong>
                  {c.title} · {c.version}
                </strong>
                <small>{c.changed}</small>
              </div>
            </a>
          ))}
        </Panel>
      ) : (
        <Panel>
          <State
            kind="empty"
            title={"暂无" + tab + "记录"}
            body="此演示范围内尚未产生相关记录。"
          />
        </Panel>
      )}
    </>
  );
}
