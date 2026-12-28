"""提示層級（HintTier）與層級狀態機。

基本版（Stage 1）規則：
- 新問題串從 Tier 1 開始。
- 「更多提示」讓層級 + 1，到 Tier 3 為止。
- 追問維持目前層級（基本版不自動升級）。
- 「新問題」「我解決了」結束問題串；下一個問題串重新從 Tier 1 開始。
"""

from __future__ import annotations

from enum import IntEnum

from ai_ta.domain.errors import TierLimitReachedError


class HintTier(IntEnum):
    DIRECTION = 1
    SPECIFIC = 2
    EXAMPLE = 3

    @classmethod
    def first(cls) -> HintTier:
        return cls.DIRECTION

    @classmethod
    def last(cls) -> HintTier:
        return cls.EXAMPLE

    @property
    def is_last(self) -> bool:
        return self is HintTier.last()

    def escalate(self) -> HintTier:
        """回傳下一個層級；已是最高層級時丟出 TierLimitReachedError。"""
        if self.is_last:
            raise TierLimitReachedError()
        return HintTier(self + 1)

    @property
    def label(self) -> str:
        return TIER_LABELS[self]


TIER_LABELS: dict[HintTier, str] = {
    HintTier.DIRECTION: "方向",
    HintTier.SPECIFIC: "具體提示",
    HintTier.EXAMPLE: "程式提示",
}
