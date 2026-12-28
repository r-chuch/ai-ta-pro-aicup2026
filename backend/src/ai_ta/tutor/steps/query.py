"""QueryBuilder：問題 + 想法 + 本問題串最近 N 輪的學生輸入（基本版直接串接）。"""

from __future__ import annotations

from ai_ta.domain import TurnKind
from ai_ta.tutor.context import TurnContext, TutorDeps
from ai_ta.tutor.events import EventSink


class QueryBuildStep:
    name = "query"
    always = False

    async def run(self, ctx: TurnContext, deps: TutorDeps, sink: EventSink) -> None:
        n = deps.params.history_turns
        parts: list[str] = []
        if ctx.kind is not TurnKind.ASK:
            parts.append(ctx.thread.title)
        recent = [t for t in ctx.history if t.kind is not TurnKind.MORE_HINTS][-n:] if n > 0 else []
        # 之前回合的「想法」也要帶進來：按「更多提示」時本輪沒有新的問題與想法，只靠標題會漏掉關鍵詞
        # （實測：「我猜是類別不平衡」沒帶進查詢，信心從 0.642 掉到 0.587，檢索到不相關的評分說明）
        for t in recent:
            parts.extend([t.user_text, t.user_thinking or ""])
        parts.extend([ctx.request.text, ctx.request.thinking])
        seen: set[str] = set()
        uniq = []
        for p in parts:
            p = p.strip()
            if p and p not in seen:
                seen.add(p)
                uniq.append(p)
        ctx.query = "\n".join(uniq)
        ctx.trace["query"] = ctx.query
