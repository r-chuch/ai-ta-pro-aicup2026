"""ChatService：工作階段、問題串與對話輪（API 與 CLI 共用）。"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from typing import Any

from ai_ta.domain import Phase, QuestionThread, Session, TurnKind, new_id
from ai_ta.domain.errors import ValidationError as InputError
from ai_ta.ports.audit import AuditEventType, AuditLog
from ai_ta.ports.clock import Clock
from ai_ta.ports.repositories import SessionRepository, ThreadRepository, TurnRepository
from ai_ta.services.errors import to_user_error
from ai_ta.tutor.context import TurnContext, TurnRequest
from ai_ta.tutor.pipeline import TutorPipeline

log = logging.getLogger("ai_ta.chat")

SSEEvent = tuple[str, dict[str, Any]]
TITLE_MAX = 80


class QueueSink:
    def __init__(self, queue: asyncio.Queue[SSEEvent | None], *, trace: bool) -> None:
        self.queue = queue
        self.trace = trace

    async def emit(self, event: str, data: dict[str, Any]) -> None:
        if event == "trace" and not self.trace:
            return
        await self.queue.put((event, data))


class ChatService:
    def __init__(
        self,
        *,
        sessions: SessionRepository,
        threads: ThreadRepository,
        turns: TurnRepository,
        audit: AuditLog,
        clock: Clock,
        pipeline_factory: Callable[[], TutorPipeline],
        user_id: str = "local",
        is_busy: Callable[[], bool] = lambda: False,
    ) -> None:
        self.sessions = sessions
        self.threads = threads
        self.turns = turns
        self.audit = audit
        self.clock = clock
        self._pipeline_factory = pipeline_factory
        self.user_id = user_id
        self._is_busy = is_busy
        self._tasks: set[asyncio.Task[None]] = set()

    # ---- 工作階段 ----

    def create_session(self, *, title: str = "", phase: Phase = Phase.TASK) -> Session:
        now = self.clock.now()
        s = Session(id=new_id(), user_id=self.user_id, title=title.strip() or now.strftime("%m/%d %H:%M 的工作階段"),
                    current_phase=phase, created_at=now)
        self.sessions.add(s)
        self.audit.append(AuditEventType.SESSION_STARTED, {"title": s.title, "phase": phase.value,
                                                           "user_id": s.user_id}, session_id=s.id)
        return s

    def update_session(
        self, session_id: str, *, phase: Phase | None = None, archived: bool | None = None, title: str | None = None
    ) -> Session:
        s = self.sessions.get(session_id)
        if phase is not None and phase != s.current_phase:
            self.audit.append(AuditEventType.PHASE_CHANGED, {"from": s.current_phase.value, "to": phase.value},
                              session_id=s.id)
            s.current_phase = phase
        if archived is not None and archived != s.archived:
            self.audit.append(AuditEventType.SESSION_ARCHIVED, {"archived": archived}, session_id=s.id)
            s.archived = archived
        if title is not None and title.strip() and title.strip() != s.title:
            s.title = title.strip()
        self.sessions.update(s)
        return s

    # ---- 問題串 ----

    def open_thread(self, session_id: str, *, question: str, phase: Phase | None = None) -> QuestionThread:
        question = question.strip()
        if not question:
            raise InputError("「問題」欄是必填的")
        s = self.sessions.get(session_id)
        phase = phase or s.current_phase
        if phase != s.current_phase:
            self.update_session(session_id, phase=phase)
        title = question if len(question) <= TITLE_MAX else question[: TITLE_MAX - 1] + "…"
        t = QuestionThread(id=new_id(), session_id=session_id, phase=phase, title=title, opened_at=self.clock.now())
        self.threads.add(t)
        self.audit.append(AuditEventType.THREAD_OPENED, {"phase": phase.value, "question": question,
                                                         "tier": int(t.current_tier)},
                          session_id=session_id, thread_id=t.id)
        return t

    def close_thread(self, thread_id: str, *, resolved: bool, note: str = "") -> QuestionThread:
        t = self.threads.get(thread_id)
        closed = t.closed(resolved=resolved, now=self.clock.now())
        self.threads.update(closed)
        self.audit.append(
            AuditEventType.THREAD_CLOSED,
            {"status": closed.status.value, "final_tier": int(closed.current_tier), "note": note},
            session_id=t.session_id, thread_id=t.id,
        )
        return closed

    def feedback(self, turn_id: str, *, rating: int, comment: str = "") -> None:
        turn = self.turns.get(turn_id)
        if rating not in (-1, 1):
            raise InputError("rating 只能是 1（👍）或 -1（👎）")
        self.audit.append(AuditEventType.FEEDBACK, {"rating": rating, "comment": comment},
                          session_id=turn.session_id, thread_id=turn.thread_id, turn_id=turn.id)

    # ---- 一輪對話 ----

    def _request(self, thread: QuestionThread, kind: TurnKind, text: str, thinking: str,
                 phase: Phase | None) -> TurnRequest:
        thread.ensure_open()
        if kind is TurnKind.MORE_HINTS:
            thread.current_tier.escalate()  # Tier 3 時直接丟 TierLimitReachedError（API 回 409）
        elif not text.strip():
            raise InputError("「問題」欄是必填的")
        return TurnRequest(session_id=thread.session_id, thread_id=thread.id, kind=kind, text=text.strip(),
                           thinking=thinking.strip(), phase=phase)

    def prepare(self, thread_id: str, kind: TurnKind, *, text: str = "", thinking: str = "",
                phase: Phase | None = None) -> tuple[TurnRequest, Session, QuestionThread]:
        thread = self.threads.get(thread_id)
        req = self._request(thread, kind, text, thinking, phase)
        return req, self.sessions.get(thread.session_id), thread

    async def run(self, req: TurnRequest, session: Session, thread: QuestionThread) -> TurnContext:
        """不串流，直接回傳結果（CLI、基準測試用）。"""
        return await self._pipeline_factory().run(req, session=session, thread=thread)

    async def stream(
        self, req: TurnRequest, session: Session, thread: QuestionThread, *, trace: bool = False
    ) -> AsyncIterator[SSEEvent]:
        """SSE 事件流。用戶端中途斷線時，pipeline 仍在背景跑完並寫入紀錄。"""
        queue: asyncio.Queue[SSEEvent | None] = asyncio.Queue()
        sink = QueueSink(queue, trace=trace)
        pipeline = self._pipeline_factory()

        async def runner() -> None:
            try:
                if self._is_busy():
                    await sink.emit("status", {"phase": "queued"})
                ctx = await pipeline.run(req, session=session, thread=thread, sink=sink)
                if trace:
                    await sink.emit("trace", {"turn": {k: v for k, v in ctx.trace.items() if k != "attempts"}})
                await sink.emit("done", {"turn_id": ctx.turn.id if ctx.turn else None})
            except Exception as e:  # 轉成 SSE error 事件，並留下稽核紀錄
                err = to_user_error(e)
                if err.code == "internal_error":
                    log.exception("turn failed")
                self.audit.append(AuditEventType.TURN_FAILED, {"code": err.code, "message": err.message,
                                                               "kind": req.kind.value},
                                  session_id=req.session_id, thread_id=req.thread_id)
                await sink.emit("error", {"code": err.code, "message": err.message, "hint": err.hint})
            finally:
                await queue.put(None)

        task = asyncio.create_task(runner())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        while True:
            item = await queue.get()
            if item is None:
                break
            yield item

    async def wait_idle(self) -> None:
        if self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)
