import type { NoteType } from "@/api/agent";
import { NOTE_LABEL } from "@/i18n/agent";
import { cn } from "@/lib/utils";

/** 每種便利貼的紙色。寫成完整 class 名稱，Tailwind 才掃得到。 */
export const NOTE_PAPER: Record<NoteType, string> = {
  question: "bg-note-question text-note-question-ink",
  idea: "bg-note-idea text-note-idea-ink",
  attempt: "bg-note-attempt text-note-attempt-ink",
  hint: "bg-note-hint text-note-hint-ink",
  reflection: "bg-note-reflection text-note-reflection-ink",
};

export const NOTE_MARK: Record<NoteType, string> = {
  question: "bg-note-question-mark",
  idea: "bg-note-idea-mark",
  attempt: "bg-note-attempt-mark",
  hint: "bg-note-hint-mark",
  reflection: "bg-note-reflection-mark",
};

/** 種類標籤：顏色之外一定有文字，不靠顏色分辨。 */
export function NoteTag({ type, tier }: { type: NoteType; tier?: number | null }) {
  return (
    <span className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap text-xs font-semibold">
      <span className={cn("h-2 w-2 rounded-[2px]", NOTE_MARK[type])} aria-hidden />
      {NOTE_LABEL[type]}
      {type === "hint" && tier ? <span className="font-normal">第 {tier} 層</span> : null}
    </span>
  );
}
