"""PhaseResolver：使用 UI 選擇的 Phase；沒選就沿用問題串的 Phase。"""

from __future__ import annotations

from ai_ta.tutor.context import TurnContext, TutorDeps
from ai_ta.tutor.events import EventSink


class PhaseResolveStep:
    name = "phase"
    always = False

    async def run(self, ctx: TurnContext, deps: TutorDeps, sink: EventSink) -> None:
        ctx.phase = ctx.request.phase or ctx.thread.phase
