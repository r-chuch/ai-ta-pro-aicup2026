import { ArrowRight, StickyNote } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";

import { useTopic, type Note } from "@/api/agent";
import { NOTE_PAPER, NoteTag } from "@/components/NoteTag";
import { TopicStatusTag } from "@/components/TopicStatusTag";
import { Button, ErrorBox, Spinner } from "@/components/ui/primitives";
import { NoteDialog, type NoteDialogTarget } from "@/features/map/NoteDialog";
import { cn } from "@/lib/utils";

function MiniNote({ note, onOpen }: { note: Note; onOpen: () => void }) {
  return (
    <button
      type="button"
      onClick={onOpen}
      className={cn(
        "block w-full rounded-[3px] px-3 py-2 text-left shadow-note transition-transform hover:-translate-y-px",
        NOTE_PAPER[note.type],
      )}
    >
      <NoteTag type={note.type} tier={note.tier} />
      <span className="mt-0.5 line-clamp-3 text-[13px] leading-relaxed">{note.text}</span>
    </button>
  );
}

/** 對話旁邊的便利貼：目前主題到現在記了什麼。最新的在最上面。 */
export function NotesPanel({ topicId, className }: { topicId: string | null; className?: string }) {
  const q = useTopic(topicId);
  const [target, setTarget] = useState<NoteDialogTarget | null>(null);
  const t = topicId ? q.data : undefined;
  const notes = [...(t?.notes ?? [])].filter((n) => !n.hidden).reverse();
  return (
    <aside aria-label="目前主題的便利貼" className={cn("flex min-h-0 flex-col bg-surface", className)}>
      {!topicId ? (
        <div className="px-5 py-6 text-sm leading-relaxed text-ink-2">
          <StickyNote className="mb-2 h-5 w-5 text-ink-3" aria-hidden />
          你說的想法、試過的做法和助教給的提示，會自動記成便利貼，顯示在這裡，也會貼到
          <Link to="/map" className="text-accent-strong underline underline-offset-2">
            學習地圖
          </Link>
          。
        </div>
      ) : (
        <>
          <div className="border-b border-line px-5 pb-3 pt-4">
            <div className="flex items-start justify-between gap-2">
              <h2 className="font-semibold text-ink">{t?.title ?? "……"}</h2>
              {t && <TopicStatusTag status={t.status} />}
            </div>
            <div className="mt-2.5 flex items-center gap-2">
              <Button size="sm" variant="outline" onClick={() => setTarget({ topicId })}>
                寫便利貼
              </Button>
              <Link
                to={`/map/${topicId}`}
                className="inline-flex items-center gap-1 text-[13px] text-accent-strong hover:underline"
              >
                看便利貼牆
                <ArrowRight className="h-3.5 w-3.5" aria-hidden />
              </Link>
            </div>
          </div>
          <div className="min-h-0 flex-1 space-y-2.5 overflow-y-auto px-5 py-4">
            {q.isLoading && <Spinner />}
            <ErrorBox error={q.error} onRetry={() => void q.refetch()} />
            {t && !notes.length && <p className="text-sm text-ink-3">這個主題還沒有便利貼。</p>}
            {notes.map((n) => (
              <MiniNote key={n.id} note={n} onOpen={() => setTarget({ note: n })} />
            ))}
          </div>
        </>
      )}
      <NoteDialog target={target} onClose={() => setTarget(null)} />
    </aside>
  );
}
