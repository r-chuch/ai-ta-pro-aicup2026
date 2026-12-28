import { Bug, CheckCircle2, CircleSlash, PanelLeft } from "lucide-react";
import { useCallback, useEffect, useId, useRef, useState } from "react";

import {
  useCloseThread,
  useCreateSession,
  usePatchSession,
  useSession,
  useSettings,
  useThread,
} from "@/api/hooks";
import type { Phase, Thread } from "@/api/types";
import { Badge, Button, ErrorBox, Select, Spinner } from "@/components/ui/primitives";
import { PHASES, PHASE_LABEL, t } from "@/i18n/zh-TW";
import { useUI } from "@/stores/ui";

import { NewQuestionGuide, WelcomePanel } from "./ChatGuide";
import { Composer } from "./Composer";
import { PendingItem, TurnItem } from "./Conversation";
import { SessionSidebar } from "./SessionSidebar";
import { ChunkDialog } from "./Sources";
import { useTurnStream } from "./useTurnStream";

const prefersReducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** 窄螢幕：工作階段列表改成從左邊滑出的抽屜，按背景或 Esc 關閉。 */
function SidebarDrawer({ open, onClose }: { open: boolean; onClose: () => void }) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div
      className="fixed inset-0 z-40 flex md:hidden"
      role="dialog"
      aria-modal="true"
      aria-label={t.chat.sidebarToggle}
    >
      <button
        type="button"
        className="absolute inset-0 bg-black/30"
        aria-label={t.common.close}
        onClick={onClose}
      />
      <SessionSidebar className="relative z-10 flex w-[min(20rem,85vw)] shadow-xl" onPicked={onClose} />
    </div>
  );
}

export function ChatPage() {
  const { sessionId, threadId, setSession, setThread, traceEnabled, toggleTrace, setDraftText } = useUI();
  const session = useSession(sessionId);
  const thread = useThread(threadId, traceEnabled);
  const settings = useSettings();
  const patchSession = usePatchSession();
  const closeThread = useCloseThread();
  const createSession = useCreateSession();
  const [chunkId, setChunkId] = useState<string | null>(null);
  const [drawer, setDrawer] = useState(false);
  const closeDrawer = useCallback(() => setDrawer(false), []);
  // 按「新問題」時記下當時的問題串；切到別的問題串（或新問題建立後）就自動離開這個模式
  const [newFrom, setNewFrom] = useState<string | null>(null);
  const composeNew = newFrom !== null && newFrom === (threadId ?? "");
  const bottomRef = useRef<HTMLDivElement>(null);
  const questionRef = useRef<HTMLTextAreaElement>(null);
  const phaseId = useId();

  const onThread = useCallback(
    (th: Thread) => {
      setNewFrom(null);
      setThread(th.id);
    },
    [setThread],
  );
  const { pending, busy, start, clear } = useTurnStream(traceEnabled, onThread);

  // 只用「目前選取的問題串」的資料：keepPreviousData（切換追蹤面板時不閃爍）在換問題串時會暫時留著上一個
  const current = threadId && thread.data?.id === threadId ? thread.data : null;
  // 已存進資料庫的那一輪出現後，就不必再顯示暫存畫面
  const turns = current?.turns ?? [];
  const pendingId = pending?.message?.turn_id;
  const pendingSaved = !!pendingId && turns.some((x) => x.id === pendingId);
  const belongsHere = pending ? pending.threadId === null || pending.threadId === threadId : false;
  const showPending = pending && belongsHere && !(pending.done && pendingSaved);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: prefersReducedMotion() ? "auto" : "smooth", block: "end" });
  }, [turns.length, pending?.status, pending?.message, pending?.error]);

  const startSession = () =>
    createSession.mutate(
      { title: "", phase: session.data?.current_phase ?? "task" },
      { onSuccess: (s) => setSession(s.id) },
    );

  if (!sessionId) {
    return (
      <div className="flex h-full">
        <SessionSidebar className="hidden md:flex" />
        <SidebarDrawer open={drawer} onClose={closeDrawer} />
        <div className="min-w-0 flex-1 overflow-y-auto">
          <WelcomePanel
            onStart={startSession}
            starting={createSession.isPending}
            onOpenList={() => setDrawer(true)}
          />
          <ErrorBox error={createSession.error} className="mx-auto max-w-2xl" />
        </div>
      </div>
    );
  }

  const phase: Phase = session.data?.current_phase ?? "task";
  const activeThread = composeNew ? null : current;
  const loadingThread = !!threadId && !composeNew && !activeThread && thread.isFetching;
  const requireThinking = settings.data ? Boolean(settings.data["tutor.require_thinking"]) : true;
  const closed = activeThread && activeThread.status !== "open";

  return (
    <div className="flex h-full">
      <SessionSidebar className="hidden md:flex" />
      <SidebarDrawer open={drawer} onClose={closeDrawer} />
      <section className="flex min-w-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-line bg-surface px-4 py-2.5">
          <Button
            size="icon"
            variant="ghost"
            className="md:hidden"
            onClick={() => setDrawer(true)}
            aria-label={t.chat.sidebarToggle}
          >
            <PanelLeft className="h-4 w-4" aria-hidden />
          </Button>
          <div className="min-w-36 flex-1">
            <h1 className="truncate text-base font-semibold text-ink">
              {activeThread ? activeThread.title : "新問題"}
            </h1>
            {activeThread && (
              <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-ink-3">
                {activeThread.status === "open" ? (
                  <Badge tone="accent">進行中</Badge>
                ) : (
                  <Badge tone={activeThread.status === "resolved" ? "success" : "neutral"}>
                    {activeThread.status === "resolved" ? "已解決" : "已結束"}
                  </Badge>
                )}
                <span>
                  {PHASE_LABEL[activeThread.phase]}階段・{turns.length} 輪
                </span>
              </div>
            )}
          </div>
          <div className="flex items-center gap-2">
            <label htmlFor={phaseId} className="text-sm font-medium text-ink-2">
              {t.chat.phaseLabel}
            </label>
            <Select
              id={phaseId}
              value={phase}
              onChange={(e) => patchSession.mutate({ id: sessionId, phase: e.target.value as Phase })}
              className="h-8 w-auto text-[13px]"
              disabled={busy || patchSession.isPending}
            >
              {PHASES.map((p) => (
                <option key={p} value={p}>
                  {PHASE_LABEL[p]}（{p}）
                </option>
              ))}
            </Select>
          </div>
          <Button
            size="sm"
            variant={traceEnabled ? "secondary" : "ghost"}
            onClick={toggleTrace}
            aria-pressed={traceEnabled}
            title="顯示每次嘗試的草稿、違規原因與 prompt 組成"
          >
            <Bug className="h-4 w-4" aria-hidden />
            <span className="sr-only sm:not-sr-only">{t.chat.trace}</span>
          </Button>
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto">
          <div className="mx-auto max-w-3xl space-y-8 px-4 py-6">
            {session.error && <ErrorBox error={session.error} />}
            {loadingThread && <Spinner />}
            <ErrorBox error={activeThread ? thread.error : null} onRetry={() => void thread.refetch()} />
            {!activeThread && !loadingThread && !showPending && (
              <NewQuestionGuide
                phase={phase}
                onPick={(q) => {
                  setDraftText(q);
                  questionRef.current?.focus();
                }}
              />
            )}
            {activeThread &&
              turns.map((turn) => (
                <TurnItem key={turn.id} turn={turn} trace={traceEnabled} onOpenChunk={setChunkId} />
              ))}
            {showPending && pending && (
              <PendingItem
                p={pending}
                trace={traceEnabled}
                currentTier={activeThread?.current_tier ?? 1}
                onOpenChunk={setChunkId}
              />
            )}
            {closed && !busy && (
              <div className="flex items-center justify-center gap-2 rounded-lg border border-dashed border-line px-4 py-3 text-sm text-ink-2">
                {activeThread.status === "resolved" ? (
                  <CheckCircle2 className="h-4 w-4 text-success" aria-hidden />
                ) : (
                  <CircleSlash className="h-4 w-4 text-ink-3" aria-hidden />
                )}
                {t.chat.threadClosed}
              </div>
            )}
            <div ref={bottomRef} />
          </div>
        </div>

        <Composer
          thread={activeThread}
          requireThinking={requireThinking}
          busy={busy}
          inputRef={questionRef}
          onAsk={(question, thinking) => {
            void start({ kind: "ask", sessionId, question, thinking, phase });
          }}
          onFollowup={(text, thinking) =>
            activeThread && void start({ kind: "followup", threadId: activeThread.id, text, thinking, phase })
          }
          onMoreHints={(thinking) =>
            activeThread && void start({ kind: "more_hints", threadId: activeThread.id, thinking })
          }
          onNewQuestion={() => {
            if (activeThread?.status === "open")
              closeThread.mutate({ id: activeThread.id, resolved: false, note: "開新問題" });
            clear();
            setNewFrom(threadId ?? "");
          }}
          onSolved={() => activeThread && closeThread.mutate({ id: activeThread.id, resolved: true })}
        />
        <ErrorBox error={closeThread.error ?? patchSession.error} className="mx-4 mb-3" />
      </section>
      <ChunkDialog chunkId={chunkId} onClose={() => setChunkId(null)} />
    </div>
  );
}
