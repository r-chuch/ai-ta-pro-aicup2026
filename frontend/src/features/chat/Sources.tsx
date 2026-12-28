import { BookOpen, X } from "lucide-react";
import { useEffect, useRef } from "react";

import { useKBChunk } from "@/api/hooks";
import type { RetrievedRef, SourceCard } from "@/api/types";
import { Markdown } from "@/components/Markdown";
import { Badge, Button, ErrorBox, Spinner } from "@/components/ui/primitives";
import { t } from "@/i18n/zh-TW";
import { cn } from "@/lib/utils";

/** 來源卡片：串流中用 SSE 的完整卡片（含預覽與分數）；歷史紀錄只有 id 與標題，點開再載入全文。 */
export function SourceList({
  cards,
  refs,
  lowConfidence,
  highlight,
  onOpen,
}: {
  cards?: SourceCard[];
  refs?: RetrievedRef[];
  lowConfidence?: boolean;
  highlight?: number | null;
  onOpen: (chunkId: string) => void;
}) {
  const items = cards
    ? cards.map((c) => ({
        n: c.n,
        id: c.chunk_id,
        title: c.doc_title,
        section: c.section_path,
        preview: c.preview,
      }))
    : (refs ?? []).map((r) => ({
        n: r.rank,
        id: r.chunk_id,
        title: r.doc_title,
        section: r.section_path,
        preview: "",
      }));
  if (!items.length && !lowConfidence) return null;
  return (
    <div className="mt-3">
      <div className="mb-1.5 flex items-center gap-2 text-xs font-medium text-ink-3">
        <BookOpen className="h-3.5 w-3.5" aria-hidden />
        {t.chat.sources}
        {lowConfidence && <Badge tone="warning">{t.chat.lowConfidence}</Badge>}
      </div>
      <div className="grid gap-2 sm:grid-cols-2">
        {items.map((it) => (
          <button
            key={it.id}
            id={`src-${it.id}`}
            type="button"
            onClick={() => onOpen(it.id)}
            className={cn(
              "group rounded-md border bg-surface px-3 py-2 text-left transition-colors hover:border-accent/50",
              highlight === it.n ? "border-accent ring-2 ring-accent/20" : "border-line",
            )}
          >
            <div className="flex items-center gap-2">
              <span className="inline-flex h-5 min-w-5 items-center justify-center rounded bg-accent-soft px-1 text-[11px] font-semibold text-accent-strong">
                {it.n}
              </span>
              <span className="truncate text-[13px] font-medium text-ink">{it.title}</span>
            </div>
            <div className="mt-0.5 truncate text-xs text-ink-3">{it.section}</div>
            {it.preview && (
              <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-ink-2">{it.preview}</p>
            )}
          </button>
        ))}
      </div>
    </div>
  );
}

/** 片段全文對話框。 */
export function ChunkDialog({ chunkId, onClose }: { chunkId: string | null; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const q = useKBChunk(chunkId);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (chunkId && !d.open) d.showModal();
    if (!chunkId && d.open) d.close();
  }, [chunkId]);
  return (
    <dialog
      ref={ref}
      onClose={onClose}
      className="m-auto w-[min(720px,92vw)] rounded-lg border border-line bg-surface p-0 text-ink shadow-xl backdrop:bg-black/30"
    >
      <div className="flex items-start justify-between gap-3 border-b border-line px-4 py-3">
        <div className="min-w-0">
          <div className="text-[15px] font-semibold">{q.data?.doc_title ?? "來源片段"}</div>
          <div className="truncate text-xs text-ink-3">{q.data?.section_path}</div>
        </div>
        <Button size="icon" variant="ghost" onClick={onClose} aria-label={t.common.close}>
          <X className="h-4 w-4" />
        </Button>
      </div>
      <div className="max-h-[65vh] overflow-y-auto px-4 py-3">
        {q.isLoading && <Spinner />}
        <ErrorBox error={q.error} />
        {q.data && (
          <>
            <Markdown text={q.data.text} className="text-sm text-ink-2" />
            <div className="mt-3 flex flex-wrap gap-1.5">
              <Badge>{q.data.doc_id}</Badge>
              {q.data.doc_type.map((d) => (
                <Badge key={d} tone="info">
                  {d}
                </Badge>
              ))}
            </div>
          </>
        )}
      </div>
    </dialog>
  );
}
