// 一輪對話的 SSE 狀態：status → sources → (trace) → message → done。
// message 事件代表回覆「已通過輸出檢查」；前端只做打字效果，不是邊生成邊送。
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useRef, useState } from "react";

import { qk } from "@/api/hooks";
import { postSSE } from "@/api/sse";
import type {
  ErrorEvent,
  MessageEvent,
  SourcesEvent,
  StatusEvent,
  Thread,
  TraceAttempt,
  TraceTurn,
} from "@/api/types";

export interface PendingTurn {
  /** 這一輪所屬的問題串；新問題在收到 thread 事件前為 null */
  threadId: string | null;
  kind: "ask" | "followup" | "more_hints";
  userText: string;
  thinking: string;
  status: StatusEvent | null;
  sources: SourcesEvent | null;
  attempts: TraceAttempt[];
  traceTurn: TraceTurn | null;
  message: MessageEvent | null;
  error: ErrorEvent | null;
  done: boolean;
}

export type StartArgs =
  | { kind: "ask"; sessionId: string; question: string; thinking: string; phase?: string }
  | { kind: "followup"; threadId: string; text: string; thinking: string; phase?: string }
  | { kind: "more_hints"; threadId: string; thinking: string };

export function useTurnStream(trace: boolean, onThread: (th: Thread) => void) {
  const qc = useQueryClient();
  const [pending, setPending] = useState<PendingTurn | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const busy = !!pending && !pending.done;

  const start = useCallback(
    async (args: StartArgs) => {
      abortRef.current?.abort();
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      const init: PendingTurn = {
        threadId: args.kind === "ask" ? null : args.threadId,
        kind: args.kind,
        userText: args.kind === "ask" ? args.question : args.kind === "followup" ? args.text : "",
        thinking: args.thinking,
        status: null,
        sources: null,
        attempts: [],
        traceTurn: null,
        message: null,
        error: null,
        done: false,
      };
      setPending(init);
      const update = (fn: (p: PendingTurn) => PendingTurn) => setPending((p) => (p ? fn(p) : p));

      let path: string;
      let body: Record<string, unknown>;
      if (args.kind === "ask") {
        path = `/sessions/${args.sessionId}/threads`;
        body = { question: args.question, thinking: args.thinking, phase: args.phase || null, trace };
      } else if (args.kind === "followup") {
        path = `/threads/${args.threadId}/messages`;
        body = { text: args.text, thinking: args.thinking, phase: args.phase || null, trace };
      } else {
        path = `/threads/${args.threadId}/more-hints`;
        body = { thinking: args.thinking, trace };
      }

      let threadId = args.kind === "ask" ? null : args.threadId;
      let sessionId = args.kind === "ask" ? args.sessionId : null;
      try {
        await postSSE(
          path,
          body,
          (ev) => {
            switch (ev.event) {
              case "thread": {
                const th = ev.data;
                threadId = th.id;
                sessionId = th.session_id;
                update((p) => ({ ...p, threadId: th.id }));
                onThread(th);
                break;
              }
              case "status":
                update((p) => ({ ...p, status: ev.data }));
                break;
              case "sources":
                update((p) => ({ ...p, sources: ev.data }));
                break;
              case "trace":
                if (ev.data.attempt) {
                  const a = ev.data.attempt;
                  update((p) => ({ ...p, attempts: [...p.attempts, a] }));
                }
                if (ev.data.turn) {
                  const tt = ev.data.turn;
                  update((p) => ({ ...p, traceTurn: tt }));
                }
                break;
              case "message":
                update((p) => ({ ...p, message: ev.data, status: null }));
                break;
              case "error":
                update((p) => ({ ...p, error: ev.data, status: null }));
                break;
              case "done":
                update((p) => ({ ...p, done: true }));
                break;
            }
          },
          ctrl.signal,
        );
      } catch (e) {
        if (e instanceof DOMException && e.name === "AbortError") return;
        const err = e as { code?: string; message?: string; hint?: string };
        update((p) => ({
          ...p,
          error: { code: err.code ?? "error", message: err.message ?? String(e), hint: err.hint ?? "" },
        }));
      } finally {
        update((p) => ({ ...p, done: true, status: null }));
        if (threadId) await qc.invalidateQueries({ queryKey: ["thread", threadId] });
        // 追問與更多提示沒有 thread 事件、不知道 sessionId：側欄的層級與輪數一律重新整理
        await qc.invalidateQueries({ queryKey: sessionId ? qk.session(sessionId) : ["session"] });
        void qc.invalidateQueries({ queryKey: qk.dashboard });
      }
    },
    [trace, onThread, qc],
  );

  const clear = useCallback(() => {
    abortRef.current?.abort();
    setPending(null);
  }, []);

  return { pending, busy, start, clear };
}
