import { Check, Circle, Loader2, PenLine, ThumbsDown, ThumbsUp } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";

import { ApiError } from "@/api/client";

import { useFeedback } from "@/api/hooks";
import type { CheckSummary, GateKind, Tier, Turn, TurnKind } from "@/api/types";
import { Markdown } from "@/components/Markdown";
import { Badge, Button, ErrorBox } from "@/components/ui/primitives";
import { STATUS_LABEL, TIER_LABEL, t } from "@/i18n/zh-TW";
import { cn, fmtTime } from "@/lib/utils";

import { SourceList } from "./Sources";
import { TracePanel } from "./TracePanel";
import type { PendingTurn } from "./useTurnStream";

const KIND_LABEL: Record<TurnKind, string> = { ask: "提問", followup: "追問", more_hints: "更多提示" };

export function TierBadge({ tier }: { tier: Tier }) {
  return (
    <Badge tone="accent" title={`第 ${tier} 層：${TIER_LABEL[tier]}`}>
      Tier {tier}／3・{TIER_LABEL[tier]}
    </Badge>
  );
}

function CheckBadges({
  check,
  gated,
  gate,
}: {
  check: Pick<CheckSummary, "rewritten" | "fallback">;
  gated: boolean;
  gate?: GateKind | null;
}) {
  return (
    <>
      {gated && gate === "integrity" && (
        <Badge tone="warning" title="這個請求違反競賽規則，回覆是固定的規則說明（沒有呼叫模型）">
          {t.chat.gatedIntegrity}
        </Badge>
      )}
      {gated && gate !== "integrity" && <Badge tone="warning">{t.chat.gated}</Badge>}
      {check.rewritten && !check.fallback && (
        <Badge
          tone="info"
          title="前一次生成的回覆違反規則（例如程式碼太長、編造數字、照抄參考資料），已重新回答；被擋下的草稿可在「追蹤」裡看到"
        >
          {t.chat.rewritten}
        </Badge>
      )}
      {check.fallback && (
        <Badge tone="warning" title="重答仍不符合規則，改用固定的提示樣板">
          {t.chat.fallback}
        </Badge>
      )}
    </>
  );
}

function UserBubble({ kind, text, thinking }: { kind: TurnKind; text: string; thinking: string | null }) {
  return (
    <div className="flex justify-end">
      <div className="max-w-[85%] rounded-lg rounded-tr-sm bg-accent-soft px-4 py-2.5">
        {kind === "more_hints" ? (
          <p className="text-sm font-medium text-accent-strong">（按了「更多提示」）</p>
        ) : (
          <p className="whitespace-pre-wrap text-[15px] leading-relaxed text-ink">{text}</p>
        )}
        {thinking && (
          <p className="mt-1.5 flex gap-1.5 border-t border-accent/15 pt-1.5 text-[13px] text-ink-2">
            <PenLine className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
            <span className="whitespace-pre-wrap">{thinking}</span>
          </p>
        )}
      </div>
    </div>
  );
}

/** 打字效果：回覆早已完整通過檢查，只是逐步顯示。 */
function useTypewriter(text: string, enabled: boolean): [string, boolean] {
  const [animate] = useState(() => enabled && !window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  const [n, setN] = useState(animate ? 0 : text.length);
  useEffect(() => {
    if (!animate) return;
    const step = Math.max(2, Math.ceil(text.length / 120));
    const id = window.setInterval(() => {
      setN((v) => {
        if (v + step >= text.length) {
          window.clearInterval(id);
          return text.length;
        }
        return v + step;
      });
    }, 16);
    return () => window.clearInterval(id);
  }, [text, animate]);
  const shown = animate ? n : text.length;
  return [text.slice(0, shown), shown < text.length];
}

function AssistantBubble({
  text,
  tier,
  gated,
  gate,
  check,
  footer,
  animate,
  meta,
  onCite,
}: {
  text: string;
  tier: Tier;
  gated: boolean;
  gate?: GateKind | null;
  check: Pick<CheckSummary, "rewritten" | "fallback">;
  footer?: ReactNode;
  animate?: boolean;
  meta?: string;
  onCite?: (n: number) => void;
}) {
  const [shown, typing] = useTypewriter(text, !!animate);
  return (
    <div className="max-w-[92%]">
      <div className="mb-1 flex flex-wrap items-center gap-1.5">
        <span className="text-xs font-semibold text-ink-2">AI TA</span>
        {!gated && <TierBadge tier={tier} />}
        <CheckBadges check={check} gated={gated} gate={gate} />
        {meta && <span className="text-xs text-ink-3">{meta}</span>}
      </div>
      <div className="rounded-lg rounded-tl-sm border border-line bg-surface px-4 py-3 shadow-xs">
        <Markdown
          text={shown}
          className={cn(typing && "typing-caret")}
          onCite={typing ? undefined : onCite}
        />
        {!typing && footer}
      </div>
    </div>
  );
}

function Feedback({ turnId }: { turnId: string }) {
  const fb = useFeedback();
  const [rating, setRating] = useState<1 | -1 | null>(null);
  const send = (r: 1 | -1) => {
    setRating(r);
    fb.mutate({ turnId, rating: r });
  };
  return (
    <div className="mt-3 flex items-center gap-1 border-t border-line pt-2 text-ink-3">
      <span className="mr-1 text-xs">{t.chat.feedbackAsk}</span>
      <Button
        size="icon"
        variant="ghost"
        aria-label={t.chat.feedbackUp}
        aria-pressed={rating === 1}
        className={cn(rating === 1 && "text-success")}
        onClick={() => send(1)}
      >
        <ThumbsUp className="h-4 w-4" />
      </Button>
      <Button
        size="icon"
        variant="ghost"
        aria-label={t.chat.feedbackDown}
        aria-pressed={rating === -1}
        className={cn(rating === -1 && "text-danger")}
        onClick={() => send(-1)}
      >
        <ThumbsDown className="h-4 w-4" />
      </Button>
      {fb.isSuccess && (
        <span className="text-xs text-success" role="status">
          {t.chat.feedbackThanks}
        </span>
      )}
    </div>
  );
}

export function TurnItem({
  turn,
  trace,
  onOpenChunk,
}: {
  turn: Turn;
  trace: boolean;
  onOpenChunk: (id: string) => void;
}) {
  const [hl, setHl] = useState<number | null>(null);
  const cite = (n: number) => {
    setHl(n);
    const ref = turn.retrieved.find((r) => r.rank === n);
    if (ref) onOpenChunk(ref.chunk_id);
  };
  return (
    <div className="space-y-3">
      <UserBubble kind={turn.kind} text={turn.user_text} thinking={turn.user_thinking} />
      <AssistantBubble
        text={turn.assistant_text}
        tier={turn.tier}
        gated={turn.gated}
        gate={turn.gate}
        check={{ rewritten: turn.rewritten, fallback: turn.fallback_used }}
        meta={`${KIND_LABEL[turn.kind]}・${fmtTime(turn.created_at)}`}
        onCite={cite}
        footer={
          <>
            {!turn.gated && <SourceList refs={turn.retrieved} highlight={hl} onOpen={onOpenChunk} />}
            {trace && !turn.gated && <TracePanel stored={turn.attempts} turn={turn} />}
            {!turn.gated && <Feedback turnId={turn.id} />}
          </>
        }
      />
    </div>
  );
}

const STEPS = ["retrieving", "generating", "checking"] as const;

export function PendingItem({
  p,
  trace,
  currentTier,
  onOpenChunk,
}: {
  p: PendingTurn;
  trace: boolean;
  currentTier: Tier;
  onOpenChunk: (id: string) => void;
}) {
  const [hl, setHl] = useState<number | null>(null);
  const m = p.message;
  const cite = (n: number) => {
    setHl(n);
    const c = p.sources?.chunks.find((x) => x.n === n);
    if (c) onOpenChunk(c.chunk_id);
  };
  return (
    <div className="space-y-3">
      <UserBubble kind={p.kind} text={p.userText} thinking={p.thinking || null} />
      {m ? (
        <AssistantBubble
          text={m.text}
          tier={m.tier}
          gated={m.gated}
          gate={m.gate}
          check={m.check}
          animate
          onCite={cite}
          footer={
            <>
              {!m.gated && p.sources && (
                <SourceList
                  cards={p.sources.chunks}
                  lowConfidence={p.sources.low_confidence}
                  highlight={hl}
                  onOpen={onOpenChunk}
                />
              )}
              {trace && <TracePanel attempts={p.attempts} turnTrace={p.traceTurn} />}
              {p.done && !m.gated && <Feedback turnId={m.turn_id} />}
            </>
          }
        />
      ) : p.error ? (
        <ErrorBox
          error={new ApiError(0, p.error.code, p.error.message, p.error.hint)}
          className="max-w-[92%]"
        />
      ) : (
        <div className="max-w-[92%]">
          <div className="mb-1 flex items-center gap-1.5">
            <span className="text-xs font-semibold text-ink-2">AI TA</span>
            <TierBadge
              tier={p.kind === "more_hints" ? (Math.min(3, currentTier + 1) as Tier) : currentTier}
            />
          </div>
          <div
            className="rounded-lg rounded-tl-sm border border-line bg-surface px-4 py-3"
            aria-live="polite"
          >
            <div className="flex items-center gap-2 text-sm text-ink-2">
              <Loader2 className="h-4 w-4 animate-spin text-accent" aria-hidden />
              {p.status ? STATUS_LABEL[p.status.phase] : "送出中"}
              {p.status?.attempt && p.status.attempt > 1 ? `（第 ${p.status.attempt} 次）` : ""}
            </div>
            <ol className="mt-2.5 flex flex-wrap items-center gap-x-1 gap-y-1 text-xs" aria-label="處理進度">
              {STEPS.map((s, i) => {
                const cur = p.status?.phase === "rewriting" ? "generating" : p.status?.phase;
                const idx = STEPS.indexOf(cur as (typeof STEPS)[number]);
                const mine = STEPS.indexOf(s);
                const state = idx > mine ? "done" : idx === mine ? "current" : "todo";
                return (
                  <li
                    key={s}
                    className="flex items-center gap-1"
                    aria-current={state === "current" ? "step" : undefined}
                  >
                    {i > 0 && <span className="mx-1 h-px w-4 bg-line-strong" aria-hidden />}
                    {state === "done" && <Check className="h-3.5 w-3.5 text-success" aria-hidden />}
                    {state === "current" && (
                      <Loader2 className="h-3.5 w-3.5 animate-spin text-accent" aria-hidden />
                    )}
                    {state === "todo" && <Circle className="h-3.5 w-3.5 text-ink-3" aria-hidden />}
                    <span className={cn(state === "todo" ? "text-ink-3" : "font-medium text-ink-2")}>
                      {STATUS_LABEL[s].replace("中", "")}
                    </span>
                  </li>
                );
              })}
            </ol>
            <p className="mt-2 text-xs leading-relaxed text-ink-3">{t.chat.waitNote}</p>
            {p.sources && (
              <SourceList
                cards={p.sources.chunks}
                lowConfidence={p.sources.low_confidence}
                onOpen={onOpenChunk}
              />
            )}
            {trace && <TracePanel attempts={p.attempts} turnTrace={p.traceTurn} />}
          </div>
        </div>
      )}
    </div>
  );
}
