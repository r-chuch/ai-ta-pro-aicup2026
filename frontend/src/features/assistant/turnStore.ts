// 進行中的一輪。放在 store 而不是元件裡：等待回覆時切到學習地圖再回來，進度還在。
import { create } from "zustand";

import {
  invalidateAgent,
  type AgentEvent,
  type AgentTurn,
  type Note,
  type SignalsEvent,
  type ThreadEvent,
  type TurnSignals,
} from "@/api/agent";
import { queryClient } from "@/api/queryClient";
import { postSSE } from "@/api/sse";
import type { ErrorEvent, MessageEvent, SourcesEvent, StatusEvent } from "@/api/types";

export interface PendingTurn {
  /** 送出時所在的對話；新對話在收到 thread 事件前是 null */
  sessionId: string | null;
  userText: string;
  /** 更正「這是新問題」時，被更正的那一輪 */
  corrects: string | null;
  thread: ThreadEvent | null;
  signals: SignalsEvent | null;
  status: StatusEvent | null;
  sources: SourcesEvent | null;
  message: MessageEvent | null;
  notes: Note[];
  error: ErrorEvent | null;
  done: boolean;
}

export type Send = { text: string; sessionId: string | null } | { corrects: string; text: string; sessionId: string };

/** 收到一個事件後的新狀態（純函式，方便測試）。 */
export function applyEvent(p: PendingTurn, ev: AgentEvent): PendingTurn {
  switch (ev.event) {
    case "thread":
      return { ...p, thread: ev.data, sessionId: ev.data.session_id };
    case "signals":
      return { ...p, signals: ev.data };
    case "status":
      return { ...p, status: ev.data };
    case "sources":
      return { ...p, sources: ev.data };
    case "message":
      return { ...p, message: ev.data, status: null };
    case "notes":
      return { ...p, notes: ev.data.notes };
    case "error":
      return { ...p, error: ev.data, status: null };
    case "done":
      return { ...p, done: true };
    default:
      return p;
  }
}

export function toSignals(s: SignalsEvent): TurnSignals {
  return {
    intent: s.intent,
    relation: s.relation,
    rule: s.rule,
    reason: s.reason,
    tier_before: s.tier_from,
    tier_after: s.tier_to,
    topic_id: s.topic,
    topic_title: s.topic_title,
    why: s.why,
  };
}

/** 剛收到的回覆轉成和歷史紀錄相同的形狀，用同一個元件顯示。 */
export function toTurn(p: PendingTurn): AgentTurn | null {
  const m = p.message;
  if (!m) return null;
  return {
    id: m.turn_id,
    thread_id: m.thread.id,
    user_text: p.userText,
    assistant_text: m.text,
    tier: m.tier,
    created_at: "",
    latency_ms: 0,
    model: "",
    rewritten: m.check.rewritten,
    fallback: m.check.fallback,
    corrected: false,
    sources: (p.sources?.chunks ?? []).map((c) => ({
      chunk_id: c.chunk_id,
      score: c.score,
      rank: c.n,
      doc_title: c.doc_title,
      section_path: c.section_path,
    })),
    notes: p.notes,
    signals: p.signals && toSignals(p.signals),
  };
}

interface TurnStore {
  pending: PendingTurn | null;
  /** 送出一則訊息。同時只處理一則；失敗時回傳 false，讓輸入框保留文字。 */
  send: (args: Send) => Promise<boolean>;
  clear: () => void;
}

export const isBusy = (p: PendingTurn | null): boolean => !!p && !p.done;

export const useTurns = create<TurnStore>()((set, get) => ({
  pending: null,
  clear: () => {
    if (!isBusy(get().pending)) set({ pending: null });
  },
  send: async (args) => {
    if (isBusy(get().pending)) return false;
    const corrects = "corrects" in args ? args.corrects : null;
    set({
      pending: {
        sessionId: args.sessionId,
        userText: args.text,
        corrects,
        thread: null,
        signals: null,
        status: null,
        sources: null,
        message: null,
        notes: [],
        error: null,
        done: false,
      },
    });
    const update = (fn: (p: PendingTurn) => PendingTurn) =>
      set((s) => (s.pending ? { pending: fn(s.pending) } : s));
    try {
      await postSSE<AgentEvent>(
        corrects ? `/turns/${corrects}/as-new-question` : "/chat/messages",
        corrects ? {} : { text: args.text, session_id: args.sessionId },
        (ev) => update((p) => applyEvent(p, ev)),
      );
    } catch (e) {
      const err = e as Partial<ErrorEvent>;
      update((p) => ({
        ...p,
        error: { code: err.code ?? "error", message: err.message ?? String(e), hint: err.hint ?? "" },
      }));
    }
    const last = get().pending;
    // 串流中途斷線：後端會在背景寫完紀錄，重新整理對話就看得到
    if (last && !last.message && !last.error)
      update((p) => ({ ...p, error: { code: "stream", message: "連線中斷，還沒收到回覆", hint: "重新送出一次" } }));
    await invalidateAgent(queryClient);
    update((p) => ({ ...p, done: true, status: null }));
    return !get().pending?.error;
  },
}));
