"""RecordInput：先把學生這一輪的輸入寫進稽核紀錄（時間戳由伺服器產生）。"""

from __future__ import annotations

from ai_ta.ports.audit import AuditEventType
from ai_ta.tutor.context import TurnContext, TutorDeps
from ai_ta.tutor.events import EventSink


class RecordInputStep:
    name = "record_input"
    always = False

    async def run(self, ctx: TurnContext, deps: TutorDeps, sink: EventSink) -> None:
        req = ctx.request
        deps.audit.append(
            AuditEventType.USER_MESSAGE,
            {
                "kind": req.kind.value,
                "phase": (req.phase or ctx.thread.phase).value,
                "text": req.text,
                "thinking": req.thinking,
                "tier_before": int(ctx.thread.current_tier),
            },
            session_id=req.session_id,
            thread_id=req.thread_id,
            turn_id=ctx.turn_id,
        )
