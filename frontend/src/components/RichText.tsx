import type { ReactNode } from "react";

/** Shows the little Markdown that Genie uses: bold and lists.
 *
 * It builds React elements and never HTML, so text from a model or a restaurant cannot run code.
 */
export function RichText({ text }: { text: string }) {
  const blocks: { list: "ul" | "ol" | null; lines: string[] }[] = [];
  // The model likes a narrow space (U+202F), which looks like no space at all in our font.
  for (const raw of text.replaceAll("\u202f", "\u00a0").split("\n")) {
    const line = raw.trim();
    const last = blocks.at(-1);
    const list = /^[-*•] /.test(line) ? "ul" : /^\d+[.)] /.test(line) ? "ol" : null;
    if (!line) {
      if (last && !last.list) blocks.push({ list: null, lines: [] });
    } else if (last && last.list === list) {
      last.lines.push(line);
    } else {
      blocks.push({ list, lines: [line] });
    }
  }
  return (
    <div className="grid gap-2.5 break-words">
      {blocks
        .filter((block) => block.lines.length)
        .map(({ list: List, lines }, index) =>
          List ? (
            <List key={index} className={`grid gap-1 pl-5 ${List === "ul" ? "list-disc" : "list-decimal"}`}>
              {lines.map((line, i) => (
                <li key={i}>{withBold(line.replace(/^([-*•]|\d+[.)]) /, ""))}</li>
              ))}
            </List>
          ) : (
            <p key={index} className="whitespace-pre-line">
              {withBold(lines.map((line) => line.replace(/^#+ /, "")).join("\n"))}
            </p>
          ),
        )}
    </div>
  );
}

function withBold(text: string): ReactNode[] {
  return text
    .split(/\*\*(.+?)\*\*/g)
    .map((part, index) => (index % 2 ? <strong key={index}>{part}</strong> : part));
}
