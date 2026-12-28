"""ThinkingGate：「我的想法」為空時，回覆改為請學生先說想法（不呼叫模型、不消耗層級）。

「更多提示」不需要重寫想法（學生只是按了按鈕），所以不擋。
"""

from __future__ import annotations

from ai_ta.domain import TurnKind
from ai_ta.tutor.context import TurnContext, TutorDeps
from ai_ta.tutor.events import EventSink


class ThinkingGateStep:
    name = "thinking_gate"
    always = False

    async def run(self, ctx: TurnContext, deps: TutorDeps, sink: EventSink) -> None:
        if not deps.params.require_thinking or ctx.kind is TurnKind.MORE_HINTS:
            return
        if ctx.request.thinking.strip():
            return
        prompts = deps.prompts.get(deps.params.prompt_version)
        ctx.final_text = prompts.render("ask_thinking.md.j2")
        ctx.gated = True
        ctx.gate_info = {"gate": "thinking"}
        ctx.stop = True
        ctx.trace["thinking_gate"] = "「我的想法」為空，請學生先說想法"
