import { BookOpen, ChevronDown, CornerUpLeft, Loader2, ThumbsDown, ThumbsUp } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router";

import type { AgentTurn, Note, TurnSignals } from "@/api/agent";
import { useFeedback } from "@/api/hooks";
import type { RetrievedRef } from "@/api/types";
import { Markdown } from "@/components/Markdown";
import { NOTE_PAPER, NoteTag } from "@/components/NoteTag";
import { INTENT_LABEL } from "@/i18n/agent";
import { cn, fmtTime } from "@/lib/utils";

import { TierMeter } from "./TierMeter";

const reducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** 打字效果：回覆早已通過檢查，只是逐步顯示。 */
function useTypewriter(text: string, enabled: boolean): [string, boolean] {
  const [animate] = useState(() => enabled && !reducedMotion());
  const [n, setN] = useState(animate ? 0 : text.length);
  useEffect(() => {
    if (!animate) return;
    const step = Math.max(2, Math.ceil(text.length / 70));
    const id = window.setInterval(() => {
      setN((v) => {
        if (v + step >= text.length) window.clearInterval(id);
        return Math.min(text.length, v + step);
      });
    }, 16);
    return () => window.clearInterval(id);
  }, [text, animate]);
  const shown = animate ? n : text.length;
  return [text.slice(0, shown), shown < text.length];
}

export function UserMessage({ text }: { text: string }) {
  return (
    <div className="flex justify-end">
      <p className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-accent-soft px-4 py-2.5 leading-relaxed text-ink [overflow-wrap:anywhere]">
        {text}
      </p>
    </div>
  );
}

/** 換到另一題時的分隔線，讓學生知道助教把這句話當成哪個主題。 */
export function TopicDivider({ signals }: { signals: TurnSignals }) {
  return (
    <div className="flex items-center gap-3 pt-2 text-[13px] text-ink-3">
      <span className="h-px flex-1 bg-line" aria-hidden />
      <span>
        {signals.relation === "return" ? "回到之前的問題" : "新問題"}
        {signals.topic_id && (
          <>
            ：
            <Link to={`/map/${signals.topic_id}`} className="text-ink-2 hover:text-accent-strong hover:underline">
              {signals.topic_title}
            </Link>
          </>
        )}
      </span>
      <span className="h-px flex-1 bg-line" aria-hidden />
    </div>
  );
}

function Header({ turn }: { turn: AgentTurn }) {
  const [open, setOpen] = useState(false);
  const s = turn.signals;
  if (!s) return null;
  const label = INTENT_LABEL[s.intent];
  const guided = !label && s.rule !== "";
  if (!guided && !label) return null;
  return (
    <div className="mb-1.5">
      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
        {guided ? (
          <TierMeter tier={turn.tier} />
        ) : (
          <span className={cn("text-[13px] font-medium", s.intent === "violation" ? "text-warning" : "text-ink-2")}>
            {label}
          </span>
        )}
        {guided && <span className="text-[13px] text-ink-2">{s.reason}</span>}
        {s.why.length > 0 && (
          <button
            type="button"
            aria-expanded={open}
            onClick={() => setOpen((v) => !v)}
            className="inline-flex items-center gap-0.5 rounded text-xs text-ink-3 hover:text-ink"
          >
            判斷依據
            <ChevronDown className={cn("h-3.5 w-3.5 transition-transform", open && "rotate-180")} aria-hidden />
          </button>
        )}
      </div>
      {open && (
        <ul className="mt-1.5 space-y-0.5 border-l-2 border-line pl-3 text-[13px] leading-relaxed text-ink-2">
          {s.why.map((w) => (
            <li key={w}>{w}</li>
          ))}
          {s.rule && <li>套用規則 {s.rule}</li>}
          {turn.rewritten && <li>第一次寫的回覆沒通過檢查，已經重寫</li>}
          {turn.fallback && <li>模型寫的回覆都沒通過檢查，改用講義內容組成</li>}
        </ul>
      )}
    </div>
  );
}

function Sources({ refs, onOpen }: { refs: RetrievedRef[]; onOpen: (chunkId: string) => void }) {
  if (!refs.length) return null;
  // 同一節被切成兩段時合併成一項，編號仍對得上文中的引用
  const groups = new Map<string, RetrievedRef[]>();
  for (const r of refs) {
    const label = r.section_path.split(" > ").at(-1) || r.doc_title;
    groups.set(label, [...(groups.get(label) ?? []), r]);
  }
  return (
    <div className="mt-3 flex flex-wrap items-center gap-1.5 text-[13px]">
      <BookOpen className="h-3.5 w-3.5 text-ink-3" aria-hidden />
      <span className="sr-only">參考來源</span>
      {[...groups].map(([label, rs]) => (
        <button
          key={label}
          type="button"
          title={rs[0]!.section_path}
          onClick={() => onOpen(rs[0]!.chunk_id)}
          className="max-w-64 truncate rounded-md border border-line bg-surface px-2 py-0.5 text-ink-2 hover:border-accent/50 hover:text-accent-strong"
        >
          {rs.map((r) => r.rank).join("、")} {label}
        </button>
      ))}
    </div>
  );
}

/** 這一輪貼到學習地圖的便利貼。 */
function NewNotes({ notes }: { notes: Note[] }) {
  if (!notes.length) return null;
  return (
    <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
      <span className="text-xs text-ink-3">貼到學習地圖</span>
      {notes.map((n) => (
        <Link
          key={n.id}
          to={`/map/${n.topic_id}`}
          className={cn(
            "flex max-w-72 items-center gap-2 rounded px-2 py-1 text-xs shadow-xs hover:brightness-97",
            NOTE_PAPER[n.type],
          )}
        >
          <NoteTag type={n.type} />
          <span className="truncate">{n.text}</span>
        </Link>
      ))}
    </div>
  );
}

function Feedback({ turnId }: { turnId: string }) {
  const fb = useFeedback();
  const [rating, setRating] = useState<1 | -1 | null>(null);
  const button = (r: 1 | -1, label: string, Icon: typeof ThumbsUp) => (
    <button
      type="button"
      aria-label={label}
      aria-pressed={rating === r}
      onClick={() => {
        setRating(r);
        fb.mutate({ turnId, rating: r });
      }}
      className={cn(
        "rounded p-1 text-ink-3 hover:bg-surface-2 hover:text-ink",
        rating === r && (r === 1 ? "text-success" : "text-danger"),
      )}
    >
      <Icon className="h-4 w-4" aria-hidden />
    </button>
  );
  return (
    <span className="inline-flex items-center gap-0.5">
      {button(1, "這個回覆有幫助", ThumbsUp)}
      {button(-1, "這個回覆沒幫助", ThumbsDown)}
      {fb.isSuccess && (
        <span className="ml-1 text-xs text-ink-3" role="status">
          已記錄
        </span>
      )}
    </span>
  );
}

export function AssistantMessage({
  turn,
  animate = false,
  onOpenChunk,
  onCorrect,
}: {
  turn: AgentTurn;
  animate?: boolean;
  onOpenChunk: (id: string) => void;
  /** 有給才顯示「這是新問題」：只有最新一輪、而且助教當成接續時 */
  onCorrect?: () => void;
}) {
  const [text, typing] = useTypewriter(turn.assistant_text, animate);
  const cite = (n: number) => {
    const ref = turn.sources.find((r) => r.rank === n);
    if (ref) onOpenChunk(ref.chunk_id);
  };
  return (
    <div className={cn(turn.corrected && "opacity-60")}>
      <Header turn={turn} />
      <div className="rounded-2xl rounded-tl-md border border-line bg-surface px-4 py-3 shadow-xs">
        <Markdown text={text} className={cn(typing && "typing-caret")} onCite={typing ? undefined : cite} />
        {!typing && <Sources refs={turn.sources} onOpen={onOpenChunk} />}
      </div>
      {!typing && (
        <>
          <NewNotes notes={turn.notes} />
          <div className="mt-1 flex flex-wrap items-center gap-x-3 text-xs text-ink-3">
            <Feedback turnId={turn.id} />
            {turn.created_at && <time dateTime={turn.created_at}>{fmtTime(turn.created_at)}</time>}
            {turn.corrected && <span>已改成新問題，重新回答</span>}
            {onCorrect && (
              <button
                type="button"
                onClick={onCorrect}
                title="助教把這句話當成同一題的追問。如果其實是新的問題，按這裡重新回答。"
                className="inline-flex items-center gap-1 rounded hover:text-ink hover:underline"
              >
                <CornerUpLeft className="h-3.5 w-3.5" aria-hidden />
                這是新問題
              </button>
            )}
          </div>
        </>
      )}
    </div>
  );
}

export function Working({ children }: { children: ReactNode }) {
  return (
    <div className="flex items-center gap-2.5 px-1 py-2 text-sm text-ink-2" role="status">
      <Loader2 className="h-4 w-4 animate-spin text-accent" aria-hidden />
      {children}
    </div>
  );
}
