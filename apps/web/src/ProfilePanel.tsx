import { useRef, useState } from "react";
import { useData, type LocalBot } from "./core-client";
import BotStudioModal from "./BotStudioModal";
import {
  asList,
  asValues,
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
  const profile = data.data?.profile;
  const sections = profileRoleSections(profile);
  const tags = profile ? profileRoleTags(profile) : (bot.tags ?? []);
  const permissions = asValues(profile?.permissions);
  return (
    <div className="article-grid">
      <Panel className="article">
        {profile ? (
          <>
            <div className="article-meta">
              <Tag tone="jade">Profile v{data.data?.version_number}</Tag>
              {bot.slug}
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
          <State
            kind={
              data.error
                ? "error"
                : bot.current_profile_version_id
                  ? "loading"
                  : "empty"
            }
            title={
              bot.current_profile_version_id ? undefined : "尚未发布 Profile"
            }
            body={data.error?.message}
          />
        )}
      </Panel>
      <Panel className="metadata">
        <Section title="成员上下文" />
        <dl>
          <Info label="状态">{lifeNames[bot.lifecycle]}</Info>
          {!!tags.length && <Info label="标签">{tags.join("、")}</Info>}
          <Info label="项目">
            {asList(permissions.project_allowlist).join("、") || "无"}
          </Info>
        </dl>
        <div className="actions">
          <button
            type="button"
            className="button primary"
            onClick={(event) => {
              opener.current = event.currentTarget;
              setStudio("");
            }}
          >
            {["archived", "retired"].includes(bot.lifecycle)
              ? "查看 Bot Profile"
              : "编辑 Bot"}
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
              refresh();
            }
            opener.current?.focus();
          }}
        />
      )}
    </div>
  );
}
