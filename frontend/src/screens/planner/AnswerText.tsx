import { Fragment } from "react";

function Emphasis({ text }: { text: string }) {
  const parts = text.split(/(\*\*[^*]+\*\*|\d[\d.,\u00a0 ]*\s*(?:₫|%))/gu);
  return parts.map((part, index) =>
    part.startsWith("**") && part.endsWith("**")
      ? <strong key={index} className="font-semibold text-ink">{part.slice(2, -2)}</strong>
      : /\d.*(?:₫|%)$/u.test(part)
        ? <strong key={index} className="font-semibold text-ink tnum">{part}</strong>
        : <Fragment key={index}>{part}</Fragment>,
  );
}

export function AnswerText({ text, summary = false }: { text: string; summary?: boolean }) {
  const blocks: { kind: "paragraph" | "list" | "ordered"; lines: string[] }[] = [];
  let previous: (typeof blocks)[number] | undefined;
  for (const line of text.split("\n")) {
    const value = line.trim();
    if (!value || /^[-*•]$/u.test(value)) {
      previous = undefined;
      continue;
    }
    const bullet = /^(?:[-*•]|\d+[.)])\s+(.+)$/u.exec(value);
    const kind = bullet ? /^\d/u.test(value) ? "ordered" : "list" : "paragraph";
    if (bullet && previous?.kind === kind) {
      previous.lines.push(bullet[1]);
    } else {
      previous = { kind, lines: [bullet ? bullet[1] : value] };
      blocks.push(previous);
    }
  }
  return <div className="min-w-0 space-y-3 text-sm leading-7 wrap-anywhere">
    {blocks.map((block, index) => {
      const sentences = block.lines[0].split(/(?<=[.!?])\s+(?=[A-ZĐÀ-Ỹ«])/u);
      const items = summary && block.kind === "paragraph" && sentences.length > 1
        ? sentences : block.lines;
      if (block.kind === "ordered") {
        return <ol key={index} className="list-decimal space-y-2 pl-5">
          {items.map((item, i) => <li key={i}><Emphasis text={item} /></li>)}
        </ol>;
      }
      if (block.kind === "list" || (summary && items.length > 1)) {
        return <ul key={index} className="list-disc space-y-2 pl-5 marker:text-visor-700">
          {items.map((item, i) => <li key={i}><Emphasis text={item} /></li>)}
        </ul>;
      }
      return <div key={index} className="space-y-2">
        {(block.lines[0].length > 200 ? sentences : block.lines).map((item, i) =>
          <p key={i}><Emphasis text={item} /></p>,
        )}
      </div>;
    })}
  </div>;
}
