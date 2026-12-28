import { MessageSquarePlus, StickyNote, X } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";

import { useConversation, useHistory, type AgentTurn } from "@/api/agent";
import { ApiError } from "@/api/client";
import { Button, ErrorBox, Spinner } from "@/components/ui/primitives";
import { ChunkDialog } from "@/features/chat/Sources";
import { AGENT_STATUS, STARTERS } from "@/i18n/agent";
import { cn } from "@/lib/utils";
import { useUI } from "@/stores/ui";

import { MessageBox } from "./MessageBox";
import { NotesPanel } from "./NotesPanel";
import { AssistantMessage, TopicDivider, UserMessage, Working } from "./TurnView";
import { isBusy, toSignals, toTurn, useTurns } from "./turnStore";

/** 助教把這句話當成同一題的追問時，學生可以更正成新問題。 */
function canCorrect(turn: AgentTurn): boolean {
  const s = turn.signals;
  return !!s && s.relation !== "new" && !turn.corrected && !["", "R1", "R2", "R3"].includes(s.rule);
}

const opensTopic = (turn: AgentTurn) =>
  !!turn.signals && turn.signals.rule !== "" && turn.signals.rule !== "R1" && turn.signals.relation !== "same";

/** 只捲動對話區。不用 scrollIntoView：它會連外層頁面一起捲。 */
function scrollToTop(box: HTMLElement | null, el: HTMLElement, gap = 24) {
  if (!box) return;
  box.scrollTo({ top: box.scrollTop + el.getBoundingClientRect().top - box.getBoundingClientRect().top - gap });
}

function Welcome({ busy, onSend }: { busy: boolean; onSend: (text: string) => void }) {
  const setDraft = useUI((s) => s.setChatDraft);
  const history = useHistory();
  const open = (history.data ?? [])
    .filter((r) => r.kind === "guide" && (r.status === "open" || r.status === "needs_help"))
    .slice(0, 3);
  return (
    <div className="mx-auto w-full max-w-2xl px-4 pb-10 pt-[12vh]">
      <h1 className="text-2xl font-semibold text-ink">你現在卡在哪一步？</h1>
      <p className="mb-5 mt-2 leading-relaxed text-ink-2">
        說說問題，也說說你的猜測。助教會先給方向；你說出想法或試過的結果，提示就會越來越具體。
      </p>
      <MessageBox busy={busy} onSend={onSend} autoFocus placeholder="例如：crack 的樣本很少，我猜要先補資料……" />
      <div className="mt-8 space-y-7">
        {open.length > 0 && (
          <section aria-label="還沒解決的問題">
            <h2 className="mb-1 text-sm font-medium text-ink-2">還沒解決的問題</h2>
            <ul className="divide-y divide-line border-y border-line">
              {open.map((r) => (
                <li key={r.thread_id}>
                  <Link
                    to={`/c/${r.session_id}`}
                    className="flex items-baseline justify-between gap-4 py-2.5 text-[15px] hover:text-accent-strong"
                  >
                    <span className="truncate">{r.title}</span>
                    <span className="shrink-0 text-[13px] text-ink-3">{r.topic_title ?? r.phase_label}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        )}
        <section aria-label="可以這樣問">
          <h2 className="mb-2 text-sm font-medium text-ink-2">可以這樣問</h2>
          <div className="flex flex-wrap gap-2">
            {STARTERS.map((q) => (
              <button
                key={q}
                type="button"
                onClick={() => {
                  setDraft(q);
                  document.getElementById("message-box")?.focus();
                }}
                className="rounded-full border border-line bg-surface px-3.5 py-1.5 text-left text-sm text-ink-2 hover:border-accent/50 hover:text-accent-strong"
              >
                {q}
              </button>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}

/** 回覆之後常用的三種說法：沒有「更多提示」按鈕，用說的就能讓助教調整層級。 */
function QuickReplies({ onSend }: { onSend: (text: string) => void }) {
  const setDraft = useUI((s) => s.setChatDraft);
  const cls =
    "rounded-full border border-line bg-surface px-3 py-1 text-[13px] text-ink-2 hover:border-accent/50 hover:text-accent-strong";
  return (
    <div className="mb-2 flex flex-wrap gap-1.5">
      <button type="button" className={cls} onClick={() => onSend("我還是不懂，可以再具體一點嗎？")}>
        還是不懂
      </button>
      <button
        type="button"
        className={cls}
        onClick={() => {
          setDraft("我試了");
          document.getElementById("message-box")?.focus();
        }}
      >
        我試過了，結果是……
      </button>
      <button type="button" className={cls} onClick={() => onSend("我解決了，謝謝！")}>
        解決了
      </button>
    </div>
  );
}

export function AssistantPage() {
  const { sessionId } = useParams();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { setChat, setChatDraft, notesOpen, toggleNotes } = useUI();
  const { pending, send, clear } = useTurns();
  const conv = useConversation(sessionId);
  const [chunkId, setChunkId] = useState<string | null>(null);
  const [drawer, setDrawer] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  const liveRef = useRef<HTMLDivElement>(null);
  const focusTurn = params.get("turn");

  // 進行中的這一輪屬於這個畫面嗎？（可能是在別的對話送出的）
  const mine = pending && pending.sessionId === (sessionId ?? null) ? pending : null;
  const waitingId = pending?.thread?.session_id;
  const startedHere = !sessionId && !!pending && !pending.done;

  // 新對話：後端建立好之後換到它的網址
  useEffect(() => {
    if (startedHere && waitingId) void navigate(`/c/${waitingId}`, { replace: true });
  }, [startedHere, waitingId, navigate]);
  useEffect(() => {
    if (sessionId) setChat(sessionId);
  }, [sessionId, setChat]);
  // 記住的對話已經不存在（例如換了資料庫）：回到新對話
  const missing = conv.error instanceof ApiError && conv.error.status === 404;
  useEffect(() => {
    if (!missing) return;
    setChat(null);
    void navigate("/", { replace: true });
  }, [missing, navigate, setChat]);

  const submit = useCallback(
    (text: string) => {
      setChatDraft("");
      void send({ text, sessionId: sessionId ?? null }).then((ok) => {
        if (!ok && !useUI.getState().chatDraft) setChatDraft(text); // 失敗時把文字還給學生
      });
    },
    [send, sessionId, setChatDraft],
  );

  const live = mine ? toTurn(mine) : null;
  const turns = (conv.data?.turns ?? [])
    .filter((t) => t.id !== live?.id)
    .map((t) => (mine?.corrects === t.id && !mine.error ? { ...t, corrected: true } : t));
  const latest = live ?? turns.at(-1);
  const busy = isBusy(pending);
  // 中途查事實時，側欄留在原本在做的主題
  const looking = mine?.signals?.rule === "R2" ? conv.data?.topic_id : null;
  const topicId = looking ?? mine?.signals?.topic ?? conv.data?.topic_id ?? null;

  // 開啟對話：捲到最後，或便利貼連過來的那一輪
  const loaded = conv.data?.id;
  useLayoutEffect(() => {
    if (!loaded) return;
    const el = focusTurn && document.getElementById(`turn-${focusTurn}`);
    if (el) scrollToTop(scroller.current, el, 80);
    else if (liveRef.current) scrollToTop(scroller.current, liveRef.current);
    else scroller.current?.scrollTo({ top: scroller.current.scrollHeight });
  }, [loaded, focusTurn]);
  // 送出新訊息：把它捲到畫面上方，回覆往下展開，不用再往上找開頭
  const sending = mine?.userText;
  useLayoutEffect(() => {
    if (sending && liveRef.current) scrollToTop(scroller.current, liveRef.current);
  }, [sending]);

  if (!sessionId && !mine) return <Welcome busy={busy} onSend={submit} />;

  return (
    <div className="flex h-full">
      <section aria-label="對話" className="flex min-w-0 flex-1 flex-col">
        <div className="flex h-12 shrink-0 items-center gap-2 border-b border-line px-4">
          <h1 className="min-w-0 flex-1 truncate text-[15px] font-medium text-ink">
            {conv.data?.title ?? mine?.thread?.session_title ?? "新對話"}
          </h1>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              clear();
              setChat(null);
              void navigate("/");
            }}
          >
            <MessageSquarePlus className="h-4 w-4" aria-hidden />
            新對話
          </Button>
          <Button size="sm" variant="ghost" className="lg:hidden" onClick={() => setDrawer(true)}>
            <StickyNote className="h-4 w-4" aria-hidden />
            便利貼
          </Button>
          <Button
            size="sm"
            variant="ghost"
            className="hidden lg:inline-flex"
            aria-pressed={notesOpen}
            onClick={toggleNotes}
          >
            <StickyNote className="h-4 w-4" aria-hidden />
            {notesOpen ? "收起便利貼" : "顯示便利貼"}
          </Button>
        </div>
        <div ref={scroller} className="relative min-h-0 flex-1 overflow-y-auto">
          <div className="mx-auto max-w-3xl space-y-5 px-4 py-6">
            {conv.isLoading && <Spinner />}
            {!missing && <ErrorBox error={conv.error} onRetry={() => void conv.refetch()} />}
            {turns.map((t) => (
              <div
                key={t.id}
                id={`turn-${t.id}`}
                className={cn(
                  "space-y-4",
                  t.id === focusTurn && "-mx-3 rounded-xl bg-accent-soft/50 px-3 py-3 ring-1 ring-accent/20",
                )}
              >
                {opensTopic(t) && t.signals && <TopicDivider signals={t.signals} />}
                <UserMessage text={t.user_text} />
                <AssistantMessage
                  turn={t}
                  onOpenChunk={setChunkId}
                  onCorrect={
                    t.id === latest?.id && !busy && canCorrect(t)
                      ? () => void send({ corrects: t.id, text: t.user_text, sessionId: sessionId! })
                      : undefined
                  }
                />
              </div>
            ))}
            {mine && (
              <div ref={liveRef} className="min-h-[calc(100dvh-20rem)] space-y-4" aria-live="polite">
                {mine.signals && live && opensTopic(live) && <TopicDivider signals={toSignals(mine.signals)} />}
                <UserMessage text={mine.userText} />
                {live ? (
                  <AssistantMessage
                    key={live.id}
                    turn={live}
                    animate
                    onOpenChunk={setChunkId}
                    onCorrect={
                      mine.done && canCorrect(live)
                        ? () => void send({ corrects: live.id, text: live.user_text, sessionId: sessionId! })
                        : undefined
                    }
                  />
                ) : mine.error ? (
                  <ErrorBox error={new ApiError(0, mine.error.code, mine.error.message, mine.error.hint)} />
                ) : (
                  <Working>{mine.status ? AGENT_STATUS[mine.status.phase] : "判讀你說的內容"}……</Working>
                )}
              </div>
            )}
          </div>
        </div>
        <div className="shrink-0 pb-4 pt-1">
          <div className="mx-auto max-w-3xl px-4">
            {!busy && latest?.signals && !["", "R1", "R2", "R3"].includes(latest.signals.rule) && (
              <QuickReplies onSend={submit} />
            )}
            <MessageBox
              busy={busy}
              onSend={submit}
              autoFocus={!focusTurn}
              placeholder="說說你的想法、試過的結果，或哪裡還不懂"
            />
            <p className="mt-1.5 text-center text-xs text-ink-3">
              <span className="hidden sm:inline">Enter 送出，Shift＋Enter 換行。</span>助教只給提示，程式要由你完成；規則請以官方公告為準。
            </p>
          </div>
        </div>
      </section>
      {notesOpen && <NotesPanel topicId={topicId} className="hidden w-80 shrink-0 border-l border-line lg:flex" />}
      {drawer && (
        <div className="fixed inset-0 z-40 flex justify-end lg:hidden" role="dialog" aria-modal="true" aria-label="便利貼">
          <button type="button" className="absolute inset-0 bg-black/30" aria-label="關閉" onClick={() => setDrawer(false)} />
          <div className="relative flex w-[min(22rem,88vw)] flex-col bg-surface shadow-xl">
            <Button
              size="icon"
              variant="ghost"
              className="absolute right-2 top-2 z-10"
              aria-label="關閉"
              onClick={() => setDrawer(false)}
            >
              <X className="h-4 w-4" />
            </Button>
            <NotesPanel topicId={topicId} className="flex-1 pt-8" />
          </div>
        </div>
      )}
      <ChunkDialog chunkId={chunkId} onClose={() => setChunkId(null)} />
    </div>
  );
}
