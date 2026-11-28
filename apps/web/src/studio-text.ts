import { asList } from "./bot-profile";
import type { FieldSpec, Values } from "./studio-fields";

const heading = (field: FieldSpec) => "## " + field.label;

export function formatTextCards(fields: FieldSpec[], values: Values) {
  const headings = new Set(fields.map(heading));
  const escape = (line: string) =>
    headings.has(line) || line.startsWith("\\") ? "\\" + line : line;
  return fields
    .map((field) => {
      const value = values[field.key];
      const content =
        field.kind === "lines"
          ? asList(value)
              .map((item) =>
                String(item)
                  .replace(/\r\n?/g, "\n")
                  .split("\n")
                  .map((line, i) => (i ? "  " : "- ") + line)
                  .join("\n"),
              )
              .join("\n")
          : String(value ?? "")
              .replace(/\r\n?/g, "\n")
              .split("\n")
              .map(escape)
              .join("\n");
      return heading(field) + "\n" + content;
    })
    .join("\n");
}

export function parseTextCards(fields: FieldSpec[], text: string): Values {
  const labels = fields.map(heading);
  const lines = text.replace(/\r\n?/g, "\n").split("\n");
  const starts = lines.flatMap((line, i) => (labels.includes(line) ? [i] : []));
  if (
    starts.length !== fields.length ||
    starts[0] !== 0 ||
    starts.some((start, i) => lines[start] !== labels[i])
  ) {
    throw new Error("请保留全部二级标题及原有顺序。");
  }
  return Object.fromEntries(
    fields.map((field, i) => {
      const body = lines.slice(starts[i] + 1, starts[i + 1] ?? lines.length);
      if (field.kind !== "lines") {
        return [
          field.key,
          body
            .map((line) => {
              const plain = line.slice(1);
              return line.startsWith("\\") &&
                (labels.includes(plain) || plain.startsWith("\\"))
                ? plain
                : line;
            })
            .join("\n"),
        ];
      }
      const items: string[] = [];
      for (const line of body) {
        if (line.startsWith("- ")) items.push(line.slice(2));
        else if (line.startsWith("  ") && items.length)
          items[items.length - 1] += "\n" + line.slice(2);
        else if (line.trim())
          throw new Error(field.label + " 中请用「- 」开始每一项。");
      }
      return [field.key, items];
    }),
  );
}
