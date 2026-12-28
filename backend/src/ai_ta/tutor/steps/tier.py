"""TierResolve：由 TierPolicy 決定這一輪的層級。層級變更在 Finalize 才寫回問題串。"""

from __future__ import annotations

from ai_ta.tutor.context import TurnContext, TutorDeps
from ai_ta.tutor.events import EventSink


class TierResolveStep:
    name = "tier"
    always = False

    async def run(self, ctx: TurnContext, deps: TutorDeps, sink: EventSink) -> None:
        ctx.tier_decision = deps.tier_policy.decide(ctx.thread, ctx.kind, ctx.history, ctx.request.text)
        ctx.trace["tier"] = {
            "from": int(ctx.tier_decision.previous),
            "to": int(ctx.tier_decision.tier),
            "reason": ctx.tier_decision.reason,
            "policy": deps.tier_policy.name,
        }
