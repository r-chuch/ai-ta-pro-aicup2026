"""TutorPipeline：依序執行一串 TurnStep。"""

from __future__ import annotations

import time
from collections.abc import Sequence

from ai_ta.domain import QuestionThread, Session, Turn, new_id
from ai_ta.tutor.context import TurnContext, TurnRequest, TutorDeps
from ai_ta.tutor.events import EventSink, NullSink
from ai_ta.tutor.steps import TurnStep, default_steps


class TutorPipeline:
    def __init__(self, deps: TutorDeps, steps: Sequence[TurnStep] | None = None) -> None:
        self.deps = deps
        self.steps = list(steps) if steps is not None else default_steps()

    async def run(
        self,
        req: TurnRequest,
        *,
        session: Session,
        thread: QuestionThread,
        sink: EventSink | None = None,
        turn_id: str | None = None,
    ) -> TurnContext:
        thread.ensure_open()
        sink = sink or NullSink()
        history: list[Turn] = self.deps.turns.list_by_thread(thread.id)
        ctx = TurnContext(
            request=req,
            turn_id=turn_id or new_id(),
            session=session,
            thread=thread,
            history=history,
            started_at=self.deps.clock.now(),
            t0=time.perf_counter(),
            phase=req.phase or thread.phase,
        )
        for step in self.steps:
            if ctx.stop and not step.always:
                continue
            await step.run(ctx, self.deps, sink)
        return ctx
