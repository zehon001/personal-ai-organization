import type { Profile } from "../api";

export type Body = NonNullable<Profile["norms"]>;
export type Section = Body["sections"][number];
export type Kind = "cards" | "norms";

export const leadName = (kind: Kind) => (kind === "cards" ? "开场" : "前言");
export const formatTitle = (kind: Kind, title: string) =>
  kind === "cards" ? "【" + title + "】" : "## " + title;

// A title-like line in the body must survive a round-trip, even when invalid
// as a heading (e.g. an unmatched bracket) or written in the other syntax.
function reserved(line: string) {
  return /^(?:【|##(?:\s|$)|\\)/.test(line);
}

function escapeBody(text: string) {
  return text
    .split("\n")
    .map((line) => (reserved(line) ? "\\" + line : line))
    .join("\n");
}

export function serialize(kind: Kind, body: Body) {
  return [
    ...(body.lead ? [escapeBody(body.lead)] : []),
    ...body.sections.map((s) => formatTitle(kind, s.title) + "\n" + escapeBody(s.text)),
  ].join("\n\n");
}

export function invalidTitle(title: string) {
  return !title.trim() || /[【】]|^## /.test(title) || title.length > 200;
}

export function parse(kind: Kind, raw: string, previous: Body): Body {
  const lines = raw.replace(/\r\n?/g, "\n").split("\n");
  let block: string[] = [];
  let lead = "";
  const sections: Section[] = [];
  const remaining = new Set(previous.sections);
  function finish(atHeading: boolean) {
    if (atHeading && block.at(-1) === "") block.pop();
    const text = block.join("\n");
    if (sections.length) sections[sections.length - 1].text = text;
    else lead = text;
    block = [];
  }
  lines.forEach((line, index) => {
    if (line.startsWith("\\") && reserved(line.slice(1))) {
      block.push(line.slice(1));
      return;
    }
    if (!reserved(line) || line.startsWith("\\")) {
      block.push(line);
      return;
    }
    const match = (kind === "cards" ? /^【(.*)】$/ : /^## (.*)$/).exec(line);
    if (!match || invalidTitle(match[1])) {
      throw new Error(
        `第 ${index + 1} 行标题有误。请用 ${formatTitle(kind, "标题")}，标题限 1 至 200 字。正文以反斜杠转义。`,
      );
    }
    finish(true);
    sections.push({ id: "", title: match[1], text: "" });
  });
  finish(false);

  // Reordering or renaming a section should keep the original UI identity.
  for (const matches of [
    (a: Section, b: Section) => a.title === b.title && a.text === b.text,
    (a: Section, b: Section) => a.title === b.title,
    (a: Section, b: Section) => a.text === b.text,
  ])
    for (const section of sections) {
      if (section.id) continue;
      const old = [...remaining].find((s) => matches(s, section));
      if (old) {
        section.id = old.id;
        remaining.delete(old);
      }
    }
  for (const section of sections) if (!section.id) section.id = crypto.randomUUID();
  return { lead, sections };
}

export function activeCard(profile: Profile) {
  return profile.cards.find((card) => card.id === profile.active_card);
}

// Compare JSON profile values by field. Unchanged branches are shared during typing.
export function differs(a: unknown, b: unknown): boolean {
  if (a === b) return false;
  if (!a || !b || typeof a !== "object" || typeof b !== "object" || Array.isArray(a) !== Array.isArray(b))
    return true;
  const keys = Object.keys(a);
  return (
    keys.length !== Object.keys(b).length ||
    keys.some((key) => !Object.hasOwn(b, key) || differs(Reflect.get(a, key), Reflect.get(b, key)))
  );
}
