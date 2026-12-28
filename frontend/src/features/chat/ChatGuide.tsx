// 對話頁的引導：三層提示的進度條、第一次使用的歡迎說明、新問題的提問步驟與範例問題。
import { Check, MessageSquarePlus, PanelLeft, Sparkles } from "lucide-react";

import type { Phase, Tier } from "@/api/types";
import { Button } from "@/components/ui/primitives";
import { EXAMPLE_QUESTIONS, PHASE_LABEL, TIER_HINT, TIER_LABEL, t } from "@/i18n/zh-TW";
import { cn } from "@/lib/utils";

const TIERS: Tier[] = [1, 2, 3];

/** 三層提示的進度：已經過的打勾、目前這層實心、還沒到的空心。 */
export function TierSteps({ tier }: { tier: Tier }) {
  return (
    <ol aria-label={t.chat.tierLabel} className="flex items-center">
      {TIERS.map((n, i) => {
        const done = n < tier;
        const cur = n === tier;
        return (
          <li key={n} className="flex items-center" aria-current={cur ? "step" : undefined}>
            {i > 0 && (
              <span
                className={cn("mx-1 h-0.5 w-3 rounded-full sm:w-5", n <= tier ? "bg-accent" : "bg-line")}
                aria-hidden
              />
            )}
            <span
              className={cn(
                "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium",
                cur && "border-accent bg-accent text-white",
                done && "border-accent/30 bg-accent-soft text-accent-strong",
                !cur && !done && "border-line bg-surface text-ink-3",
              )}
            >
              {done ? <Check className="h-3 w-3" aria-hidden /> : <span className="tabular-nums">{n}</span>}
              {TIER_LABEL[n]}
              <span className="sr-only">{cur ? "（目前）" : done ? "（已經過）" : ""}</span>
            </span>
          </li>
        );
      })}
    </ol>
  );
}

/** 三層各給什麼：歡迎畫面與新問題畫面共用。 */
function TierLadder() {
  return (
    <ol className="grid gap-2 sm:grid-cols-3">
      {TIERS.map((n) => (
        <li key={n} className="rounded-lg border border-line bg-surface px-3.5 py-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-ink">
            <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-accent-soft text-xs font-semibold text-accent-strong">
              {n}
            </span>
            {TIER_LABEL[n]}
          </div>
          <p className="mt-1.5 text-[13px] leading-relaxed text-ink-2">{TIER_HINT[n]}</p>
        </li>
      ))}
    </ol>
  );
}

/** 還沒選工作階段：說明 TA 怎麼運作，並直接給一個開始的按鈕。 */
export function WelcomePanel({
  onStart,
  starting,
  onOpenList,
}: {
  onStart: () => void;
  starting: boolean;
  onOpenList: () => void;
}) {
  return (
    <div className="mx-auto max-w-2xl space-y-6 px-4 py-10">
      <div>
        <h1 className="text-2xl font-semibold text-ink">{t.chat.welcomeTitle}</h1>
        <p className="mt-2 text-base leading-relaxed text-ink-2">{t.chat.welcomeBody}</p>
      </div>
      <TierLadder />
      <div className="flex flex-wrap items-center gap-3">
        <Button onClick={onStart} loading={starting}>
          <MessageSquarePlus className="h-4 w-4" aria-hidden />
          {t.chat.welcomeStart}
        </Button>
        <Button variant="outline" className="md:hidden" onClick={onOpenList}>
          <PanelLeft className="h-4 w-4" aria-hidden />
          {t.chat.sidebarToggle}
        </Button>
        <span className="hidden text-sm text-ink-3 md:inline">{t.chat.pickSession}</span>
      </div>
    </div>
  );
}

/** 新問題（還沒送出）：提問步驟、三層說明、這個階段的範例問題。 */
export function NewQuestionGuide({ phase, onPick }: { phase: Phase; onPick: (q: string) => void }) {
  return (
    <div className="space-y-6">
      <p className="text-base leading-relaxed text-ink-2">{t.chat.emptyThread}</p>
      <section className="rounded-lg border border-line bg-surface px-4 py-3.5">
        <h2 className="text-sm font-semibold text-ink">{t.chat.howTitle}</h2>
        <ol className="mt-2 space-y-1.5">
          {t.chat.howSteps.map((s, i) => (
            <li key={s} className="flex gap-2.5 text-sm leading-relaxed text-ink-2">
              <span className="mt-0.5 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-surface-2 text-xs font-semibold text-ink-2">
                {i + 1}
              </span>
              {s}
            </li>
          ))}
        </ol>
      </section>
      <TierLadder />
      <section>
        <div className="flex flex-wrap items-baseline gap-x-2">
          <h2 className="flex items-center gap-1.5 text-sm font-semibold text-ink">
            <Sparkles className="h-4 w-4 text-accent" aria-hidden />
            {t.chat.examplesTitle}
          </h2>
          <span className="text-xs text-ink-3">
            「{PHASE_LABEL[phase]}」階段・{t.chat.examplesHint}
          </span>
        </div>
        <ul className="mt-2 flex flex-wrap gap-2">
          {EXAMPLE_QUESTIONS[phase].map((q) => (
            <li key={q}>
              <button
                type="button"
                onClick={() => onPick(q)}
                className="rounded-full border border-line bg-surface px-3.5 py-1.5 text-left text-sm text-ink-2 transition-colors hover:border-accent/50 hover:bg-accent-soft hover:text-accent-strong"
              >
                {q}
              </button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
