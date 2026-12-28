import { CheckCircle2, Lightbulb, Plus, Send, TriangleAlert } from "lucide-react";
import { useId, type KeyboardEvent, type Ref } from "react";

import type { Thread } from "@/api/types";
import { Button, Label, Textarea } from "@/components/ui/primitives";
import { TIER_HINT, TIER_LABEL, t } from "@/i18n/zh-TW";
import { useUI } from "@/stores/ui";

import { TierSteps } from "./ChatGuide";

// 輸入框高度跟著內容長，最少 2 行、最多約 8 行（不支援 field-sizing 的瀏覽器維持 rows）
const autoGrow = "field-sizing-content min-h-[4.25rem] max-h-52 text-[15px]";

/**
 * 輸入區。兩種模式：
 * - 沒有進行中的問題串：「問題」＋「我的想法」→ 新問題（Tier 1）
 * - 問題串進行中：追問（維持層級）＋ 更多提示／新問題／我解決了
 * 草稿存在 UI store，切頁面或重新整理都不會不見。
 */
export function Composer({
  thread,
  requireThinking,
  busy,
  inputRef,
  onAsk,
  onFollowup,
  onMoreHints,
  onNewQuestion,
  onSolved,
}: {
  thread: Thread | null;
  requireThinking: boolean;
  busy: boolean;
  inputRef?: Ref<HTMLTextAreaElement>;
  onAsk: (question: string, thinking: string) => void;
  onFollowup: (text: string, thinking: string) => void;
  onMoreHints: (thinking: string) => void;
  onNewQuestion: () => void;
  onSolved: () => void;
}) {
  const { draftText: text, draftThinking: thinking, setDraftText, setDraftThinking, clearDraft } = useUI();
  const ids = { text: useId(), thinking: useId(), help: useId() };
  const open = thread?.status === "open";
  const tier = thread?.current_tier ?? 1;
  const atMax = tier >= 3;
  const needThinking = requireThinking && !thinking.trim();
  const warnThinking = needThinking && text.trim().length > 0;
  const canSend = !busy && text.trim().length > 0;

  const submit = () => {
    if (!canSend) return;
    if (open) onFollowup(text.trim(), thinking.trim());
    else onAsk(text.trim(), thinking.trim());
    clearDraft();
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key !== "Enter" || !(e.ctrlKey || e.metaKey)) return;
    e.preventDefault();
    // 中文輸入法選字時的 Enter 是「確認選字」，不是送出
    if (e.nativeEvent.isComposing) return;
    submit();
  };
  const next = (atMax ? 3 : tier + 1) as 1 | 2 | 3;

  return (
    <div className="border-t border-line bg-surface px-4 pb-3 pt-3">
      <div className="mx-auto max-w-5xl">
        {open && (
          <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-2">
            <div className="flex items-center gap-2">
              <span className="text-xs font-medium text-ink-3">{t.chat.tierLabel}</span>
              <TierSteps tier={tier} />
            </div>
            <p className="min-w-48 flex-1 text-xs leading-relaxed text-ink-3">
              {atMax ? t.chat.moreHintsMax : `「更多提示」會進到「${TIER_LABEL[next]}」：${TIER_HINT[next]}`}
            </p>
            <div className="flex flex-wrap gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={busy || atMax}
                onClick={() => {
                  onMoreHints(thinking.trim());
                  setDraftThinking("");
                }}
              >
                <Lightbulb className="h-4 w-4 text-warning" aria-hidden />
                {t.chat.moreHints}
              </Button>
              <Button variant="outline" size="sm" disabled={busy} onClick={onNewQuestion}>
                <Plus className="h-4 w-4" aria-hidden />
                {t.chat.newQuestion}
              </Button>
              <Button variant="outline" size="sm" disabled={busy} onClick={onSolved}>
                <CheckCircle2 className="h-4 w-4 text-success" aria-hidden />
                {t.chat.solved}
              </Button>
            </div>
          </div>
        )}
        <div className="grid gap-x-3 gap-y-2 md:grid-cols-2 lg:grid-cols-[1fr_1fr_auto]">
          <div>
            <Label htmlFor={ids.text}>{open ? "追問" : t.chat.question}</Label>
            <Textarea
              ref={inputRef}
              id={ids.text}
              rows={2}
              value={text}
              onChange={(e) => setDraftText(e.target.value)}
              onKeyDown={onKey}
              placeholder={open ? t.chat.followupPlaceholder : t.chat.questionPlaceholder}
              disabled={busy}
              className={autoGrow}
            />
          </div>
          <div>
            <Label htmlFor={ids.thinking} className="flex items-center gap-1.5">
              {t.chat.thinking}
              {requireThinking && (
                <span className="rounded bg-warning-soft px-1.5 py-px text-[11px] font-medium text-warning">
                  {t.chat.required}
                </span>
              )}
            </Label>
            <Textarea
              id={ids.thinking}
              rows={2}
              value={thinking}
              onChange={(e) => setDraftThinking(e.target.value)}
              onKeyDown={onKey}
              placeholder={t.chat.thinkingPlaceholder}
              disabled={busy}
              aria-describedby={ids.help}
              aria-invalid={warnThinking || undefined}
              className={autoGrow}
            />
            <p
              id={ids.help}
              role={warnThinking ? "status" : undefined}
              className={
                warnThinking
                  ? "mt-1 flex items-start gap-1 text-xs font-medium text-warning"
                  : "mt-1 text-xs leading-relaxed text-ink-3"
              }
            >
              {warnThinking && <TriangleAlert className="mt-px h-3.5 w-3.5 shrink-0" aria-hidden />}
              {warnThinking ? t.chat.thinkingRequired : t.chat.thinkingHelp}
            </p>
          </div>
          <div className="flex flex-wrap items-center justify-end gap-x-3 gap-y-1 md:col-span-2 lg:col-span-1 lg:flex-col lg:items-end lg:justify-end lg:pb-5">
            <span className="hidden text-xs text-ink-3 sm:inline">
              {t.chat.sendHintPrefix} <kbd>Ctrl</kbd> + <kbd>Enter</kbd> {t.chat.sendHintSuffix}
            </span>
            <Button onClick={submit} disabled={!canSend} loading={busy}>
              <Send className="h-4 w-4" aria-hidden />
              {t.chat.send}
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
