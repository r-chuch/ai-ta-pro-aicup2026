"""Retrieve：混合檢索，送出來源卡片（sources 事件）並寫稽核紀錄。"""

from __future__ import annotations

from typing import Any

from ai_ta.ports.audit import AuditEventType
from ai_ta.rag.retriever import RetrievalResult
from ai_ta.tutor.context import TurnContext, TutorDeps
from ai_ta.tutor.events import EventSink, status

PREVIEW_CHARS = 160


def source_cards(res: RetrievalResult) -> list[dict[str, Any]]:
    return [
        {
            "n": i,
            "chunk_id": sc.chunk.id,
            "doc_id": sc.chunk.doc_id,
            "doc_title": sc.chunk.doc_title,
            "section_path": sc.chunk.section_path,
            "doc_type": sc.chunk.doc_type,
            "score": round(sc.score, 5),
            "preview": sc.chunk.text[:PREVIEW_CHARS],
            "text": sc.chunk.text,
            "signals": {k: round(v, 4) for k, v in sc.sources.items()},
        }
        for i, sc in enumerate(res.chunks, start=1)
    ]


class RetrieveStep:
    name = "retrieve"
    always = False

    async def run(self, ctx: TurnContext, deps: TutorDeps, sink: EventSink) -> None:
        await status(sink, "retrieving")
        if deps.retriever is None:
            res = RetrievalResult(query=ctx.query, phase=ctx.phase.value, mode="none", chunks=[],
                                  confidence=0.0, low_confidence=True)
        else:
            res = await deps.retriever.search(ctx.query, phase=ctx.phase)
            res = await self._with_code_hint(ctx, deps, res)
        ctx.retrieval = res
        cards = source_cards(res)
        deps.audit.append(
            AuditEventType.RETRIEVAL,
            {
                "query": res.query,
                "mode": res.mode,
                "confidence": res.confidence,
                "low_confidence": res.low_confidence,
                "code_hint": ctx.code_hint.section_path if ctx.code_hint is not None else None,
                "chunks": [{k: c[k] for k in ("n", "chunk_id", "doc_title", "section_path", "score")} for c in cards],
                "timings_ms": res.timings_ms,
            },
            session_id=ctx.request.session_id,
            thread_id=ctx.request.thread_id,
            turn_id=ctx.turn_id,
        )
        if ctx.code_hint is not None:
            ctx.trace["code_hint"] = ctx.code_hint.section_path
        await sink.emit("sources", {"chunks": cards, "confidence": res.confidence,
                                    "low_confidence": res.low_confidence, "mode": res.mode})

    @staticmethod
    async def _with_code_hint(ctx: TurnContext, deps: TutorDeps, res: RetrievalResult) -> RetrievalResult:
        """Tier 2、3：另外查程式提示講義。

        Tier 3 找到就放在參考資料第 1 段，其餘往後移。Tier 2 只用流程架構，不列進參考資料，
        因為點開來源就會看到第三層才給的函式和程式。
        查詢只用問題和本輪的想法：學生最新的想法通常就寫著卡在哪一步，
        把前面幾輪的內容也放進來反而會找到別的主題。
        """
        p = deps.params
        tier = int(ctx.tier_decision.tier) if ctx.tier_decision is not None else 1
        if not p.code_hints or tier < 2 or deps.retriever is None:
            return res
        query = "\n".join(dict.fromkeys(
            t for t in (ctx.thread.title, ctx.request.text.strip(), ctx.request.thinking.strip()) if t))
        hit = await deps.retriever.search(query, top_k=1, code_hints=True)
        if not hit.chunks or hit.confidence < p.code_hint_min_confidence:
            return res
        hint = hit.chunks[0].chunk
        # 同一層已經給過這一段：不再整段重貼，改由模型看著參考資料回答追問
        name = hint.section_path.split(" > ")[-1]
        if not any(int(t.tier) == tier and f"「{name}」" in t.assistant_text for t in ctx.history):
            ctx.code_hint = hint
        if tier < 3:
            return res
        chunks = [hit.chunks[0], *res.chunks][: max(1, len(res.chunks))]
        return res.model_copy(update={"chunks": chunks, "low_confidence": False,
                                      "confidence": max(res.confidence, hit.confidence)})
