"""基本版層級策略：層級完全由按鈕決定（作業 Stage 1 要求）。

- ask（新問題）：Tier 1。
- more_hints（更多提示）：目前層級 + 1；已是 Tier 3 時丟出 TierLimitReachedError。
- followup（追問）：維持目前層級，不自動升級。
"""

from __future__ import annotations

from collections.abc import Sequence

from ai_ta.domain import HintTier, QuestionThread, Turn, TurnKind
from ai_ta.tutor.tier_policy.base import TierDecision


class ButtonTierPolicy:
    name = "button"

    def decide(
        self, thread: QuestionThread, kind: TurnKind, history: Sequence[Turn], user_text: str
    ) -> TierDecision:
        current = thread.current_tier
        if kind is TurnKind.ASK and not history:
            return TierDecision(HintTier.first(), current, "新問題從 Tier 1 開始")
        if kind is TurnKind.MORE_HINTS:
            return TierDecision(current.escalate(), current, "學生按了「更多提示」")
        return TierDecision(current, current, "追問維持目前層級")
