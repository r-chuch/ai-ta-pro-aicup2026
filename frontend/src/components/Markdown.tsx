import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { rehypeHighlightLite } from "@/lib/highlight";
import { cn, fixCjkBold } from "@/lib/utils";

/** TA 回覆的 Markdown：GFM 表格、程式碼上色；連結一律開新分頁。引用編號 [n] 轉成可點的上標。 */
export function Markdown({
  text,
  className,
  onCite,
}: {
  text: string;
  className?: string;
  onCite?: (n: number) => void;
}) {
  const fixed = fixCjkBold(text);
  const withCites = onCite ? fixed.replace(/\[(\d{1,2})\](?!\()/g, "[[$1]](#cite-$1)") : fixed;
  return (
    <div className={cn("prose-ta", className)}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[rehypeHighlightLite]}
        components={{
          a: ({ href, children }) => {
            const m = /^#cite-(\d+)$/.exec(href ?? "");
            if (m && onCite) {
              const n = Number(m[1]);
              return (
                <button type="button" className="cite" onClick={() => onCite(n)} aria-label={`查看來源 ${n}`}>
                  {n}
                </button>
              );
            }
            return (
              <a href={href} target="_blank" rel="noreferrer">
                {children}
              </a>
            );
          },
        }}
      >
        {withCites}
      </ReactMarkdown>
    </div>
  );
}
