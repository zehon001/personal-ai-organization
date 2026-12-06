import { Pending } from "./local-display";
import { useRef, useState } from "react";
import { useData, type LocalBot, type ProjectChoice } from "./core-client";
import BotStudioModal from "./BotStudioModal";
import {
  lifeNames,
  profileRoleDescription,
  profileRoleSections,
  profileRoleTags,
  type Version,
} from "./bot-profile";
import RichText from "./RichText";
import { Action, Info, Panel, Section, State, Tag } from "./ui";

export default function ProfilePanel({
  bot,
  refresh,
}: {
  bot: LocalBot;
  refresh: () => void;
}) {
  const [studio, setStudio] = useState<string | null>(null);
  const opener = useRef<HTMLButtonElement | null>(null);
  const path = "bots/" + bot.id + "/profile";
  const data = useData<Version>(bot.current_profile_version_id ? path : "");
  const projects = useData<ProjectChoice[]>(`projects?bot_id=${bot.id}`);
  const profile = data.data?.profile;
  const sections = profileRoleSections(profile);
  const tags = profile ? profileRoleTags(profile) : (bot.tags ?? []);
  return (
    <div className="article-grid">
      <Panel className="article">
        {profile ? (
          <>
            <div className="article-meta">
              <Tag tone="jade">已发布 v{data.data?.version_number}</Tag>
            </div>
            <h2>角色卡</h2>
            <RichText text={profileRoleDescription(profile, bot.description)} />
            {sections.map(({ id, title, text }) => (
              <div key={String(id)}>
                {title && <h3>{String(title)}</h3>}
                <RichText text={String(text ?? "")} />
              </div>
            ))}
          </>
        ) : (
          bot.current_profile_version_id ? (
            <Pending error={data.error} retry={data.refresh}
              title={data.error ? undefined : "正在读取角色卡"} />
          ) : <State kind="empty" title="尚未发布角色"
            body="在成员上下文继续配置。发布角色后可核对项目访问与 Agent 连接。" />
        )}
      </Panel>
      <Panel className="metadata member-context">
        <Section title="成员上下文" />
        <dl>
          <Info label="状态">{lifeNames[bot.lifecycle]}</Info>
          {!!tags.length && <Info label="标签">{tags.join("、")}</Info>}
          <Info label="可访问项目">
            {projects.error ? (
              <button type="button" className="text-action" onClick={projects.refresh}>重新读取项目访问</button>
            ) : projects.data ? projects.data.map(({ title }) => title).join("、") || "暂无有效访问" : "正在读取"}
          </Info>
        </dl>
        <div className="actions">
          <button
            type="button"
            className="button primary"
            onClick={(event) => {
              opener.current = event.currentTarget;
              setStudio(bot.current_profile_version_id ? "" : "section=setup");
            }}
          >
            {["archived", "retired"].includes(bot.lifecycle)
              ? "查看 Bot Profile"
              : bot.current_profile_version_id ? "编辑 Bot" : "继续配置 Bot"}
          </button>
          <button
            type="button"
            className="button"
            onClick={(event) => {
              opener.current = event.currentTarget;
              setStudio("section=history");
            }}
          >
            版本历史
          </button>
          {bot.lifecycle === "active" && bot.default_conversation_id && (
            <Action to={"chat/" + bot.default_conversation_id}>打开聊天</Action>
          )}
          {bot.lifecycle === "active" && (
            <Action to={"chat?bot=" + bot.id}>新建成员会话</Action>
          )}
        </div>
      </Panel>
      {studio !== null && (
        <BotStudioModal
          id={bot.id}
          query={new URLSearchParams(studio)}
          onClose={(published) => {
            setStudio(null);
            if (published) {
              data.refresh();
              projects.refresh();
              refresh();
            }
            opener.current?.focus();
          }}
        />
      )}
    </div>
  );
}
