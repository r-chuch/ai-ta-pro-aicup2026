"""PromptBuild：固定模板，示範對話依 Phase／Tier 挑選，並控制 token 預算。"""

from __future__ import annotations

from ai_ta.tutor.context import TurnContext, TutorDeps
from ai_ta.tutor.events import EventSink
from ai_ta.tutor.prompt_builder import PromptBuilder, PromptInput


class PromptBuildStep:
    name = "prompt"
    always = False

    async def run(self, ctx: TurnContext, deps: TutorDeps, sink: EventSink) -> None:
        p = deps.params
        assert ctx.tier_decision is not None
        builder = PromptBuilder(
            deps.prompts.get(p.prompt_version),
            budget=p.budget,
            examples_in_prompt=p.examples_in_prompt,
            max_reply_chars=p.max_reply_chars,
            history_mode=p.history_mode,
            context_placement=p.context_placement,
        )
        res = ctx.retrieval
        ctx.prompt = builder.build(
            PromptInput(
                phase=ctx.phase,
                tier=int(ctx.tier_decision.tier),
                kind=ctx.kind,
                question=ctx.request.text,
                thinking=ctx.request.thinking,
                thread_question=ctx.thread.title,
                history=ctx.history,
                chunks=res.chunks if res else [],
                low_confidence=res.low_confidence if res else True,
                code_hint=ctx.code_hint is not None,
            )
        )
        ctx.options = p.generation
        ctx.trace["prompt"] = {
            "version": ctx.prompt.prompt_version,
            "examples": ctx.prompt.example_ids,
            "token_estimate": ctx.prompt.token_estimate,
            "blocks": ctx.prompt.block_tokens,
            "trims": ctx.prompt.trims,
            "messages": [m.model_dump() for m in ctx.prompt.messages],
        }
