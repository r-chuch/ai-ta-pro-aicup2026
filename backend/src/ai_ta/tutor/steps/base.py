"""TurnStep 介面。每一步只讀寫 TurnContext，透過 EventSink 送 SSE、透過 deps.audit 寫稽核紀錄。"""

from __future__ import annotations

from typing import Protocol

from ai_ta.tutor.context import TurnContext, TutorDeps
from ai_ta.tutor.events import EventSink


class TurnStep(Protocol):
    name: str
    always: bool  # True：即使前面的步驟設了 ctx.stop 也要執行（例如 Finalize）

    async def run(self, ctx: TurnContext, deps: TutorDeps, sink: EventSink) -> None: ...
