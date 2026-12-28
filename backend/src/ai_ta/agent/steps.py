"""Agent 專用的 pipeline 步驟：準備素材（工具、引導摘要）→ 產生回覆（模型＋講義）→ 三關輸出檢查。

前後的 RecordInput、Finalize 沿用原有步驟，所以紀錄格式和舊版相同。
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any

from ai_ta.agent import direct
from ai_ta.agent import reply as rp
from ai_ta.agent.signals import rules
from ai_ta.agent.signals.faq import FaqTitles
from ai_ta.agent.skills import SkillBook
from ai_ta.agent.turn import AgentTurn
from ai_ta.domain import Attempt, Effort
from ai_ta.ports.audit import AuditEventType
from ai_ta.ports.llm import ChatMessage
from ai_ta.ports.vector_store import Chunk, ScoredChunk
from ai_ta.rag.retriever import RetrievalResult
from ai_ta.tutor.context import TurnContext, TutorDeps
from ai_ta.tutor.events import EventSink, status
from ai_ta.tutor.hint_brief import build_brief, mentions_idea
from ai_ta.tutor.output_check import (
    CheckContext,
    CheckResult,
    ModelJudge,
    SolutionJudge,
    SolutionVerdict,
    SourceRef,
    Violation,
    ViolationCode,
    rewrite_as_hint,
)
from ai_ta.tutor.output_check.known_calls import unknown_calls
from ai_ta.tutor.output_check.rule_based import question_sentences
from ai_ta.tutor.output_check.solution_judge import code_of
from ai_ta.tutor.prompt_builder import BuiltPrompt
from ai_ta.tutor.steps import FinalizeStep, RecordInputStep, TurnStep, source_cards
from ai_ta.tutor.steps.generate import generate_draft
from ai_ta.tutor.token_budget import estimate_messages

Embed = Callable[[Sequence[str]], Awaitable[Any]]
MAX_SOURCES = 3
# 第 1 層還在確認狀況，不能先說對錯：3B 會稱讚「隨機切 8:2 是好的做法」
# 重寫時模型偶爾把修正說明講給學生聽（「剛才的做法有問題：沒有回應學生說的……」）
_RETRY_ECHO = re.compile(
    r"(?<!你)剛才的(?:回答|做法|回覆|說法)(?:有(?:問題|誤)|不(?:太|夠)?(?:正確|對|好|清楚|完整)|錯)"
    r"|沒有回應|第一句要?|學生說")
FACT_TEMPERATURE = 0.0  # 規則和定義要照文件說，不需要變化
# 和常見問題的標題這麼像，就把標題加進查詢；原本就查得到時要更像才加
FAQ_WEAK, FAQ_STRONG = 0.75, 0.80
_VERDICT = re.compile(r"(?:好的?|不錯的?|正確的?|對的|很棒的?|合理的?)(?:做法|想法|方向|選擇|方法|開始|主意)"
                      r"|(?:想法|方向|做法)(?:是|很)?(?:正確|沒錯|不錯|很好|對)|猜對|說得對|完全正確|沒錯|不錯|很好|很棒|很合理"
                      r"|問題不大|沒(?:有|什麼)?問題|沒關係")
# 說學生「試過」。「你檢查過」「你算過」不算，那些通常是重述學生剛說的話
_SAYS_TRIED = re.compile(
    r"你(?:們)?(?:已經?|現在|剛剛|剛才|之前|先前|目前)*(?:嘗試|試|做|用|複製)(?:過(?!採樣)|了(?!解))")
_DID = re.compile(r"(?:試|做|用|複製)(?:過(?!採樣)|了(?!解))|我(?:是|都)?用")  # 學生的話裡提到已經做了什麼
CODE_VIOLATIONS = frozenset({ViolationCode.CODE_TOO_LONG, ViolationCode.FULL_DEFINITION,
                             ViolationCode.TIER_CODE_LIMIT, ViolationCode.COMPLETE_SOLUTION})


@dataclass(frozen=True)
class ReplyTools:
    """產生回覆需要的共用元件。"""

    skills: SkillBook
    styles: rp.StyleBook
    judge: SolutionJudge
    model_judge: ModelJudge | None = None
    embed: Embed | None = None
    faq: FaqTitles | None = None


def agent_steps(turn: AgentTurn, tools: ReplyTools) -> list[TurnStep]:
    return [RecordInputStep(), PrepareStep(turn, tools.faq), ReplyStep(turn, tools), FinalizeStep()]


def _ids(ctx: TurnContext) -> dict[str, str]:
    return {"session_id": ctx.request.session_id, "thread_id": ctx.request.thread_id, "turn_id": ctx.turn_id}


class PrepareStep:
    """寫入判讀結果，呼叫規劃好的工具，整理成引導摘要。"""

    name = "agent_prepare"
    always = False

    def __init__(self, turn: AgentTurn, faq: FaqTitles | None = None) -> None:
        self.turn = turn
        self.faq = faq

    async def run(self, ctx: TurnContext, deps: TutorDeps, sink: EventSink) -> None:
        t, s, d = self.turn, self.turn.signals, self.turn.decision
        ctx.tier_decision = d
        info = {"intent": s.intent.value, "relation": s.relation.value, "topic": t.topic.id if t.topic else None,
                "stuck": s.stuck, "effort": s.effort.value, "effort_quote": s.effort_quote,
                "effort_new": s.effort_new, "rule": d.rule, "reason": d.reason, "approach": d.approach,
                "tier_from": int(d.previous), "tier_to": int(d.tier), "skill": t.plan.skill, "why": list(s.reasons)}
        deps.audit.append(AuditEventType.STUDENT_SIGNALS, info, **_ids(ctx))
        ctx.trace["signals"] = info
        ctx.trace["tier"] = {"from": int(d.previous), "to": int(d.tier), "reason": d.reason, "policy": "adaptive"}
        await sink.emit("signals", {**info, "topic_title": t.topic.title if t.topic else None})
        if t.direct_reply:
            ctx.final_text, ctx.gated, ctx.stop = t.direct_reply, True, True
            ctx.gate_info = {"gate": "skill", **t.gate}
            ctx.trace["tools"] = t.tools.log
            return

        await status(sink, "retrieving")
        if t.plan.skill == "answer-fact":
            await self._lookup(ctx, deps, sink)
        else:
            await self._guide(ctx, deps, sink)
        ctx.trace["tools"] = t.tools.log

    async def _lookup(self, ctx: TurnContext, deps: TutorDeps, sink: EventSink) -> None:
        """查事實。和某個常見問題很像時，把它的標題加進查詢；接續的短句單獨查不到時，加上前一個問題。"""
        t = self.turn
        query = t.plan.query or t.signals.fact_question or t.text
        if t.tools.can("kb_search"):
            first: RetrievalResult = await t.tools.call("kb_search", query=query, phase=ctx.phase, top_k=4)
            title, score = await self._title(query)
            if score >= (FAQ_WEAK if first.low_confidence else FAQ_STRONG):
                query = f"{title} {query}"
            elif first.low_confidence and t.previous_text and rules.is_followup(t.text):
                query = f"{t.previous_text[:80]} {query}"
        await self._search(ctx, deps, sink, query, top_k=4)

    async def _title(self, question: str) -> tuple[str, float]:
        return await self.faq.nearest(question) if self.faq else ("", 0.0)

    async def _embedded_fact(self, ctx: TurnContext) -> ScoredChunk | None:
        """第一次提問時夾帶的事實問題：找出能回答它的那一段，沒有把握就不附。"""
        t = self.turn
        question = t.signals.fact_question
        if not question or int(t.decision.tier) != 1 or not t.tools.can("kb_search"):
            return None
        title, score = await self._title(question)
        query = f"{title} {question}" if score >= FAQ_WEAK else question
        res: RetrievalResult = await t.tools.call("kb_search", query=query, phase=ctx.phase, top_k=4)
        return res.chunks[0] if res.chunks and not res.low_confidence else None

    async def _guide(self, ctx: TurnContext, deps: TutorDeps, sink: EventSink) -> None:
        t = self.turn
        t.fact_chunk = await self._embedded_fact(ctx)
        if t.tools.can("map_read"):
            t.memory = await t.tools.call("map_read", topic_id=t.topic.id if t.topic else None,
                                          thread_id=ctx.thread.id, resumed_from=t.state.resumed_from,
                                          use_map=t.use_map)
        t.brief = build_brief(signals=t.signals, decision=t.decision, topic=t.topic, text=t.text, memory=t.memory)
        ctx.trace["brief"] = t.brief.to_dict()
        query = t.plan.query or (f"{t.topic.title} {t.text}" if t.topic else t.text)
        await self._search(ctx, deps, sink, query, top_k=6, prefer=t.topic.lectures if t.topic else ())
        tech = t.brief.technique
        if tech and tech.code_hint and t.tools.can("kb_code_hint"):
            chunk: Chunk | None = await t.tools.call("kb_code_hint", name=tech.code_hint)
            if chunk is not None:
                t.code_hint = SourceRef(n=1, doc_title=chunk.doc_title, section_path=chunk.section_path,
                                        text=chunk.text)
                ctx.trace["code_hint"] = chunk.section_path

    async def _search(self, ctx: TurnContext, deps: TutorDeps, sink: EventSink, query: str, *, top_k: int,
                      prefer: tuple[str, ...] = ()) -> None:
        t = self.turn
        if not t.tools.can("kb_search"):
            return
        res: RetrievalResult = await t.tools.call("kb_search", query=query, phase=ctx.phase, top_k=top_k)
        if prefer:  # 這個主題對應的講義排前面
            ranked = sorted(res.chunks, key=lambda c: not any(_is_lecture(c.chunk.doc_id, p) for p in prefer))
            res = res.model_copy(update={"chunks": ranked[:MAX_SOURCES]})
        if t.fact_chunk is not None:  # 會引用原文，所以固定是第 1 個來源
            rest = [c for c in res.chunks if c.chunk.id != t.fact_chunk.chunk.id]
            res = res.model_copy(update={"chunks": [t.fact_chunk, *rest][:MAX_SOURCES], "low_confidence": False})
        ctx.query, ctx.retrieval, t.retrieval = query, res, res
        cards = source_cards(res)
        deps.audit.append(
            AuditEventType.RETRIEVAL,
            {"query": res.query, "mode": res.mode, "confidence": res.confidence, "low_confidence": res.low_confidence,
             "code_hint": None, "timings_ms": res.timings_ms,
             "chunks": [{k: c[k] for k in ("n", "chunk_id", "doc_title", "section_path", "score")} for c in cards]},
            **_ids(ctx))
        shown = [] if res.low_confidence else cards
        await sink.emit("sources", {"chunks": shown, "confidence": res.confidence,
                                    "low_confidence": res.low_confidence, "mode": res.mode})


def _is_lecture(doc_id: str, lecture: str) -> bool:
    """主題表寫 methods-04，索引裡的文件代號是 curated-methods:04_類別不平衡。"""
    if lecture.startswith("methods-"):
        return doc_id == lecture or doc_id.startswith(f"curated-methods:{lecture.removeprefix('methods-')}_")
    return doc_id == lecture


class ReplyStep:
    """模型寫回覆，接上講義內容，通過三關檢查才算完成。"""

    name = "agent_reply"
    always = False

    def __init__(self, turn: AgentTurn, tools: ReplyTools) -> None:
        self.turn = turn
        self.tools = tools

    async def run(self, ctx: TurnContext, deps: TutorDeps, sink: EventSink) -> None:
        if self.turn.plan.skill == "answer-fact":
            await self._fact(ctx, deps, sink)
        else:
            await self._guide(ctx, deps, sink)

    # ---- 分層引導 ----

    async def _guide(self, ctx: TurnContext, deps: TutorDeps, sink: EventSink) -> None:
        t = self.turn
        brief = t.brief
        assert brief is not None
        found = t.retrieval is not None and not t.retrieval.low_confidence
        t.style = rp.choose_style(brief, has_code_hint=t.code_hint is not None, found=found)
        ctx.trace["style"] = t.style
        t.hint_note = rp.hint_note(brief, t.style, t.code_hint)
        if t.style == "choice":
            t.technique_ids = tuple(c.id for c in brief.choices)
        elif t.style in ("technique", "example", "free_example") and brief.technique:
            t.technique_ids = (brief.technique.id,)
        if t.style in rp.PROGRAM_STYLES:
            times = sum(1 for x in ctx.history if (x.params or {}).get("style") == t.style)
            self._direct(ctx, rp.program_reply(brief, t.style, code_hint=t.code_hint, times=times), t.style)
            return

        prompts = deps.prompts.get(deps.params.prompt_version)
        chunks = t.retrieval.chunks if found and t.retrieval else []
        lead_limit = rp.lead_sentences(brief, t.style)
        fact, quote = "", ""
        if t.fact_chunk is not None and t.style == "direction":
            quote, source = (await self._quotes([t.fact_chunk], t.signals.fact_question))[0]
            fact = rp.quote_block(quote, source, 1)
        user = rp.brief_message(prompts, brief, t.style, rp.reference_text(chunks), quote)
        messages = rp.build_messages(prompts, self.tools.styles, skill=self.tools.skills["guide-with-hints"].body,
                                     style=t.style, tier=brief.tier, user=user, avoid=brief.avoid)
        self._set_prompt(ctx, deps, messages, chunks, t.style)
        previous = [x.assistant_text for x in ctx.history if x.assistant_text]
        hint_text = t.code_hint.text if t.code_hint else ""
        check_ctx = CheckContext(
            n_sources=1 if fact else 0,
            grounding_text="\n".join([user, hint_text, rp.technique_note(brief, "technique"),
                                      *(c.chunk.text for c in chunks), *previous,
                                      *(x.user_text for x in ctx.history)]),
            previous_replies=tuple(x.assistant_text for x in ctx.history if not x.gated),
            source_texts=(rp.reference_text(chunks),) if t.style == "explain" and chunks else (),
            student_text=t.text,
            example_questions=tuple(q for ex in prompts.examples for u in ex.turns
                                    for q in question_sentences(u.reply)),
        )

        async def review(draft: str) -> tuple[str, CheckResult, SolutionVerdict]:
            lead = rp.clean_draft(draft, lead_limit)
            res = deps.checker.check(lead, brief.tier, check_ctx)
            res = _with(res, self._extra_violations(res.text))
            if made_up := unknown_calls(code_of(res.text), check_ctx.grounding_text or ""):
                message = f"不要使用不存在的函式（{made_up[0]}），改用常見套件的函式，或用文字說明"
                res = _with(res, [Violation(ViolationCode.UNKNOWN_FUNCTION, message, True, {"functions": made_up})])
            full = "\n\n".join(p for p in (fact, rp.compose(prompts, brief, t.style, res.text, t.code_hint)) if p)
            verdict = self.tools.judge.judge(full, previous)
            if not verdict.complete and self.tools.model_judge is not None:
                verdict = await self.tools.model_judge.judge(full, f"{brief.topic_title}：{ctx.thread.title}")
            if verdict.complete:
                res = _with(res, [Violation(ViolationCode.COMPLETE_SOLUTION, verdict.reason, True, verdict.to_dict())])
            if res.passed:  # 接上講義之後再檢查一次整則回覆
                res = deps.checker.check(full, brief.tier, replace(check_ctx, previous_replies=(), source_texts=()))
            return full, res, verdict

        def rewrite(full: str, verdict: SolutionVerdict) -> CheckResult | None:
            if brief.tier < 2:
                return None  # 第 1 層不該有程式，重寫一次比較自然
            lead = rp.fixed_lead(self.tools.styles, brief, t.style)
            text = rewrite_as_hint(full, verdict, tier=brief.tier, lead=lead,
                                   question=prompts.tier(brief.tier).closing,
                                   known_text=check_ctx.grounding_text or "")
            again = deps.checker.check(text, brief.tier, replace(check_ctx, previous_replies=(), source_texts=()))
            return again if again.passed and not self.tools.judge.judge(again.text, previous).complete else None

        def fallback() -> CheckResult:
            lead = rp.fixed_lead(self.tools.styles, brief, t.style, times=max(0, len(ctx.history) - 1))
            text = "\n\n".join(p for p in (fact, rp.compose(prompts, brief, t.style, lead, t.code_hint)) if p)
            relaxed = replace(check_ctx, previous_replies=(), source_texts=(), student_text="")
            res = deps.checker.check(text, brief.tier, relaxed)
            if res.passed and not self.tools.judge.judge(res.text, previous).complete:
                return res
            return deps.checker.check(prompts.tier(brief.tier).fallback, brief.tier, relaxed)

        if not rp.needs_model(brief, t.style):
            ctx.final_check = fallback()
            ctx.final_text = ctx.final_check.text
            return
        limit = 0 if t.style in rp.LEAD_STYLES else deps.checker.rules.tier_limit(brief.tier)
        await self._loop(ctx, deps, sink, messages, review, rewrite, fallback, abort_limit=limit)

    def _extra_violations(self, text: str) -> list[Violation]:
        t, out = self.turn, []
        s = t.signals
        if s.effort is not Effort.NONE and s.effort_new and not mentions_idea(text, s.effort_quote):
            out.append(Violation(ViolationCode.IDEA_IGNORED,
                                 f"沒有回應學生說的「{s.effort_quote[:40]}」；第一句要具體提到它", True))
        if m := _RETRY_ECHO.search(text):
            message = f"不要提到修正說明（「{m.group(0)}」），直接對學生說話"
            out.append(Violation(ViolationCode.META_VOICE, message, True))
        tried = s.effort is Effort.ATTEMPT or any(e.kind is Effort.ATTEMPT for e in t.memory.efforts)
        if not tried and not _DID.search(t.text) and (m := _SAYS_TRIED.search(text)):
            out.append(Violation(ViolationCode.MISSTATED,
                                 f"他還沒有試，不要說「{m.group(0)}」；只是打算的話就說「你想…」", True))
        tech = t.brief.technique if t.brief and t.style in rp.LEAD_STYLES else None
        if tech and tech.name in text and not tech.mentioned_in(t.text):  # 學生自己說的做法可以重述
            out.append(Violation(ViolationCode.REPETITION, "不要重複做法的名稱，下面會介紹；只回應他說的內容", True))
        if int(t.decision.tier) == 1 and t.topic is not None:
            said = " ".join(e.quote for e in t.memory.efforts)
            seen = f"{t.text}\n{said}\n{t.topic.look_at}\n{t.topic.ask}\n{t.topic.title}"
            if t.style == "direction" and (m := _VERDICT.search(text)):
                out.append(Violation(ViolationCode.EARLY_VERDICT,
                                     f"還沒確認之前不要說「{m.group(0)}」，只說要先確認什麼", True))
            leak = [x.name for x in t.topic.techniques if x.mentioned_in(text) and not x.mentioned_in(seen)]
            if leak:
                message = f"第 1 層不要說出具體做法（{leak[0]}），只說要先看哪裡"
                out.append(Violation(ViolationCode.TECHNIQUE_LEAK, message, True, {"techniques": leak}))
        return out

    # ---- 查證回答 ----

    async def _fact(self, ctx: TurnContext, deps: TutorDeps, sink: EventSink) -> None:
        t = self.turn
        t.style = "fact"
        res = t.retrieval
        if res is None or res.low_confidence or not res.chunks:
            self._direct(ctx, direct.NOT_FOUND, "not_found")
            return
        chunks = res.chunks[:MAX_SOURCES]
        prompts = deps.prompts.get(deps.params.prompt_version)
        messages = rp.build_messages(prompts, self.tools.styles, skill=self.tools.skills["answer-fact"].body,
                                     style="fact", tier=1, user=rp.fact_message(prompts, chunks, t.text))
        self._set_prompt(ctx, deps, messages, chunks, "fact")
        ctx.options = deps.params.generation.model_copy(update={"temperature": FACT_TEMPERATURE})
        grounding = "\n".join([t.text, *(c.chunk.text for c in chunks)])
        check_ctx = CheckContext(n_sources=len(chunks), grounding_text=grounding)
        quotes = await self._quotes(chunks, t.signals.fact_question or t.text)
        t.hint_note = quotes[0][0] if quotes else ""
        ask = (f"知道這一點之後，「{t.guide_topic}」這一題你會怎麼做？" if t.guide_topic
               else "這會怎麼影響你接下來的做法？")

        def compose(answer: str) -> str:
            cited = [n for n in rp.cited_numbers(answer) if 1 <= n <= len(chunks)] or [1]
            n = cited[0]
            quote, source = quotes[n - 1] if n <= len(quotes) else quotes[0]
            return "\n\n".join(p for p in (answer, rp.quote_block(quote, source, n), f"**{ask}**") if p)

        async def review(draft: str) -> tuple[str, CheckResult, SolutionVerdict]:
            text = rp.drop_inference(rp.clean_draft(draft, 0), [c.chunk.text for c in chunks])
            if rp.says_no_answer(text):
                res = deps.checker.check(direct.NOT_FOUND, 1, replace(check_ctx, grounding_text=None))
                return res.text, res, SolutionVerdict(False)
            answer = deps.checker.check(text, 1, check_ctx)
            full = compose(answer.text)
            if answer.passed:
                answer = deps.checker.check(full, 1, check_ctx)
            return full, answer, SolutionVerdict(False)

        def fallback() -> CheckResult:
            text = compose(self.tools.styles["fact"].leads[0])
            return deps.checker.check(text, 1, replace(check_ctx, grounding_text=None))

        await self._loop(ctx, deps, sink, messages, review, lambda *_: None, fallback, abort_limit=0)

    async def _quotes(self, chunks: list[ScoredChunk], question: str) -> list[tuple[str, str]]:
        """每一段挑出和問題最像的一句原文。"""
        out = []
        for c in chunks:
            options = rp.quote_candidates(c)
            best = options[0] if options else ""
            if len(options) > 1 and self.tools.embed is not None:
                vecs = await self.tools.embed([question, *options[:24]])
                if vecs is not None:
                    best = options[int((vecs[1:] @ vecs[0]).argmax())]
            out.append((best, f"《{c.chunk.doc_title}》{c.chunk.section_path.split(' > ')[-1]}"))
        return out

    # ---- 共用 ----

    def _direct(self, ctx: TurnContext, text: str, style: str) -> None:
        ctx.final_text, ctx.gated, ctx.stop = text, True, True
        ctx.gate_info = {"gate": "skill", "style": style}

    def _set_prompt(self, ctx: TurnContext, deps: TutorDeps, messages: list[ChatMessage], chunks: list[ScoredChunk],
                    style: str) -> None:
        prompts = deps.prompts.get(deps.params.prompt_version)
        tokens = estimate_messages([m.content for m in messages])
        ctx.prompt = BuiltPrompt(messages=messages, prompt_version=prompts.version, example_ids=[style],
                                 chunks=chunks, history_turns_used=0, token_estimate=tokens)
        ctx.options = deps.params.generation
        ctx.trace["prompt"] = {"version": prompts.version, "examples": [style], "token_estimate": tokens,
                               "messages": [m.model_dump() for m in messages]}

    async def _loop(
        self, ctx: TurnContext, deps: TutorDeps, sink: EventSink, messages: list[ChatMessage],
        review: Callable[[str], Awaitable[tuple[str, CheckResult, SolutionVerdict]]],
        rewrite: Callable[[str, SolutionVerdict], CheckResult | None], fallback: Callable[[], CheckResult], *,
        abort_limit: int,
    ) -> None:
        """生成 → 檢查 → 程式碼問題就改寫，其他問題就重新生成 → 仍不通過用保底。"""
        assert ctx.options is not None and ctx.tier_decision is not None
        p = deps.params
        tier = int(ctx.tier_decision.tier)
        prompts = deps.prompts.get(p.prompt_version)
        trace: list[dict[str, Any]] = []
        ctx.trace["attempts"] = trace
        current = messages

        async def note(seq: str | int, res: CheckResult, **extra: Any) -> None:
            deps.audit.append(AuditEventType.OUTPUT_CHECK, {"seq": seq, "tier": tier, **res.to_dict()}, **_ids(ctx))
            trace.append({"seq": seq, **extra, **res.to_dict()})
            await sink.emit("trace", {"attempt": trace[-1]})

        for i in range(1 + max(0, p.max_retries)):
            temperature = ctx.options.temperature if i == 0 else p.retry_temperature
            await status(sink, "generating" if i == 0 else "rewriting", attempt=i + 1)
            draft = await generate_draft(deps.llm, current, ctx.options.model_copy(update={"temperature": temperature}),
                                         abort_over_code_lines=abort_limit if p.early_abort else None)
            await status(sink, "checking", attempt=i + 1)
            full, result, verdict = await review(draft.text)
            attempt = Attempt(
                seq=i + 1, draft=draft.text, passed=result.passed, violations=tuple(result.codes),
                temperature=temperature, latency_ms=draft.latency_ms, finish_reason=draft.finish_reason,
                aborted_early=draft.aborted_early, prompt_tokens=draft.prompt_tokens,
                completion_tokens=draft.completion_tokens)
            ctx.attempts.append(attempt)
            deps.audit.append(
                AuditEventType.LLM_ATTEMPT,
                {"seq": i + 1, "model": deps.llm.model, "temperature": temperature, "draft": draft.text,
                 "finish_reason": draft.finish_reason, "aborted_early": draft.aborted_early,
                 "latency_ms": draft.latency_ms, "prompt_tokens": draft.prompt_tokens,
                 "completion_tokens": draft.completion_tokens}, **_ids(ctx))
            await note(i + 1, result, draft=draft.text, temperature=temperature, latency_ms=draft.latency_ms)
            if result.passed:
                ctx.final_text, ctx.final_check, ctx.rewritten = result.text, result, i > 0
                return
            blocking = {v.code for v in result.blocking}
            if blocking & CODE_VIOLATIONS:
                fixed = rewrite(full if verdict.complete else draft.text, verdict)
                if fixed is not None:
                    await note("rewrite", fixed, text=fixed.text)
                    ctx.final_text, ctx.final_check, ctx.rewritten = fixed.text, fixed, True
                    ctx.trace["rewritten_as_hint"] = True
                    return
            reasons = [v.message for v in result.blocking]
            extra = prompts.render("retry.md.j2", reasons=reasons)
            current = [*messages[:-1], ChatMessage(role="user", content=f"{messages[-1].content}\n\n{extra}")]
        fb = fallback()
        await note("fallback", fb, text=fb.text)
        ctx.final_text, ctx.final_check = fb.text, fb
        ctx.rewritten = ctx.fallback_used = True


def _with(res: CheckResult, extra: list[Violation]) -> CheckResult:
    if not extra:
        return res
    violations = (*res.violations, *extra)
    return CheckResult(passed=not any(v.blocking for v in violations), text=res.text, violations=violations,
                       metrics=res.metrics)
