import { useData, type LocalBot } from "./core-client";
import { asList, asValues, lifeNames, type Version } from "./bot-profile";
import { Action, Info, Panel, Section, State, Tag } from "./ui";

export default function ProfilePanel({ bot }: { bot: LocalBot }) {
  const path = "bots/" + bot.id + "/profile";
  const data = useData<Version>(bot.current_profile_version_id ? path : "");
  const profile = data.data?.profile;
  const role = asValues(profile?.role);
  const persona = asValues(profile?.persona);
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
            <h2>职责范围</h2>
            <p>{String(role.mission)}</p>
            <ul>
              {asList(role.responsibilities).map((item, index) => (
                <li key={index}>{String(item)}</li>
              ))}
            </ul>
            <dl>
              <Info label="职责边界">
                {asList(role.non_responsibilities).join("、")}
              </Info>
              <Info label="沟通风格">{String(persona.tone ?? "")}</Info>
            </dl>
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
          <Info label="项目">
            {asList(permissions.project_allowlist).join("、") || "无"}
          </Info>
        </dl>
        <div className="actions">
          <Action to={"bots/" + bot.id + "/studio"} primary>
            {["archived", "retired"].includes(bot.lifecycle)
              ? "查看 Bot Profile"
              : "编辑 Bot"}
          </Action>
          <Action to={"bots/" + bot.id + "/studio?section=history"}>
            版本历史
          </Action>
          {bot.lifecycle === "active" && (
            <Action to={"chat?bot=" + bot.id}>新建成员会话</Action>
          )}
        </div>
      </Panel>
    </div>
  );
}
