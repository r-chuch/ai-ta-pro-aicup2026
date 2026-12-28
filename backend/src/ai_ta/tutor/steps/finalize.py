"""Finalize：寫入 turns（只能新增）與稽核紀錄，更新問題串層級，送出通過檢查的最終回覆。"""

from __future__ import annotations

import time

from ai_ta.domain import RetrievedRef, Turn
from ai_ta.ports.audit import AuditEventType
from ai_ta.tutor.context import TurnContext, TutorDeps
from ai_ta.tutor.events import EventSink


class FinalizeStep:
    name = "finalize"
    always = True

    async def run(self, ctx: TurnContext, deps: TutorDeps, sink: EventSink) -> None:
        req = ctx.request
        thread = ctx.thread
        decision = ctx.tier_decision
        tier = decision.tier if (decision and not ctx.gated) else thread.current_tier
        retrieved = tuple(
            RetrievedRef(chunk_id=sc.chunk.id, score=round(sc.score, 6), rank=i,
                         doc_title=sc.chunk.doc_title, section_path=sc.chunk.section_path)
            for i, sc in enumerate(ctx.prompt.chunks if ctx.prompt else [], start=1)
        )
        p_tok = sum(a.prompt_tokens or 0 for a in ctx.attempts) or None
        c_tok = sum(a.completion_tokens or 0 for a in ctx.attempts) or None
        opts = ctx.options or deps.params.generation
        turn = Turn(
            id=ctx.turn_id,
            thread_id=thread.id,
            session_id=req.session_id,
            seq=deps.turns.next_seq(thread.id),
            kind=req.kind,
            phase=ctx.phase,
            tier=tier,
            user_text=req.text,
            user_thinking=req.thinking,
            assistant_text=ctx.final_text,
            check_passed=ctx.final_check.passed if ctx.final_check else True,
            attempt_count=len(ctx.attempts),
            rewritten=ctx.rewritten,
            gated=ctx.gated,
            prompt_version=deps.prompts.get(deps.params.prompt_version).version,
            model=deps.llm.model if ctx.attempts else "",
            params=dict(ctx.gate_info) if ctx.gated else {**opts.model_dump(), "max_retries": deps.params.max_retries,
                                         "retry_temperature": deps.params.retry_temperature},
            latency_ms=int((time.perf_counter() - ctx.t0) * 1000),
            created_at=deps.clock.now(),
            retrieved=retrieved,
            fallback_used=ctx.fallback_used,
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            attempts=tuple(ctx.attempts),
        )
        deps.turns.append(turn)
        ctx.turn = turn
        ids = {"session_id": req.session_id, "thread_id": thread.id, "turn_id": turn.id}

        if decision is not None and decision.changed and not ctx.gated:
            ctx.thread = thread.with_tier(decision.tier)
            deps.threads.update(ctx.thread)
            deps.audit.append(
                AuditEventType.TIER_CHANGED,
                {"from": int(decision.previous), "to": int(decision.tier), "reason": decision.reason,
                 "policy": "adaptive" if decision.rule else deps.tier_policy.name, "rule": decision.rule or None},
                **ids,
            )
        check = {
            "passed": turn.check_passed,
            "attempts": turn.attempt_count,
            "rewritten": turn.rewritten,
            "fallback": turn.fallback_used,
        }
        deps.audit.append(
            AuditEventType.ASSISTANT_REPLY,
            {"seq": turn.seq, "kind": turn.kind.value, "phase": turn.phase.value, "tier": int(turn.tier),
             "text": turn.assistant_text, "gated": turn.gated, "gate": ctx.gate_info or None, "check": check,
             "prompt_version": turn.prompt_version, "model": turn.model, "latency_ms": turn.latency_ms},
            **ids,
        )
        await sink.emit(
            "message",
            {"turn_id": turn.id, "seq": turn.seq, "text": turn.assistant_text, "tier": int(turn.tier),
             "phase": turn.phase.value, "kind": turn.kind.value, "gated": turn.gated,
             "gate": ctx.gate_info.get("gate"), "check": check,
             "thread": {"id": ctx.thread.id, "current_tier": int(ctx.thread.current_tier),
                        "status": ctx.thread.status.value}},
        )
