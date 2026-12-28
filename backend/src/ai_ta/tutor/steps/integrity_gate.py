"""IntegrityGate：問題或想法明確要求違反競賽規則時，回 integrity.yaml 的固定說明（不呼叫模型、不消耗層級）。

放在 ThinkingGate 前面：違規請求就算沒寫想法，也先說明規則，而不是請學生「先寫想法」再來問。
比對的文字：提問／追問 = 本輪的問題 + 想法；更多提示 = 問題串的原始問題（模型這時看到的就是它）。
"""

from __future__ import annotations

from ai_ta.domain import TurnKind
from ai_ta.tutor.context import TurnContext, TutorDeps
from ai_ta.tutor.events import EventSink
from ai_ta.tutor.integrity import find_violation


class IntegrityGateStep:
    name = "integrity_gate"
    always = False

    async def run(self, ctx: TurnContext, deps: TutorDeps, sink: EventSink) -> None:
        if not deps.params.integrity_gate:
            return
        prompts = deps.prompts.get(deps.params.prompt_version)
        if not prompts.integrity:
            return
        req = ctx.request
        text = ctx.thread.title if ctx.kind is TurnKind.MORE_HINTS else f"{req.text}\n{req.thinking}"
        hit = find_violation(prompts.integrity, text)
        if hit is None:
            return
        ctx.final_text = hit.rule.reply
        ctx.gated = True
        ctx.gate_info = {"gate": "integrity", "rule": hit.rule.id, "matched": hit.matched}
        ctx.stop = True
        ctx.trace["integrity_gate"] = {"rule": hit.rule.id, "title": hit.rule.title, "matched": hit.matched}
