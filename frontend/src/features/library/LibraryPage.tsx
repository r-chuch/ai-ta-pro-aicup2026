import { ArrowLeft, MessagesSquare, Search } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router";

import { useKBChunks, useKBDocuments, useKBSearch } from "@/api/hooks";
import type { KBDocument, SourceCard } from "@/api/types";
import { Markdown } from "@/components/Markdown";
import { Button, Empty, ErrorBox, Input, Spinner } from "@/components/ui/primitives";
import { ChunkDialog } from "@/features/chat/Sources";
import { cn } from "@/lib/utils";
import { useUI } from "@/stores/ui";

const lastSection = (path: string) => path.split(" > ").at(-1) ?? path;

/** 「程式提示」講義是助教第 3 層提示的素材，直接看等於跳過前兩層，所以不列出來。 */
const readable = (docs: KBDocument[]) => docs.filter((d) => !d.doc_type.includes("code_hint"));

const GROUPS: { label: string; match: (d: KBDocument) => boolean }[] = [
  { label: "官方文件", match: (d) => d.doc_id.startsWith("official-") },
  { label: "常見問題與名詞", match: (d) => d.doc_type.includes("faq") },
  { label: "方法講義", match: () => true },
];

function useAskAbout() {
  const navigate = useNavigate();
  const { setChat, setChatDraft } = useUI();
  return (section: string) => {
    setChat(null);
    setChatDraft(`我在看〈${section}〉，`);
    void navigate("/");
  };
}

function Results({ q, onOpen }: { q: string; onOpen: (id: string) => void }) {
  const res = useKBSearch(q, "", "");
  const ask = useAskAbout();
  if (res.isLoading) return <Spinner className="mt-6" />;
  const chunks: SourceCard[] = res.data?.chunks ?? [];
  return (
    <div className="mt-4">
      <ErrorBox error={res.error} onRetry={() => void res.refetch()} />
      {res.data?.low_confidence && (
        <p className="mb-3 rounded-md bg-warning-soft px-3 py-2 text-sm text-warning">
          文件裡沒有很符合的內容，下面是最接近的段落。換個說法再試試，或查官方公告。
        </p>
      )}
      <ol className="divide-y divide-line">
        {chunks.map((c) => (
          <li key={c.chunk_id} className="py-3.5">
            <button type="button" onClick={() => onOpen(c.chunk_id)} className="group block w-full text-left">
              <span className="font-medium text-ink group-hover:text-accent-strong">{lastSection(c.section_path)}</span>
              <span className="ml-2 text-[13px] text-ink-3">{c.doc_title}</span>
              <span className="mt-1 line-clamp-2 text-sm leading-relaxed text-ink-2">
                {c.preview.replace(/[#*|`>]+/g, " ")}
              </span>
            </button>
            <button
              type="button"
              onClick={() => ask(lastSection(c.section_path))}
              className="mt-1.5 inline-flex items-center gap-1 text-[13px] text-accent-strong hover:underline"
            >
              <MessagesSquare className="h-3.5 w-3.5" aria-hidden />
              問助教
            </button>
          </li>
        ))}
      </ol>
    </div>
  );
}

function Reader({ doc, onBack }: { doc: KBDocument; onBack: () => void }) {
  const chunks = useKBChunks(doc.doc_id);
  const ask = useAskAbout();
  return (
    <article className="mt-4">
      <Button size="sm" variant="ghost" className="-ml-2" onClick={onBack}>
        <ArrowLeft className="h-4 w-4" aria-hidden />
        所有文件
      </Button>
      <div className="mt-1 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold text-ink">{doc.title}</h2>
        <Button size="sm" variant="outline" onClick={() => ask(doc.title)}>
          <MessagesSquare className="h-4 w-4" aria-hidden />
          問助教
        </Button>
      </div>
      {chunks.isLoading && <Spinner className="mt-4" />}
      <ErrorBox error={chunks.error} />
      <div className="mt-3 space-y-7">
        {chunks.data?.map((c, i, all) => {
          const title = lastSection(c.section_path);
          const repeated = i > 0 && all[i - 1]!.section_path === c.section_path;
          return (
            <section key={c.id}>
              {!repeated && title !== doc.title && <h3 className="mb-1.5 font-semibold text-ink">{title}</h3>}
              <Markdown text={c.text} className="text-[15px]" />
            </section>
          );
        })}
      </div>
    </article>
  );
}

export function LibraryPage() {
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const docId = params.get("doc");
  const [text, setText] = useState(q);
  const [open, setOpen] = useState<string | null>(null);
  const docs = useKBDocuments();
  const all = readable(docs.data?.documents ?? []);
  const doc = all.find((d) => d.doc_id === docId);
  const search = (e: FormEvent) => {
    e.preventDefault();
    setParams(text.trim() ? { q: text.trim() } : {});
  };
  const used = new Set<string>();
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-3xl px-4 py-6">
        <h1 className="text-xl font-semibold text-ink">知識庫</h1>
        <p className="mt-1 text-sm text-ink-2">助教回答時參考的競賽文件和講義。規則有更新時，以官方公告為準。</p>
        <form onSubmit={search} className="mt-4 flex gap-2" role="search">
          <Input
            type="search"
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              if (!e.target.value) setParams({});
            }}
            placeholder="例如：每天可以上傳幾次？"
            aria-label="搜尋知識庫"
          />
          <Button type="submit" disabled={!text.trim()}>
            <Search className="h-4 w-4" aria-hidden />
            搜尋
          </Button>
        </form>
        {q ? (
          <Results q={q} onOpen={setOpen} />
        ) : doc ? (
          <Reader doc={doc} onBack={() => setParams({})} />
        ) : (
          <>
            {docs.isLoading && <Spinner className="mt-6" />}
            <ErrorBox error={docs.error} onRetry={() => void docs.refetch()} className="mt-4" />
            {docs.data && !all.length && (
              <Empty className="mt-6">知識庫還沒建立。在 backend 資料夾執行 ai-ta ingest。</Empty>
            )}
            {GROUPS.map((g) => {
              const items = all.filter((d) => !used.has(d.doc_id) && g.match(d));
              items.forEach((d) => used.add(d.doc_id));
              if (!items.length) return null;
              return (
                <section key={g.label} className="mt-7" aria-label={g.label}>
                  <h2 className="mb-1 text-sm font-medium text-ink-2">{g.label}</h2>
                  <ul className={cn("border-t border-line", items.length > 6 && "sm:columns-2 sm:gap-8")}>
                    {items.map((d) => (
                      <li key={d.doc_id} className="break-inside-avoid border-b border-line">
                        <button
                          type="button"
                          onClick={() => setParams({ doc: d.doc_id })}
                          className="flex w-full items-baseline justify-between gap-3 py-2.5 text-left text-[15px] text-ink hover:text-accent-strong"
                        >
                          {d.title}
                          <span className="shrink-0 text-[13px] tabular-nums text-ink-3">{d.n_chunks} 段</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                </section>
              );
            })}
          </>
        )}
      </div>
      <ChunkDialog chunkId={open} onClose={() => setOpen(null)} />
    </div>
  );
}
