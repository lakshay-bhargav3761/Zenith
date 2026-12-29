import { Fragment, memo, useMemo } from "react";
import katex from "katex";
import { cn } from "@/lib/utils";

const cache = new Map<string, string>();
/** KaTeX output is cached: re-rendering a question (or returning to it) does not re-typeset its maths. */
function tex(src: string, display: boolean) {
  const k = (display ? "D" : "I") + src;
  let html = cache.get(k);
  if (html === undefined) {
    html = katex.renderToString(src, { throwOnError: false, displayMode: display, output: "html", strict: "ignore", trust: false });
    if (cache.size > 2000) cache.clear();
    cache.set(k, html);
  }
  return html;
}

/** Renders question text: paragraphs, markdown tables, **bold**, and $inline$ / $$display$$ math via KaTeX. */
function renderInline(text: string, key: string) {
  const parts: React.ReactNode[] = [];
  const re = /(\$\$[^$]+\$\$|\$[^$\n]+\$|\*\*[^*]+\*\*)/g;
  let last = 0;
  let m: RegExpExecArray | null;
  let i = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) parts.push(text.slice(last, m.index));
    const tok = m[0];
    if (tok.startsWith("**")) parts.push(<strong key={`${key}-${i++}`}>{tok.slice(2, -2)}</strong>);
    else {
      const display = tok.startsWith("$$");
      const src = display ? tok.slice(2, -2) : tok.slice(1, -1);
      const html = tex(src, display);
      parts.push(<span key={`${key}-${i++}`} dangerouslySetInnerHTML={{ __html: html }} />);
    }
    last = m.index + tok.length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

function isTableBlock(lines: string[]) {
  return lines.length >= 2 && lines.every((l) => l.trim().startsWith("|")) && /^\|?\s*:?-{2,}/.test(lines[1].trim().replace(/^\|/, "").trim());
}

export const RichText = memo(function RichText({ text, className }: { text: string; className?: string }) {
  const blocks = useMemo(() => text.replace(/\r/g, "").split(/\n\s*\n/), [text]);
  return (
    <div className={cn("prose-q text-[15px] text-fg", className)}>
      {blocks.map((block, bi) => {
        const lines = block.split("\n").filter((l) => l.trim());
        const tableStart = lines.findIndex((l, idx) => l.trim().startsWith("|") && isTableBlock(lines.slice(idx, idx + 2)));
        if (tableStart >= 0) {
          const pre = lines.slice(0, tableStart);
          const rows = lines.slice(tableStart).filter((l) => l.trim().startsWith("|"));
          const cells = (l: string) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
          return (
            <Fragment key={bi}>
              {pre.length > 0 && <p>{renderInline(pre.join(" "), `p${bi}`)}</p>}
              <div className="overflow-x-auto">
                <table>
                  <thead><tr>{cells(rows[0]).map((c, i) => <th key={i}>{renderInline(c, `h${bi}${i}`)}</th>)}</tr></thead>
                  <tbody>
                    {rows.slice(2).map((r, ri) => (
                      <tr key={ri}>{cells(r).map((c, ci) => <td key={ci}>{renderInline(c, `c${bi}${ri}${ci}`)}</td>)}</tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Fragment>
          );
        }
        return <p key={bi} className="whitespace-pre-line">{renderInline(lines.join("\n"), `b${bi}`)}</p>;
      })}
    </div>
  );
});
