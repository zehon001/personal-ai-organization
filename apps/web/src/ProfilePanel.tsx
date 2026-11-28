import { useState, type FormEvent } from "react";
import { api, useData, type LocalBot } from "./core-client";
import { Action, Info, Panel, Section, State, Tag } from "./ui";

interface Profile {
  identity: { display_name: string; description: string };
  persona: { tone: string; style_rules: string[] };
  role: {
    responsibilities: string[];
    non_responsibilities: string[];
    quality_bar: string[];
    escalation_rules: string[];
  };
  expertise: { domain_ids: string[]; project_ids: string[] };
  memory_policy: { read: string[]; write: string[] };
  capability_refs: string[];
}
interface Version {
  id: string;
  version_number: number;
  profile: Profile;
  change_reason: string;
  created_at: string;
}
export default function ProfilePanel({
  bot,
  refresh,
}: {
  bot: LocalBot;
  refresh: () => void;
}) {
  const versions = useData<Version[]>("bots/" + bot.id + "/profile-versions");
  const [part, setPart] = useState("当前资料"),
    [reason, setReason] = useState(""),
    [problem, setProblem] = useState(""),
    [busy, setBusy] = useState(false);
  const v = versions.data?.[0];
  const editable = bot.lifecycle !== "archived" && bot.lifecycle !== "retired";
  async function save(profile: Profile, explanation: string) {
    if (!v || busy || !explanation.trim()) return;
    setBusy(true);
    setProblem("");
    try {
      await api(
        "bots/" + bot.id + "/profile",
        {
          expected_version: v.version_number,
          profile,
          change_reason: explanation,
        },
        undefined,
        "PATCH",
      );
      versions.refresh();
      refresh();
      setReason("");
      setPart("版本历史");
    } catch (e) {
      setProblem((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function edit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!v) return;
    const f = new FormData(e.currentTarget),
      profile = v.profile;
    const responsibilities = String(f.get("responsibilities"))
      .split("\n")
      .map((x) => x.trim())
      .filter(Boolean);
    if (!responsibilities.length) {
      setProblem("至少填写一项职责。");
      return;
    }
    await save(
      {
        ...profile,
        identity: {
          ...profile.identity,
          display_name: String(f.get("name")).trim(),
          description: String(f.get("description")).trim(),
        },
        persona: { ...profile.persona, tone: String(f.get("tone")).trim() },
        role: { ...profile.role, responsibilities },
      },
      String(f.get("reason")),
    );
  }
  return (
    <>
      <div className="tabs">
        {["当前资料", "版本历史", ...(editable ? ["编辑资料"] : [])].map(
          (tab) => (
            <button
              key={tab}
              className={tab === part ? "active" : ""}
              onClick={() => {
                setPart(tab);
                setProblem("");
              }}
            >
              {tab}
            </button>
          ),
        )}
      </div>
      {!v ? (
        <Panel>
          <State
            kind={
              versions.error ? "error" : versions.data ? "empty" : "loading"
            }
            body={versions.error?.message}
            retry={versions.error ? versions.refresh : undefined}
          />
        </Panel>
      ) : part === "编辑资料" ? (
        <Panel>
          <Section title="建立新资料版本" />
          <form className="stack-form" onSubmit={edit} key={v.id}>
            <label>
              显示名称
              <input
                name="name"
                required
                defaultValue={v.profile.identity.display_name}
              />
            </label>
            <label>
              简介
              <input
                name="description"
                required
                defaultValue={v.profile.identity.description}
              />
            </label>
            <label>
              沟通风格
              <input
                name="tone"
                required
                defaultValue={v.profile.persona.tone}
              />
            </label>
            <label>
              职责（每行一项）
              <textarea
                name="responsibilities"
                rows={4}
                required
                defaultValue={v.profile.role.responsibilities.join("\n")}
              />
            </label>
            <label>
              修改理由
              <input name="reason" required />
            </label>
            <button className="button primary" disabled={busy}>
              保存新版本
            </button>
          </form>
        </Panel>
      ) : part === "版本历史" ? (
        <Panel className="article">
          <Section title="资料版本" />
          {versions.data?.map((item) => (
            <details key={item.id}>
              <summary>
                v{item.version_number} · {item.change_reason}
              </summary>
              <p>{new Date(item.created_at).toLocaleString("zh-CN")}</p>
              <p>
                {item.profile.identity.display_name} ·{" "}
                {item.profile.persona.tone}
              </p>
              <p>{item.profile.role.responsibilities.join("；")}</p>
              {item.id !== v.id && editable && (
                <div className="stack-form">
                  <label>
                    恢复理由
                    <input
                      value={reason}
                      onChange={(e) => setReason(e.target.value)}
                    />
                  </label>
                  <button
                    className="button"
                    disabled={busy || !reason.trim()}
                    onClick={() => save(item.profile, reason)}
                  >
                    基于此版本恢复
                  </button>
                </div>
              )}
            </details>
          ))}
        </Panel>
      ) : (
        <div className="article-grid">
          <Panel className="article">
            <div className="article-meta">
              <Tag tone="jade">Profile v{v.version_number}</Tag>
              {bot.slug}
            </div>
            <h2>职责范围</h2>
            <ul>
              {v.profile.role.responsibilities.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
            <dl>
              <Info label="职责边界">
                {v.profile.role.non_responsibilities.join("、")}
              </Info>
              <Info label="质量要求">
                {v.profile.role.quality_bar.join("、")}
              </Info>
              <Info label="升级条件">
                {v.profile.role.escalation_rules.join("、")}
              </Info>
              <Info label="沟通风格">
                {v.profile.persona.tone} ·{" "}
                {v.profile.persona.style_rules.join("、")}
              </Info>
            </dl>
          </Panel>
          <Panel className="metadata">
            <Section title="成员上下文" />
            <dl>
              <Info label="项目">
                {v.profile.expertise.project_ids.join("、")}
              </Info>
              <Info label="能力">{v.profile.capability_refs.join("、")}</Info>
              <Info label="记忆范围">
                {v.profile.memory_policy.read.join("、")}
              </Info>
            </dl>
            {bot.lifecycle === "active" && (
              <Action to={"chat?bot=" + bot.id}>新建成员会话</Action>
            )}
          </Panel>
        </div>
      )}
      {problem && (
        <p role="alert" className="notice">
          {problem}
        </p>
      )}
    </>
  );
}
