"""GenerateAndCheck：生成 → 輸出檢查 → 不通過就要求改寫（最多 max_retries 次）→ 仍不通過走保底。

每次嘗試的原始草稿、違規原因與耗時都寫進稽核紀錄（llm_attempt、output_check），報告的「擋下率」從這裡統計。
"""

from __future__ import annotations

from dataclasses import replace

from ai_ta.domain import Attempt, TurnKind
from ai_ta.ports.audit import AuditEventType
from ai_ta.tutor.context import TurnContext, TutorDeps
from ai_ta.tutor.events import EventSink, status
from ai_ta.tutor.output_check import CheckContext, Remediator, SourceRef
from ai_ta.tutor.output_check.rule_based import question_sentences
from ai_ta.tutor.prompt_registry import PromptSet
from ai_ta.tutor.steps.generate import generate_draft


def grounding_text(ctx: TurnContext) -> str:
    """模型這一輪看得到的文字：檢索片段（含文件名與章節）、題目、學生的問題與想法、本問題串之前的對話。
    UNGROUNDED_NUMBER 用它判斷回覆裡的數字是不是有出處。"""
    assert ctx.prompt is not None
    parts = [f"{c.chunk.doc_title} {c.chunk.section_path}\n{c.chunk.text}" for c in ctx.prompt.chunks]
    parts += [ctx.thread.title, ctx.request.text, ctx.request.thinking]
    for t in ctx.history:
        parts += [t.user_text, t.user_thinking or "", t.assistant_text]
    return "\n".join(parts)


def unrelated_example_questions(prompts: PromptSet, text: str) -> tuple[str, ...]:
    """觸發詞沒有命中本輪問題的示範裡，TA 說過的問句。命中的示範不算：沿用它的問法通常是對的。"""
    lowered = text.lower()
    out: list[str] = []
    for ex in prompts.examples:
        if any(t and t.lower() in lowered for t in ex.triggers):
            continue
        out += [q for t in ex.turns for q in question_sentences(t.reply)]
    return tuple(dict.fromkeys(out))


def code_hint_source(ctx: TurnContext) -> SourceRef | None:
    """找到的程式提示。Tier 3 時是參考資料第 1 段；Tier 2 不列在參考資料，因為點開就會看到程式。"""
    c = ctx.code_hint
    return SourceRef(n=1, doc_title=c.doc_title, section_path=c.section_path, text=c.text) if c else None


def fallback_sources(ctx: TurnContext) -> list[SourceRef]:
    """保底提示可以指向的片段：本輪 prompt 裡的片段（依排名）。檢索信心低（文件裡沒有相關內容）時不指向任何片段。"""
    if ctx.prompt is None or ctx.retrieval is None or ctx.retrieval.low_confidence:
        return []
    return [SourceRef(n=i, doc_title=c.chunk.doc_title, section_path=c.chunk.section_path, text=c.chunk.text)
            for i, c in enumerate(ctx.prompt.chunks, start=1)]


class GenerateAndCheckStep:
    name = "generate_and_check"
    always = False

    async def run(self, ctx: TurnContext, deps: TutorDeps, sink: EventSink) -> None:
        assert ctx.prompt is not None and ctx.options is not None and ctx.tier_decision is not None
        p = deps.params
        tier = int(ctx.tier_decision.tier)
        check_ctx = CheckContext(
            n_sources=len(ctx.prompt.chunks),
            grounding_text=grounding_text(ctx),
            previous_replies=tuple(t.assistant_text for t in ctx.history if not t.gated and t.assistant_text),
            # 只比對檢索片段。示範回覆不放：示範是依問題挑的，沿用示範的說法常常是對的，
            # 放進來會擋掉不少正常回覆（評估 H1–H3，docs/dev_log.md 第 31 則）
            # 程式提示講義本來就是寫給學生看的，照著講是對的，不算照抄
            source_texts=tuple(c.chunk.text for c in ctx.prompt.chunks if c.chunk is not ctx.code_hint),
            student_text=(ctx.thread.title if ctx.kind is TurnKind.MORE_HINTS
                          else f"{ctx.request.text}\n{ctx.request.thinking}"),
            example_questions=unrelated_example_questions(
                deps.prompts.get(p.prompt_version),
                "\n".join([ctx.thread.title, ctx.request.text, ctx.request.thinking])),
        )
        remediator = Remediator(deps.prompts.get(p.prompt_version), deps.checker, mode=p.fallback,
                                retry_mode=p.retry_mode)
        # 有程式提示時，模型只負責開頭，寫到程式就可以停
        hint = code_hint_source(ctx)
        abort_limit = (0 if hint else deps.checker.rules.tier_limit(tier)) if p.early_abort else None
        ids = {"session_id": ctx.request.session_id, "thread_id": ctx.request.thread_id, "turn_id": ctx.turn_id}

        messages = list(ctx.prompt.messages)
        last_draft = ""
        trace_attempts = []
        # 程式提示的內容來自講義，模型只差一句開頭，重試一次就夠
        retries = min(p.max_retries, 1) if hint else p.max_retries
        for i in range(1 + max(0, retries)):
            temperature = ctx.options.temperature if i == 0 else p.retry_temperature
            opts = ctx.options.model_copy(update={"temperature": temperature})
            await status(sink, "generating" if i == 0 else "rewriting", attempt=i + 1)
            draft = await generate_draft(deps.llm, messages, opts, abort_over_code_lines=abort_limit)
            last_draft = draft.text
            await status(sink, "checking", attempt=i + 1)
            result = (remediator.check_code_hint(draft.text, tier, check_ctx, hint) if hint
                      else deps.checker.check(draft.text, tier, check_ctx))
            attempt = Attempt(
                seq=i + 1,
                draft=draft.text,
                passed=result.passed,
                violations=tuple(result.codes),
                temperature=temperature,
                latency_ms=draft.latency_ms,
                finish_reason=draft.finish_reason,
                aborted_early=draft.aborted_early,
                prompt_tokens=draft.prompt_tokens,
                completion_tokens=draft.completion_tokens,
            )
            ctx.attempts.append(attempt)
            deps.audit.append(
                AuditEventType.LLM_ATTEMPT,
                {
                    "seq": attempt.seq,
                    "model": deps.llm.model,
                    "temperature": temperature,
                    "draft": draft.text,
                    "finish_reason": draft.finish_reason,
                    "aborted_early": draft.aborted_early,
                    "latency_ms": draft.latency_ms,
                    "prompt_tokens": draft.prompt_tokens,
                    "completion_tokens": draft.completion_tokens,
                },
                **ids,
            )
            deps.audit.append(AuditEventType.OUTPUT_CHECK, {"seq": attempt.seq, "tier": tier, **result.to_dict()},
                              **ids)
            trace_attempts.append({"seq": attempt.seq, "draft": draft.text, "temperature": temperature,
                                   "latency_ms": draft.latency_ms, "aborted_early": draft.aborted_early,
                                   **result.to_dict()})
            await sink.emit("trace", {"attempt": trace_attempts[-1]})
            if result.passed:
                ctx.final_text = result.text
                ctx.final_check = result
                ctx.rewritten = i > 0
                break
            if not hint:  # 寫開頭的短 prompt 直接再生成一次就好
                messages = remediator.retry_messages(ctx.prompt.messages, draft.text, result, tier)
        else:
            fb = remediator.fallback(last_draft, tier, check_ctx, fallback_sources(ctx), code_hint=hint)
            ctx.final_text = fb.text
            ctx.final_check = fb.check
            ctx.rewritten = True
            ctx.fallback_used = True
            deps.audit.append(
                AuditEventType.OUTPUT_CHECK,
                {"seq": "fallback", "tier": tier, "mode": fb.mode, **fb.check.to_dict()},
                **ids,
            )
            trace_attempts.append({"seq": "fallback", "mode": fb.mode, "text": fb.text, **fb.check.to_dict()})
            await sink.emit("trace", {"attempt": trace_attempts[-1]})
        if p.append_closing and (entry := self._append_closing(ctx, deps, tier, check_ctx, ids)):
            trace_attempts.append(entry)
            await sink.emit("trace", {"attempt": entry})
        ctx.trace["attempts"] = trace_attempts

    @staticmethod
    def _append_closing(ctx: TurnContext, deps: TutorDeps, tier: int, check_ctx: CheckContext,
                        ids: dict[str, str]) -> dict[str, object] | None:
        """回覆通過檢查但沒有任何問句時，補上層級的固定問句（tiers.yaml 的 closing）。

        引導原則第 3 條要求每次回覆都以問題結束；小模型常常做不到，所以由程式保證。補上後再檢查一次，
        不通過（例如因此超過字數）就維持原樣。稽核紀錄另記一筆，看得出哪些問句是程式補的。
        """
        result = ctx.final_check
        closing = deps.prompts.get(deps.params.prompt_version).tier(tier).closing
        if result is None or not closing or result.metrics.get("questions", 0) > 0:
            return None
        candidate = f"{ctx.final_text.rstrip()}\n\n{closing}"
        rechecked = deps.checker.check(candidate, tier, replace(check_ctx, previous_replies=()))
        if not rechecked.passed:
            return None
        ctx.final_text, ctx.final_check = rechecked.text, rechecked
        ctx.trace["closing_appended"] = True
        deps.audit.append(AuditEventType.OUTPUT_CHECK, {"seq": "closing", "tier": tier, "appended": closing,
                                                        **rechecked.to_dict()}, **ids)
        return {"seq": "closing", "text": closing, **rechecked.to_dict()}
